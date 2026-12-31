"""The web app, its API and the chat widget."""

from __future__ import annotations

import hmac
import json
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, available_timezones

import sqlalchemy as sa
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, demo, voice
from . import db as d
from .agent import EMAIL
from .calendar import BadHours, check_closed, check_hours, free_slots
from .db import Database, NotFound, iso, now, parse
from .desk import MAX_FACTS, STAGES, Desk, Refused
from .google import Google
from .outlook import Outlook
from .outside import Outside
from .texts import text
from .worker import Mailer, Worker

CalendarKind = Literal["google", "outlook"]

WEB = Path(__file__).parent / "web"
COOKIE = "tresen"
DEMO_HOURS, DEMO_CAP_USD, MAX_DEMOS = 24, 0.03, 3000  # the last one is for the size of the database
SOURCES = ("linkedin", "x", "hn", "reddit", "github", "test")  # a link such as /?from=linkedin tells which post led here
DEFAULT_MODEL = "anthropic/claude-haiku-5.5"
WEEK = {day: [["09:00", "17:00"]] for day in ("mon", "tue", "wed", "thu", "fri")}


class SignIn(BaseModel):
    email: str
    password: str


class SignUp(SignIn):
    name: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=120)
    timezone: str = "Europe/Berlin"


class DemoStart(BaseModel):
    language: str
    source: str = ""


class Words(BaseModel):
    text: str | None = None


class Status(BaseModel):
    status: str


class ContactChange(BaseModel):
    name: str | None = Field(None, max_length=120)
    email: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=60)
    stage: str | None = None
    notes: str | None = Field(None, max_length=5000)


class NewBooking(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field("", max_length=60)
    service_id: int
    start: datetime  # local time at the company


class Service(BaseModel):
    id: int | None = None
    name: str = Field(min_length=1, max_length=120)
    minutes: int = Field(ge=5, le=600)
    price: str = Field("", max_length=120)
    details: str = Field("", max_length=1000)


class Fact(BaseModel):
    id: int | None = None
    title: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=2000)


class Learnt(BaseModel):
    message: int
    title: str = Field(max_length=120)
    text: str = Field(max_length=2000)


class Settings(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    about: str = Field("", max_length=1000)
    timezone: str
    hours: dict[str, list[list[str]]]
    closed: list[str] = Field([], max_length=400)
    parallel: int = Field(ge=1, le=50)
    notice_hours: int = Field(ge=0, le=720)
    mode: str = Field(pattern="^(off|draft|live)$")
    language: str = Field("en", pattern="^(en|de|fr)$")
    privacy_url: str = Field("", max_length=500, pattern=r"^(https?://\S+)?$")
    keep_days: int = Field(0, ge=0, le=3650)
    followup_hours: int = Field(ge=0, le=720)
    summary_at: str = Field("", pattern=r"^(([01]\d|2[0-3]):[0-5]\d)?$")
    cap_usd: float = Field(ge=0, le=10_000)
    services: list[Service] = Field(max_length=60)
    facts: list[Fact] = Field(max_length=MAX_FACTS)


class Teammate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str


class NewPassword(BaseModel):
    old: str
    new: str


class Message(BaseModel):
    text: str
    ready: bool = False  # one of the demo's own questions


class Lead(BaseModel):
    name: str = Field("", max_length=120)
    email: str = Field(max_length=200)
    phone: str = Field("", max_length=60)
    message: str


class CallStart(BaseModel):
    code: str = ""


def create_company(db: Database, name: str, owner_id: int, **values) -> int:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower().translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}))).strip("-")[:40] or "company"
    with db.shared() as c:
        if values.get("demo_until"):
            slug += "-" + secrets.token_hex(8)  # nobody should find a stranger's demo by its name
        elif c.scalar(sa.select(d.companies.c.id).where(d.companies.c.slug == slug)):
            slug += "-" + secrets.token_hex(3)
        company_id = c.execute(d.companies.insert().values(slug=slug, name=name, created_at=iso(now()), **{"hours": WEEK, **values})).inserted_primary_key[0]
        c.execute(d.members.insert().values(company_id=company_id, user_id=owner_id, role="owner"))
        return company_id


def check_new_password(password: str) -> None:
    if len(password) < auth.MIN_PASSWORD:
        raise Refused(f"Use at least {auth.MIN_PASSWORD} characters for the password.")


def create_user(db: Database, name: str, email: str, password: str) -> int:
    email = email.strip().lower()
    if not EMAIL.fullmatch(email):
        raise Refused("That is not an email address.")
    check_new_password(password)
    with db.shared() as c:
        if c.scalar(sa.select(d.users.c.id).where(d.users.c.email == email)):
            raise Refused("There is already an account with this email address.")
        return c.execute(d.users.insert().values(name=name, email=email, password=auth.hash_password(password))).inserted_primary_key[0]


def create_app(db: Database | None = None, desk: Desk | None = None, work: bool = True, signups: str | None = None, demo_usd: float | None = None, inline: bool = False) -> FastAPI:
    """`inline` answers within the visitor's request, for hosts that stop between requests. Follow-ups and email need the worker."""
    env = os.environ
    db = db or Database(env.get("TRESEN_DB", "sqlite:///tresen.db"))
    base_url = env.get("TRESEN_URL", "http://localhost:8000")
    secret = env.get("TRESEN_SECRET", "")
    if not secret:
        logging.getLogger(__name__).warning("TRESEN_SECRET is not set: open chats lose their history when the server restarts.")
        secret = secrets.token_hex(32)
    outside = Outside(db, secret, {"google": Google(env.get("TRESEN_GOOGLE_ID", ""), env.get("TRESEN_GOOGLE_SECRET", "")),
                                   "outlook": Outlook(env.get("TRESEN_OUTLOOK_ID", ""), env.get("TRESEN_OUTLOOK_SECRET", ""))}, base_url)
    desk = desk or Desk(db, env.get("TRESEN_MODEL", DEFAULT_MODEL), secret, base_url, outside=outside)
    signups = signups or env.get("TRESEN_SIGNUPS", "first")  # "first": only until the first account exists; "open": a hosted service
    db.demo_usd = float(env.get("TRESEN_DEMO_USD_PER_DAY") or 0) if demo_usd is None else demo_usd
    demos = db.demo_usd > 0
    if demos:
        desk.ready = demo.ready
        desk.moved = lambda company, move: db.count(company["demo_source"], move)
    worker = Worker(db, desk, Mailer(env.get("TRESEN_SMTP_URL"), env.get("TRESEN_MAIL_FROM", "front desk <noreply@localhost>")))
    sign_ins, new_demos, new_chats, chat_messages = auth.RateLimit(10, 300), auth.RateLimit(20, 3600), auth.RateLimit(20, 3600), auth.RateLimit(12, 60)

    # Calls through ElevenLabs. Off until both the agent's id and the password that ElevenLabs sends are set.
    voice_agent, voice_key, voice_code = (env.get(f"TRESEN_VOICE_{x}", "").strip() for x in ("AGENT", "KEY", "CODE"))
    calls = bool(voice_agent and len(voice_key) >= 20)
    if not calls and (voice_agent or voice_key):
        logging.getLogger(__name__).warning("Calls are off: they need TRESEN_VOICE_AGENT and a TRESEN_VOICE_KEY of at least 20 characters.")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if work:
            worker.start()
        yield
        if work:
            worker.stop()

    app = FastAPI(title="Tresen", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.db, app.state.desk, app.state.worker = db, desk, worker

    @app.exception_handler(Refused)
    async def refused(_: Request, exc: Refused):
        return JSONResponse({"detail": str(exc)}, 409)

    @app.exception_handler(BadHours)
    async def bad_hours(_: Request, exc: BadHours):
        return JSONResponse({"detail": str(exc)}, 422)

    @app.exception_handler(NotFound)
    async def not_found(_: Request, exc: NotFound):
        return JSONResponse({"detail": "Not found."}, 404)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        private = path.startswith("/api/") and not path.startswith("/api/public/")
        if private and request.method not in ("GET", "HEAD") and request.headers.get("x-tresen") != "1":
            return JSONResponse({"detail": "Missing X-Tresen header."}, 403)  # another website cannot send it
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        framing = "*" if path.startswith("/chat/") else "'none'"
        if not path.startswith("/api/docs"):
            styles = " 'unsafe-inline'" if path == "/" else ""  # the dashboard's component library adds style elements
            sound = " script-src 'self' blob:; connect-src 'self' https://api.elevenlabs.io wss://api.elevenlabs.io; media-src 'self' blob:;" if path == "/call" or path.startswith("/call/") else ""
            response.headers["Content-Security-Policy"] = f"default-src 'self';{sound} style-src 'self'{styles}; img-src 'self' data:; frame-ancestors {framing}; base-uri 'none'"
        if path.startswith("/web/") or path == "/":
            response.headers["Cache-Control"] = "no-cache"  # ask each time, so that an update shows at once
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if path.startswith("/api/public/") and path.endswith("/leads"):
            response.headers["Access-Control-Allow-Origin"] = "*"
            response.headers["Access-Control-Allow-Headers"] = "content-type"
        return response

    # ---------- who is asking ----------

    def user(request: Request) -> dict:
        found = auth.user_of(db, request.cookies.get(COOKIE, ""))
        if found is None:
            raise HTTPException(401, "Please sign in.")
        return found

    def member(company_id: int, who: dict = Depends(user)) -> dict:
        role = auth.role_in(db, who["id"], company_id)
        if role is None:
            raise HTTPException(404, "Not found.")
        return {**who, "role": role}

    def owner(who: dict = Depends(member)) -> dict:
        if who["role"] != "owner":
            raise HTTPException(403, "Only an owner can change this.")
        return who

    def address(request: Request) -> str:
        return request.client.host if request.client else "?"

    def remember(response: Response, token: str) -> None:
        response.set_cookie(COOKIE, token, max_age=int(auth.SESSION.total_seconds()), httponly=True, samesite="lax",
                            secure=desk.base_url.startswith("https://"))

    def known(source: str) -> str:
        return source if source in SOURCES else "other" if source else "direct"

    def may_sign_up() -> bool:
        with db.shared() as c:
            return signups == "open" or c.scalar(sa.select(sa.func.count()).select_from(d.users)) == 0

    @app.get("/api/start")
    def start(source: str | None = None):
        if demos and source is not None:
            db.count(known(source), "first_screen")
        return {"signup": may_sign_up() and not demos, "demo": demos}

    @app.post("/api/demo")
    def try_it(request: Request, response: Response, body: DemoStart | None = None):
        """A made-up company of one's own for a day. All demos share one AI budget per day."""
        if not demos:
            raise HTTPException(404, "Not found.")
        if not new_demos.allows(address(request)):
            raise HTTPException(429, "You have opened a few demos already. Please come back in an hour.")
        db.erase_old_demos()
        with db.shared() as c:
            recent = c.scalar(sa.select(sa.func.count()).select_from(d.companies).where(d.companies.c.demo_until > iso(now() + timedelta(hours=DEMO_HOURS - 24))))
        if recent >= MAX_DEMOS:
            raise HTTPException(429, "Today's demos are used up. Please come back tomorrow.")
        wanted = body.language if body else request.headers.get("accept-language", "").lower()
        shop = demo.GERMAN if wanted.startswith("de") else demo.AMERICAN
        user_id = create_user(db, shop.person, f"demo-{secrets.token_hex(8)}@demo.example", secrets.token_urlsafe(16))
        company_id = create_company(db, owner_id=user_id, **shop.company | {"cap_usd": DEMO_CAP_USD}, mode="live", demo_source=known(body.source if body else ""), demo_until=iso(now() + timedelta(hours=DEMO_HOURS)))
        demo.fill(db, company_id, shop)
        demo.fill_examples(db, company_id, shop)
        db.count(known(body.source if body else ""), "opened")
        remember(response, auth.open_session(db, user_id))
        return {"ok": True}

    @app.get("/api/public-demo/tidy")
    def tidy():
        """Called every hour where nothing runs in the background. Erases demos that are over and logs how the demo was used."""
        if not demos:
            raise HTTPException(404, "Not found.")
        db.erase_old_demos(at_most=200)
        with db.shared() as c:
            known_demos, others = (c.scalar(sa.select(sa.func.count()).select_from(d.companies).where(x)) for x in (d.companies.c.demo_until != "", d.companies.c.demo_until == ""))
            print("demo companies", known_demos, "others", others, flush=True)  # others should be 0
            rows = c.execute(sa.select(d.demo_counts).order_by(d.demo_counts.c.day, d.demo_counts.c.source, d.demo_counts.c.what)).mappings().all()
        days: dict[str, dict] = {}
        for r in rows:
            days.setdefault(r["day"], {}).setdefault(r["source"], {})[r["what"]] = r["n"]
        for day, sources in list(days.items())[-14:]:
            print("demo numbers", day, json.dumps(sources), flush=True)
        return {"ok": True}

    @app.post("/api/signup")
    def signup(body: SignUp, request: Request, response: Response):
        if not sign_ins.allows(address(request)):
            raise HTTPException(429, "Too many tries. Please wait five minutes.")
        if demos or not may_sign_up():  # a demo server has no accounts again whenever all its demos are over
            raise HTTPException(403, "Ask the owner of this front desk for an account.")
        if body.timezone not in available_timezones():
            raise Refused("Unknown time zone.")
        user_id = create_user(db, body.name, body.email, body.password)
        create_company(db, body.company, user_id, timezone=body.timezone)
        remember(response, auth.open_session(db, user_id))
        return {"ok": True}

    @app.post("/api/signin")
    def signin(body: SignIn, request: Request, response: Response):
        if not (sign_ins.allows(address(request)) and sign_ins.allows(body.email.strip().lower())):
            raise HTTPException(429, "Too many tries. Please wait five minutes.")
        token = auth.sign_in(db, body.email, body.password)
        if token is None:
            raise HTTPException(401, "Email or password is wrong.")
        remember(response, token)
        return {"ok": True}

    @app.post("/api/signout")
    def signout(request: Request, response: Response):
        auth.close_session(db, request.cookies.get(COOKIE, ""))
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.post("/api/password")
    def change_password(body: NewPassword, request: Request, who: dict = Depends(user)):
        if not sign_ins.allows(who["email"]):
            raise HTTPException(429, "Too many tries. Please wait five minutes.")
        with db.shared() as c:
            stored = c.scalar(sa.select(d.users.c.password).where(d.users.c.id == who["id"]))
        if not auth.check_password(body.old, stored):
            raise Refused("The current password is wrong.")
        check_new_password(body.new)
        auth.set_password(db, who["id"], body.new, keep=request.cookies.get(COOKIE, ""))
        return {"ok": True}

    @app.get("/api/me")
    def me(who: dict = Depends(user)):
        with db.shared() as c:
            rows = c.execute(sa.select(d.companies.c.id, d.companies.c.name, d.companies.c.slug, d.companies.c.mode, d.companies.c.timezone, d.companies.c.demo_until, d.members.c.role)
                             .join(d.members, d.members.c.company_id == d.companies.c.id).where(d.members.c.user_id == who["id"])
                             .order_by(d.companies.c.name)).mappings()
            return {**who, "companies": [dict(r) for r in rows]}

    # ---------- inbox ----------

    @app.get("/api/c/{company_id}/inbox")
    def inbox(company_id: int, _: dict = Depends(member)):
        with db.company(company_id) as t:
            conversations = t.rows(d.conversations, order=[d.conversations.c.updated_at.desc()], limit=200)
            numbers = [c["id"] for c in conversations]
            newest = sa.select(sa.func.max(d.messages.c.id)).where(d.messages.c.company_id == company_id, d.messages.c.conversation_id.in_(numbers)).group_by(d.messages.c.conversation_id)
            last = {m["conversation_id"]: m for m in t.rows(d.messages, d.messages.c.id.in_(newest))}
            people = {p["id"]: p for p in t.rows(d.contacts, d.contacts.c.id.in_([c["contact_id"] for c in conversations]))}
            return [{**c, "contact": people[c["contact_id"]], "last": last.get(c["id"])} for c in conversations]

    @app.get("/api/c/{company_id}/conversations/{number}")
    def conversation(company_id: int, number: int, _: dict = Depends(member)):
        with db.company(company_id) as t:
            c = t.one(d.conversations, number)
            return {**c, "contact": t.one(d.contacts, c["contact_id"]), "messages": t.rows(d.messages, d.messages.c.conversation_id == number),
                    "bookings": t.rows(d.bookings, d.bookings.c.contact_id == c["contact_id"], order=[d.bookings.c.start]),
                    "facts": {f"F{f['id']}": f["title"] for f in t.rows(d.facts)} | {f"S{s['id']}": s["name"] for s in t.rows(d.services)}}

    @app.post("/api/c/{company_id}/conversations/{number}/approve")
    def approve(company_id: int, number: int, body: Words, who: dict = Depends(member)):
        desk.approve(company_id, number, who["name"], body.text)
        return {"ok": True}

    @app.post("/api/c/{company_id}/conversations/{number}/messages")
    def write(company_id: int, number: int, body: Message, who: dict = Depends(member)):
        desk.person_writes(company_id, number, who["name"], body.text)
        return {"ok": True}

    @app.post("/api/c/{company_id}/conversations/{number}/learn")
    def learn(company_id: int, number: int, body: Learnt, who: dict = Depends(owner)):
        desk.learn(company_id, number, body.message, body.title, body.text, who["name"])
        return {"ok": True}

    @app.post("/api/c/{company_id}/conversations/{number}/status")
    def set_status(company_id: int, number: int, body: Status, who: dict = Depends(member)):
        if body.status not in ("agent", "person", "closed"):
            raise HTTPException(422, "Unknown status.")
        desk.set_status(company_id, number, body.status, who["name"])
        if inline and body.status == "agent":
            worker.answer_now(company_id, number)
        return {"ok": True}

    @app.get("/api/c/{company_id}/today")
    def today(company_id: int, _: dict = Depends(member)):
        return desk.today(company_id)

    # ---------- contacts and calendar ----------

    @app.get("/api/c/{company_id}/contacts")
    def contacts(company_id: int, _: dict = Depends(member)):
        with db.company(company_id) as t:
            latest = {c["contact_id"]: c["id"] for c in t.rows(d.conversations)}
            return [{**p, "conversation": latest.get(p["id"])} for p in t.rows(d.contacts, order=[d.contacts.c.id.desc()], limit=1000)]

    @app.patch("/api/c/{company_id}/contacts/{number}")
    def change_contact(company_id: int, number: int, body: ContactChange, _: dict = Depends(member)):
        values = body.model_dump(exclude_none=True)
        if values.get("stage", "new") not in STAGES:
            raise HTTPException(422, "Unknown stage.")
        with db.company(company_id) as t:
            if values:
                t.change(d.contacts, number, **values)
            return t.one(d.contacts, number)

    @app.delete("/api/c/{company_id}/contacts/{number}")
    def forget(company_id: int, number: int, who: dict = Depends(owner)):
        desk.forget_contact(company_id, number, who["name"])
        return {"ok": True}

    @app.get("/api/c/{company_id}/calendar")
    def calendar(company_id: int, start: date, _: dict = Depends(member)):
        problem = desk.outside.refresh(company_id, max_age=60)
        with db.company(company_id) as t:
            company = t.profile()
            zone = ZoneInfo(company["timezone"])
            first = datetime.combine(start, datetime.min.time(), zone)
            rows = t.rows(d.bookings, d.bookings.c.status == "booked", d.bookings.c.start >= iso(first), d.bookings.c.start < iso(first + timedelta(days=7)),
                          order=[d.bookings.c.start])
            people = {p["id"]: p for p in t.rows(d.contacts, d.contacts.c.id.in_([b["contact_id"] for b in rows]))}
            end = iso(first + timedelta(days=7))
            elsewhere = [[parse(a).astimezone(zone).isoformat(), parse(b).astimezone(zone).isoformat()]
                         for row in t.rows(d.calendars) for a, b, _ in row["busy"] if a < end and b > iso(first)]
            return {"elsewhere": elsewhere, "calendar_problem": problem, "hours": company["hours"], "closed": company["closed"], "services": t.rows(d.services),
                    "bookings": [{**b, "contact": people[b["contact_id"]], "start": parse(b["start"]).astimezone(zone).isoformat(),
                                  "end": parse(b["end"]).astimezone(zone).isoformat()} for b in rows]}

    @app.get("/api/c/{company_id}/free")
    def free(company_id: int, service_id: int, day: date, _: dict = Depends(member)):
        with db.company(company_id) as t:
            service = t.one(d.services, service_id)
            return [f"{at:%H:%M}" for at in free_slots(t.profile(), service["minutes"], desk._busy(t), day, day, desk.clock())]

    @app.post("/api/c/{company_id}/bookings")
    def book(company_id: int, body: NewBooking, who: dict = Depends(member)):
        return {"id": desk.book_by_hand(company_id, body.service_id, body.start, body.name, body.phone, who["name"])}

    @app.post("/api/c/{company_id}/bookings/{number}/cancel")
    def cancel(company_id: int, number: int, who: dict = Depends(member)):
        desk.cancel_booking(company_id, number, who["name"])
        return {"ok": True}

    # ---------- settings ----------

    @app.get("/api/c/{company_id}/settings")
    def settings(company_id: int, _: dict = Depends(member)):
        with db.company(company_id) as t:
            calendars = [{k: x[k] for k in ("kind", "name", "problem")} for x in t.rows(d.calendars)]
            unsent = [m for m in t.rows(d.outbox) if m["status"] in ("no mail server", "failed")]
            return {**t.profile(), "services": t.rows(d.services), "facts": t.rows(d.facts), "spent_usd": d.spent(t), "url": desk.base_url,
                    "mail_ready": worker.mailer.url is not None, "unsent_mails": len(unsent),
                    "outside_ready": desk.outside.ready, "outside": calendars[0] if calendars else None}

    @app.put("/api/c/{company_id}/settings")
    def save_settings(company_id: int, body: Settings, who: dict = Depends(owner)):
        if body.timezone not in available_timezones():
            raise Refused("Unknown time zone.")
        check_hours(body.hours)
        values = body.model_dump(exclude={"services", "facts"}) | {"closed": check_closed(body.closed)}
        with db.company(company_id) as t:
            t.lock()
            before = t.profile()
            if before["demo_until"]:
                values["cap_usd"] = before["cap_usd"]
            for table, items in ((d.services, body.services), (d.facts, body.facts)):
                kept = [i.id for i in items if i.id is not None]
                t.remove(table, table.c.id.not_in(kept))
                for item in items:
                    row = item.model_dump(exclude={"id"})
                    if item.id is None:
                        t.add(table, **row)
                    else:
                        t.change(table, item.id, **row)
            t.c.execute(d.companies.update().where(d.companies.c.id == company_id).values(**values))
            desk.plan_summary(t)
            t.note(who["name"], "settings", changed=[k for k in values if values[k] != before[k]])
        return {"ok": True}

    @app.post("/api/c/{company_id}/outside/{kind}")
    def connect_outside(company_id: int, kind: CalendarKind, who: dict = Depends(owner)):
        """The address at Google or Microsoft where the owner allows access."""
        with db.company(company_id) as t:
            if t.profile()["demo_until"]:
                raise Refused("A demo cannot be connected to a real calendar.")
        if kind not in desk.outside.ready:
            raise Refused(f"{desk.outside.kinds[kind].name} is not set up on this server.")
        return {"url": desk.outside.address(kind, company_id, who["id"])}

    @app.get("/api/{kind}/back")
    def outside_back(kind: CalendarKind, state: str = "", code: str = "", who: dict = Depends(user)):
        """Google and Microsoft send the owner back here."""
        company_id = desk.outside.company_of(kind, state, who["id"])
        if company_id is None or auth.role_in(db, who["id"], company_id) != "owner":
            result = "failed"
        else:
            result = desk.outside.connect(kind, company_id, code, who["name"]) if code else "not_allowed"
        return RedirectResponse(f"/?{kind}={result}#/setup", 303)

    @app.delete("/api/c/{company_id}/outside")
    def disconnect_outside(company_id: int, who: dict = Depends(owner)):
        desk.outside.disconnect(company_id, who["name"])
        return {"ok": True}

    @app.get("/api/c/{company_id}/team")
    def team(company_id: int, _: dict = Depends(member)):
        with db.shared() as c:
            return [dict(r) for r in c.execute(sa.select(d.users.c.id, d.users.c.name, d.users.c.email, d.members.c.role)
                                               .join(d.members, d.members.c.user_id == d.users.c.id)
                                               .where(d.members.c.company_id == company_id).order_by(d.users.c.name)).mappings()]

    @app.post("/api/c/{company_id}/team")
    def add_teammate(company_id: int, body: Teammate, _: dict = Depends(owner)):
        with db.company(company_id) as t:
            if t.profile()["demo_until"]:
                raise Refused("A demo has no teammates.")
        password = secrets.token_urlsafe(12)
        user_id = create_user(db, body.name, body.email, password)
        with db.shared() as c:
            c.execute(d.members.insert().values(company_id=company_id, user_id=user_id, role="staff"))
        return {"password": password}

    def colleague(company_id: int, number: int) -> dict:
        """Someone an owner may manage: staff of this company, never another owner."""
        if auth.role_in(db, number, company_id) != "staff":
            raise HTTPException(404, "Not found.")
        with db.shared() as c:
            return dict(c.execute(sa.select(d.users.c.id, d.users.c.name).where(d.users.c.id == number)).mappings().one())

    @app.post("/api/c/{company_id}/team/{number}/password")
    def reset_password(company_id: int, number: int, who: dict = Depends(owner)):
        mate, password = colleague(company_id, number), secrets.token_urlsafe(12)
        auth.set_password(db, number, password)
        with db.company(company_id) as t:
            t.note(who["name"], "reset_password", of=mate["name"])
        return {"password": password}

    @app.delete("/api/c/{company_id}/team/{number}")
    def remove_teammate(company_id: int, number: int, who: dict = Depends(owner)):
        mate = colleague(company_id, number)
        with db.shared() as c:
            c.execute(d.members.delete().where(d.members.c.company_id == company_id, d.members.c.user_id == number))
            c.execute(d.sessions.delete().where(d.sessions.c.user_id == number))
            c.execute(d.users.delete().where(d.users.c.id == number, d.users.c.id.not_in(sa.select(d.members.c.user_id))))
        with db.company(company_id) as t:
            t.note(who["name"], "remove_teammate", of=mate["name"])
        return {"ok": True}

    @app.get("/api/c/{company_id}/log")
    def activity(company_id: int, _: dict = Depends(member)):
        with db.company(company_id) as t:
            return t.rows(d.log, order=[d.log.c.id.desc()], limit=200)

    # ---------- visitors ----------

    def company_by(slug: str) -> dict:
        with db.shared() as c:
            row = c.execute(sa.select(d.companies.c.id, d.companies.c.name, d.companies.c.language, d.companies.c.privacy_url, d.companies.c.demo_until, d.companies.c.demo_source).where(d.companies.c.slug == slug)).mappings().first()
        if row is None:
            raise HTTPException(404, "Not found.")
        return dict(row)

    def limited(limit: auth.RateLimit, key: str) -> None:
        if not limit.allows(key):
            raise HTTPException(429, "That was a bit fast. Please wait a moment.")

    def count_message(company: dict, body: Message) -> None:
        """How many visitors of the demo tried the chat, and how. Never who, or what they wrote."""
        if not demos or not company["demo_until"]:
            return
        with db.company(company["id"]) as t:
            first = not t.rows(d.log, d.log.c.action == "tried")
            if first:
                t.note("visitor", "tried")
        for what in (["tried"] if first else []) + ["clicked" if body.ready else "typed"]:
            db.count(company["demo_source"], what)

    def visitor(slug: str, request: Request) -> tuple[int, int]:
        company_id = company_by(slug)["id"]
        return company_id, desk.conversation_of(company_id, request.headers.get("authorization", "").removeprefix("Bearer "))

    @app.get("/api/public/{slug}")
    def hello(slug: str):
        company = company_by(slug)
        return {k: company[k] for k in ("name", "language", "privacy_url")} | {"ready": desk.offers(company["id"]), "demo": bool(company["demo_until"])}

    @app.post("/api/public/{slug}/chats")
    def new_chat(slug: str, body: Message, request: Request):
        company = company_by(slug)
        limited(new_chats, address(request))
        number = desk.start(company["id"], body.text)
        count_message(company, body)
        return {"token": desk.token(company["id"], number)}

    @app.options("/api/public/{slug}/leads")
    def leads_preflight(slug: str):
        return Response(status_code=204)

    @app.post("/api/public/{slug}/leads")
    def new_lead(slug: str, body: Lead, request: Request):
        """For a contact form on the company's website. The answer goes out by email."""
        company_id = company_by(slug)["id"]
        limited(new_chats, address(request))
        if not EMAIL.fullmatch(body.email.strip()):
            raise HTTPException(422, "Please enter an email address.")
        number = desk.start(company_id, body.message, "form", body.name, body.email, body.phone)
        if inline:
            worker.answer_now(company_id, number)
        return {"ok": True}

    @app.get("/api/public/{slug}/chat")
    def read_chat(slug: str, request: Request):
        company_id, number = visitor(slug, request)
        ready = desk.offers(company_id, number)
        with db.company(company_id) as t:
            c = t.one(d.conversations, number)
            rows = t.rows(d.messages, d.messages.c.conversation_id == number, d.messages.c.author != "draft")
            waits = inline and c["status"] == "agent" and bool(rows) and rows[-1]["author"] == "visitor"
            due = waits and not t.rows(d.messages, d.messages.c.conversation_id == number, d.messages.c.author == "draft")
            typing = c["status"] == "agent" and t.profile()["mode"] == "live" and bool(rows) and rows[-1]["author"] == "visitor"
            return {"ready": ready, "handed_over": c["status"] != "agent", "typing": typing, "due": due, "with_team": not typing and rows[-1]["author"] == "visitor",
                    "messages": [{"id": m["id"], "author": m["author"], "text": m["text"], "name": m["detail"].get("name", "")} for m in rows]}

    @app.post("/api/public/{slug}/chat/answer")
    def answer_chat(slug: str, request: Request):
        company_id, number = visitor(slug, request)
        return {"worked": inline and worker.answer_now(company_id, number)}

    @app.post("/api/public/{slug}/chat")
    def write_chat(slug: str, body: Message, request: Request):
        company_id, number = visitor(slug, request)
        limited(chat_messages, f"{company_id}:{number}")
        desk.visitor_writes(company_id, number, body.text)
        count_message(company_by(slug), body)
        return {"ok": True}

    # ---------- calls ----------

    @app.post("/api/public/{slug}/calls")
    def new_call(slug: str, body: CallStart, request: Request):
        """The page asks for this after the visitor has read the notice and pressed the button."""
        company = company_by(slug)
        if not calls:
            raise HTTPException(404, "Not found.")
        limited(new_chats, address(request))
        if voice_code and not hmac.compare_digest(body.code.encode(), voice_code.encode()):
            raise HTTPException(403, "This link cannot start a call.")
        number, greeting = desk.start_call(company["id"])
        return {"agent": voice_agent, "greeting": greeting, "chat": desk.token(company["id"], number)}

    @app.post("/api/public/voice/v1")
    @app.post("/api/public/voice/v1/chat/completions")
    def heard(body: voice.Heard, request: Request):
        """ElevenLabs asks what to say next."""
        if not calls or not hmac.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {voice_key}".encode()):
            raise HTTPException(401, "Wrong password.")
        company = company_by(body.elevenlabs_extra_body.company)
        number = desk.conversation_of(company["id"], body.elevenlabs_extra_body.chat)
        said, silent = voice.spoken(body.messages)

        def think() -> str:
            if silent:
                return text("still_there", company["language"], call=True)
            try:
                desk.caller_says(company["id"], number, said)
                words = voice.wait_for(lambda: desk.answer_to_caller(company["id"], number), lambda: worker.answer_now(company["id"], number))
            except Refused as exc:
                return str(exc)
            except Exception:
                logging.getLogger(__name__).exception("call")
                words = None
            return words or text("sorry", company["language"], call=True)

        return StreamingResponse(voice.as_stream(think, text("hold_on", company["language"], call=True)), media_type="text/event-stream")

    # ---------- pages ----------

    @app.get("/healthz")
    def health():
        with db.shared() as c:
            c.execute(sa.text("SELECT 1"))
        return {"ok": True, "time": datetime.now(UTC).isoformat()}

    @app.get("/chat/{slug}")
    def chat_page(slug: str):
        company_by(slug)
        return FileResponse(WEB / "chat.html")

    @app.get("/call")
    def any_call_page():
        """For whoever is signed in. The page opens a demo first where nobody is, if this server offers demos."""
        if not calls:
            raise HTTPException(404, "Not found.")
        return FileResponse(WEB / "call.html")

    @app.get("/call/{slug}")
    def call_page(slug: str):
        company_by(slug)
        if not calls:
            raise HTTPException(404, "Not found.")
        return FileResponse(WEB / "call.html")

    @app.get("/widget.js")
    def widget():
        return FileResponse(WEB / "widget.js", media_type="text/javascript")

    @app.get("/")
    def home():
        return FileResponse(WEB / "app" / "index.html")

    app.mount("/web", StaticFiles(directory=WEB))
    return app
