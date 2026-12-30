"""Against a stand-in for Google that keeps events the way the real one documents it."""

import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from tresen import db as d
from tresen.app import create_app, create_company, create_user
from tresen.desk import Desk, SlotTaken
from tresen.google import SCOPE, Google
from tresen.outside import Outside
from tresen.worker import Mailer, Worker

from .conftest import MONDAY, rows

DAY = "2027-01-12"  # a Tuesday, open from 9


class FakeGoogle:
    def __init__(self):
        self.events, self.down, self.withdrawn, self.scope, self.calls, self.revoked = {}, False, False, SCOPE, [], []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(f"{request.method} {path.split('/')[-1]}")
        if self.down:
            raise httpx.ConnectTimeout("down")
        if path == "/token":
            form = parse_qs(request.content.decode())
            if self.withdrawn:
                return httpx.Response(400, json={"error": "invalid_grant"})
            if form["grant_type"] == ["authorization_code"]:
                return httpx.Response(200, json={"access_token": "a", "refresh_token": "the-long-lived-one", "expires_in": 3600, "scope": self.scope})
            assert form["refresh_token"] == ["the-long-lived-one"]
            return httpx.Response(200, json={"access_token": "a", "expires_in": 3600})
        if path == "/revoke":
            self.revoked.append(parse_qs(request.content.decode())["token"][0])
            return httpx.Response(200, json={})
        assert request.headers["authorization"] == "Bearer a"
        number = path.split("/events")[1].strip("/")
        if request.method == "GET":
            assert "summary" not in request.url.params["fields"].split("items(")[1]  # titles stay with Google
            return httpx.Response(200, json={"summary": "mara@radwerk.example", "items": list(self.events.values())})
        if request.method == "DELETE":
            return httpx.Response(204 if self.events.pop(number, None) else 410)
        event = json.loads(request.content)
        if request.method == "PUT" and number not in self.events:
            return httpx.Response(404)
        self.events[event["id"]] = event
        return httpx.Response(200, json=event)

    def add(self, name, start, end, **more):
        key = "date" if len(start) == 10 else "dateTime"
        self.events[name] = {"id": name, "start": {key: start}, "end": {key: end}, **more}


@pytest.fixture
def outside():
    return FakeGoogle()


@pytest.fixture
def desk(db, script, clock, outside):
    calendars = Outside(db, "test-secret", {"google": Google("id", "secret")}, clock=clock, client=httpx.Client(transport=httpx.MockTransport(outside)))
    return Desk(db, "script", "test-secret", clock=clock, gateway=lambda _: script, outside=calendars)


@pytest.fixture
def work(db, desk):
    def run():
        worker = Worker(db, desk, Mailer(None, ""))
        while worker.run_once():
            pass
    return run


@pytest.fixture
def connected(desk, shop):
    assert desk.outside.connect("google", shop, "code", "Mara") == "connected"
    return shop


def signed_in(client):
    assert client.post("/api/signin", json={"email": "mara@radwerk.example", "password": "a long password"}).status_code == 200


def by_hand(desk, shop, services, hour, name="Tim Koch"):
    return desk.book_by_hand(shop, services["Repair visit"] if "Repair visit" in services else next(iter(services.values())), datetime.fromisoformat(f"{DAY}T{hour}"), name, "0170 1234567", "Mara")


def test_the_owner_connects_and_disconnects(client, desk, shop, outside, db):
    signed_in(client)
    url = client.post(f"/api/c/{shop}/outside/google").json()["url"]
    asked = parse_qs(urlsplit(url).query)
    assert asked["scope"] == [SCOPE] and asked["access_type"] == ["offline"]
    back = client.get("/api/google/back", params={"state": asked["state"][0], "code": "x"}, follow_redirects=False)
    assert back.headers["location"] == "/?google=connected#/setup"
    seen = client.get(f"/api/c/{shop}/settings").json()
    assert seen["outside"] == {"kind": "google", "name": "mara@radwerk.example", "problem": ""} and "the-long-lived-one" not in json.dumps(seen)
    assert "the-long-lived-one" not in rows(db, shop, d.calendars)[0]["token"]
    assert client.delete(f"/api/c/{shop}/outside").status_code == 200
    assert outside.revoked == ["the-long-lived-one"] and client.get(f"/api/c/{shop}/settings").json()["outside"] is None


def test_an_answer_for_someone_else_is_refused(client, desk, shop, db):
    signed_in(client)
    other = create_user(db, "Eve", "eve@other.example", "a long password")
    hers = create_company(db, "Eve", other)
    for state in (desk.outside.address("google", shop, other), desk.outside.address("google", hers, other), "x", "1.2.3.abc"):
        state = parse_qs(urlsplit(state).query).get("state", [state])[0]
        assert "google=failed" in client.get("/api/google/back", params={"state": state, "code": "x"}, follow_redirects=False).headers["location"]
    good = parse_qs(urlsplit(desk.outside.address("google", shop, rows_user(db))).query)["state"][0]
    assert "google=not_allowed" in client.get("/api/google/back", params={"state": good, "error": "access_denied"}, follow_redirects=False).headers["location"]
    assert rows(db, shop, d.calendars) == rows(db, hers, d.calendars) == []


def rows_user(db):
    with db.shared() as c:
        return c.execute(d.users.select().where(d.users.c.email == "mara@radwerk.example")).mappings().one()["id"]


def test_the_box_for_the_calendar_was_left_empty(desk, shop, outside, db):
    outside.scope = "openid"
    assert desk.outside.connect("google", shop, "code", "Mara") == "not_allowed" and rows(db, shop, d.calendars) == []


def test_busy_times_block_and_other_entries_do_not(client, desk, connected, services, outside):
    signed_in(client)
    service = next(iter(services.values()))

    def free(day=DAY):
        desk.outside.refresh(connected)
        return client.get(f"/api/c/{connected}/free", params={"service_id": service, "day": day}).json()

    before = free()
    outside.add("free", f"{DAY}T10:00:00+01:00", f"{DAY}T12:00:00+01:00", transparency="transparent")
    outside.add("declined", f"{DAY}T10:00:00+01:00", f"{DAY}T12:00:00+01:00", attendees=[{"self": True, "responseStatus": "declined"}])
    outside.add("office", DAY, "2027-01-13", eventType="workingLocation")
    assert free() == before and "10:00" in before
    outside.add("dentist", f"{DAY}T10:00:00+01:00", f"{DAY}T11:00:00+01:00")
    assert "10:00" not in free()
    week = client.get(f"/api/c/{connected}/calendar", params={"start": "2027-01-11"}).json()
    assert week["elsewhere"] == [[f"{DAY}T10:00:00+01:00", f"{DAY}T11:00:00+01:00"]]
    outside.add("holiday", DAY, "2027-01-13")
    assert free() == []


def test_a_whole_day_closes_all_places_and_an_entry_only_one(db, desk, connected, services, outside, clock):
    with db.shared() as c:
        c.execute(d.companies.update().values(parallel=2))
    outside.add("dentist", f"{DAY}T10:00:00+01:00", f"{DAY}T11:00:00+01:00")
    clock.pass_(seconds=10)
    by_hand(desk, connected, services, "10:00")
    with pytest.raises(SlotTaken):
        by_hand(desk, connected, services, "10:00")
    outside.add("holiday", "2027-01-13", "2027-01-14")
    desk.outside.refresh(connected)
    with db.company(connected) as t, pytest.raises(SlotTaken):
        desk.check_free(t, 30, datetime.fromisoformat("2027-01-13T10:00:00+01:00"))


def test_a_booking_appears_moves_and_goes(db, desk, connected, services, outside, work):
    number = by_hand(desk, connected, services, "10:00")
    work()
    (event,) = outside.events.values()
    assert "Tim Koch" in event["summary"] and "0170 1234567" in event["description"]
    assert datetime.fromisoformat(event["start"]["dateTime"]) == datetime.fromisoformat(f"{DAY}T10:00:00+01:00")
    desk.outside.refresh(connected)
    assert rows(db, connected, d.calendars)[0]["busy"] == []  # its own entry does not count twice
    desk.cancel_booking(connected, number, "Mara")
    work()
    assert outside.events == {}


def test_an_erased_person_leaves_google_too(db, desk, connected, services, outside, work):
    by_hand(desk, connected, services, "10:00")
    work()
    desk.forget_contact(connected, rows(db, connected, d.contacts)[-1]["id"], "Mara")
    work()
    assert outside.events == {}


def test_what_differs_is_repaired(db, desk, shop, services, outside, work):
    by_hand(desk, shop, services, "10:00")  # before the calendar was connected
    desk.outside.connect("google", shop, "code", "Mara")
    work()
    (event,) = outside.events.values()
    right = event["start"]
    event["start"] = {"dateTime": f"{DAY}T15:00:00+01:00"}  # dragged in Google
    desk.outside.refresh(shop)
    work()
    assert next(iter(outside.events.values()))["start"] == right
    copied = {**next(iter(outside.events.values())), "id": "a-copy"}
    outside.events = {"a-copy": copied}  # the original deleted, and a copy that is not ours
    desk.outside.refresh(shop)
    work()
    assert len(outside.events) == 2 and len(rows(db, shop, d.calendars)[0]["busy"]) == 1
    calls = len(outside.calls)
    desk.outside.refresh(shop)
    work()
    assert len(outside.calls) == calls + 1  # nothing left to repair


def book(services, hour):
    return {"move": "book", "service_id": next(iter(services.values())), "start": f"{DAY}T{hour}", "name": "Tim Koch", "email": "tim@mail.example"}


def test_a_time_taken_in_google_a_moment_ago_is_not_booked(db, desk, connected, services, outside, script, clock):
    script.plan(book(services, "10:00"), {"reply": "Sorry, that time has just gone. Shall I look for another?"})

    def meanwhile():
        clock.pass_(seconds=10)
        outside.add("dentist", f"{DAY}T10:00:00+01:00", f"{DAY}T11:00:00+01:00")
    script.before = meanwhile
    desk.answer(connected, desk.start(connected, f"I am Tim Koch, tim@mail.example. {DAY} at 10:00 please"))
    assert rows(db, connected, d.bookings) == [] and "just gone" in rows(db, connected, d.messages)[-1]["text"]


def test_without_google_it_answers_but_does_not_book(db, desk, connected, services, outside, script, clock):
    clock.pass_(minutes=5)
    outside.down = True
    script.plan({"reply": "Hello! How can I help?"}, {"move": "look_up_times", "service_id": next(iter(services.values())), "from_date": DAY, "to_date": DAY})
    desk.answer(connected, desk.start(connected, "Hello"))
    assert rows(db, connected, d.conversations)[-1]["status"] == "agent"
    desk.answer(connected, desk.start(connected, "When are you free?"))
    c = rows(db, connected, d.conversations)[-1]
    assert (c["status"], c["reason"]) == ("waiting", "Google Calendar did not answer.")
    by_hand(desk, connected, services, "10:00")  # the team still can


def test_withdrawn_access_is_shown_and_a_dead_service_is_not_asked_all_the_time(db, desk, connected, outside, clock):
    clock.pass_(minutes=5)
    outside.withdrawn = True
    desk.outside.access.clear()
    assert "connect it again" in desk.outside.refresh(connected, max_age=60)
    calls = len(outside.calls)
    assert "connect it again" in desk.outside.refresh(connected, max_age=60) and len(outside.calls) == calls
    clock.pass_(seconds=20)
    outside.withdrawn = False
    assert desk.outside.refresh(connected, max_age=60) == "" and rows(db, connected, d.calendars)[0]["problem"] == ""


def test_companies_do_not_share_a_calendar(db, desk, connected, services, outside, work):
    by_hand(desk, connected, services, "10:00")
    work()
    second = create_company(db, "Second", rows_user(db))
    desk.outside.connect("google", second, "code", "Mara")  # the same account: the other company's entries are busy times there
    assert len(rows(db, second, d.calendars)[0]["busy"]) == 1
    work()
    assert len(outside.events) == 1


def test_a_demo_or_a_server_without_google_cannot_connect(db, desk, shop, client):
    signed_in(client)
    with db.shared() as c:
        c.execute(d.companies.update().values(demo_until="2099"))
    assert client.post(f"/api/c/{shop}/outside/google").json()["detail"] == "A demo cannot be connected to a real calendar."
    with db.shared() as c:
        c.execute(d.companies.update().values(demo_until=""))
    desk.outside.kinds["google"].client_id = ""
    assert client.post(f"/api/c/{shop}/outside/google").status_code == 409


def test_an_entry_over_a_bookings_own_time_does_not_stop_its_move(db, desk, connected, services, outside, work, script):
    script.plan(book(services, "10:00"), {"move": "change_booking", "start": f"{DAY}T10:30"})
    number = desk.start(connected, f"I am Tim Koch, tim@mail.example. {DAY} at 10:00 please")
    work()
    desk.outside.refresh(connected)
    desk.visitor_writes(connected, number, "Better 10:30")
    work()
    (event,) = outside.events.values()
    assert datetime.fromisoformat(event["start"]["dateTime"]) == datetime.fromisoformat(f"{DAY}T10:30:00+01:00")


def test_the_worker_compares_calendars(db, desk, connected, outside, clock):
    outside.add("dentist", f"{DAY}T10:00:00+01:00", f"{DAY}T11:00:00+01:00")
    clock.at = MONDAY + timedelta(hours=1)
    Worker(db, desk, Mailer(None, "")).tidy()
    assert len(rows(db, connected, d.calendars)[0]["busy"]) == 1


def test_the_app_passes_the_settings_on(db, monkeypatch):
    monkeypatch.setenv("TRESEN_GOOGLE_ID", "id")
    monkeypatch.setenv("TRESEN_GOOGLE_SECRET", "secret")
    monkeypatch.setenv("TRESEN_SECRET", "s")
    monkeypatch.setenv("TRESEN_URL", "https://desk.example.com")
    app = create_app(db, work=False)
    with TestClient(app):
        assert app.state.desk.outside.ready == ["google"] and app.state.desk.outside.back("google") == "https://desk.example.com/api/google/back"
