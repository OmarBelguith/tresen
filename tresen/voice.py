"""Lets ElevenLabs do the listening and speaking, while the agent and its checks decide what is said.

ElevenLabs treats this server as if it were a language model ("custom LLM"): it sends what was said so far in the
format of a chat completion and reads the answer aloud. The model it asks for is ignored.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel, Field

PATIENCE = 25.0  # seconds a caller waits before hearing an apology
FIRST_WORDS = 9.0  # ElevenLabs gives up on a server that says nothing for 15 seconds, or fewer if so configured
_DIGITS = {word: str(n) for n, words in enumerate(("zero oh null zéro", "one eins", "two zwei zwo deux", "three drei trois", "four vier quatre", "five fünf cinq",
                                                    "six sechs", "seven sieben sept", "eight acht huit", "nine neun neuf")) for word in words.split()}
_SPELT = re.compile(rf"\b(?:plus[ ,]+)?(?:{'|'.join(_DIGITS)})(?:[ ,.-]+(?:{'|'.join(_DIGITS)})){{6,}}\b", re.I)  # seven or more, so a phone number


class Turn(BaseModel):
    role: str
    content: str | None = None


class Call(BaseModel):
    company: str = ""
    chat: str = ""


class Heard(BaseModel):
    messages: list[Turn] = Field(max_length=500)
    elevenlabs_extra_body: Call = Call()  # what our own page passed on when the call began


def digits(words: str) -> str:
    """A phone number that was written down as "five one two, five five five" and so on."""
    def number(found: re.Match) -> str:
        return ("+" if found[0].lower().startswith("plus") else "") + "".join(_DIGITS.get(x, "") for x in re.findall(r"\w+", found[0].lower()))
    return _SPELT.sub(number, words)


def spoken(messages: list[Turn]) -> tuple[list[str], bool]:
    """What the caller said, turn by turn, and whether the last turn was silence, which arrives as "..."."""
    turns = [m.content or "" for m in messages if m.role == "user"]
    said = [digits(x) for x in turns if any(c.isalnum() for c in x)]
    return said, not turns or messages[-1].role != "user" or not any(c.isalnum() for c in turns[-1])


def wait_for(answer: Callable[[], str | None], work: Callable[[], object], patience: float = PATIENCE) -> str | None:
    until = time.monotonic() + patience
    while True:
        work()  # does nothing while another request is on it
        if (words := answer()) is not None or time.monotonic() > until:
            return words
        time.sleep(0.2)


def as_stream(think: Callable[[], str], hold_on: str) -> Iterator[str]:
    """Says `hold_on` when thinking takes long. The thinking is never cut short: it may be making a booking."""
    with ThreadPoolExecutor(1) as pool:
        thought = pool.submit(think)
        try:
            words = thought.result(FIRST_WORDS)
        except TimeoutError:
            yield _chunk({"role": "assistant", "content": hold_on + " "})
            words = thought.result()
    yield _chunk({"role": "assistant", "content": words})
    yield _chunk({}, "stop")
    yield "data: [DONE]\n\n"


def _chunk(delta: dict, reason: str | None = None) -> str:
    chunk = {"id": "tresen", "object": "chat.completion.chunk", "created": int(time.time()), "model": "tresen",
             "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
    return f"data: {json.dumps(chunk)}\n\n"
