import json
import threading
from datetime import UTC, datetime

import httpx
import pytest

from tests.conftest import rows
from tresen import db as d
from tresen.agent import _number, _numbers
from tresen.db import CompanyBudget
from tresen.desk import Desk, Refused
from tresen.gateway import CapReached, Gateway, ModelUnavailable
from tresen.worker import Mailer, Worker

HELLO = {"reply": "Hello, how can I help?"}


def draft_mode(db, shop, **more):
    with db.shared() as c:
        c.execute(d.companies.update().where(d.companies.c.id == shop).values(mode="draft", **more))


def authors(db, shop):
    return [m["author"] for m in rows(db, shop, d.messages)]


def test_drafts_wait_for_a_person(db, desk, shop, script, services):
    draft_mode(db, shop)
    script.plan({"move": "book", "service_id": services["Puncture repair"], "start": "2027-01-12T10:00", "name": "Jo", "phone": "040 111222"})
    number = desk.start(shop, "Tuesday 10, Jo, 040 111222")
    desk.answer(shop, number)
    assert authors(db, shop) == ["visitor", "draft"] and rows(db, shop, d.bookings) == []
    desk.approve(shop, number, "Mara")
    assert authors(db, shop) == ["visitor", "agent"] and len(rows(db, shop, d.bookings)) == 1
    assert rows(db, shop, d.messages)[-1]["detail"]["approved_by"] == "Mara"


def test_a_draft_is_dropped_when_the_visitor_writes_again(db, desk, shop, script):
    draft_mode(db, shop)
    script.plan(HELLO)
    number = desk.start(shop, "Hi")
    desk.answer(shop, number)
    desk.visitor_writes(shop, number, "Never mind")
    with pytest.raises(Refused):
        desk.approve(shop, number, "Mara")


def test_an_edited_draft_is_sent_as_edited(db, desk, shop, script):
    draft_mode(db, shop)
    script.plan(HELLO)
    number = desk.start(shop, "Hi")
    desk.answer(shop, number)
    desk.approve(shop, number, "Mara", "Moin!")
    assert rows(db, shop, d.messages)[-1]["text"] == "Moin!"


def test_an_answer_that_is_out_of_date_is_thrown_away(db, desk, shop, script):
    number = desk.start(shop, "Hi")
    script.plan(HELLO)
    script.before = lambda: desk.visitor_writes(shop, number, "One more thing")
    desk.answer(shop, number)
    assert authors(db, shop) == ["visitor", "visitor"]


def test_the_agent_stays_quiet_once_a_person_took_over(db, desk, shop, script):
    number = desk.start(shop, "Hi")
    script.plan(HELLO)
    script.before = lambda: desk.person_writes(shop, number, "Mara", "I have got this")
    desk.answer(shop, number)
    desk.visitor_writes(shop, number, "Thanks")
    desk.answer(shop, number)
    assert authors(db, shop) == ["visitor", "person", "visitor"]


def test_answering_twice_sends_once(db, desk, shop, script):
    script.plan(HELLO)
    number = desk.start(shop, "Hi")
    desk.answer(shop, number)
    desk.answer(shop, number)
    assert authors(db, shop) == ["visitor", "agent"]


def test_two_visitors_cannot_take_the_same_time(db, desk, shop, services):
    start, results = datetime(2027, 1, 12, 9, tzinfo=UTC), []

    def take():
        try:
            with db.company(shop) as t:
                desk.check_free(t, 60, start)
                contact = t.add(d.contacts, created_at="x")
                t.add(d.bookings, contact_id=contact, service_id=1, service="x", start=d.iso(start), end="2027-01-12T10:00:00.000000Z", made_by="x")
            results.append("booked")
        except Refused:
            results.append("taken")

    threads = [threading.Thread(target=take) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["booked"] + ["taken"] * 7


def test_a_time_taken_while_the_agent_thinks_is_not_booked_twice(db, desk, shop, script, services):
    def someone_faster():
        with db.company(shop) as t:
            contact = t.add(d.contacts, created_at="x")
            t.add(d.bookings, contact_id=contact, service_id=1, service="x", start="2027-01-12T09:00:00.000000Z", end="2027-01-12T10:00:00.000000Z", made_by="x")

    move = {"move": "book", "service_id": services["Puncture repair"], "start": "2027-01-12T10:00", "name": "Jo", "phone": "040 111222"}
    script.plan(move, move, {"reply": "That time has just gone. Another one?"})
    script.before = someone_faster
    number = desk.start(shop, "Tuesday 10, Jo, 040 111222")
    desk.answer(shop, number)
    assert len(rows(db, shop, d.bookings)) == 1
    assert rows(db, shop, d.messages)[-1]["text"].startswith("That time has just gone")


def test_one_follow_up_and_only_for_the_quiet(db, desk, shop, script, clock):
    with db.shared() as c:
        c.execute(d.companies.update().where(d.companies.c.id == shop).values(followup_hours=24))
    script.plan(HELLO)
    number = desk.start(shop, "Hi, I am at jo@mail.example")
    desk.answer(shop, number)
    with db.shared() as c:
        assert "followup" in [j.kind for j in c.execute(d.jobs.select())]
    desk.follow_up(shop, number)
    desk.follow_up(shop, number)
    assert len(rows(db, shop, d.outbox)) == 1
    assert "/chat/radwerk-altona#" in rows(db, shop, d.outbox)[0]["text"]


def test_no_follow_up_once_booked_or_taken_over(db, desk, shop, script):
    with db.shared() as c:
        c.execute(d.companies.update().where(d.companies.c.id == shop).values(followup_hours=24))
    script.plan(HELLO)
    number = desk.start(shop, "Hi, I am at jo@mail.example")
    desk.answer(shop, number)
    desk.set_status(shop, number, "person", "Mara")
    desk.follow_up(shop, number)
    assert rows(db, shop, d.outbox) == []


@pytest.mark.parametrize("problem,words", [(CapReached(), "budget"), (ModelUnavailable("The model service did not answer."), "did not answer")])
def test_a_person_gets_it_when_the_model_cannot(db, shop, clock, problem, words):
    class Broken(Gateway):
        def __init__(self):
            pass

        def complete(self, *a, **k):
            raise problem

    desk = Desk(db, "x", "s", clock=clock, gateway=lambda _: Broken())
    number = desk.start(shop, "Hi")
    desk.answer(shop, number)
    conversation = rows(db, shop, d.conversations)[0]
    assert conversation["status"] == "waiting" and words in conversation["reason"]
    assert "leave an email" in rows(db, shop, d.messages)[-1]["text"]


def test_the_budget_holds_when_calls_run_together(db, shop):
    budget, results = CompanyBudget(db, shop), []  # 5 USD

    def spend():
        try:
            budget.settle(budget.reserve(2.0), 1.9)
            results.append(True)
        except CapReached:
            results.append(False)

    threads = [threading.Thread(target=spend) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(results) <= 2


def test_erasing_a_contact_leaves_nothing(db, desk, shop, script, services):
    script.plan({"move": "book", "service_id": services["Puncture repair"], "start": "2027-01-12T10:00", "name": "Jo", "email": "jo@mail.example"})
    number = desk.start(shop, "Tuesday 10, Jo, jo@mail.example")
    desk.answer(shop, number)
    desk.forget_contact(shop, rows(db, shop, d.contacts)[0]["id"], "Mara")
    assert all(rows(db, shop, table) == [] for table in (d.contacts, d.conversations, d.messages, d.bookings, d.outbox))
    assert "jo@" not in str(rows(db, shop, d.log)).lower()


def test_the_worker_answers_and_keeps_unsent_mail(db, desk, shop, script):
    script.plan(HELLO)
    desk.start(shop, "Hi", "form", "Jo", "jo@mail.example")
    worker = Worker(db, desk, Mailer(None, "x"))
    while worker.run_once():
        pass
    assert authors(db, shop) == ["visitor", "agent"]
    assert rows(db, shop, d.outbox)[0]["status"] == "no mail server"
    with db.shared() as c:
        assert c.execute(d.jobs.select()).all() == []


def test_the_worker_gives_up_loudly(db, desk, shop, script):
    desk.start(shop, "Hi")  # the script is empty, so every try fails
    worker = Worker(db, desk, Mailer(None, "x"))
    for _ in range(5):
        with db.shared() as c:
            c.execute(d.jobs.update().values(due_at="2000"))
        worker.run_once()
    assert rows(db, shop, d.conversations)[0]["status"] == "waiting"


def test_a_cut_off_answer_gets_a_second_try():
    sizes = []

    def answer(request):
        sizes.append(json.loads(request.content)["max_tokens"])
        reason = "length" if len(sizes) == 1 else "stop"
        return httpx.Response(200, json={"choices": [{"finish_reason": reason, "message": {"content": "ok"}}], "usage": {"cost": 0.01}})

    reply = Gateway("m", client=httpx.Client(transport=httpx.MockTransport(answer))).complete([{"role": "user", "content": "x"}], "s", {})
    assert reply.text == "ok" and reply.cost_usd == 0.02 and sizes[1] > sizes[0]


def busy_service(monkeypatch, *codes, backups="b"):
    """Answers with these codes in turn, and notes the models asked and the seconds waited."""
    asked, waited, codes = [], [], list(codes)
    monkeypatch.setenv("TRESEN_MODEL_BACKUPS", backups)
    monkeypatch.setattr("tresen.gateway.time.sleep", waited.append)

    def answer(request):
        asked.append(json.loads(request.content)["model"])
        body = {"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}], "usage": {"cost": 0.01}}
        return httpx.Response(codes.pop(0), json=body, headers={"retry-after": "60"})

    gateway = Gateway("a", client=httpx.Client(transport=httpx.MockTransport(answer)))
    return lambda: gateway.complete([{"role": "user", "content": "x"}], "s", {}), asked, waited


def test_a_backup_model_answers_when_the_first_is_busy(monkeypatch):
    ask, asked, waited = busy_service(monkeypatch, 429, 200)
    assert ask().text == "ok" and asked == ["a", "b"] and waited == []


def test_it_waits_when_every_model_is_busy_but_not_for_long(monkeypatch):
    ask, asked, waited = busy_service(monkeypatch, 429, 403, 200)
    assert ask().text == "ok" and asked == ["a", "b", "a"] and waited == [10.0]


def test_a_refusal_of_the_first_model_is_not_hidden(monkeypatch):
    ask, asked, _ = busy_service(monkeypatch, 403)
    with pytest.raises(ModelUnavailable, match="403"):
        ask()
    assert asked == ["a"]


def test_numbers_are_compared_by_value():
    assert _number("1.200,00") == _number("1200") == _number("1,200.00")
    assert _number("9:00") == "09:00"
    assert _numbers("am 13.01.2027") == {"13", "1", "2027"}
    assert {"14", "2", "02:00"} <= _numbers("14:00")
