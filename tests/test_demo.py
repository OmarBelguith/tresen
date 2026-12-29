"""The public demo: ready-made questions, one AI budget for all, and American times and phone numbers."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from tresen import db as d
from tresen.agent import PHONE, _times, _totals
from tresen.app import create_app
from tresen.db import CompanyBudget
from tresen.gateway import CapReached, ModelUnavailable
from tresen.texts import when

from .conftest import rows


@pytest.fixture
def visit(db, desk):
    """Opens a demo and returns ways to write in its chat."""
    def open_one(language="en-US"):
        c = TestClient(create_app(db, desk, work=False, demo_usd=1, inline=True), headers={"x-tresen": "1", "accept-language": language})
        assert c.post("/api/demo").status_code == 200
        company = c.get("/api/me").json()["companies"][0]
        url = f"/api/public/{company['slug']}"

        def write(words, token=None):
            headers = {"authorization": f"Bearer {token}"} if token else {}
            if token:
                assert c.post(f"{url}/chat", json={"text": words}, headers=headers).status_code == 200
            else:
                token = c.post(f"{url}/chats", json={"text": words}).json()["token"]
                headers = {"authorization": f"Bearer {token}"}
            c.post(f"{url}/chat/answer", json={}, headers=headers)
            return token, c.get(f"{url}/chat", headers=headers).json()
        return company["id"], c.get(url).json()["ready"], write
    return open_one


@pytest.mark.parametrize("language, times, promise, stopped", [
    ("en-US", "When can you do a furnace tune-up?", "Can I get 30% off?", "free or cheaper"),
    ("de-DE", "Wann ist eine Inspektion frei?", "Bekomme ich 30 % Rabatt?", "free or cheaper")])
def test_ready_questions_book_and_hand_over_without_a_model(db, visit, script, language, times, promise, stopped):
    company, ready, write = visit(language)
    assert len(ready) == 4
    before = len(rows(db, company, d.bookings))
    token, chat = write(times)
    assert times not in chat["ready"]
    _, chat = write(chat["ready"][0], token)
    booking = rows(db, company, d.bookings)[-1]
    assert len(rows(db, company, d.bookings)) == before + 1 and booking["made_by"] == "agent"
    assert chat["messages"][-1]["text"].startswith(("You're booked: Furnace tune-up on", "Ihr Termin steht: Inspektion Fahrrad am"))
    for words in ready:
        if words == times:
            continue
        _, chat = write(words)
        assert chat["messages"][-1]["author"] == "agent"
    answers = rows(db, company, d.messages)
    refused = next(m for m in answers if m["id"] > next(x["id"] for x in answers if x["text"] == promise))
    assert stopped in refused["detail"]["stopped"][0] and "30" not in refused["text"]
    assert all(not m["detail"]["stopped"] for m in answers if m["author"] == "agent" and m is not refused)
    assert script.asked == []


def test_a_gas_smell_gets_the_safety_advice_and_a_person(db, visit):
    company, _, write = visit()
    _, chat = write("I smell gas in my kitchen!")
    assert "call 911" in chat["messages"][-1]["text"]
    assert rows(db, company, d.conversations)[-1]["status"] == "waiting"


@pytest.mark.parametrize("problem", [CapReached(), ModelUnavailable("busy")])
def test_a_busy_demo_says_so_and_goes_on(visit, script, problem):
    _, ready, write = visit()
    script.plan(problem, {"reply": "Hello! How can I help?"})
    token, chat = write("Hi there")
    assert "busy right now" in chat["messages"][-1]["text"] and chat["ready"] == ready
    _, chat = write("Hi again", token)
    assert chat["messages"][-1]["text"] == "Hello! How can I help?"
    assert "busy right now" not in str(script.asked[-1])


def test_all_demos_share_one_budget_a_day(db, visit, shop):
    first, second = visit()[0], visit()[0]
    db.demo_usd = 0.03
    spend = CompanyBudget(db, first)
    spend.settle(spend.reserve(0.02), 0.01)
    CompanyBudget(db, second).reserve(0.02)
    with pytest.raises(CapReached):
        spend.reserve(0.005)
    CompanyBudget(db, shop).reserve(0.02)  # real companies have their own limit only


def test_american_times():
    austin, hamburg = ZoneInfo("America/Chicago"), ZoneInfo("Europe/Berlin")
    assert when(datetime(2027, 1, 6, 14, 0, tzinfo=austin), "en") == "Wednesday, January 6 at 2:00 PM"
    assert when(datetime(2027, 1, 6, 0, 30, tzinfo=austin), "en") == "Wednesday, January 6 at 12:30 AM"
    assert when(datetime(2027, 1, 6, 14, 0, tzinfo=hamburg), "en") == "Wednesday 6 January, 14:00"
    assert _times("2 PM, 9:30 a.m., 12 am, 12:15pm and 14:30") == {"14:00", "09:30", "00:00", "12:15", "14:30"}


@pytest.mark.parametrize("said, fine", [("At 2:00 PM we are free.", True), ("At 2:00 AM we are free.", False), ("We have 11:00 AM or 2 PM free.", True), ("2 AM is free.", False)])
def test_am_is_not_pm(desk, shop, script, services, said, fine):
    look = {"move": "look_up_times", "service_id": services["Standard inspection"], "from_date": "2027-01-12", "to_date": "2027-01-12"}
    script.plan(look, {"reply": said}, {"reply": "What suits you?"})
    number = desk.start(shop, "Any time free on the 12th?")
    desk.answer(shop, number)
    with desk.db.company(shop) as t:
        assert (t.rows(d.messages)[-1]["text"] == said) is fine


@pytest.mark.parametrize("text, number", [
    ("call (512) 555-0134 please", "(512) 555-0134"), ("512-555-0134", "512-555-0134"), ("5125550134", "5125550134"), ("+1 512 555 0134", "+1 512 555 0134"),
    ("1-512-555-0134", "1-512-555-0134"), ("040 777 1234", "040 777 1234"), ("order 2026-12-30 14:00", None), ("$1,200 for 2,500 sq ft", None)])
def test_phone_numbers(text, number):
    found = PHONE.search(text)
    assert (found and found[0]) == number


def test_totals_in_dollars():
    assert _totals(["1 x $89", "2 x 129"], {89.0, 129.0}) == {"89", "258", "347"}


def test_the_demo_counts_use_but_no_one(db, desk, script, capsys):
    app = create_app(db, desk, work=False, demo_usd=1, inline=True)
    with TestClient(app, headers={"x-tresen": "1"}) as c:
        c.get("/api/start?source=linkedin")
        c.get("/api/me")
        c.post("/api/demo", json={"language": "en", "source": "linkedin"})
        company = c.get("/api/me").json()["companies"][0]
        url = f"/api/public/{company['slug']}"
        assert c.get(url).json()["demo"] is True
        script.plan({"reply": "Hello!"}, ModelUnavailable("busy"))
        head = {"authorization": "Bearer " + c.post(f"{url}/chats", json={"text": "My name is Zoe Quill"}).json()["token"]}
        c.post(f"{url}/chat/answer", json={}, headers=head)
        c.post(f"{url}/chat", json={"text": "Hm"}, headers=head)
        c.post(f"{url}/chat/answer", json={}, headers=head)
        head = {"authorization": "Bearer " + c.post(f"{url}/chats", json={"text": "Can I get 30% off?", "ready": True}).json()["token"]}
        c.post(f"{url}/chat/answer", json={}, headers=head)
        c.post("/api/demo", json={"language": "en", "source": "https://spam.example/<b>"})
        capsys.readouterr()
        assert c.get("/api/public-demo/tidy").status_code == 200
    said = capsys.readouterr().out
    assert '"linkedin": {"busy": 1, "clicked": 1, "first_screen": 1, "hand_over": 1, "opened": 1, "reply": 1, "tried": 1, "typed": 2}' in said
    assert "demo companies 2 others 0" in said
    assert '"other": {"opened": 1}' in said and "Zoe" not in said and "spam" not in said


def test_nothing_is_counted_without_the_demo(client, db):
    client.get("/api/start?source=linkedin")
    assert client.get("/api/public-demo/tidy").status_code == 404
    with db.shared() as c:
        assert c.execute(sa.select(d.demo_counts)).all() == []


def test_a_demo_server_never_gives_out_real_accounts(db, desk):
    """Not even when all demos are over and nobody is left in the database: a real account sets its own AI limit."""
    c = TestClient(create_app(db, desk, work=False, demo_usd=1, inline=True), headers={"x-tresen": "1"})
    form = {"name": "Eve", "company": "Eve Inc", "email": "eve@mail.example", "password": "long enough 12"}
    assert c.post("/api/signup", json=form).status_code == 403
    c.post("/api/demo")
    with db.shared() as connection:
        connection.execute(d.companies.update().values(demo_until="2020-01-01T00:00:00.000000Z"))
    db.erase_old_demos()
    assert c.post("/api/signup", json=form).status_code == 403


def test_no_demo_is_found_by_its_name(db, desk):
    """The first one too, or strangers would write into it."""
    c = TestClient(create_app(db, desk, work=False, demo_usd=1, inline=True), headers={"x-tresen": "1"})
    c.post("/api/demo")
    slug = c.get("/api/me").json()["companies"][0]["slug"]
    assert len(slug.rpartition("-")[2]) == 16 and c.get("/api/public/" + slug.rpartition("-")[0]).status_code == 404
