"""What is particular to Outlook calendars (Microsoft 365 and outlook.com), through Microsoft Graph. The rest is in `outside.py`."""

from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from .db import iso, parse
from .outside import Appointment, CalendarProblem, Call, Entry, trouble

SIGN_IN = "https://login.microsoftonline.com/common/oauth2/v2.0"  # "common": work, school and personal accounts
ME = "https://graph.microsoft.com/v1.0/me"
MARK = "String {5b0f7c6e-3a1d-4d0b-9c52-7e8f1a2b3c4d} Name tresen"  # our own property on an entry, not visible in Outlook
FREE = ("free", "workingElsewhere")


class Outlook:
    name, maker = "Outlook", "Microsoft"
    scope, sign_in_extra = "offline_access https://graph.microsoft.com/Calendars.ReadWrite", {"response_mode": "query", "prompt": "select_account"}

    def __init__(self, client_id: str = "", client_secret: str = ""):
        self.client_id, self.client_secret = client_id, client_secret
        self.sign_in, self.tokens = f"{SIGN_IN}/authorize", f"{SIGN_IN}/token"

    def allowed(self, scopes: list[str]) -> bool:
        return any(s.rpartition("/")[2].lower() == "calendars.readwrite" for s in scopes)  # with or without the address in front

    def read(self, call: Call, first: datetime, last: datetime, zone: ZoneInfo) -> tuple[str, list[Entry]]:
        about = self._get(call, f"{ME}/calendar", {"$select": "name,owner"})
        data = self._get(call, f"{ME}/calendarView", {
            "startDateTime": iso(first), "endDateTime": iso(last), "$top": 500, "$select": "start,end,showAs,isAllDay,isCancelled,responseStatus",
            "$expand": f"singleValueExtendedProperties($filter=id eq '{MARK}')"})
        entries = data["value"]
        while following := data.get("@odata.nextLink"):
            if not following.startswith(f"{ME.partition('/v1.0')[0]}/"):
                raise CalendarProblem(f"{self.name} did not answer.")  # the access token goes nowhere else
            data = self._get(call, following)
            entries = entries + data["value"]
        return (about.get("owner") or {}).get("address") or about.get("name", ""), [self._entry(e, zone) for e in entries]

    def _get(self, call: Call, address: str, params: dict | None = None) -> dict:
        r = call("GET", address, **({"params": params} if params else {}))
        if r.status_code != 200:
            raise trouble(self.name, r)
        return r.json()

    @staticmethod
    def _entry(e: dict, zone: ZoneInfo) -> Entry:
        # Without another wish, Graph gives times in UTC. A whole day is midnight to midnight, and means the days themselves.
        start, end = (datetime.fromisoformat(e[k]["dateTime"][:19]).replace(tzinfo=zone if e["isAllDay"] else ZoneInfo("UTC")) for k in ("start", "end"))
        declined = (e.get("responseStatus") or {}).get("response") == "declined"
        return Entry(start, end, e["isAllDay"], e.get("showAs") not in FREE and not e.get("isCancelled") and not declined,
                     next((p["value"] for p in e.get("singleValueExtendedProperties", [])), ""))

    def _own(self, call: Call, mark: str) -> list[dict]:
        return self._get(call, f"{ME}/events", {"$select": "id,type", "$filter": f"singleValueExtendedProperties/Any(p: p/id eq '{MARK}' and p/value eq '{mark}')"})["value"]

    def put(self, call: Call, a: Appointment) -> None:
        """Graph chooses the ids, so our entry is found by its mark. One too many, such as a copy or a series made from it, goes."""
        times = {k: {"dateTime": parse(v).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"} for k, v in (("start", a.start), ("end", a.end))}
        event = {"subject": a.title, "body": {"contentType": "text", "content": a.text}, **times, "isAllDay": False, "showAs": "busy",
                 "singleValueExtendedProperties": [{"id": MARK, "value": a.mark}]}
        found = self._own(call, a.mark)
        ours = next((e for e in found if e["type"] == "singleInstance"), None)
        for e in found:
            if e is not ours:
                self._delete(call, e)
        r = call("PATCH", self._address(ours), json=event) if ours else call("POST", f"{ME}/events", json=event)
        if r.status_code not in (200, 201):
            raise trouble(self.name, r)

    def remove(self, call: Call, mark: str) -> None:
        for e in self._own(call, mark):
            self._delete(call, e)

    def _delete(self, call: Call, e: dict) -> None:
        r = call("DELETE", self._address(e))
        if r.status_code not in (204, 404):
            raise trouble(self.name, r)

    @staticmethod
    def _address(e: dict) -> str:
        return f"{ME}/events/{quote(e['id'], safe='')}"

    def revoke(self, http: httpx.Client, token: str) -> None:
        """Microsoft has no request for this. The person can remove the app in their account."""
