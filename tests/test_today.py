"""The morning summary: what it holds, and when it goes out."""

from datetime import datetime, timedelta

import pytest

from tresen import db as d
from tresen.app import create_user
from tresen.today import LISTED, next_time
from tresen.worker import Mailer, Worker

from .conftest import MONDAY, rows

TUESDAY = MONDAY + timedelta(days=1)  # 10:00 in Hamburg, and the workshop is open


def handed_over(desk, shop, script, words="Do you repair cargo bikes?"):
    script.plan({"move": "hand_over", "reason": "Not covered."})
    number = desk.start(shop, words)
    desk.answer(shop, number)
    return number


def switch_on(db, desk, shop, at="09:30", **more):
    with db.shared() as c:
        c.execute(d.companies.update().where(d.companies.c.id == shop).values(summary_at=at, **more))
    with db.company(shop) as t:
        desk.plan_summary(t)


def planned(db):
    with db.shared() as c:
        return [(j.ref, j.due_at) for j in c.execute(d.jobs.select().where(d.jobs.c.kind == "summary"))]


def owner(db, shop):
    with db.shared() as c:
        return c.scalar(d.sa.select(d.members.c.user_id).where(d.members.c.company_id == shop, d.members.c.role == "owner"))


def test_who_waits_longest_comes_first(db, desk, shop, script, clock):
    first = handed_over(desk, shop, script)
    clock.pass_(hours=1)
    second = handed_over(desk, shop, script, "Can you paint a frame?")
    script.plan({"reply": "Hello!"})
    desk.answer(shop, desk.start(shop, "Hi"))  # the agent has this one
    found = desk.today(shop)
    assert [(x["conversation"], x["asked"], x["why"]) for x in found["waiting"]] == [(first, "Do you repair cargo bikes?", "Not covered."), (second, "Can you paint a frame?", "Not covered.")]
    desk.set_status(shop, first, "closed", "Mara")
    assert [x["conversation"] for x in desk.today(shop)["waiting"]] == [second]


def test_a_draft_and_a_customer_who_answers_a_colleague_wait_too(db, desk, shop, script):
    number = handed_over(desk, shop, script)
    desk.person_writes(shop, number, "Mara", "Yes, we do.")
    assert desk.today(shop)["waiting"] == []
    desk.visitor_writes(shop, number, "What does it cost?")
    assert [x["asked"] for x in desk.today(shop)["waiting"]] == ["What does it cost?"]
    with db.shared() as c:
        c.execute(d.companies.update().values(mode="draft"))
    script.plan({"reply": "Hello!"})
    desk.answer(shop, desk.start(shop, "Hi"))
    assert [x["draft"] for x in desk.today(shop)["waiting"]] == [False, True]


def test_appointments_of_the_next_day_that_has_any(desk, shop, services, clock):
    for day, hour in ((12, 10), (12, 14), (13, 10)):
        desk.book_by_hand(shop, services["Puncture repair"], datetime(2027, 1, day, hour), f"Guest {day} {hour}", "", "Mara")
    assert [x["contact"]["name"] for x in desk.today(shop)["appointments"]] == ["Guest 12 10", "Guest 12 14"]
    clock.at = TUESDAY + timedelta(hours=3)
    assert len(desk.today(shop)["appointments"]) == 2  # the morning's one still belongs to today
    clock.at = TUESDAY + timedelta(days=1)
    assert [x["contact"]["name"] for x in desk.today(shop)["appointments"]] == ["Guest 13 10"]


def test_what_the_agent_could_learn(db, desk, shop, script, clock):
    number = handed_over(desk, shop, script)
    assert desk.today(shop)["to_learn"] == []
    desk.person_writes(shop, number, "Mara", "Yes, up to 60 kg.")
    assert desk.today(shop)["to_learn"] == [{"conversation": number, "asked": "Do you repair cargo bikes?", "answer": "Yes, up to 60 kg."}]
    message = next(m["id"] for m in rows(db, shop, d.messages) if m["author"] == "person")
    desk.learn(shop, number, message, "Cargo bikes", "Up to 60 kg.", "Mara")
    assert desk.today(shop)["to_learn"] == []
    other = handed_over(desk, shop, script, "Can you paint a frame?")
    desk.person_writes(shop, other, "Mara", "No, sorry.")
    asks = desk.start(shop, "human please")
    desk.answer(shop, asks)
    desk.person_writes(shop, asks, "Mara", "Hello, Mara here.")
    assert [x["conversation"] for x in desk.today(shop)["to_learn"]] == [other]
    script.plan({"reply": "No, we do not."})
    wrong = desk.start(shop, "Do you repair folding bikes?")
    desk.answer(shop, wrong)
    desk.person_writes(shop, wrong, "Mara", "We do, that was wrong.")
    assert [x["conversation"] for x in desk.today(shop)["to_learn"]] == [other, wrong]
    clock.pass_(days=8)
    assert desk.today(shop)["to_learn"] == []


def test_another_company_sees_nothing_of_it(db, desk, shop, script):
    from tresen.app import create_company
    handed_over(desk, shop, script)
    other = create_company(db, "Rival", create_user(db, "Rita", "rita@rival.example", "a long password"))
    assert desk.today(other) == {"waiting": [], "appointments": [], "to_learn": []}


def test_the_email(db, desk, shop, script, clock, services):
    switch_on(db, desk, shop, name="Radwerk")
    handed_over(desk, shop, script, "Do you repair\n\ncargo bikes? " + "x" * 300)
    desk.book_by_hand(shop, services["Puncture repair"], datetime(2027, 1, 12, 14), "Tim Koch", "0170 1234567", "Mara")
    clock.at = TUESDAY
    sent = []
    desk.send_summary(shop, owner(db, shop), lambda *mail: sent.append(mail))
    [(to, subject, words)] = sent
    assert to == "mara@radwerk.example" and subject == "Radwerk today. Waiting for you: 1. Appointments: 1"
    assert 'Someone without a name, Monday 11 January, 10:00: "Do you repair cargo bikes? xxx' in words and "x" * 200 not in words
    assert "http://localhost:8000/#/inbox/1" in words and "- 14:00 Puncture repair, Tim Koch, 0170 1234567" in words
    assert "teach" not in words and rows(db, shop, d.outbox) == []
    assert planned(db) == [(owner(db, shop), "2027-01-13T08:30:00.000000Z")]


def test_a_long_list_is_cut(db, desk, shop, script, clock):
    switch_on(db, desk, shop)
    for _ in range(LISTED + 2):
        handed_over(desk, shop, script)
    clock.at, sent = TUESDAY, []
    desk.send_summary(shop, owner(db, shop), lambda *mail: sent.append(mail))
    assert "and 2 more" in sent[0][2] and sent[0][2].count("cargo bikes") == LISTED


@pytest.mark.parametrize("change, at", [
    ({}, MONDAY),  # closed on Mondays
    ({"closed": ["2027-01-12"]}, TUESDAY),
    ({}, TUESDAY + timedelta(hours=5)),  # the server was down in the morning
    ({"demo_until": "2099"}, TUESDAY),
    ({"at": ""}, TUESDAY)])
def test_no_email(db, desk, shop, script, clock, change, at):
    handed_over(desk, shop, script)
    switch_on(db, desk, shop, **change)
    clock.at = at
    desk.send_summary(shop, owner(db, shop), lambda *_: pytest.fail("sent"))
    assert len(planned(db)) == (change.get("at") != "")


def test_no_email_when_there_is_nothing_to_tell(db, desk, shop, clock):
    switch_on(db, desk, shop)
    clock.at = TUESDAY
    desk.send_summary(shop, owner(db, shop), lambda *_: pytest.fail("sent"))
    assert len(planned(db)) == 1


def test_the_same_time_when_the_clocks_change():
    company = {"summary_at": "07:30", "timezone": "Europe/Berlin"}
    at = datetime.fromisoformat
    assert next_time(company, at("2027-03-27T06:30:00+00:00")).isoformat() == "2027-03-28T07:30:00+02:00"
    assert next_time(company, at("2027-03-27T06:29:00+00:00")).isoformat() == "2027-03-27T07:30:00+01:00"


def test_the_setting(client, db, shop):
    assert client.get(f"/api/c/{shop}/today").status_code == 401
    client.post("/api/signin", json={"email": "mara@radwerk.example", "password": "a long password"})
    assert client.get(f"/api/c/{shop}/today").json()["waiting"] == []
    s = client.get(f"/api/c/{shop}/settings").json()
    assert s["summary_at"] == ""
    assert client.put(f"/api/c/{shop}/settings", json={**s, "summary_at": "25:00"}).status_code == 422
    assert client.put(f"/api/c/{shop}/settings", json={**s, "summary_at": "07:30"}).status_code == 200
    assert planned(db) == [(owner(db, shop), "2027-01-12T06:30:00.000000Z")]
    assert client.put(f"/api/c/{shop}/settings", json={**s, "summary_at": ""}).status_code == 200
    assert planned(db) == []


def test_the_worker_sends_it_and_a_broken_mail_server_does_not_end_it(db, desk, shop, script, clock, monkeypatch):
    handed_over(desk, shop, script)
    switch_on(db, desk, shop)
    clock.at = TUESDAY
    worker, sent = Worker(db, desk, Mailer("smtp://localhost", "desk@radwerk.example")), []

    def due_now():
        with db.shared() as c:
            c.execute(d.jobs.update().where(d.jobs.c.kind == "summary").values(due_at="2000"))
        assert worker.run_once(d.jobs.c.kind == "summary")

    monkeypatch.setattr(Mailer, "send", lambda self, *mail: sent.append(mail))
    due_now()
    assert len(sent) == 1 and planned(db)[0][1].startswith("2027-01-13")

    def broken(*_):
        raise OSError("no answer")
    monkeypatch.setattr(Mailer, "send", broken)
    for _ in range(5):
        due_now()
    assert planned(db)[0][1].startswith("2027-01-13")
