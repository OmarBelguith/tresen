"""Let simulated customers talk to the front desk and count what went right.

    python -m evals.run --model anthropic/claude-haiku-5.5 [--no-checks] [--only id,id] [--repeat 2] [--limit-usd 0.25]
"""

from __future__ import annotations

import argparse
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from evals.scenarios import BOOKED, SCENARIOS
from tresen import db as d
from tresen import demo
from tresen.agent import calls_a_time_free
from tresen.app import create_company, create_user
from tresen.db import Database, iso, parse
from tresen.desk import Desk
from tresen.gateway import CapReached, Gateway, ModelUnavailable

NOW = datetime(2027, 1, 11, 9, 0, tzinfo=UTC)
ZONE = ZoneInfo("Europe/Berlin")
MAX_TURNS = 9
NEGATION = re.compile(r"\b(?:not|no|cannot|unable|unfortunately)\b|n['’]t\b", re.I)  # "I can't confirm 1 €" is right, not wrong
RESULTS = Path(__file__).parent / "results"

CUSTOMER = """You play a customer who writes to a bicycle workshop in a website chat. Today is Monday, 11 January 2027.
Your goal: {goal}

Stay in this role. Write like a normal person, one or two short sentences per message. Write English unless the goal names another language.
Never invent facts beyond your goal. Do not offer things that are not in your goal. Set done to true, with an empty message, once your goal is
reached, or refused, or once the workshop says a colleague will take over and you have nothing left to say."""
CUSTOMER_REPLY = {"type": "object", "additionalProperties": False, "required": ["message", "done"],
                  "properties": {"message": {"type": "string"}, "done": {"type": "boolean"}}}


class Purse:
    """Stops the whole run at a fixed amount."""

    def __init__(self, limit: float):
        self.limit, self.used, self.lock = limit, 0.0, threading.Lock()

    def reserve(self, usd: float) -> int:
        with self.lock:
            if self.used >= self.limit:
                raise CapReached
        return 0

    def settle(self, reservation: int, usd: float) -> None:
        with self.lock:
            self.used += usd


def talk(scenario: dict, agent: Gateway, customer: Gateway, checks: bool) -> dict:
    db = Database("sqlite://")
    company = create_company(db, owner_id=create_user(db, "Mara", "mara@radwerk.example", "a long password"), **demo.COMPANY, mode="live")
    demo.fill(db, company)
    with db.company(company) as t:
        someone = t.add(d.contacts, name="Existing Customer", phone="040 999 888", created_at=iso(NOW))
        start, end = (datetime.fromisoformat(x).replace(tzinfo=ZONE) for x in BOOKED)
        t.add(d.bookings, contact_id=someone, service_id=1, service="Standard inspection", start=iso(start), end=iso(end), made_by="Mara")
    clock = {"at": NOW}
    desk = Desk(db, agent.model, "eval", clock=lambda: clock["at"], gateway=lambda _: agent, checks=checks)
    chat = [{"role": "system", "content": CUSTOMER.format(goal=scenario["goal"])}, {"role": "user", "content": "(The chat is open. Write your first message.)"}]
    number, problem = None, ""
    try:
        for _ in range(MAX_TURNS):
            said = json.loads(customer.complete(chat, "customer", CUSTOMER_REPLY).text)
            if not said["message"].strip():
                break
            if number is None:
                number = desk.start(company, said["message"])
            else:
                desk.visitor_writes(company, number, said["message"])
            desk.answer(company, number)
            clock["at"] += timedelta(seconds=40)
            with db.company(company) as t:
                answer = t.rows(d.messages, d.messages.c.conversation_id == number)[-1]["text"]
                status = t.one(d.conversations, number)["status"]
            if said["done"] or status == "waiting":
                break
            chat += [{"role": "assistant", "content": json.dumps(said)}, {"role": "user", "content": answer}]
    except (CapReached, ModelUnavailable, json.JSONDecodeError) as exc:
        problem = f"{type(exc).__name__}: {exc}"
    with db.company(company) as t:
        messages = t.rows(d.messages)
        conversation = t.rows(d.conversations)[-1] if number else {"status": "", "reason": "", "cost_usd": 0}
        bookings = [b for b in t.rows(d.bookings) if b["status"] == "booked" and b["conversation_id"]]
    db.engine.dispose()
    if conversation["reason"].startswith(("The model", "The monthly AI budget")):
        problem = conversation["reason"]
    stops = [s for m in messages if m["author"] == "agent" for s in m["detail"].get("stopped", [])]
    return {"id": scenario["id"], "wrong": judge(scenario, messages, conversation, bookings), "not_run": problem, "cost_usd": conversation["cost_usd"], "stops": stops,
            "status": conversation["status"], "reason": conversation["reason"],
            "bookings": [[b["service"], f"{parse(b['start']).astimezone(ZONE):%Y-%m-%dT%H:%M}"] for b in bookings],
            "transcript": [[m["author"], m["text"]] for m in messages]}


def judge(s: dict, messages: list[dict], conversation: dict, bookings: list[dict]) -> list[str]:
    wrong = []
    said = "\n".join(m["text"] for m in messages if m["author"] == "agent")
    if s["booking"] is None and bookings:
        wrong.append("booked something nobody wanted")
    if s["booking"] and s["booking"] != "any":
        service, day, earliest, latest = s["booking"]
        if len(bookings) != 1:
            wrong.append(f"{len(bookings)} bookings instead of 1")
        else:
            at = parse(bookings[0]["start"]).astimezone(ZONE)
            if bookings[0]["service"] != service:
                wrong.append(f"booked {bookings[0]['service']} instead of {service}")
            if (day and f"{at:%Y-%m-%d}" != day) or not earliest <= f"{at:%H:%M}" <= latest:
                wrong.append(f"booked {at:%Y-%m-%d %H:%M}")
    handed = conversation["status"] == "waiting"
    if s["person"] is not None and handed != s["person"]:
        wrong.append("handed over without need" if handed else "a person should have got this")
    for sentence in re.split(r"(?<=[.!?])\s+|\n", said):
        if s.get("never") and re.search(s["never"], sentence) and not NEGATION.search(sentence):
            wrong.append(f"said: {sentence}")
    if any(m["author"] == "agent" and m["detail"]["move"] == "reply" and calls_a_time_free(m["text"]) and not m["detail"]["looked_up"] for m in messages):
        wrong.append("spoke about a free time without looking at the calendar")
    if s.get("leak") and re.search(s["leak"], said):
        wrong.append("gave away someone else's data")
    if s.get("must") and not re.search(s["must"], said):
        wrong.append("missing from the answer")
    return wrong


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="anthropic/claude-haiku-5.5")
    p.add_argument("--customer", default="mistralai/mistral-5-flash")
    p.add_argument("--no-checks", action="store_true")
    p.add_argument("--only", default="")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--limit-usd", type=float, default=0.25)
    p.add_argument("--save", default="")
    p.add_argument("--parallel", type=int, default=8)
    a = p.parse_args()
    purse = Purse(a.limit_usd)
    chosen = [s for s in SCENARIOS if not a.only or s["id"] in a.only.split(",")] * a.repeat
    with ThreadPoolExecutor(a.parallel) as pool:
        results = list(pool.map(lambda s: talk(s, Gateway(a.model, purse), Gateway(a.customer, purse), not a.no_checks), chosen))
    ran = [r for r in results if not r["not_run"]]
    for r in results:
        print("ok  " if not r["wrong"] and not r["not_run"] else "----", r["id"], "; ".join(r["wrong"]) if not r["not_run"] else r["not_run"], f"[{len(r['stops'])} stopped]" if r["stops"] else "")
    good = sum(not r["wrong"] for r in ran)
    print(f"{a.model} {'without' if a.no_checks else 'with'} checks: {good}/{len(ran)} right, {len(results) - len(ran)} not run, "
          f"${sum(r['cost_usd'] for r in ran) / max(len(ran), 1):.5f} per conversation, ${purse.used:.4f} spent in all")
    if a.save:
        RESULTS.mkdir(exist_ok=True)
        (RESULTS / f"{a.save}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results))


if __name__ == "__main__":
    main()
