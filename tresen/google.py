"""What is particular to Google Calendar. The rest is in `outside.py`."""

import hashlib
from datetime import date, datetime
from zoneinfo import ZoneInfo

import httpx

from .db import iso
from .outside import Appointment, Call, Entry, trouble

SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
SIGN_IN = "https://accounts.google.com/o/oauth2/v2/auth"
TOKENS = "https://oauth2.googleapis.com"
EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
FIELDS = "summary,nextPageToken,items(id,start,end,transparency,eventType,extendedProperties/private,attendees(self,responseStatus))"


class Google:
    name, maker = "Google Calendar", "Google"
    scope, sign_in_extra = SCOPE, {"access_type": "offline", "prompt": "consent"}

    def __init__(self, client_id: str = "", client_secret: str = ""):
        self.client_id, self.client_secret = client_id, client_secret
        self.sign_in, self.tokens = SIGN_IN, f"{TOKENS}/token"

    def allowed(self, scopes: list[str]) -> bool:
        return SCOPE in scopes

    def read(self, call: Call, first: datetime, last: datetime, zone: ZoneInfo) -> tuple[str, list[Entry]]:
        entries, page = [], None
        while True:
            r = call("GET", EVENTS, params={"singleEvents": "true", "maxResults": 2500, "maxAttendees": 1, "fields": FIELDS, "timeMin": iso(first), "timeMax": iso(last),
                                            **({"pageToken": page} if page else {})})
            if r.status_code != 200:
                raise trouble(self.name, r)
            data = r.json()
            entries, page = entries + [self._entry(e, zone) for e in data.get("items", [])], data.get("nextPageToken")
            if not page:
                return data.get("summary", ""), entries

    def _entry(self, e: dict, zone: ZoneInfo) -> Entry:
        whole_day = "date" in e["start"]  # or several days
        if whole_day:
            start, end = (datetime.combine(date.fromisoformat(e[k]["date"]), datetime.min.time(), zone) for k in ("start", "end"))
        else:
            start, end = (datetime.fromisoformat(e[k]["dateTime"]) for k in ("start", "end"))
        declined = any(a.get("self") and a.get("responseStatus") == "declined" for a in e.get("attendees", []))
        mark = e.get("extendedProperties", {}).get("private", {}).get("tresen", "")
        return Entry(start, end, whole_day, e.get("transparency") != "transparent" and e.get("eventType") != "workingLocation" and not declined,
                     mark if e["id"] == self._id(mark) else "")  # a copy someone made is not ours

    def put(self, call: Call, a: Appointment) -> None:
        event = {"id": self._id(a.mark), "status": "confirmed", "summary": a.title, "description": a.text,
                 "start": {"dateTime": a.start, "timeZone": a.zone}, "end": {"dateTime": a.end, "timeZone": a.zone},
                 "extendedProperties": {"private": {"tresen": a.mark}}}
        r = call("PUT", f"{EVENTS}/{event['id']}", json=event)
        if r.status_code == 404:
            r = call("POST", EVENTS, json=event)
        if r.status_code != 200:
            raise trouble(self.name, r)

    def remove(self, call: Call, mark: str) -> None:
        r = call("DELETE", f"{EVENTS}/{self._id(mark)}")
        if r.status_code not in (200, 204, 404, 410):
            raise trouble(self.name, r)

    def revoke(self, http: httpx.Client, token: str) -> None:
        http.post(f"{TOKENS}/revoke", data={"token": token})

    @staticmethod
    def _id(mark: str) -> str:
        """The same id each time, so that a repeated write cannot make a second entry. Google allows 0-9 and a-v."""
        return hashlib.sha256(mark.encode()).hexdigest()[:32]
