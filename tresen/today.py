"""What an owner wants to know in the morning: who waits for an answer, who comes today, and what the agent could still learn.

No model writes any of this. It is read from the database, so it costs nothing and makes nothing up."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from . import db as d
from .agent import asks_for_a_person, says_it_did_not_help
from .calendar import DAYS
from .db import Company, iso, parse
from .texts import clock, text, when

LISTED = 10  # of each kind in the email. The dashboard has the rest
LEARN_DAYS = 7


def _short(words: str) -> str:
    words = " ".join(words.split())
    return words if len(words) <= 160 else words[:159].rstrip() + "…"


def _waiting(t: Company) -> list[dict]:
    """Handed over, a draft to approve, or a customer who wrote again to a colleague. Whoever waits longest comes first."""
    c, m = d.conversations.c, d.messages.c
    newest = sa.select(sa.func.max(m.id)).where(m.company_id == t.id).group_by(m.conversation_id)
    last = {x["conversation_id"]: x["author"] for x in t.rows(d.messages, m.id.in_(newest), m.author.in_(("visitor", "draft")))}
    drafts = [number for number, author in last.items() if author == "draft"]
    answered = [number for number, author in last.items() if author == "visitor"]
    found = t.rows(d.conversations, sa.or_(c.status == "waiting", sa.and_(c.status == "agent", c.id.in_(drafts)), sa.and_(c.status == "person", c.id.in_(answered))))
    asked = sa.select(sa.func.max(m.id)).where(m.company_id == t.id, m.author == "visitor", m.conversation_id.in_([x["id"] for x in found])).group_by(m.conversation_id)
    words = {x["conversation_id"]: x for x in t.rows(d.messages, m.id.in_(asked))}
    people = {p["id"]: p for p in t.rows(d.contacts, d.contacts.c.id.in_([x["contact_id"] for x in found]))}
    listed = [{"conversation": x["id"], "contact": people[x["contact_id"]], "asked": _short(words[x["id"]]["text"]), "since": words[x["id"]]["at"],
               "why": x["reason"], "draft": x["id"] in drafts and x["status"] == "agent"} for x in found if x["id"] in words]
    return sorted(listed, key=lambda x: x["since"])


def _appointments(t: Company, midnight: datetime) -> list[dict]:
    """Those of today, or of the next day that has any."""
    b = d.bookings.c
    coming = t.rows(d.bookings, b.status == "booked", b.start >= iso(midnight), order=[b.start], limit=200)
    zone = midnight.tzinfo
    first = parse(coming[0]["start"]).astimezone(zone).date() if coming else None
    those = [x for x in coming if parse(x["start"]).astimezone(zone).date() == first]
    people = {p["id"]: p for p in t.rows(d.contacts, d.contacts.c.id.in_([x["contact_id"] for x in those]))}
    return [{"id": x["id"], "conversation": x["conversation_id"], "service": x["service"], "start": x["start"], "end": x["end"], "contact": people[x["contact_id"]]} for x in those]


def _to_learn(t: Company, now: datetime) -> list[dict]:
    """Questions a colleague has answered, after a handover or to correct the agent, unless the agent was taught the answer."""
    numbers = {x["conversation_id"] for x in t.rows(d.messages, d.messages.c.author == "person", d.messages.c.at >= iso(now - timedelta(days=LEARN_DAYS)))}
    chats: dict[int, list[dict]] = {}
    for x in t.rows(d.messages, d.messages.c.conversation_id.in_(numbers), d.messages.c.author != "draft"):
        chats.setdefault(x["conversation_id"], []).append(x)
    found = []
    for number, chat in chats.items():
        by_team = next(i for i, x in enumerate(chat) if x["author"] == "person")
        handed_over = any(x["detail"].get("move") == "hand_over" for x in chat[:by_team])
        if any(x["detail"].get("fact") for x in chat):
            continue
        question = next((x["text"] for x in reversed(chat[:by_team]) if x["author"] == "visitor" and not asks_for_a_person(x["text"]) and not says_it_did_not_help(x["text"])), "")
        if question and (handed_over or "?" in question):
            found.append({"conversation": number, "asked": _short(question), "answer": _short(chat[by_team]["text"])})
    return found


def summary(t: Company, now: datetime) -> dict:
    zone = ZoneInfo(t.profile()["timezone"])
    midnight = datetime.combine(now.astimezone(zone).date(), datetime.min.time(), zone)
    waiting = _waiting(t)
    open_ones = {x["conversation"] for x in waiting}
    return {"waiting": waiting, "appointments": _appointments(t, midnight), "to_learn": [x for x in _to_learn(t, now) if x["conversation"] not in open_ones]}


def next_time(company: dict, now: datetime) -> datetime | None:
    """When the next email is due, or None if it is switched off."""
    if not company["summary_at"]:
        return None
    zone = ZoneInfo(company["timezone"])
    hour, minute = map(int, company["summary_at"].split(":"))
    due = now.astimezone(zone).replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0)
    return due if due > now else due + timedelta(days=1)  # the same time on the clock, also when the clocks change


def is_due(company: dict, now: datetime) -> bool:
    """Not on a day off, and not in the afternoon because the server was down in the morning."""
    due = next_time(company, now)
    if due is None or due - timedelta(days=1) < now - timedelta(hours=3):
        return False
    today = now.astimezone(due.tzinfo).date()
    return bool(company["hours"].get(DAYS[today.weekday()])) and today.isoformat() not in company["closed"]


def letter(company: dict, found: dict, now: datetime, base_url: str) -> tuple[str, str] | None:
    """Subject and text, or None when there is nothing to tell."""
    language, zone = company["language"], ZoneInfo(company["timezone"])
    today = [x for x in found["appointments"] if parse(x["start"]).astimezone(zone).date() == now.astimezone(zone).date()]
    waiting, to_learn = found["waiting"], found["to_learn"]
    if not (waiting or today or to_learn):
        return None

    def say(kind: str, **values) -> str:
        return text(f"summary_{kind}", language, **values)

    def who(contact: dict) -> str:
        return ", ".join(filter(None, (contact["name"], contact["phone"] or contact["email"]))) or say("visitor")

    def listed(title: str, items: list[str]) -> list[str]:
        more = [say("more", n=len(items) - LISTED)] if len(items) > LISTED else []
        return ["\n".join([f"{say(title)} ({len(items)})", *items[:LISTED], *more])] if items else []

    def chat(number: int) -> str:
        return f"{base_url}/#/inbox/{number}"

    parts = [say("hello"),
             *listed("waiting", [f"- {who(x['contact'])}, {when(parse(x['since']).astimezone(zone), language)}: \"{x['asked']}\"\n  {chat(x['conversation'])}" for x in waiting]),
             *listed("today", [f"- {clock(parse(x['start']).astimezone(zone))} {x['service']}, {who(x['contact'])}" for x in today]),
             *listed("learn", [f"- \"{x['asked']}\"\n  {chat(x['conversation'])}" for x in to_learn]),
             say("off")]
    return say("subject", company=" ".join(company["name"].split()), waiting=len(waiting), today=len(today)), "\n\n".join(parts)
