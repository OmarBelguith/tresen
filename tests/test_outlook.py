"""Against a stand-in for Microsoft Graph that keeps events the way the real one documents it."""

import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import pytest

from tresen import db as d
from tresen.db import parse
from tresen.desk import Desk
from tresen.google import Google
from tresen.outlook import MARK, Outlook
from tresen.outside import CalendarProblem, Outside
from tresen.worker import Mailer, Worker

from .conftest import rows
from .test_google import DAY, by_hand, signed_in

BACK = "/api/outlook/back"


class FakeGraph:
    def __init__(self):
        self.events, self.down, self.error, self.calls, self.token, self.page = {}, False, "", [], 0, 500
        self.scope, self.next_host = "https://graph.microsoft.com/Calendars.ReadWrite", "https://graph.microsoft.com"

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, asked = request.url.path, request.url.params
        self.calls.append(f"{request.method} {path.split('/')[-1]}")
        if self.down:
            raise httpx.ConnectTimeout("down")
        if path.endswith("/token"):
            form = parse_qs(request.content.decode())
            if self.error:
                return httpx.Response(401 if self.error == "invalid_client" else 400, json={"error": self.error})
            assert form["grant_type"] == ["authorization_code"] or form["refresh_token"] == [f"refresh-{self.token}"]  # the one given last
            self.token += 1
            return httpx.Response(200, json={"access_token": f"access-{self.token}", "refresh_token": f"refresh-{self.token}", "expires_in": 3599, "scope": self.scope})
        assert request.url.host == "graph.microsoft.com"
        if request.headers["authorization"] != f"Bearer access-{self.token}":
            return httpx.Response(401)
        if path == "/v1.0/me/calendar":
            return httpx.Response(200, json={"name": "Calendar", "owner": {"name": "Mara", "address": "mara@radwerk.example"}})
        if path == "/v1.0/me/calendarView":
            assert MARK in asked["$expand"] and not {"subject", "attendees", "body"} & set(asked["$select"].split(","))  # titles stay there
            start = int(asked.get("$skip", 0))
            seen = [{k: v for k, v in e.items() if k != "subject"} for e in self.events.values()]
            more = {"@odata.nextLink": f"{self.next_host}{path}?{httpx.QueryParams({**asked, '$skip': start + self.page})}"} if start + self.page < len(seen) else {}
            return httpx.Response(200, json={"value": seen[start:start + self.page], **more})
        number = unquote(request.url.raw_path.decode().partition("/me/events")[2].partition("?")[0]).strip("/")
        if request.method == "GET":
            name, value = re.fullmatch(r"singleValueExtendedProperties/Any\(p: p/id eq '(.+)' and p/value eq '(.+)'\)", asked["$filter"]).groups()
            assert name == MARK
            return httpx.Response(200, json={"value": [{"id": e["id"], "type": e["type"]} for e in self.events.values() if value in str(e.get("singleValueExtendedProperties"))]})
        if request.method == "DELETE":
            return httpx.Response(204 if self.events.pop(number, None) else 404)
        event = json.loads(request.content)
        if request.method == "POST":
            number = f"AAMk/{len(self.calls)}="  # real ids hold such characters too
            self.events[number] = {"id": number, "type": "singleInstance", "isCancelled": False, "responseStatus": {"response": "organizer"}}
        self.events[number] |= event
        for k in ("start", "end"):
            assert event[k]["timeZone"] == "UTC"
            self.events[number][k] = {"dateTime": event[k]["dateTime"] + ".0000000", "timeZone": "UTC"}
        return httpx.Response(201 if request.method == "POST" else 200, json=self.events[number])

    def add(self, name, start, end, **more):
        """Times in UTC, as Graph gives them."""
        self.events[name] = {"id": name, "type": "singleInstance", "subject": "Secret", "isAllDay": False, "isCancelled": False, "showAs": "busy",
                             "responseStatus": {"response": "none"}, "start": {"dateTime": f"{start}.0000000", "timeZone": "UTC"}, "end": {"dateTime": f"{end}.0000000", "timeZone": "UTC"}, **more}


@pytest.fixture
def graph():
    return FakeGraph()


@pytest.fixture
def desk(db, script, clock, graph):
    outside = Outside(db, "test-secret", {"google": Google("id", "secret"), "outlook": Outlook("id", "secret")}, clock=clock, client=httpx.Client(transport=httpx.MockTransport(graph)))
    return Desk(db, "script", "test-secret", clock=clock, gateway=lambda _: script, outside=outside)


@pytest.fixture
def work(db, desk):
    def run():
        worker = Worker(db, desk, Mailer(None, ""))
        while worker.run_once():
            pass
    return run


@pytest.fixture
def connected(desk, shop):
    assert desk.outside.connect("outlook", shop, "code", "Mara") == "connected"
    return shop


def busy(db, shop):
    return rows(db, shop, d.calendars)[0]["busy"]


def test_the_owner_connects_and_disconnects(client, desk, shop, db):
    signed_in(client)
    assert client.get(f"/api/c/{shop}/settings").json()["outside_ready"] == ["google", "outlook"]
    url = client.post(f"/api/c/{shop}/outside/outlook").json()["url"]
    asked = parse_qs(urlsplit(url).query)
    assert url.startswith("https://login.microsoftonline.com/common/") and "offline_access" in asked["scope"][0] and asked["redirect_uri"][0].endswith(BACK)
    state = asked["state"][0]
    assert "google=failed" in client.get("/api/google/back", params={"state": state, "code": "x"}, follow_redirects=False).headers["location"]  # made for the other one
    assert "outlook=not_allowed" in client.get(BACK, params={"state": state, "error": "access_denied"}, follow_redirects=False).headers["location"]
    assert client.get(BACK, params={"state": state, "code": "x"}, follow_redirects=False).headers["location"] == "/?outlook=connected#/setup"
    seen = client.get(f"/api/c/{shop}/settings").json()
    assert seen["outside"] == {"kind": "outlook", "name": "mara@radwerk.example", "problem": ""} and "refresh-" not in json.dumps(seen)
    assert "refresh-" not in rows(db, shop, d.calendars)[0]["token"]
    assert client.delete(f"/api/c/{shop}/outside").status_code == 200 and rows(db, shop, d.calendars) == []
    assert client.post(f"/api/c/{shop}/outside/yahoo").status_code == 422
    desk.outside.kinds["outlook"].client_id = ""
    assert client.post(f"/api/c/{shop}/outside/outlook").json()["detail"] == "Outlook is not set up on this server."


@pytest.mark.parametrize("scope, result", [("Calendars.ReadWrite", "connected"), ("openid https://graph.microsoft.com/Calendars.Read", "not_allowed")])
def test_the_permission_it_needs(desk, shop, graph, scope, result):
    graph.scope = scope
    assert desk.outside.connect("outlook", shop, "code", "Mara") == result


def test_a_new_refresh_token_is_kept(db, desk, connected, graph, clock):
    for _ in range(3):  # the stand-in only takes the one it gave last
        desk.outside.access.clear()
        clock.pass_(minutes=5)
        assert desk.outside.refresh(connected) == ""
    assert graph.token == 5
    desk.outside.access.clear()
    fresh = Outside(db, "test-secret", desk.outside.kinds, clock=clock, client=desk.outside.http)  # after a restart
    clock.pass_(minutes=5)
    assert fresh.refresh(connected) == ""


def test_only_busy_entries_block(client, db, desk, connected, services, graph):
    signed_in(client)
    service = next(iter(services.values()))

    def free():
        desk.outside.refresh(connected)
        return client.get(f"/api/c/{connected}/free", params={"service_id": service, "day": DAY}).json()

    before = free()
    ten, noon = f"{DAY}T09:00:00", f"{DAY}T11:00:00"  # 10 to 12 in Berlin
    graph.add("free", ten, noon, showAs="free")
    graph.add("home", ten, noon, showAs="workingElsewhere")
    graph.add("declined", ten, noon, responseStatus={"response": "declined"})
    graph.add("cancelled", ten, noon, isCancelled=True)
    assert free() == before and "10:00" in before
    graph.add("maybe", ten, f"{DAY}T10:00:00", showAs="tentative")
    assert "10:00" not in free() and before[-1] in free()
    graph.add("holiday", f"{DAY}T00:00:00", "2027-01-13T00:00:00", isAllDay=True, showAs="oof")
    assert free() == []
    start, end, whole_day = busy(db, connected)[-1]  # the day in Berlin, not in UTC
    assert whole_day and parse(start) == datetime.fromisoformat(f"{DAY}T00:00:00+01:00") and parse(end) == datetime.fromisoformat("2027-01-13T00:00:00+01:00")


def test_all_pages_are_read_but_only_from_microsoft(db, desk, connected, graph):
    graph.page = 2
    for i in range(5):
        graph.add(f"e{i}", f"{DAY}T1{i}:00:00", f"{DAY}T1{i}:30:00")
    assert desk.outside.refresh(connected) == "" and len(busy(db, connected)) == 5
    graph.next_host = "https://graph.microsoft.com.evil.example"
    assert desk.outside.refresh(connected) == "Outlook did not answer."


def test_a_booking_appears_moves_and_goes(db, desk, connected, services, graph, work):
    number = by_hand(desk, connected, services, "10:00")
    work()
    (event,) = graph.events.values()
    assert "Tim Koch" in event["subject"] and "0170 1234567" in event["body"]["content"] and event["start"]["dateTime"].startswith(f"{DAY}T09:00:00")
    desk.outside.refresh(connected)
    assert busy(db, connected) == []  # its own entry does not count twice
    event["start"] = {"dateTime": f"{DAY}T14:00:00.0000000", "timeZone": "UTC"}  # dragged in Outlook
    desk.outside.refresh(connected)
    work()
    assert len(graph.events) == 1 and event["start"]["dateTime"].startswith(f"{DAY}T09:00:00")
    desk.cancel_booking(connected, number, "Mara")
    work()
    assert graph.events == {}


def test_deleted_copied_and_repeated_entries_are_repaired(db, desk, connected, services, graph, work):
    by_hand(desk, connected, services, "10:00")
    work()
    ((name, event),) = graph.events.items()
    graph.events["a-copy"] = {**event, "id": "a-copy"}
    desk.outside.refresh(connected)
    work()
    assert list(graph.events) == [name]
    event["type"] = "seriesMaster"  # someone made it repeat
    event["start"] = {"dateTime": f"{DAY}T14:00:00.0000000", "timeZone": "UTC"}
    desk.outside.refresh(connected)
    work()
    (event,) = graph.events.values()
    assert event["type"] == "singleInstance" and event["start"]["dateTime"].startswith(f"{DAY}T09:00:00")
    graph.events.clear()
    desk.outside.refresh(connected)
    work()
    assert len(graph.events) == 1
    calls = len(graph.calls)
    desk.outside.refresh(connected)
    work()
    assert graph.calls[calls:] == ["GET calendar", "GET calendarView"]  # nothing left to repair


def test_a_repeated_write_makes_no_second_entry(db, desk, connected, services, graph, work):
    number = by_hand(desk, connected, services, "10:00")
    for _ in range(3):
        desk.outside.write(connected, number)
    assert len(graph.events) == 1


def test_trouble_is_told(desk, connected, graph, clock, services):
    number = by_hand(desk, connected, services, "10:00")
    graph.down = True
    assert desk.outside.refresh(connected) == "Outlook did not answer."
    with pytest.raises(CalendarProblem):  # the worker tries again later
        desk.outside.write(connected, number)
    graph.down = False
    for error, words in (("invalid_grant", "Microsoft no longer allows access"), ("invalid_client", "secret may have expired"), ("temporarily_unavailable", "did not answer")):
        graph.error = error
        desk.outside.access.clear()
        clock.pass_(minutes=1)
        assert words in desk.outside.refresh(connected)
    graph.error = ""
    clock.pass_(minutes=1)
    assert desk.outside.refresh(connected) == ""


def test_the_worker_compares_outlook_too(db, desk, connected, graph, clock):
    graph.add("dentist", f"{DAY}T09:00:00", f"{DAY}T10:00:00")
    clock.pass_(minutes=60)
    Worker(db, desk, Mailer(None, "")).tidy()
    assert len(busy(db, connected)) == 1


def test_the_dashboard_has_german_for_both():
    german = Path("ui/src/lib/de.ts").read_text().split("export const fromServer")[1]
    for kind in (Google, Outlook):
        for text in (f"{kind.name} did not answer.", f"{kind.name} is not set up on this server.", f"{kind.name} refused the request (HTTP *).",
                     f"{kind.maker} no longer allows access to the calendar. Please connect it again.", "* no longer accepts this server's registration. Its secret may have expired."):
            assert f'"{text}"' in german
