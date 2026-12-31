"""Lets ElevenLabs do the listening and speaking, while the agent and its checks decide what is said.

ElevenLabs treats this server as if it were a language model ("custom LLM"): it sends what was said so far in the
format of a chat completion and reads the answer aloud. The model it asks for is ignored.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator

from pydantic import BaseModel, Field

PATIENCE = 25.0  # seconds a caller waits before hearing an apology


class Turn(BaseModel):
    role: str
    content: str | None = None


class Call(BaseModel):
    company: str = ""
    chat: str = ""


class Heard(BaseModel):
    messages: list[Turn] = Field(max_length=500)
    elevenlabs_extra_body: Call = Call()  # what our own page passed on when the call began


def spoken(messages: list[Turn]) -> tuple[list[str], bool]:
    """What the caller said, turn by turn, and whether the last turn was silence, which arrives as "..."."""
    turns = [m.content or "" for m in messages if m.role == "user"]
    said = [x for x in turns if any(c.isalnum() for c in x)]
    return said, not turns or messages[-1].role != "user" or not any(c.isalnum() for c in turns[-1])


def wait_for(answer: Callable[[], str | None], work: Callable[[], object], patience: float = PATIENCE) -> str | None:
    until = time.monotonic() + patience
    while True:
        work()  # does nothing while another request is on it
        if (words := answer()) is not None or time.monotonic() > until:
            return words
        time.sleep(0.2)


def as_stream(words: str) -> Iterator[str]:
    for delta, reason in (({"role": "assistant", "content": words}, None), ({}, "stop")):
        chunk = {"id": "tresen", "object": "chat.completion.chunk", "created": int(time.time()), "model": "tresen",
                 "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
        yield f"data: {json.dumps(chunk)}\n\n"
    yield "data: [DONE]\n\n"
