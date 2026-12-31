"""What a company needs before its customers' data goes in: erasing, switching off, passwords, the chat's own language."""

import re
from datetime import timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from tests.conftest import rows
from tresen import db as d
from tresen import demo
from tresen.app import create_app
from tresen.db import Database, iso
from tresen.reset_password import reset
from tresen.worker import Mailer, Worker

PASSWORD = "a long password"


def sign_in(client, email="mara@radwerk.example", password=PASSWORD):
    return client.post("/api/signin", json={"email": email, "password": password}).status_code


def change(db, **values):
    with db.shared() as c:
        c.execute(d.companies.update().values(**values))


def test_people_are_erased_after_the_set_days(db, desk, shop, clock, script, services):
    script.plan({"move": "hand_over", "reason": "Asks about their illness."}, {"reply": "Hello!"})
    old = desk.start(shop, "Old question, old@mail.example")
    desk.answer(shop, old)
    coming = desk.start(shop, "I have an appointment")
    with db.company(shop) as t:
        t.add(d.bookings, contact_id=t.one(d.conversations, coming)["contact_id"], service_id=services["Puncture repair"], service="Puncture repair",
              start=iso(clock() + timedelta(days=35)), end=iso(clock() + timedelta(days=35, minutes=30)), made_by="agent")
    clock.pass_(days=31)
    fresh = desk.start(shop, "New question")
    worker = Worker(db, desk, Mailer(None, "x"))
    worker.tidy()
    assert len(rows(db, shop, d.conversations)) == 3  # off until the company turns it on
    change(db, keep_days=30)
    worker.tidy()
    assert [c["id"] for c in rows(db, shop, d.conversations)] == [coming, fresh]
    assert "old@mail.example" not in str(rows(db, shop, d.contacts) + rows(db, shop, d.messages) + rows(db, shop, d.outbox))
    assert "illness" not in str(rows(db, shop, d.log))  # the reason of a handover quotes the visitor
    clock.pass_(days=70)
    worker.tidy()
    assert rows(db, shop, d.contacts) == rows(db, shop, d.bookings) == []
    assert len(rows(db, shop, d.services)) == 4


def test_switched_off_means_no_model_call(db, desk, shop, script):
    change(db, mode="off", language="de")
    number = desk.start(shop, "Was kostet eine Inspektion?")
    desk.answer(shop, number)
    c = rows(db, shop, d.conversations)[0]
    assert script.asked == [] and c["status"] == "waiting" and c["reason"] == "The AI is switched off."
    assert "Kollegin" in rows(db, shop, d.messages)[-1]["text"]


def test_mail_from_the_agent_says_so(db, desk, shop, script):
    script.plan({"reply": "Hallo!", "language": "de"})
    desk.answer(shop, desk.start(shop, "Hallo", "form", email="jo@mail.example"))
    assert rows(db, shop, d.outbox)[0]["text"].endswith("Diese Nachricht hat ein KI-Assistent geschrieben.")
    desk.person_writes(shop, rows(db, shop, d.conversations)[0]["id"], "Mara", "Mara hier.")
    assert "KI" not in rows(db, shop, d.outbox)[1]["text"]


def test_chat_language_and_privacy_link(client, db, shop):
    assert sign_in(client) == 200
    s = client.get(f"/api/c/{shop}/settings").json()
    url = f"/api/c/{shop}/settings"
    assert client.put(url, json={**s, "language": "de", "privacy_url": "https://radwerk.example/datenschutz", "keep_days": 30}).status_code == 200
    assert client.get("/api/public/radwerk-altona").json() == {"name": "Radwerk Altona", "language": "de", "privacy_url": "https://radwerk.example/datenschutz", "ready": [], "demo": False}
    assert client.put(url, json={**s, "privacy_url": "javascript:alert(1)"}).status_code == 422
    assert client.put(url, json={**s, "keep_days": -1}).status_code == 422


def test_passwords_can_be_changed_and_reset(client, db, desk, shop):
    with TestClient(create_app(db, desk, work=False), headers={"x-tresen": "1"}) as tom, TestClient(client.app, headers={"x-tresen": "1"}) as elsewhere:
        assert sign_in(client) == sign_in(elsewhere) == 200
        team = f"/api/c/{shop}/team"
        first = client.post(team, json={"name": "Tom", "email": "tom@radwerk.example"}).json()["password"]
        assert sign_in(tom, "tom@radwerk.example", first) == 200
        people = {m["name"]: m["id"] for m in client.get(team).json()}
        # one's own
        assert client.post("/api/password", json={"old": "wrong", "new": "another password"}).status_code == 409
        assert client.post("/api/password", json={"old": PASSWORD, "new": "short"}).status_code == 409
        assert client.post("/api/password", json={"old": PASSWORD, "new": "another password"}).status_code == 200
        assert client.get("/api/me").status_code == 200 and elsewhere.get("/api/me").status_code == 401
        # staff cannot reset anyone, and nobody resets an owner here
        assert tom.post(f"{team}/{people['Mara']}/password").status_code == 403
        assert client.post(f"{team}/{people['Mara']}/password").status_code == 404
        second = client.post(f"{team}/{people['Tom']}/password").json()["password"]
        assert tom.get("/api/me").status_code == 401
        assert sign_in(tom, "tom@radwerk.example", first) == 401 and sign_in(tom, "tom@radwerk.example", second) == 200
        # leaving
        assert client.delete(f"{team}/{people['Mara']}").status_code == 404
        assert client.delete(f"{team}/{people['Tom']}").status_code == 200
        assert tom.get("/api/me").status_code == 401 and sign_in(tom, "tom@radwerk.example", second) == 401
        # on the server
        assert reset(db, "nobody@radwerk.example") is None
        assert sign_in(elsewhere, password=reset(db, "Mara@radwerk.example")) == 200


def test_an_older_database_gets_the_new_columns(db, shop):
    new = ("language", "privacy_url", "keep_days", "demo_source", "summary_at")
    with db.shared() as c:
        for name in new:
            c.execute(sa.text(f"ALTER TABLE companies DROP COLUMN {name}"))
    again = Database(db.engine.url.render_as_string(hide_password=False))
    with again.company(shop) as t:
        assert [t.profile()[name] for name in new] == ["en", "", 0, "", ""]
        t.c.execute(sa.text("INSERT INTO companies (slug, name, about, timezone, hours, closed, parallel, notice_hours, mode, followup_hours, cap_usd, demo_until, created_at) "
                            "VALUES ('x', 'x', '', 'UTC', '{}', '[]', 1, 2, 'draft', 0, 5, '', 'x')"))  # as the older version does
    again.engine.dispose()


@pytest.mark.parametrize("language, name", [("de-DE,de;q=0.9", "Inspektion Fahrrad"), ("en-US", "Repair visit")])
def test_the_demo_speaks_the_visitors_language(db, desk, language, name):
    with TestClient(create_app(db, desk, work=False, demo_usd=1), headers={"x-tresen": "1", "accept-language": language}) as c:
        assert c.post("/api/demo").status_code == 200
        company = c.get("/api/me").json()["companies"][0]
        assert c.get(f"/api/c/{company['id']}/settings").json()["services"][0]["name"] == name
        assert sorted(x["status"] for x in c.get(f"/api/c/{company['id']}/inbox").json()) == ["agent"] * 3 + ["waiting"] * 2
        assert all(not m["detail"].get("stopped") for m in rows(db, company["id"], d.messages))
        assert len(rows(db, company["id"], d.bookings)) == len((demo.GERMAN if language.startswith("de") else demo.AMERICAN).week) + 2


def test_the_team_reads_reasons_in_its_language(db, desk, shop, script):
    script.plan({"reply": "Hello!"}, {"reply": "Hello!"})
    desk.answer(shop, desk.start(shop, "Hello"))
    change(db, language="de")
    desk.answer(shop, desk.start(shop, "Hello"))
    assert ["Say why in reason, in German." in asked[0]["content"] for asked in script.asked] == [False, True]


# Only a visitor sees these, or nobody who uses the dashboard.
NOT_FOR_THE_TEAM = ("This chat link", "That is a lot of messages", "That was a bit fast", "Please enter an email", "Unknown status", "Unknown stage", "This is not a call", "This link cannot start a call", "Wrong password")


def test_the_dashboard_has_german_for_what_the_server_says():
    german = Path("ui/src/lib/de.ts").read_text().split("export const fromServer")[1]
    source = "\n".join(p.read_text() for p in Path("tresen").glob("*.py"))
    said = re.findall(r'(?:Refused|BadHours|ModelUnavailable|SlotTaken|CalendarProblem)\("([^"]+)"|HTTPException\(\d+, "([^"]+)"|reason="([^"]+)"', source)
    texts = {next(filter(None, x)) for x in said}
    assert len(texts) > 30
    assert [x for x in sorted(texts) if f'"{x}"' not in german and not x.startswith(NOT_FOR_THE_TEAM)] == []
