"""What happens to a conversation: messages come in, the agent or a person answers, bookings are made."""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from . import db as d
from . import today
from .agent import EMAIL, PHONE, Decision, Situation, as_json, decide, from_json
from .calendar import free_slots
from .db import Company, CompanyBudget, Database, iso, parse
from .gateway import CapReached, Gateway, ModelUnavailable, Prepared
from .outside import Outside
from .texts import is_busy_note, text, when

MAX_MESSAGE = 2000
MAX_FACTS = 100
MAX_VISITOR_MESSAGES = 60  # per conversation and day
STAGES = ("new", "talking", "booked", "won", "lost")


def _names(contact: dict, words: str) -> bool:
    """Whether a text gives away who the customer is."""
    digits = re.sub(r"\D", "", contact["phone"])
    return any(re.search(rf"(?<!\w){re.escape(contact[k])}(?!\w)", words, re.I) for k in ("name", "email") if contact[k]) or (
        len(digits) >= 6 and digits in re.sub(r"\D", "", words))


class Refused(ValueError):
    """The message is safe to show."""


class SlotTaken(Refused):
    pass


class Desk:
    def __init__(self, db: Database, model: str, secret: str, base_url: str = "http://localhost:8000",
                 clock: Callable[[], datetime] = d.now, gateway: Callable[[int], Gateway] | None = None, checks: bool = True,
                 outside: Outside | None = None):
        self.db, self.secret, self.base_url, self.clock, self.checks = db, secret.encode(), base_url.rstrip("/"), clock, checks
        self.gateway = gateway or (lambda company_id: Gateway(model, CompanyBudget(db, company_id)))
        self.outside = outside or Outside(db, secret, base_url=base_url, clock=clock)
        self.ready: Callable[[Situation], dict[str, list[dict]]] = lambda _: {}  # questions with written answers, for demo companies
        self.moved: Callable[[dict, str], None] = lambda *_: None  # told what the agent did for a demo's visitor

    # ---------- the visitor's side ----------

    def token(self, company_id: int, conversation_id: int) -> str:
        """Whoever holds it may read and continue this one conversation."""
        mac = hmac.new(self.secret, f"visitor:{company_id}:{conversation_id}".encode(), hashlib.sha256).hexdigest()
        return f"{conversation_id}.{mac}"

    def conversation_of(self, company_id: int, token: str) -> int:
        number = token.partition(".")[0]
        if not (number.isascii() and number.isdigit()) or not hmac.compare_digest(self.token(company_id, int(number)).encode(), token.encode()):
            raise Refused("This chat link is not valid.")
        return int(number)

    def start(self, company_id: int, message: str, channel: str = "chat", name: str = "", email: str = "", phone: str = "") -> int:
        at = iso(self.clock())
        with self.db.company(company_id) as t:
            language = t.profile()["language"]
            contact_id = t.add(d.contacts, name=name.strip()[:120], email=email.strip()[:200], phone=phone.strip()[:60], source=channel,
                               created_at=at)
            conversation_id = t.add(d.conversations, contact_id=contact_id, channel=channel, language=language, updated_at=at)
        self.visitor_writes(company_id, conversation_id, message)
        return conversation_id

    def start_call(self, company_id: int) -> tuple[int, str]:
        """The conversation and the greeting, which the caller hears first."""
        at = iso(self.clock())
        with self.db.company(company_id) as t:
            company = t.profile()
            greeting = text("greeting", company["language"], company=company["name"])
            contact_id = t.add(d.contacts, source="call", created_at=at)
            number = t.add(d.conversations, contact_id=contact_id, channel="call", language=company["language"], updated_at=at)
            t.add(d.messages, conversation_id=number, author="agent", text=greeting, detail={"greeting": True}, at=at)
        return number, greeting

    def caller_says(self, company_id: int, conversation_id: int, said: list[str]) -> None:
        """Everything the caller has said so far, one entry per turn. A voice service sends a turn again when the line
        was interrupted, or with more words once the caller goes on, so only what is new is written down."""
        with self.db.company(company_id) as t:
            t.lock()
            if t.one(d.conversations, conversation_id)["channel"] != "call":
                raise Refused("This is not a call.")
            known = {m["detail"].get("turn"): m["text"] for m in t.rows(d.messages, d.messages.c.conversation_id == conversation_id, d.messages.c.author == "visitor")}
            for turn, words in enumerate(said):
                words = words.strip()[:MAX_MESSAGE]
                if turn not in known or turn == len(said) - 1 and known[turn] != words:
                    self._write(t, conversation_id, words, {"turn": turn})

    def answer_to_caller(self, company_id: int, conversation_id: int) -> str | None:
        """What to say to the caller's last words, or None while the agent is thinking."""
        with self.db.company(company_id) as t:
            conversation = t.one(d.conversations, conversation_id)
            rows = t.rows(d.messages, d.messages.c.conversation_id == conversation_id)
            last = max((n for n, m in enumerate(rows) if m["author"] == "visitor"), default=-1)
            words = " ".join(m["text"] for m in rows[last + 1:] if m["author"] in ("agent", "person"))
            if words:
                return " ".join(words.split())
            if conversation["status"] != "agent" or any(m["author"] == "draft" for m in rows[last + 1:]):
                return text("noted", conversation["language"], call=True)  # a person answers, now or after approving the draft
            return None

    def visitor_writes(self, company_id: int, conversation_id: int, message: str) -> None:
        message = message.strip()
        if not message:
            raise Refused("Please write something.")
        if len(message) > MAX_MESSAGE:
            raise Refused(f"Please keep a message under {MAX_MESSAGE} characters.")
        with self.db.company(company_id) as t:
            t.lock()
            self._write(t, conversation_id, message, {})

    def _write(self, t: Company, conversation_id: int, message: str, detail: dict) -> None:
        conversation = t.one(d.conversations, conversation_id)
        day_ago = iso(self.clock() - timedelta(days=1))
        if len(t.rows(d.messages, d.messages.c.conversation_id == conversation_id, d.messages.c.author == "visitor",
                      d.messages.c.at > day_ago)) >= MAX_VISITOR_MESSAGES:
            raise Refused("That is a lot of messages for one day. A colleague will get back to you.")
        t.add(d.messages, conversation_id=conversation_id, author="visitor", text=message, detail=detail, at=iso(self.clock()))
        t.remove(d.messages, d.messages.c.conversation_id == conversation_id, d.messages.c.author == "draft")  # out of date now
        self._learn_contact(t, conversation, message)
        status = "waiting" if conversation["status"] == "closed" else conversation["status"]
        t.change(d.conversations, conversation_id, updated_at=iso(self.clock()), status=status,
                 reason="Wrote again after the conversation was closed." if status != conversation["status"] else conversation["reason"])
        t.unschedule("followup", conversation_id)
        if status == "agent":
            t.schedule("answer", conversation_id, d.now())

    def _learn_contact(self, t: Company, conversation: dict, message: str) -> None:
        contact = t.one(d.contacts, conversation["contact_id"])
        found = {"email": EMAIL.search(message), "phone": PHONE.search(EMAIL.sub("", message))}
        news = {k: m[0].strip() for k, m in found.items() if m and not contact[k]}
        if news:
            t.change(d.contacts, contact["id"], **news)

    # ---------- the agent's side ----------

    def offers(self, company_id: int, conversation_id: int | None = None) -> list[str]:
        """What a visitor of a demo can click instead of writing."""
        with self.db.company(company_id) as t:
            company = t.profile()
            if not company["demo_until"] or company["mode"] != "live":
                return []
            if conversation_id is None:
                zone = ZoneInfo(company["timezone"])
                return list(self.ready(Situation(company, t.rows(d.services), t.rows(d.facts), {}, [], [], self._busy(t), self.clock().astimezone(zone))))
            return list(self.ready(self._situation(t, t.one(d.conversations, conversation_id))[0]))

    def answer(self, company_id: int, conversation_id: int) -> None:
        """Let the agent answer what the visitor wrote last. Runs in the worker; may run twice without harm."""
        for _ in range(3):
            problem = self.outside.refresh(company_id, max_age=60)
            with self.db.company(company_id) as t:
                conversation = t.one(d.conversations, conversation_id)
                situation, seen = self._situation(t, conversation)
                situation.calendar_problem, situation.language = problem, conversation["language"]
                switched_off = t.profile()["mode"] == "off"
            if conversation["status"] != "agent" or not situation.messages or situation.messages[-1]["author"] != "visitor":
                return
            try:
                if switched_off:
                    raise ModelUnavailable("The AI is switched off.")
                written = self.ready(situation).get(situation.messages[-1]["text"]) if situation.company["demo_until"] else None
                gateway = Prepared(written, conversation["language"]) if written else self.gateway(company_id)
                gateway.quick = situation.call
                decision = decide(situation, gateway, self.checks)
            except (CapReached, ModelUnavailable) as exc:
                if situation.company["demo_until"] and not switched_off:  # nobody is there to take over
                    decision = Decision("reply", conversation["language"], text("demo_busy", conversation["language"], situation.call))
                else:
                    decision = Decision("hand_over", conversation["language"], reason="The monthly AI budget is used up." if isinstance(exc, CapReached) else str(exc))
            if decision.move in ("book", "change_booking") and (problem := self.outside.refresh(company_id, max_age=5)):
                decision = Decision("hand_over", decision.language, reason=problem, cost_usd=decision.cost_usd)
            try:
                with self.db.company(company_id) as t:
                    t.lock()
                    if decision.move == "hand_over" and decision.text and t.profile()["mode"] != "live":  # nothing goes out unapproved
                        decision.reason, decision.text = f"{decision.reason} Suggested answer to the part it knows: {decision.text}".strip(), ""
                    conversation = t.one(d.conversations, conversation_id)
                    t.change(d.conversations, conversation_id, cost_usd=conversation["cost_usd"] + decision.cost_usd)
                    newest = t.rows(d.messages, d.messages.c.conversation_id == conversation_id, order=[d.messages.c.id.desc()], limit=1)[0]
                    if newest["id"] != seen or conversation["status"] != "agent":
                        return  # the visitor wrote again, which has its own job, or a person took over
                    if t.profile()["mode"] == "live" or decision.move == "hand_over":
                        self._carry_out(t, conversation, decision, "agent")
                    else:
                        t.add(d.messages, conversation_id=conversation_id, author="draft", text=self._preview(t, conversation, decision),
                              detail=as_json(decision), at=iso(self.clock()))
                if situation.company["demo_until"]:
                    self.moved(situation.company, "busy" if is_busy_note(decision.text) else decision.move)
                return
            except SlotTaken:
                continue  # someone was faster: think again with the new calendar
        with self.db.company(company_id) as t:
            self._carry_out(t, t.one(d.conversations, conversation_id), Decision("hand_over", reason="The chosen times kept filling up."), "agent")

    def _situation(self, t: Company, conversation: dict) -> tuple[Situation, int]:
        company = t.profile()
        zone = ZoneInfo(company["timezone"])
        messages = t.rows(d.messages, d.messages.c.conversation_id == conversation["id"], d.messages.c.author != "draft")
        messages = [m for m in messages if not is_busy_note(m["text"]) and not m["detail"].get("greeting")]
        bookings = [{**b, "from": parse(b["start"]), "until": parse(b["end"]), "local": parse(b["start"]).astimezone(zone)} for b in self._upcoming(t, conversation["id"])]
        return Situation(company, t.rows(d.services), t.rows(d.facts), t.one(d.contacts, conversation["contact_id"]), messages, bookings,
                         self._busy(t), self.clock().astimezone(zone), call=conversation["channel"] == "call"), messages[-1]["id"] if messages else 0

    def _upcoming(self, t: Company, conversation_id: int) -> list[dict]:
        return t.rows(d.bookings, d.bookings.c.conversation_id == conversation_id, d.bookings.c.status == "booked",
                      d.bookings.c.start > iso(self.clock()))

    def _meant(self, t: Company, conversation_id: int, x: Decision) -> dict:
        """The booking to change or cancel, as it is now."""
        found = [b for b in self._upcoming(t, conversation_id) if x.booking_id in (None, b["id"])]
        if not found:
            raise Refused("The booking no longer exists.")
        return found[-1]

    def _busy(self, t: Company, without: int | None = None) -> list[tuple[datetime, datetime]]:
        rows = t.rows(d.bookings, d.bookings.c.status == "booked", d.bookings.c.end > iso(self.clock()))
        busy = [(parse(b["start"]), parse(b["end"])) for b in rows if b["id"] != without]
        for calendar in t.rows(d.calendars):  # an entry takes one place, a whole day takes all of them
            for start, end, whole_day in calendar["busy"]:
                busy += [(parse(start), parse(end))] * (t.profile()["parallel"] if whole_day else 1)
        return busy

    def _to_outside(self, t: Company, booking_id: int) -> None:
        """After every change to a booking. The worker writes what is true by then."""
        if t.rows(d.calendars):
            t.schedule("calendar", booking_id, d.now())

    def _preview(self, t: Company, conversation: dict, x: Decision) -> str:
        if x.move == "reply":
            return x.text
        name, service, start = self._names(t, conversation, x)
        call = conversation["channel"] == "call"
        return " ".join(filter(None, [text(name, x.language, call, service=service, when=when(start, x.language)), x.text,
                                     x.not_booked and text("not_booked", x.language, call, service=x.not_booked)]))

    def _names(self, t: Company, conversation: dict, x: Decision) -> tuple[str, str, datetime]:
        zone = ZoneInfo(t.profile()["timezone"])
        booking = self._meant(t, conversation["id"], x) if x.move != "book" else None
        if x.move == "cancel_booking":
            return "cancelled", booking["service"], parse(booking["start"]).astimezone(zone)
        service = t.one(d.services, x.service_id)["name"] if x.move == "book" else booking["service"]
        return ("booked" if x.move == "book" else "moved"), service, x.start.astimezone(zone)

    def _carry_out(self, t: Company, conversation: dict, x: Decision, actor: str) -> None:
        """Turn a decision into bookings and messages, all in one transaction."""
        number = conversation["id"]
        if x.contact:
            t.change(d.contacts, conversation["contact_id"], **x.contact)
        contact = t.one(d.contacts, conversation["contact_id"])
        if x.move == "hand_over":
            words = f"{x.text}\n\n{text('handover_rest', x.language)}" if x.text else text("handover", x.language)
            if not contact["email"] and not contact["phone"]:
                words += text("leave_contact", x.language, conversation["channel"] == "call")
            t.change(d.conversations, number, status="waiting", reason=x.reason or "The agent asked for a person.", language=x.language)
        else:
            words = self._preview(t, conversation, x)
            t.change(d.conversations, number, language=x.language)
            if x.move in ("book", "change_booking"):
                self._put_in_calendar(t, conversation, x, actor)
            elif x.move == "cancel_booking":
                cancelled = self._meant(t, number, x)["id"]
                t.change(d.bookings, cancelled, status="cancelled")
                self._to_outside(t, cancelled)
                if not self._upcoming(t, number):
                    t.change(d.contacts, contact["id"], stage="talking")
            elif contact["stage"] == "new":
                t.change(d.contacts, contact["id"], stage="talking")
        t.note(actor, x.move, conversation=number, reason=x.reason, sources=x.sources, objections=x.objections)
        detail = {"move": x.move, "sources": x.sources, "stopped": x.objections, "looked_up": x.looked_up, "approved_by": "" if actor == "agent" else actor}
        self._say(t, conversation, "agent", words, detail, mail=x.move in ("book", "change_booking", "cancel_booking"))

    def _put_in_calendar(self, t: Company, conversation: dict, x: Decision, actor: str) -> None:
        old = self._meant(t, conversation["id"], x) if x.move == "change_booking" else None
        service = t.one(d.services, x.service_id)
        if x.move == "book" and conversation["channel"] == "call" and any(
                b["service_id"] == x.service_id and b["start"] == iso(x.start) for b in self._upcoming(t, conversation["id"])):
            return  # the caller's sentence came twice, and the first one made this booking
        self.check_free(t, service["minutes"], x.start, without=old["id"] if old else None)
        times = {"start": iso(x.start), "end": iso(x.start + timedelta(minutes=service["minutes"]))}
        if old:
            t.change(d.bookings, old["id"], **times)
            self._to_outside(t, old["id"])
        else:
            self._to_outside(t, t.add(d.bookings, contact_id=conversation["contact_id"], conversation_id=conversation["id"], service_id=service["id"],
                                     service=service["name"], made_by=actor, **times))
        t.change(d.contacts, conversation["contact_id"], stage="booked")

    def book_by_hand(self, company_id: int, service_id: int, start: datetime, name: str, phone: str, person: str) -> int:
        """`start` is local time at the company. If the outside calendar does not answer, the times read last still count."""
        self.outside.refresh(company_id, max_age=5)
        with self.db.company(company_id) as t:
            service = t.one(d.services, service_id)
            start = start.replace(tzinfo=ZoneInfo(t.profile()["timezone"]))
            self.check_free(t, service["minutes"], start)
            contact = t.add(d.contacts, name=name, phone=phone, stage="booked", source="added by " + person, created_at=iso(d.now()))
            t.note(person, "book", service=service["name"])
            booking_id = t.add(d.bookings, contact_id=contact, service_id=service["id"], service=service["name"], start=iso(start),
                               end=iso(start + timedelta(minutes=service["minutes"])), made_by=person)
            self._to_outside(t, booking_id)
            return booking_id

    def check_free(self, t: Company, minutes: int, start: datetime, without: int | None = None) -> None:
        """Holds the company's lock until the transaction ends, so two bookings cannot take the same time."""
        t.lock()
        company = t.profile()
        day = start.astimezone(ZoneInfo(company["timezone"])).date()
        if start not in free_slots(company, minutes, self._busy(t, without), day, day, self.clock()):
            raise SlotTaken("That time is no longer free.")

    def _say(self, t: Company, conversation: dict, author: str, words: str, detail: dict, mail: bool = False) -> None:
        at = self.clock()
        t.add(d.messages, conversation_id=conversation["id"], author=author, text=words, detail=detail, at=iso(at))
        t.change(d.conversations, conversation["id"], updated_at=iso(at))
        contact, company = t.one(d.contacts, conversation["contact_id"]), t.profile()
        if (mail or conversation["channel"] == "form" or author == "person") and contact["email"]:
            self._mail(t, contact, company, "\n\n".join([words, self.link(company, conversation["id"]), *([text("by_ai", t.one(d.conversations, conversation["id"])["language"])] if author == "agent" else [])]))
        wants_followup = company["followup_hours"] and contact["email"] and not conversation["followed_up"]
        if wants_followup and author == "agent" and t.one(d.conversations, conversation["id"])["status"] == "agent":
            t.schedule("followup", conversation["id"], d.now() + timedelta(hours=company["followup_hours"]))

    def link(self, company: dict, conversation_id: int) -> str:
        return f"{self.base_url}/chat/{company['slug']}#{self.token(company['id'], conversation_id)}"

    def _mail(self, t: Company, contact: dict, company: dict, words: str) -> None:
        mail_id = t.add(d.outbox, contact_id=contact["id"], to=contact["email"], subject=company["name"], text=words, at=iso(self.clock()))
        t.schedule("mail", mail_id, d.now())

    def follow_up(self, company_id: int, conversation_id: int) -> None:
        """One reminder to someone who asked and went quiet without booking. Off unless the company turns it on."""
        with self.db.company(company_id) as t:
            t.lock()
            conversation, company = t.one(d.conversations, conversation_id), t.profile()
            contact = t.one(d.contacts, conversation["contact_id"])
            quiet = conversation["status"] == "agent" and not conversation["followed_up"] and contact["stage"] in ("new", "talking")
            if not (quiet and contact["email"] and company["followup_hours"]):
                return
            t.change(d.conversations, conversation_id, followed_up=True)
            self._mail(t, contact, company, text("followup", conversation["language"], name=contact["name"], company=company["name"],
                                                 link=self.link(company, conversation_id)))
            t.note("agent", "follow_up", conversation=conversation_id)

    # ---------- the owner's morning ----------

    def today(self, company_id: int) -> dict:
        with self.db.company(company_id) as t:
            return today.summary(t, self.clock())

    def plan_summary(self, t: Company, user_id: int | None = None) -> None:
        """The next email to each owner, or to one of them. Switched off, there is none."""
        due = today.next_time(t.profile(), self.clock())
        owners = t.c.scalars(sa.select(d.members.c.user_id).where(d.members.c.company_id == t.id, d.members.c.role == "owner")).all()
        for number in owners if user_id is None else [user_id] if user_id in owners else []:
            if due:
                t.schedule("summary", number, due)
            else:
                t.unschedule("summary", number)

    def send_summary(self, company_id: int, user_id: int, send: Callable[[str, str, str], None] | None) -> None:
        """Goes straight out and is not stored, so that erasing a customer has no copy to miss."""
        now = self.clock()
        with self.db.company(company_id) as t:
            company = t.profile()
            to = t.c.scalar(sa.select(d.users.c.email).join(d.members, d.members.c.user_id == d.users.c.id)
                            .where(d.members.c.company_id == company_id, d.members.c.role == "owner", d.users.c.id == user_id))
            wanted = to and send and not company["demo_until"] and today.is_due(company, now)
            letter = today.letter(company, today.summary(t, now), now, self.base_url) if wanted else None
        if letter:
            send(to, *letter)
        with self.db.company(company_id) as t:
            self.plan_summary(t, user_id)

    # ---------- the team's side ----------

    def approve(self, company_id: int, conversation_id: int, person: str, edited: str | None = None) -> None:
        self.outside.refresh(company_id, max_age=5)
        with self.db.company(company_id) as t:
            t.lock()
            conversation, draft = t.one(d.conversations, conversation_id), self._draft(t, conversation_id)
            x = from_json(draft["detail"])
            if edited is not None and x.move == "reply":
                x.text = edited.strip() or x.text
            t.remove(d.messages, d.messages.c.id == draft["id"])
            self._carry_out(t, conversation, x, person)

    def _draft(self, t: Company, conversation_id: int) -> dict:
        found = t.rows(d.messages, d.messages.c.conversation_id == conversation_id, d.messages.c.author == "draft")
        if not found:
            raise Refused("There is no draft any more. The visitor may have written again.")
        return found[-1]

    def person_writes(self, company_id: int, conversation_id: int, person: str, words: str) -> None:
        if not words.strip():
            raise Refused("Please write something.")
        with self.db.company(company_id) as t:
            conversation = t.one(d.conversations, conversation_id)
            self._set_status(t, conversation_id, "person", person)
            self._say(t, conversation, "person", words.strip(), {"name": person})

    def learn(self, company_id: int, conversation_id: int, message_id: int, title: str, words: str, person: str) -> None:
        """Keeps what a colleague wrote to one customer as an answer for all. A person chose it and has read it."""
        title, words = title.strip(), words.strip()
        if not title or not words:
            raise Refused("Please fill in both fields.")
        with self.db.company(company_id) as t:
            t.lock()
            message, facts = t.one(d.messages, message_id), t.rows(d.facts)
            if message["conversation_id"] != conversation_id or message["author"] != "person":
                raise Refused("Only what your team wrote can become an answer.")
            if _names(t.one(d.contacts, t.one(d.conversations, conversation_id)["contact_id"]), f"{title}\n{words}"):
                raise Refused("This still contains the customer's name, email or phone number. Everyone who asks would read it.")
            if any(f["title"].casefold() == title.casefold() for f in facts):
                raise Refused("There is already an answer with this topic. Please choose another one, or change it under Front desk.")
            if len(facts) >= MAX_FACTS:
                raise Refused(f"There is room for {MAX_FACTS} answers. Please remove one under Front desk first.")
            number = t.add(d.facts, title=title, text=words)
            t.change(d.messages, message_id, detail={**message["detail"], "fact": number})
            t.note(person, "learn", conversation=conversation_id, fact=number)

    def set_status(self, company_id: int, conversation_id: int, status: str, person: str) -> None:
        with self.db.company(company_id) as t:
            t.lock()
            self._set_status(t, conversation_id, status, person)
            last = t.rows(d.messages, d.messages.c.conversation_id == conversation_id, order=[d.messages.c.id.desc()], limit=1)
            if status == "agent" and last and last[0]["author"] == "visitor":
                t.schedule("answer", conversation_id, d.now())

    def _set_status(self, t: Company, conversation_id: int, status: str, person: str) -> None:
        t.remove(d.messages, d.messages.c.conversation_id == conversation_id, d.messages.c.author == "draft")
        t.unschedule("followup", conversation_id)
        t.change(d.conversations, conversation_id, status=status, reason="")
        t.note(person, f"status_{status}", conversation=conversation_id)

    def cancel_booking(self, company_id: int, booking_id: int, person: str) -> None:
        with self.db.company(company_id) as t:
            t.lock()
            booking = t.one(d.bookings, booking_id)
            if booking["status"] != "booked":
                raise Refused("This appointment is already cancelled.")
            t.change(d.bookings, booking_id, status="cancelled")
            self._to_outside(t, booking_id)
            t.change(d.contacts, booking["contact_id"], stage="talking")
            t.note(person, "cancel_booking", booking=booking_id)
            if booking["conversation_id"]:
                conversation = t.one(d.conversations, booking["conversation_id"])
                at = parse(booking["start"]).astimezone(ZoneInfo(t.profile()["timezone"]))
                words = text("cancelled", conversation["language"], service=booking["service"], when=when(at, conversation["language"]))
                self._say(t, conversation, "person", words, {"name": person})

    def forget_contact(self, company_id: int, contact_id: int, person: str) -> None:
        """Erase a person and everything they wrote."""
        with self.db.company(company_id) as t:
            t.lock()
            self._forget(t, contact_id)
            t.note(person, "forget_contact")

    def _forget(self, t: Company, contact_id: int) -> None:
        t.one(d.contacts, contact_id)
        for c in t.rows(d.conversations, d.conversations.c.contact_id == contact_id):
            t.remove(d.messages, d.messages.c.conversation_id == c["id"])
            t.remove(d.log, d.log.c.detail["conversation"].as_integer() == c["id"])  # its reasons can quote the visitor
            t.unschedule("answer", c["id"])
            t.unschedule("followup", c["id"])
        for m in t.rows(d.outbox, d.outbox.c.contact_id == contact_id):
            t.unschedule("mail", m["id"])
        for b in t.rows(d.bookings, d.bookings.c.contact_id == contact_id):
            self._to_outside(t, b["id"])  # it will find no booking, and remove the entry
        for table in (d.bookings, d.outbox, d.conversations):
            t.remove(table, table.c.contact_id == contact_id)
        t.remove(d.contacts, d.contacts.c.id == contact_id)

    def forget_old_contacts(self, company_id: int) -> int:
        """Erase everyone with no message and no appointment within the company's `keep_days`."""
        with self.db.company(company_id) as t:
            t.lock()
            days = t.profile()["keep_days"]
            if not days:
                return 0
            limit = iso(self.clock() - timedelta(days=days))
            wrote = sa.select(d.conversations.c.contact_id).where(d.conversations.c.company_id == t.id, d.conversations.c.updated_at >= limit)
            comes = sa.select(d.bookings.c.contact_id).where(d.bookings.c.company_id == t.id, d.bookings.c.end >= limit)
            old = t.rows(d.contacts, d.contacts.c.created_at < limit, d.contacts.c.id.not_in(wrote), d.contacts.c.id.not_in(comes))
            for contact in old:
                self._forget(t, contact["id"])
            if old:
                t.note("Tresen", "forget_old_contacts", people=len(old), days=days)
            return len(old)
