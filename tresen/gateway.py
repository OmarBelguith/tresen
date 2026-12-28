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
          "mistralai/mistral-5-nano": (0.0525, 0.15), "mistral/mistral-5-nano": (0.105, 0.30), "openai/gpt-oss-120b": (0.35, 0.75)}
OWN_TEMPERATURE = {"mistral/mistral-5-nano", "mistralai/mistral-5-nano"}  # these refuse a request that sets one
UNLISTED_PRICE = (10.0, 50.0)  # a model without a price is treated as expensive, never as free
MAX_OUTPUT_TOKENS = 1500
IMAGE_TOKENS = 3000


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

    def body(self, messages: list[dict], schema_name: str, schema: dict, model: str | None = None) -> dict:
        model = model or self.model
        steady = {} if model in OWN_TEMPERATURE else {"temperature": 0}
        return {"model": model, "messages": messages, "max_tokens": MAX_OUTPUT_TOKENS, **steady,
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": schema_name, "strict": True, "schema": schema}}}

    def complete(self, messages: list[dict], schema_name: str, schema: dict, model: str | None = None) -> Reply:
        body = self.body(messages, schema_name, schema, model)
        reservation = self.budget.reserve(_most(body))
        cost = 0.0
        started = time.monotonic()
        try:
            for _ in range(2):  # a cut-off answer gets one more try, with more room
                data, more = self._post(body)
                cost += more
                choice = data["choices"][0]
                if choice.get("finish_reason") != "length":
                    break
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

    def _post(self, body: dict) -> tuple[dict, float]:
        reason = ""
        for attempt in range(self.retries):
            try:
                r = self.client.post(f"{self.base_url}/chat/completions", json=body,
                                     headers={"Authorization": f"Bearer {self.api_key}"} if self.api_key else {})
            except httpx.HTTPError as exc:
                r, reason = None, type(exc).__name__
            if r is not None and r.status_code == 200:
                try:
                    data = r.json()
                except json.JSONDecodeError as exc:
                    raise ModelUnavailable("The model service sent an answer that makes no sense.") from exc
                if "error" not in data:
                    return data, _cost(body["model"], data.get("usage") or {})
                reason = str(data["error"])[:200]
            elif r is not None and r.status_code in {400, 401, 402, 403, 404, 422}:
                log.error("model service refused the request (HTTP %s): %s", r.status_code, r.text[:500])
                raise ModelUnavailable(f"The model service refused the request (HTTP {r.status_code}).")
            elif r is not None:
                reason = f"HTTP {r.status_code}"
            if attempt + 1 < self.retries:
                time.sleep(min(2 ** attempt, 8))
        log.warning("model call failed after %s attempts: %s", self.retries, reason)
        raise ModelUnavailable("The model service did not answer.")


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
