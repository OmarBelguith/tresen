"""Calendars outside of Tresen: busy times there block bookings here, and bookings here appear there.

Only times are read, never titles or guests. Tresen stays the place where appointments are changed: a booking that was
moved or deleted there is put back, because the customer has been told the old time.

Everything here is the same for each kind. What differs is in `google.py` and `outlook.py`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import NamedTuple, Protocol
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx
from cryptography.fernet import Fernet, InvalidToken

from . import db as d
from .calendar import HORIZON_DAYS
from .db import Company, Database, iso, parse

log = logging.getLogger(__name__)
STATE_SECONDS = 600
RETRY_SECONDS = 15  # after a failure, so that a dead service is not asked again by every request


class CalendarProblem(RuntimeError):
    """The message is safe to show to staff."""


class Entry(NamedTuple):
    start: datetime
    end: datetime
    whole_day: bool
    busy: bool
    mark: str  # which of Tresen's bookings it is, or nothing


class Appointment(NamedTuple):
    mark: str
    title: str
    text: str
    start: str
    end: str
    zone: str


Call = Callable[..., httpx.Response]  # method, address, and what httpx takes. Knows the access token.


class Kind(Protocol):
    """One kind of calendar. `read`, `put` and `remove` raise `trouble(...)` for answers they cannot use."""

    name: str
    maker: str
    client_id: str
    client_secret: str
    sign_in: str
    sign_in_extra: dict[str, str]
    scope: str
    tokens: str

    def allowed(self, scopes: list[str]) -> bool: ...
    def read(self, call: Call, first: datetime, last: datetime, zone: ZoneInfo) -> tuple[str, list[Entry]]: ...
    def put(self, call: Call, a: Appointment) -> None: ...
    def remove(self, call: Call, mark: str) -> None: ...
    def revoke(self, http: httpx.Client, token: str) -> None: ...


def trouble(name: str, r: httpx.Response) -> CalendarProblem:
    log.warning("%s refused (HTTP %s): %s", name, r.status_code, r.text[:300])
    return CalendarProblem(f"{name} did not answer." if r.status_code in (403, 429) or r.status_code >= 500 else f"{name} refused the request (HTTP {r.status_code}).")


class Outside:
    """Connections of all companies. A kind without a client id cannot be connected."""

    def __init__(self, db: Database, secret: str, kinds: dict[str, Kind] | None = None, base_url: str = "http://localhost:8000",
                 clock: Callable[[], datetime] = d.now, client: httpx.Client | None = None):
        self.db, self.secret, self.clock, self.kinds = db, secret.encode(), clock, kinds or {}
        self.base_url = base_url.rstrip("/")
        self.http = client or httpx.Client(timeout=8)
        self.box = Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"calendar tokens:" + self.secret).digest()))
        self.access: dict[int, tuple[str, float]] = {}  # by connection: short-lived tokens, never stored
        self.one_at_a_time = threading.Lock()

    @property
    def ready(self) -> list[str]:
        return [key for key, kind in self.kinds.items() if kind.client_id and kind.client_secret]

    def back(self, key: str) -> str:
        return f"{self.base_url}/api/{key}/back"

    # ---------- connecting ----------

    def address(self, key: str, company_id: int, user_id: int) -> str:
        """Where the owner allows access. The state ties the answer to this person, this company, this kind and the next ten minutes."""
        state, kind = f"{company_id}.{user_id}.{int(time.time()) + STATE_SECONDS}", self.kinds[key]
        return kind.sign_in + "?" + urlencode({"client_id": kind.client_id, "redirect_uri": self.back(key), "response_type": "code", "scope": kind.scope,
                                               **kind.sign_in_extra, "state": f"{state}.{self._sign('state', key, state)}"})

    def company_of(self, key: str, state: str, user_id: int) -> int | None:
        text, _, mac = state.rpartition(".")
        if not hmac.compare_digest(self._sign("state", key, text).encode(), mac.encode()):
            return None
        company_id, person, until = (int(x) for x in text.split("."))
        return company_id if person == user_id and until > time.time() else None

    def connect(self, key: str, company_id: int, code: str, person: str) -> str:
        """Returns "connected", or why not."""
        kind = self.kinds[key]
        try:
            got = self._tokens(kind, {"grant_type": "authorization_code", "code": code, "redirect_uri": self.back(key)})
        except CalendarProblem:
            return "failed"
        if not kind.allowed(got.get("scope", "").split()) or not got.get("refresh_token"):
            return "not_allowed"  # the box for the calendar was left empty
        with self.db.company(company_id) as t:
            t.lock()
            t.remove(d.calendars)  # not revoked: for the same account, Google would end the new access too
            t.add(d.calendars, kind=key, token=self._shut(got["refresh_token"]))
            t.note(person, f"connect_{key}")
        return "failed" if self.refresh(company_id) else "connected"

    def disconnect(self, company_id: int, person: str) -> None:
        """Appointments that are already there stay there."""
        with self.db.company(company_id) as t:
            t.lock()
            old = t.rows(d.calendars)
            t.remove(d.calendars)
            for row in old:
                t.note(person, f"disconnect_{row['kind']}")
        for row in old:
            self.access.pop(row["id"], None)
            try:
                self.kinds[row["kind"]].revoke(self.http, self.box.decrypt(row["token"].encode()).decode())
            except (httpx.HTTPError, InvalidToken, KeyError):
                log.warning("could not tell %s that company %s has disconnected", row["kind"], company_id)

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
            name, entries = self.kinds[row["kind"]].read(self._caller(row), first, last, zone)
            busy, own = self._sort(company_id, entries)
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

    def _sort(self, company_id: int, entries: list[Entry]) -> tuple[list, dict[int, list[tuple[str, str]]]]:
        """Busy times of others as [start, end, whole day], and Tresen's own entries by booking."""
        busy, own, ours = [], {}, self._mark(company_id, "")
        for e in entries:
            if e.mark.startswith(ours):
                own.setdefault(int(e.mark.removeprefix(ours)), []).append((iso(e.start), iso(e.end)))
            elif e.busy:
                busy.append([iso(e.start), iso(e.end), e.whole_day])
        return busy, own

    def _differences(self, t: Company, own: dict, first: datetime, last: datetime) -> set[int]:
        rows = t.rows(d.bookings, d.bookings.c.status == "booked", d.bookings.c.start > iso(first), d.bookings.c.start < iso(last))
        wanted = {b["id"]: [(b["start"], b["end"])] for b in rows}
        coming = {k for k, times in own.items() if any(start > iso(first) for start, _ in times)}
        return {k for k in wanted.keys() | coming if wanted.get(k) != own.get(k)}

    # ---------- writing ----------

    def write(self, company_id: int, booking_id: int) -> None:
        """Makes the calendar show the booking as it is now, or not at all. May run twice without harm."""
        for _ in range(3):  # once more if it changed while we were writing
            row, wanted = self._wanted(company_id, booking_id)
            if row is None:
                return
            kind, call = self.kinds[row["kind"]], self._caller(row)
            if wanted:
                kind.put(call, wanted)
            else:
                kind.remove(call, self._mark(company_id, booking_id))
            if self._wanted(company_id, booking_id)[1] == wanted:
                return

    def _wanted(self, company_id: int, booking_id: int) -> tuple[dict | None, Appointment | None]:
        with self.db.company(company_id) as t:
            row = self._row(t)
            found = t.rows(d.bookings, d.bookings.c.id == booking_id, d.bookings.c.status == "booked")
            if row is None or not found:
                return row, None
            b, contact, zone = found[0], t.one(d.contacts, found[0]["contact_id"]), t.profile()["timezone"]
        lines = [contact["phone"], contact["email"], f"{self.base_url}/#/inbox/{b['conversation_id']}" if b["conversation_id"] else "",
                 "Please move or cancel this appointment in Tresen. Changes made here are undone."]
        return row, Appointment(self._mark(company_id, booking_id), f"{b['service']}: {contact['name'] or contact['email'] or contact['phone']}",
                                "\n".join(filter(None, lines)), b["start"], b["end"], zone)

    # ---------- talking ----------

    @staticmethod
    def _row(t: Company) -> dict | None:
        return next(iter(t.rows(d.calendars)), None)

    def _sign(self, *parts: object) -> str:
        return hmac.new(self.secret, ":".join(["calendar", *map(str, parts)]).encode(), hashlib.sha256).hexdigest()

    def _mark(self, company_id: int, booking_id: int | str) -> str:
        return f"{self._sign('mark', company_id)[:16]}:{booking_id}"

    def _shut(self, token: str) -> str:
        return self.box.encrypt(token.encode()).decode()

    def _tokens(self, kind: Kind, form: dict) -> dict:
        try:
            r = self.http.post(kind.tokens, data={"client_id": kind.client_id, "client_secret": kind.client_secret, **form})
        except httpx.HTTPError as exc:
            raise CalendarProblem(f"{kind.name} did not answer.") from exc
        if r.status_code == 200:
            return r.json()
        error = r.json().get("error") if "json" in r.headers.get("content-type", "") else ""
        log.warning("%s refused a token (HTTP %s): %s", kind.maker, r.status_code, error)
        if error in ("invalid_grant", "interaction_required", "consent_required"):
            raise CalendarProblem(f"{kind.maker} no longer allows access to the calendar. Please connect it again.")
        if error in ("invalid_client", "unauthorized_client"):  # at Microsoft, the secret of a server ends after two years at most
            raise CalendarProblem(f"{kind.maker} no longer accepts this server's registration. Its secret may have expired.")
        raise CalendarProblem(f"{kind.name} did not answer.")

    def _token(self, row: dict, fresh: bool) -> str:
        with self.one_at_a_time:
            token, until = self.access.get(row["id"], ("", 0.0))
            if token and not fresh and until > time.time():
                return token
        kind = self.kinds[row["kind"]]
        if row["kind"] not in self.ready:
            raise CalendarProblem(f"{kind.name} is not set up on this server.")
        try:
            secret = self.box.decrypt(row["token"].encode()).decode()
        except InvalidToken as exc:  # TRESEN_SECRET has changed
            raise CalendarProblem(f"{kind.maker} no longer allows access to the calendar. Please connect it again.") from exc
        got = self._tokens(kind, {"grant_type": "refresh_token", "refresh_token": secret})
        if got.get("refresh_token", secret) != secret:  # Microsoft gives a new one each time, and the old one ends some day
            with self.db.company(row["company_id"]) as t:
                t.lock()
                if (now := self._row(t)) and now["id"] == row["id"]:
                    t.change(d.calendars, row["id"], token=self._shut(got["refresh_token"]))
        self.access[row["id"]] = got["access_token"], time.time() + got.get("expires_in", 3600) - 60
        return got["access_token"]

    def _caller(self, row: dict) -> Call:
        def call(method: str, address: str, **more) -> httpx.Response:
            for fresh in (False, True):
                token = self._token(row, fresh)
                try:
                    r = self.http.request(method, address, headers={"Authorization": f"Bearer {token}"}, **more)
                except httpx.HTTPError as exc:
                    raise CalendarProblem(f"{self.kinds[row['kind']].name} did not answer.") from exc
                if r.status_code != 401:
                    break
            return r
        return call
