"""Google Calendar: its busy times block bookings here, and bookings here appear there.

Only times are read from Google, never titles or guests. Tresen stays the place where appointments are changed: a booking
that was moved or deleted in Google is put back, because the customer has been told the old time.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import threading
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import httpx
from cryptography.fernet import Fernet, InvalidToken

from . import db as d
from .calendar import HORIZON_DAYS
from .db import Company, Database, iso, parse

log = logging.getLogger(__name__)
SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
SIGN_IN = "https://accounts.google.com/o/oauth2/v2/auth"
TOKENS = "https://oauth2.googleapis.com"
EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
STATE_SECONDS = 600
RETRY_SECONDS = 15  # after a failure, so that a dead service is not asked again by every request
FIELDS = "summary,nextPageToken,items(id,start,end,transparency,eventType,extendedProperties/private,attendees(self,responseStatus))"


class CalendarProblem(RuntimeError):
    """The message is safe to show to staff."""


class Google:
    """Connections of all companies. Without a client id nobody can connect, and nothing here runs."""

    def __init__(self, db: Database, secret: str, client_id: str = "", client_secret: str = "", base_url: str = "http://localhost:8000",
                 clock: Callable[[], datetime] = d.now, client: httpx.Client | None = None):
        self.db, self.secret, self.clock = db, secret.encode(), clock
        self.client_id, self.client_secret = client_id, client_secret
        self.base_url = base_url.rstrip("/")
        self.back = f"{self.base_url}/api/google/back"
        self.http = client or httpx.Client(timeout=8)
        self.box = Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"google tokens:" + self.secret).digest()))
        self.access: dict[int, tuple[str, float]] = {}  # by connection: short-lived tokens, never stored
        self.one_at_a_time = threading.Lock()

    @property
    def ready(self) -> bool:
        return bool(self.client_id and self.client_secret)

    # ---------- connecting ----------

    def address(self, company_id: int, user_id: int) -> str:
        """Where the owner allows access. The state ties the answer to this person, this company and the next ten minutes."""
        state = f"{company_id}.{user_id}.{int(time.time()) + STATE_SECONDS}"
        return SIGN_IN + "?" + urlencode({"client_id": self.client_id, "redirect_uri": self.back, "response_type": "code", "scope": SCOPE,
                                          "access_type": "offline", "prompt": "consent", "state": f"{state}.{self._sign('state', state)}"})

    def company_of(self, state: str, user_id: int) -> int | None:
        text, _, mac = state.rpartition(".")
        if not hmac.compare_digest(self._sign("state", text).encode(), mac.encode()):
            return None
        company_id, person, until = (int(x) for x in text.split("."))
        return company_id if person == user_id and until > time.time() else None

    def connect(self, company_id: int, code: str, person: str) -> str:
        """Returns "connected", or why not."""
        try:
            got = self._tokens({"grant_type": "authorization_code", "code": code, "redirect_uri": self.back})
        except CalendarProblem:
            return "failed"
        if SCOPE not in got.get("scope", "").split() or not got.get("refresh_token"):
            return "not_allowed"  # the box for the calendar was left empty
        with self.db.company(company_id) as t:
            t.lock()
            t.remove(d.calendars)  # not revoked: for the same account, Google would end the new access too
            t.add(d.calendars, token=self.box.encrypt(got["refresh_token"].encode()).decode())
            t.note(person, "connect_google")
        return "failed" if self.refresh(company_id) else "connected"

    def disconnect(self, company_id: int, person: str) -> None:
        """Appointments that are already in Google stay there."""
        with self.db.company(company_id) as t:
            t.lock()
            old = t.rows(d.calendars)
            t.remove(d.calendars)
            if old:
                t.note(person, "disconnect_google")
        for row in old:
            self.access.pop(row["id"], None)
            try:
                self.http.post(f"{TOKENS}/revoke", data={"token": self.box.decrypt(row["token"].encode()).decode()})
            except (httpx.HTTPError, InvalidToken):
                log.warning("could not tell Google that company %s has disconnected", company_id)

    # ---------- reading ----------

    def refresh(self, company_id: int, max_age: float = 0) -> str:
        """Reads the busy times again if they are older than `max_age` seconds. Returns what is wrong, or nothing.

        It also compares Tresen's own entries with the bookings, and repairs those that differ."""
        started = self.clock()
        with self.db.company(company_id) as t:
            row, zone = self._row(t), ZoneInfo(t.profile()["timezone"])
            if row is None or (row["read_at"] and not row["problem"] and parse(row["read_at"]) > started - timedelta(seconds=max_age)):
                return ""
            if max_age and row["problem"] and parse(row["tried_at"]) > started - timedelta(seconds=RETRY_SECONDS):
                return row["problem"]
        first, last = started - timedelta(days=1), started + timedelta(days=HORIZON_DAYS + 2)
        found = {"problem": ""}
        try:
            name, events = self._events(row, first, last)
            busy, own = self._sort(company_id, events, zone)
            found |= {"name": name, "busy": busy, "read_at": iso(started)}
        except CalendarProblem as exc:
            found, own = {"problem": str(exc)}, None
        with self.db.company(company_id) as t:
            t.lock()
            now = self._row(t)
            if now is None or now["id"] != row["id"] or now["tried_at"] > iso(started):
                return found["problem"]  # disconnected meanwhile, or someone has read it after us
            t.change(d.calendars, row["id"], tried_at=iso(started), **found)
            if own is not None:
                for booking_id in self._differences(t, own, started, last):
                    t.schedule("calendar", booking_id, d.now())
        return found["problem"]

    def _events(self, row: dict, first: datetime, last: datetime) -> tuple[str, list[dict]]:
        name, events, page = "", [], None
        while True:
            r = self._call(row, "GET", "", params={"singleEvents": "true", "maxResults": 2500, "maxAttendees": 1, "fields": FIELDS, "timeMin": iso(first), "timeMax": iso(last),
                                                   **({"pageToken": page} if page else {})})
            if r.status_code != 200:
                raise self._trouble(r)
            data = r.json()
            name, events, page = data.get("summary", ""), events + data.get("items", []), data.get("nextPageToken")
            if not page:
                return name, events

    def _sort(self, company_id: int, events: list[dict], zone: ZoneInfo) -> tuple[list, dict[int, tuple[str, str]]]:
        """Busy times of others as [start, end, whole day], and Tresen's own entries by booking."""
        busy, own, mark = [], {}, self._mark(company_id)
        for e in events:
            if "date" in e["start"]:  # a whole day, or several
                start, end = (datetime.combine(date.fromisoformat(e[k]["date"]), datetime.min.time(), zone) for k in ("start", "end"))
            else:
                start, end = (datetime.fromisoformat(e[k]["dateTime"]) for k in ("start", "end"))
            who, _, number = e.get("extendedProperties", {}).get("private", {}).get("tresen", "").partition(":")
            if who == mark and e["id"] == self._event_id(company_id, int(number)):  # a copy someone made is not ours
                own[int(number)] = (iso(start), iso(end))
                continue
            declined = any(a.get("self") and a.get("responseStatus") == "declined" for a in e.get("attendees", []))
            if e.get("transparency") != "transparent" and e.get("eventType") != "workingLocation" and not declined:
                busy.append([iso(start), iso(end), "date" in e["start"]])
        return busy, own

    def _differences(self, t: Company, own: dict, first: datetime, last: datetime) -> set[int]:
        rows = t.rows(d.bookings, d.bookings.c.status == "booked", d.bookings.c.start > iso(first), d.bookings.c.start < iso(last))
        wanted = {b["id"]: (b["start"], b["end"]) for b in rows}
        coming = {k: v for k, v in own.items() if v[0] > iso(first)}
        return {k for k in wanted.keys() | coming.keys() if wanted.get(k) != own.get(k)}

    # ---------- writing ----------

    def write(self, company_id: int, booking_id: int) -> None:
        """Makes Google show the booking as it is now, or not at all. May run twice without harm."""
        for _ in range(3):  # once more if it changed while we were writing
            row, event = self._wanted(company_id, booking_id)
            if row is None:
                return
            path = "/" + self._event_id(company_id, booking_id)
            if event:
                r = self._call(row, "PUT", path, json=event)
                if r.status_code == 404:
                    r = self._call(row, "POST", "", json=event)
            else:
                r = self._call(row, "DELETE", path)
            if r.status_code not in (200, 204) and (event or r.status_code not in (404, 410)):
                raise self._trouble(r)
            if self._wanted(company_id, booking_id)[1] == event:
                return

    def _wanted(self, company_id: int, booking_id: int) -> tuple[dict | None, dict | None]:
        with self.db.company(company_id) as t:
            row = self._row(t)
            found = t.rows(d.bookings, d.bookings.c.id == booking_id, d.bookings.c.status == "booked")
            if row is None or not found:
                return row, None
            b, contact, zone = found[0], t.one(d.contacts, found[0]["contact_id"]), t.profile()["timezone"]
        lines = [contact["phone"], contact["email"], f"{self.base_url}/#/inbox/{b['conversation_id']}" if b["conversation_id"] else "",
                 "Please move or cancel this appointment in Tresen. Changes made here are undone."]
        return row, {"id": self._event_id(company_id, booking_id), "status": "confirmed", "summary": f"{b['service']}: {contact['name'] or contact['email'] or contact['phone']}",
                     "description": "\n".join(filter(None, lines)), "start": {"dateTime": b["start"], "timeZone": zone}, "end": {"dateTime": b["end"], "timeZone": zone},
                     "extendedProperties": {"private": {"tresen": f"{self._mark(company_id)}:{booking_id}"}}}

    # ---------- talking to Google ----------

    @staticmethod
    def _row(t: Company) -> dict | None:
        return next(iter(t.rows(d.calendars)), None)

    def _sign(self, *parts: object) -> str:
        return hmac.new(self.secret, ":".join(["google", *map(str, parts)]).encode(), hashlib.sha256).hexdigest()

    def _mark(self, company_id: int) -> str:
        return self._sign("mark", company_id)[:16]

    def _event_id(self, company_id: int, booking_id: int) -> str:
        """The same id each time, so that a repeated write cannot make a second entry. Google allows 0-9 and a-v."""
        return self._sign("event", company_id, booking_id)[:32]

    def _tokens(self, form: dict) -> dict:
        try:
            r = self.http.post(f"{TOKENS}/token", data={"client_id": self.client_id, "client_secret": self.client_secret, **form})
        except httpx.HTTPError as exc:
            raise CalendarProblem("Google Calendar did not answer.") from exc
        if r.status_code == 200:
            return r.json()
        error = r.json().get("error") if "json" in r.headers.get("content-type", "") else ""
        log.warning("Google refused a token (HTTP %s): %s", r.status_code, error)
        raise CalendarProblem("Google no longer allows access to the calendar. Please connect it again." if error == "invalid_grant" else "Google Calendar did not answer.")

    def _token(self, row: dict, fresh: bool) -> str:
        with self.one_at_a_time:
            token, until = self.access.get(row["id"], ("", 0.0))
            if token and not fresh and until > time.time():
                return token
        if not self.ready:
            raise CalendarProblem("Google Calendar is not set up on this server.")
        try:
            secret = self.box.decrypt(row["token"].encode()).decode()
        except InvalidToken as exc:  # TRESEN_SECRET has changed
            raise CalendarProblem("Google no longer allows access to the calendar. Please connect it again.") from exc
        got = self._tokens({"grant_type": "refresh_token", "refresh_token": secret})
        self.access[row["id"]] = got["access_token"], time.time() + got.get("expires_in", 3600) - 60
        return got["access_token"]

    def _call(self, row: dict, method: str, path: str, **more) -> httpx.Response:
        for fresh in (False, True):
            token = self._token(row, fresh)
            try:
                r = self.http.request(method, EVENTS + quote(path), headers={"Authorization": f"Bearer {token}"}, **more)
            except httpx.HTTPError as exc:
                raise CalendarProblem("Google Calendar did not answer.") from exc
            if r.status_code != 401:
                break
        return r

    @staticmethod
    def _trouble(r: httpx.Response) -> CalendarProblem:
        log.warning("Google Calendar refused (HTTP %s): %s", r.status_code, r.text[:300])
        return CalendarProblem("Google Calendar did not answer." if r.status_code in (403, 429) or r.status_code >= 500 else f"Google Calendar refused the request (HTTP {r.status_code}).")
