"""The only door to a model. Any server with an OpenAI-style chat API fits behind it.

It enforces the monthly cost cap: the most a call can cost is reserved before
the call and replaced by the real cost after it, so parallel conversations cannot
overshoot the cap together.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Protocol

import httpx

log = logging.getLogger(__name__)

# USD per million tokens (input, output). Used for reservations, and for cost when a provider reports none.
PRICES = {"anthropic/claude-haiku-5.5": (0.10, 0.50), "openai/gpt-6-luna": (0.10, 0.50),
          "mistralai/mistral-5-flash": (0.105, 0.30), "anthropic/claude-sonnet-5.6": (2.0, 10.0),
          "mistralai/mistral-5-nano": (0.0525, 0.15), "mistral/mistral-5-nano": (0.105, 0.30), "openai/gpt-oss-120b": (0.35, 0.75),
          "mistral-5-flash": (0.21, 0.60), "mistral-5-nano": (0.105, 0.30)}  # the last two: straight from Mistral
OWN_TEMPERATURE = {"mistral-5-nano", "mistral/mistral-5-nano", "mistralai/mistral-5-nano"}  # these refuse a request that sets one
ALWAYS_THINK = {"mistral/mistral-5-nano", "mistralai/mistral-5-nano", "openai/gpt-oss-120b"}  # most of what these write is thoughts nobody reads
UNLISTED_PRICE = (10.0, 50.0)  # a model without a price is treated as expensive, never as free
MAX_OUTPUT_TOKENS = 1500
QUICK_TOKENS = 500  # an answer has about 120, so more than this is a model lost in thought
IMAGE_TOKENS = 3000
BUSY_WAIT, LONGEST_WAIT = 5.0, 10.0  # seconds before asking a busy service again


class CapReached(RuntimeError):
    """The month's budget does not cover another call."""


class ModelUnavailable(RuntimeError):
    """The provider failed after retries. The message is safe to show to staff."""


@dataclass
class Reply:
    text: str
    model: str
    cost_usd: float
    ms: int


class Budget(Protocol):
    def reserve(self, usd: float) -> int: ...
    def settle(self, reservation: int, usd: float) -> None: ...


class NoBudget:
    """For evals, which bring their own limit."""

    def reserve(self, usd: float) -> int:
        return 0

    def settle(self, reservation: int, usd: float) -> None:
        pass


class Gateway:
    def __init__(self, model: str, budget: Budget | None = None, base_url: str | None = None, api_key: str | None = None,
                 client: httpx.Client | None = None, retries: int = 3):
        self.model = model
        self.budget = budget or NoBudget()
        self.base_url = (base_url or os.environ.get("TRESEN_MODEL_URL") or "https://openrouter.ai/api/v1").rstrip("/")
        self.api_key = api_key or os.environ.get("TRESEN_MODEL_KEY") or os.environ.get("OPENROUTER_API_KEY") or ""
        self.client = client or httpx.Client(timeout=120)
        self.retries = retries
        self.quick = False  # someone is on the phone, so think little
        self.backups = [x.strip() for x in os.environ.get("TRESEN_MODEL_BACKUPS", "").split(",") if x.strip()]

    def body(self, messages: list[dict], schema_name: str, schema: dict, model: str | None = None) -> dict:
        model = model or self.model
        return _for_model({"messages": messages, "max_tokens": MAX_OUTPUT_TOKENS,
                           "response_format": {"type": "json_schema",
                                               "json_schema": {"name": schema_name, "strict": True, "schema": schema}}}, model)

    def complete(self, messages: list[dict], schema_name: str, schema: dict, model: str | None = None) -> Reply:
        body = self.body(messages, schema_name, schema, model)
        reservation = self.budget.reserve(max(_most({**body, "model": m}) for m in [body["model"], *self.backups]))
        ramble = self.quick and self._effort(body["model"]) and self.backups
        if ramble:
            body["max_tokens"] = QUICK_TOKENS
        cost = 0.0
        started = time.monotonic()
        try:
            for _ in range(2):  # a cut-off answer gets one more try, with more room
                data, more = self._post(body)
                cost += more
                choice = data["choices"][0]
                if choice.get("finish_reason") != "length":
                    break
                if ramble:  # the backup is sooner done than a second try
                    body = {**body, "model": self.backups[0], "max_tokens": MAX_OUTPUT_TOKENS}
                else:
                    body["max_tokens"] = MAX_OUTPUT_TOKENS * 2
            else:
                raise ModelUnavailable("The model's answer was cut off.")
            text = choice["message"].get("content")
            if not text:
                raise ModelUnavailable("The model gave no answer.")
            return Reply(text, data.get("model") or body["model"], cost, round((time.monotonic() - started) * 1000))
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelUnavailable("The model service sent an answer that makes no sense.") from exc
        finally:
            self.budget.settle(reservation, cost)

    def _effort(self, model: str) -> dict:
        known = self.base_url.startswith(("https://openrouter.ai/", "https://ai-gateway.vercel.sh/"))  # others may refuse a field they do not know
        return {"reasoning": {"effort": "low"}} if self.quick and known and model in ALWAYS_THINK else {}

    def _post(self, body: dict) -> tuple[dict, float]:
        """Asks the model, then the backups when it is busy, and then waits before the next round."""
        reason, wait = "", 0.0
        for attempt in range(self.retries):
            if attempt:
                time.sleep(wait)
            wait = min(2 ** attempt, 8)
            for model in dict.fromkeys([body["model"], *self.backups]):
                began = time.monotonic()
                try:
                    r = self.client.post(f"{self.base_url}/chat/completions", json={**_for_model(body, model), **self._effort(model)},
                                         headers={"Authorization": f"Bearer {self.api_key}"} if self.api_key else {})
                except httpx.HTTPError as exc:
                    reason = type(exc).__name__
                    continue
                if r.status_code == 200:
                    try:
                        data = r.json()
                    except json.JSONDecodeError as exc:
                        raise ModelUnavailable("The model service sent an answer that makes no sense.") from exc
                    if "error" not in data:
                        usage = data.get("usage") or {}  # never what was said, only how long it took
                        log.info("model %s took %d ms, tokens in %s, out %s, of these thinking %s", model, (time.monotonic() - began) * 1000, usage.get("prompt_tokens"),
                                 usage.get("completion_tokens"), (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"))
                        return data, _cost(model, data.get("usage") or {})
                    reason = str(data["error"])[:200]
                elif r.status_code in {400, 401, 402, 403, 404, 422}:
                    log.error("model service refused %s (HTTP %s): %s", model, r.status_code, r.text[:500])
                    if model == body["model"]:
                        raise ModelUnavailable(f"The model service refused the request (HTTP {r.status_code}).")
                else:
                    reason = f"HTTP {r.status_code}"
                    if r.status_code == 429:
                        wait = max(wait, _asked_to_wait(r), BUSY_WAIT)
        log.warning("model call failed after %s attempts: %s", self.retries, reason)
        raise ModelUnavailable("The model service did not answer.")


def _for_model(body: dict, model: str) -> dict:
    steady = {} if model in OWN_TEMPERATURE else {"temperature": 0}
    return {**{k: v for k, v in body.items() if k != "temperature"}, "model": model, **steady}


def _asked_to_wait(r: httpx.Response) -> float:
    """Retry-After in seconds. Someone is waiting in a chat, so never longer than LONGEST_WAIT."""
    try:
        return min(float(r.headers.get("retry-after", 0)), LONGEST_WAIT)
    except ValueError:
        return 0.0


def _most(body: dict) -> float:
    price_in, price_out = PRICES.get(body["model"], UNLISTED_PRICE)
    characters = images = 0
    for message in body["messages"]:
        blocks = message["content"] if isinstance(message["content"], list) else [{"type": "text", "text": message["content"]}]
        for block in blocks:
            if block["type"] == "text":
                characters += len(block["text"])
            else:
                images += 1
    tokens_in = characters / 2 + images * IMAGE_TOKENS + 2000  # two characters per token is a safe overestimate
    return (2 * tokens_in * price_in + 3 * body["max_tokens"] * price_out) / 1e6  # with the second try for a cut-off answer


def _cost(model: str, usage: dict) -> float:
    if usage.get("cost") is not None:
        return float(usage["cost"])
    price_in, price_out = PRICES.get(model, UNLISTED_PRICE)
    return (usage.get("prompt_tokens", 0) * price_in + usage.get("completion_tokens", 0) * price_out) / 1e6


class Prepared(Gateway):
    """Plays written moves, so that the demo costs nothing. They pass the same checks as a model's."""

    def __init__(self, moves: list[dict], language: str = "en"):
        self.model, self.moves, self.language = "prepared", list(moves), language

    def complete(self, messages, schema_name, schema, model=None) -> Reply:
        if not self.moves:
            raise CapReached  # nothing more is written for this one
        empty = dict.fromkeys(("service_id", "booking_id", "from_date", "to_date", "start", "name", "email", "phone", "reply", "reason"))
        return Reply(json.dumps({**empty, "language": self.language, "move": "reply", "states_company_facts": False, "sources": [], "calculation": [], **self.moves.pop(0)}), "prepared", 0.0, 0)
