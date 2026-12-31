import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from tresen import db as d
from tresen import voice
from tresen.app import create_app
from tresen.days import add_dates, in_next_week
from tresen.gateway import Gateway

from .conftest import rows

KEY = "a-long-enough-password-for-tests"


@pytest.fixture
def phone(db, desk, shop, monkeypatch):
    monkeypatch.setenv("TRESEN_VOICE_AGENT", "agent_1")
    monkeypatch.setenv("TRESEN_VOICE_KEY", KEY)
    monkeypatch.setattr(voice, "PATIENCE", 0.5)
    with TestClient(create_app(db, desk, work=False)) as c:
        yield Phone(c, db, shop)


class Phone:
    def __init__(self, client, db, shop):
        self.client = client
        with db.company(shop) as t:
            self.slug = t.profile()["slug"]
        self.call = self.start().json()

    def start(self, code=""):
        return self.client.post(f"/api/public/{self.slug}/calls", json={"code": code})

    def ask(self, *said, key=KEY, chat=None):
        messages = [{"role": "system", "content": "ignored"}, {"role": "assistant", "content": "Hello"}]
        for x in said:
            messages += [{"role": "user", "content": x}, {"role": "assistant", "content": "..."}]
        return self.client.post("/api/public/voice/v1/chat/completions", headers={"authorization": f"Bearer {key}"}, json={
            "messages": messages[:-1] if said else messages, "model": "x", "stream": True, "tools": [], "temperature": 0,
            "elevenlabs_extra_body": {"company": self.slug, "chat": chat or self.call["chat"]}})

    def hear(self, *said):
        r = self.ask(*said)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        parts = r.text.strip().split("\n\n")
        assert parts[-1] == "data: [DONE]"
        chunks = [json.loads(p.removeprefix("data: ")) for p in parts[:-1]]
        assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
        return "".join(c["choices"][0]["delta"].get("content", "") for c in chunks)


def visitor(db, shop):
    return [m["text"] for m in rows(db, shop, d.messages) if m["author"] == "visitor"]


def test_the_greeting_says_that_it_is_an_ai_and_recorded(phone):
    assert phone.call["agent"] == "agent_1"
    assert "AI assistant" in phone.call["greeting"] and "recorded" in phone.call["greeting"]


def test_a_question_is_answered_aloud(phone, script, db, shop):
    script.plan({"reply": "Hello, how can I help?"})
    assert phone.hear("Hi there") == "Hello, how can I help?"
    system = script.asked[0][0]["content"]
    assert "read aloud" in system and "phone number, not an email" in system and "name of the service" in system
    assert [m["role"] for m in script.asked[0]] == ["system", "user"]  # some models refuse a chat that begins with the assistant


def test_the_same_turn_twice_is_one_message_and_one_answer(phone, script, db, shop):
    script.plan({"reply": "Good morning."})
    assert phone.hear("Hello") == phone.hear("Hello") == "Good morning."
    assert visitor(db, shop) == ["Hello"] and len(script.asked) == 1


def test_a_turn_that_grew_is_read_again(phone, script, db, shop):
    script.plan({"reply": "Yes?"}, {"reply": "Sure."})
    phone.hear("I have a question")
    assert phone.hear("I have a question about my bike") == "Sure."
    assert visitor(db, shop) == ["I have a question", "I have a question about my bike"]


def booking(services, **more):
    return {"move": "book", "service_id": next(iter(services.values())), "start": "2027-01-12T10:00", "name": "Jo Miller", "phone": "0170 1234567", **more}


def look(services):
    return {"move": "look_up_times", "service_id": next(iter(services.values())), "from_date": "2027-01-12", "to_date": "2027-01-12"}


def test_a_booking_that_comes_twice_is_made_once(phone, script, db, shop, services):
    words = f"{next(iter(services))}, Tuesday January 12 at 10:00 please, Jo Miller, 0170 1234567"
    script.plan(look(services), booking(services), look(services), booking(services), booking(services), booking(services))
    first = phone.hear(words)
    assert "You're booked" in first and "just tell me" in first
    phone.hear(words + ", thanks")
    assert len([b for b in rows(db, shop, d.bookings) if b["made_by"] == "agent" and b["status"] == "booked"]) == 1


def test_two_requests_at_once_get_the_same_answer(phone, script, db, shop):
    script.plan({"reply": "Good morning."})
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(phone.hear, ["Hello", "Hello"])) == ["Good morning."] * 2
    assert visitor(db, shop) == ["Hello"] and len(script.asked) == 1


def test_after_a_handover_the_number_is_noted(phone, script, db, shop):
    assert "Which phone number" in phone.hear("agent")
    assert phone.hear("agent", "It is 0170 1234567") == "Thank you. I've noted that for my colleagues."
    assert not script.asked
    assert any(c["phone"] == "0170 1234567" for c in rows(db, shop, d.contacts))


def test_nothing_unapproved_is_said_in_draft_mode(phone, script, db, shop):
    with db.shared() as c:
        c.execute(d.companies.update().where(d.companies.c.id == shop).values(mode="draft"))
    script.plan({"reply": "Secret draft."})
    assert "Secret" not in phone.hear("Hello")


def test_a_phone_number_in_words_is_understood(phone, script, db, shop):
    phone.hear("agent")
    phone.hear("agent", "It's five one two, five five five, zero one nine nine")
    assert any(c["phone"] == "5125550199" for c in rows(db, shop, d.contacts))
    assert voice.digits("plus four nine, eins sieben null eins zwei drei") == "+49170123"
    assert voice.digits("One of the two, or three at four") == "One of the two, or three at four"


def test_a_long_answer_is_bridged_and_not_cut_short(phone, script, monkeypatch):
    monkeypatch.setattr(voice, "FIRST_WORDS", 0.05)
    script.before = lambda: time.sleep(0.4)
    script.plan({"reply": "Good morning."})
    assert phone.hear("Hello") == "I'm still checking. Good morning."


def test_silence_costs_nothing(phone, script, db, shop):
    assert phone.hear("...") == "Are you still there?"
    assert not script.asked and not visitor(db, shop)


def test_only_the_voice_service_gets_in(phone, client, shop):
    assert phone.ask("Hello", key="wrong").status_code == 401
    assert phone.ask("Hello", chat="1.abc").status_code == 409
    assert client.post("/api/public/voice/v1/chat/completions", headers={"authorization": "Bearer "}, json={"messages": []}).status_code == 401  # calls are off there


def test_a_written_chat_cannot_be_continued_by_voice(phone, desk, db, shop):
    chat = desk.token(shop, desk.start(shop, "Hello"))
    assert "not a call" in phone.ask("Hi", chat=chat).text
    assert visitor(db, shop) == ["Hello"]


def test_calls_are_off_without_settings(client, db, shop):
    with db.company(shop) as t:
        slug = t.profile()["slug"]
    assert client.post(f"/api/public/{slug}/calls", json={}).status_code == 404
    assert client.get(f"/call/{slug}").status_code == client.get("/call").status_code == 404


def test_a_code_keeps_strangers_from_using_up_the_minutes(db, desk, shop, monkeypatch, phone):
    monkeypatch.setenv("TRESEN_VOICE_CODE", "only-for-us")
    with TestClient(create_app(db, desk, work=False)) as c:
        closed = Phone(c, db, shop)
        assert "agent" not in closed.call and closed.start("wrong").status_code == 403
        assert closed.start("only-for-us").json()["agent"] == "agent_1"


def test_the_call_page_may_reach_the_voice_service_and_others_may_not(phone):
    assert "wss://api.elevenlabs.io" in phone.client.get(f"/call/{phone.slug}").headers["content-security-policy"]
    assert "wss://api.elevenlabs.io" in phone.client.get("/call").headers["content-security-policy"]
    assert "elevenlabs" not in phone.client.get(f"/chat/{phone.slug}").headers["content-security-policy"]


def test_a_caller_need_not_wait_for_a_second_question_to_the_model(phone, script, db, shop, services):
    script.plan({"reply": "On Tuesday, January 12 I have 10:00 or 14:00. Which one suits you?"}, booking(services))
    assert "10:00" in phone.hear("Do you have time on Tuesday?")
    asked = script.asked[0][-1]["content"]
    assert asked.startswith("Do you have time on Tuesday?") and "Tuesday 2027-01-" in asked and "Friday" not in asked and len(script.asked) == 1
    assert [m["detail"]["looked_up"] for m in rows(db, shop, d.messages) if m["detail"].get("move") == "reply"] == [True]


def test_times_that_are_taken_are_still_stopped_on_a_call(phone, script, db, shop):
    script.plan({"reply": "Tuesday, January 12 at 23:00 is free."}, {"reply": "Which day suits you?"})
    assert phone.hear("Do you have time on Tuesday?") == "Which day suits you?"
    assert "not in the company information or the free times" in script.asked[1][-1]["content"]


def test_a_written_chat_still_looks_up_the_times_itself(desk, shop, script):
    script.plan({"reply": "Which day suits you?"})
    desk.answer(shop, desk.start(shop, "Do you have time on Tuesday?"))
    assert script.asked[0][-1]["content"] == "Do you have time on Tuesday?" and not script.quick


@pytest.mark.parametrize("url, model, quick, sent", [
    ("https://ai-gateway.vercel.sh/v1", "mistral/mistral-5-nano", True, {"effort": "low"}), ("https://ai-gateway.vercel.sh/v1", "mistral/mistral-5-nano", False, None),
    ("https://openrouter.ai/api/v1", "anthropic/claude-haiku-5.5", True, None), ("http://localhost:11434/v1", "openai/gpt-oss-120b", True, None)])
def test_models_that_always_think_think_little_on_a_call(url, model, quick, sent):
    bodies = []

    def answer(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}], "usage": {}})

    gateway = Gateway(model, base_url=url, client=httpx.Client(transport=httpx.MockTransport(answer)))
    gateway.quick = quick
    gateway.complete([{"role": "user", "content": "x"}], "s", {})
    assert bodies[0].get("reasoning") == sent


@pytest.mark.parametrize("quick, codes, asked", [(True, [200], ["fast"]), (True, [429, 200], ["fast", "usual"]), (False, [429, 200], ["usual", "spare"])])
def test_calls_can_have_a_faster_model_and_fall_back_to_the_usual_one(monkeypatch, quick, codes, asked):
    monkeypatch.setenv("TRESEN_CALL_MODEL", "fast")
    monkeypatch.setenv("TRESEN_MODEL_BACKUPS", "spare")
    models, codes = [], list(codes)

    def answer(request):
        models.append(json.loads(request.content)["model"])
        return httpx.Response(codes.pop(0), json={"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}], "usage": {}})

    gateway = Gateway("usual", client=httpx.Client(transport=httpx.MockTransport(answer)))
    gateway.quick = quick
    assert gateway.complete([{"role": "user", "content": "x"}], "s", {}).text == "ok" and models == asked


def test_a_caller_hears_the_date_of_an_offered_time(phone, script):
    script.plan({"reply": "Tuesday at 10:00 is free."})
    assert phone.hear("Do you have time on Tuesday?") == "Tuesday, 12 January at 10:00 is free."


def test_a_caller_is_not_left_guessing_which_day(phone, script):
    script.plan({"reply": "Friday at 10:00 is free."}, {"reply": "Which day suits you?"})
    assert phone.hear("Do you have time on Tuesday?") == "Which day suits you?"
    assert "which Friday is meant" in script.asked[1][-1]["content"]


def test_dates_are_added_only_where_they_are_missing():
    today, days = date(2026, 12, 31), [date(2027, 1, 7), date(2027, 1, 8)]
    def add(text):
        return add_dates(text, days, today, lambda x: f"January {x.day}")
    assert add("Thursday afternoon at 1:00 PM or Friday at 9:00 AM") == ("Thursday afternoon, January 7 at 1:00 PM or Friday, January 8 at 9:00 AM", "")
    assert add("Thursday, January 7 at 1:00 PM") == ("Thursday, January 7 at 1:00 PM", "")
    assert add("January 7 at 1:00 PM. Is Thursday fine?") == ("January 7 at 1:00 PM. Is Thursday fine?", "")
    assert add("Monday at 1:00 PM")[1] == "Monday"


def test_nothing_is_booked_that_the_caller_has_not_heard_of(phone, script, db, shop, services):
    script.plan(booking(services), {"reply": "Would that be for a repair?"})
    before = len(rows(db, shop, d.bookings))
    assert phone.hear("My thing is broken. January 12 at 10:00, Jo Miller, 0170 1234567") == "Would that be for a repair?"
    assert len(rows(db, shop, d.bookings)) == before and "has not heard yet" in script.asked[1][-1]["content"]


def test_next_thursday_is_not_today():
    thursday = date(2026, 12, 31)
    assert in_next_week("Can I come next Thursday, or next friday?", thursday) == {date(2027, 1, 7), date(2027, 1, 8)}
    assert in_next_week("Nächsten Montag?", thursday) == {date(2027, 1, 4)} and not in_next_week("On Thursday", thursday)
    assert len(in_next_week("Sometime next week?", thursday)) == 7 and date(2027, 1, 4) in in_next_week("Sometime next week?", thursday)
