#!/usr/bin/env python3
"""Creates the voice agent at ElevenLabs that calls need. See docs/calls.md. It needs nothing but Python.

    python3 scripts/voice_agent.py https://desk.example.com

It asks for your ElevenLabs API key and for the password in TRESEN_VOICE_KEY, shows neither, and keeps neither.
"""

import argparse
import getpass
import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit

API = "https://api.elevenlabs.io/v1/convai"
FILLER = {"en": "One moment, please.", "de": "Einen Moment, bitte.", "fr": "Un instant, s'il vous plaît."}


def agent(url: str, language: str, secret_id: str, minutes: int, calls_a_day: int) -> dict:
    return {
        "name": "Tresen",
        "conversation_config": {
            "agent": {
                "first_message": "{{greeting}}", "language": language,
                "dynamic_variables": {"dynamic_variable_placeholders": {"greeting": "Hello, this is the AI assistant. This call is recorded."}},
                "prompt": {"prompt": "Tresen decides what to say. It does not read this.", "llm": "custom-llm",
                           "backup_llm_config": {"preference": "disabled"}, "cascade_timeout_seconds": 15,  # no other model may answer, its words would be unchecked
                           "custom_llm": {"url": f"{url}/api/public/voice/v1", "model_id": "tresen", "api_type": "chat_completions", "api_key": {"secret_id": secret_id}}}},
            "tts": {"model_id": "eleven_flash_v2" if language == "en" else "eleven_flash_v2_5"},
            "turn": {"speculative_turn": False, "soft_timeout_config": {"timeout_seconds": 2.0, "message": FILLER[language], "pause_after_filler": True}},
            "conversation": {"max_duration_seconds": minutes * 60}},
        "platform_settings": {
            "overrides": {"custom_llm_extra_body": True},  # tells Tresen which call this is
            "auth": {"enable_auth": False, "allowlist": [{"hostname": urlsplit(url).netloc}], "require_origin_header": True},
            "call_limits": {"daily_limit": calls_a_day, "agent_concurrency_limit": 1, "bursting_enabled": False}}}


def post(path: str, key: str, body: dict) -> dict:
    request = urllib.request.Request(API + path, json.dumps(body).encode(), {"xi-api-key": key, "content-type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"ElevenLabs refused {path} ({exc.code}): {exc.read().decode(errors='replace')[:600]}") from None


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("url", help="where Tresen runs, such as https://desk.example.com")
    p.add_argument("--language", choices=FILLER, default="en")
    p.add_argument("--minutes", type=int, default=3, help="the longest a call may last (default: 3)")
    p.add_argument("--calls-a-day", type=int, default=5)
    a = p.parse_args()
    url = a.url.rstrip("/")
    if not url.startswith("https://"):
        p.error("the address must start with https://")
    key = getpass.getpass("ElevenLabs API key: ").strip()
    password = getpass.getpass("Password (TRESEN_VOICE_KEY): ").strip()
    if len(password) < 20:
        raise SystemExit("The password needs at least 20 characters.")
    secret = post("/secrets", key, {"type": "new", "name": "TRESEN_VOICE_KEY", "value": password})["secret_id"]
    made = post("/agents/create", key, agent(url, a.language, secret, a.minutes, a.calls_a_day))["agent_id"]
    print(f"Done. Set TRESEN_VOICE_AGENT={made}")


if __name__ == "__main__":
    main()
