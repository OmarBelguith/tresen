"""All storage. SQLite by default, Postgres through TRESEN_DB.

Company data is reached only through `Database.company(id)`. Every query it
builds is limited to that company, and on Postgres the database enforces the
same limit itself (row-level security), so a forgotten filter returns nothing
instead of another company's customers.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa

from .gateway import CapReached

meta = sa.MetaData()
Text, Int, Bool, Json = sa.String, sa.Integer, sa.Boolean, sa.JSON


def _id() -> sa.Column:
    return sa.Column("id", Int, primary_key=True)


def _company() -> sa.Column:
    return sa.Column("company_id", sa.ForeignKey("companies.id"), nullable=False, index=True)


def col(name: str, kind=Text, default: Any = None, **options) -> sa.Column:
    return sa.Column(name, kind, nullable=default is None, default=default, **options)


# ---------- shared by all companies: who exists, who may sign in, what is due ----------

companies = sa.Table(
    "companies", meta, _id(), sa.Column("slug", Text, unique=True, nullable=False), sa.Column("name", Text, nullable=False),
    col("about", default=""), col("timezone", default="Europe/Berlin"), col("hours", Json, {}), col("closed", Json, []), col("parallel", Int, 1),
    col("notice_hours", Int, 2), col("mode", default="draft"), col("followup_hours", Int, 0), col("summary_at", default=""), col("cap_usd", sa.Float, 5.0),
    col("demo_until", default=""), col("demo_source", default=""),  # a throwaway company of the public demo, and which link led to it
    col("language", default="en"), col("privacy_url", default=""), col("keep_days", Int, 0),  # 0: until someone erases them
    sa.Column("created_at", Text, nullable=False))
users = sa.Table(
    "users", meta, _id(), sa.Column("email", Text, unique=True, nullable=False), sa.Column("name", Text, nullable=False),
    sa.Column("password", Text, nullable=False))
members = sa.Table(
    "members", meta, sa.Column("company_id", sa.ForeignKey("companies.id"), primary_key=True),
    sa.Column("user_id", sa.ForeignKey("users.id"), primary_key=True), sa.Column("role", Text, nullable=False))
sessions = sa.Table(
    "sessions", meta, sa.Column("token_hash", Text, primary_key=True), sa.Column("user_id", sa.ForeignKey("users.id"), nullable=False),
    sa.Column("until", Text, nullable=False))
jobs = sa.Table(  # ids only, never content
    "jobs", meta, _id(), _company(), sa.Column("kind", Text, nullable=False), sa.Column("ref", Int, nullable=False),
    sa.Column("due_at", Text, nullable=False, index=True), col("tries", Int, 0),
    sa.UniqueConstraint("company_id", "kind", "ref"))

demo_days = sa.Table("demo_days", meta, sa.Column("day", Text, primary_key=True), sa.Column("usd", sa.Float, nullable=False))  # model costs of all demos together

demo_counts = sa.Table(  # how the public demo is used: numbers only, nothing about anyone
    "demo_counts", meta, sa.Column("day", Text, primary_key=True), sa.Column("source", Text, primary_key=True), sa.Column("what", Text, primary_key=True),
    sa.Column("n", Int, nullable=False))

# ---------- one company's data ----------

services = sa.Table(
    "services", meta, _id(), _company(), sa.Column("name", Text, nullable=False), sa.Column("minutes", Int, nullable=False),
    col("price", default=""), col("details", default=""))
facts = sa.Table("facts", meta, _id(), _company(), sa.Column("title", Text, nullable=False), sa.Column("text", Text, nullable=False))
contacts = sa.Table(
    "contacts", meta, _id(), _company(), col("name", default=""), col("email", default=""), col("phone", default=""),
    col("stage", default="new"), col("notes", default=""), col("source", default=""), sa.Column("created_at", Text, nullable=False))
conversations = sa.Table(
    "conversations", meta, _id(), _company(), sa.Column("contact_id", sa.ForeignKey("contacts.id"), nullable=False, index=True),
    sa.Column("channel", Text, nullable=False),  # chat, form or call
    col("status", default="agent"),  # agent, waiting (for a person), person, closed
    col("reason", default=""), col("language", default="en"), col("followed_up", Bool, False), col("cost_usd", sa.Float, 0.0),
    sa.Column("updated_at", Text, nullable=False))
messages = sa.Table(
    "messages", meta, _id(), _company(), sa.Column("conversation_id", sa.ForeignKey("conversations.id"), nullable=False, index=True),
    sa.Column("author", Text, nullable=False),  # visitor, agent, person, draft
    sa.Column("text", Text, nullable=False), col("detail", Json, {}), sa.Column("at", Text, nullable=False))
bookings = sa.Table(
    "bookings", meta, _id(), _company(), sa.Column("contact_id", sa.ForeignKey("contacts.id"), nullable=False),
    sa.Column("conversation_id", sa.ForeignKey("conversations.id")), sa.Column("service_id", Int, nullable=False),
    sa.Column("service", Text, nullable=False), sa.Column("start", Text, nullable=False, index=True), sa.Column("end", Text, nullable=False),
    col("status", default="booked"), sa.Column("made_by", Text, nullable=False))
outbox = sa.Table(
    "outbox", meta, _id(), _company(), sa.Column("contact_id", sa.ForeignKey("contacts.id"), nullable=False),
    sa.Column("to", Text, nullable=False), sa.Column("subject", Text, nullable=False), sa.Column("text", Text, nullable=False),
    col("status", default="waiting"), sa.Column("at", Text, nullable=False))
spending = sa.Table(
    "spending", meta, _id(), _company(), sa.Column("month", Text, nullable=False, index=True), sa.Column("usd", sa.Float, nullable=False),
    col("settled", Bool, False))
calendars = sa.Table(  # a company's calendar at Google or Microsoft, at most one
    "calendars", meta, _id(), sa.Column("company_id", sa.ForeignKey("companies.id"), nullable=False, unique=True), sa.Column("token", Text, nullable=False),  # encrypted
    col("kind", default="google"), col("name", default=""), col("busy", Json, []),  # [start, end, whole day], without titles
    col("read_at", default=""), col("tried_at", default=""), col("problem", default=""))
log = sa.Table(
    "log", meta, _id(), _company(), sa.Column("at", Text, nullable=False), sa.Column("actor", Text, nullable=False),
    sa.Column("action", Text, nullable=False), col("detail", Json, {}))

PRIVATE = (services, facts, contacts, conversations, messages, bookings, outbox, spending, calendars, log)


def now() -> datetime:
    return datetime.now(UTC)


def iso(at: datetime) -> str:
    """UTC, always the same length, so that text order is time order."""
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse(text: str) -> datetime:
    return datetime.fromisoformat(text)


class NotFound(LookupError):
    """No such row in this company."""


class UnsafeDatabaseRole(RuntimeError):
    """This Postgres role skips row-level security, so companies would be separated by code alone."""


class Company:
    """One company's rows, inside one transaction."""

    def __init__(self, connection: sa.Connection, company_id: int):
        self.c = connection
        self.id = company_id

    def rows(self, table: sa.Table, *where, order=None, limit: int | None = None) -> list[dict]:
        query = sa.select(table).where(table.c.company_id == self.id, *where).order_by(*(order or [table.c.id])).limit(limit)
        return [dict(r) for r in self.c.execute(query).mappings()]

    def one(self, table: sa.Table, row_id: int) -> dict:
        found = self.rows(table, table.c.id == row_id)
        if not found:
            raise NotFound(table.name)
        return found[0]

    def add(self, table: sa.Table, **values) -> int:
        return self.c.execute(table.insert().values(company_id=self.id, **values)).inserted_primary_key[0]

    def change(self, table: sa.Table, row_id: int, **values) -> None:
        self.one(table, row_id)
        self.c.execute(table.update().where(table.c.company_id == self.id, table.c.id == row_id).values(**values))

    def remove(self, table: sa.Table, *where) -> None:
        self.c.execute(table.delete().where(table.c.company_id == self.id, *where))

    def profile(self) -> dict:
        return dict(self.c.execute(sa.select(companies).where(companies.c.id == self.id)).mappings().one())

    def lock(self) -> None:
        """One at a time per company: bookings and budgets are read, then written. SQLite writers already queue."""
        if self.c.dialect.name == "postgresql":
            self.c.execute(sa.text("SELECT pg_advisory_xact_lock(:id)"), {"id": self.id})

    def note(self, actor: str, action: str, **detail) -> None:
        self.add(log, at=iso(now()), actor=actor, action=action, detail=detail)

    def schedule(self, kind: str, ref: int, due: datetime) -> None:
        """At most one job per thing. A new date replaces the old one."""
        self.unschedule(kind, ref)
        self.c.execute(jobs.insert().values(company_id=self.id, kind=kind, ref=ref, due_at=iso(due)))

    def unschedule(self, kind: str, ref: int) -> None:
        self.c.execute(jobs.delete().where(jobs.c.company_id == self.id, jobs.c.kind == kind, jobs.c.ref == ref))


class Database:
    demo_usd = 0.0  # what all demos together may spend on models in a day (UTC)

    def __init__(self, url: str = "sqlite:///tresen.db"):
        options: dict[str, Any] = {}
        if url in ("sqlite://", "sqlite:///:memory:"):
            options = {"poolclass": sa.pool.StaticPool, "connect_args": {"check_same_thread": False}}
        elif url.startswith("postgresql"):
            options = {"pool_pre_ping": True, "connect_args": {"prepare_threshold": None}}  # connection poolers do not keep prepared statements
        self.engine = sa.create_engine(url, **options)
        self.postgres = self.engine.dialect.name == "postgresql"
        if not self.postgres:
            @sa.event.listens_for(self.engine, "connect")
            def _pragmas(connection, _):
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("PRAGMA busy_timeout=10000")
                connection.execute("PRAGMA foreign_keys=ON")
                connection.isolation_level = None  # SQLAlchemy sends BEGIN itself, below

            @sa.event.listens_for(self.engine, "begin")
            def _begin(connection):
                connection.exec_driver_sql("BEGIN IMMEDIATE")
        with self.engine.begin() as c:
            if self.postgres:
                c.execute(sa.text("SELECT pg_advisory_xact_lock(0)"))  # two servers starting together
            meta.create_all(c)
            self._add_new_columns(c)
            if self.postgres:
                self._separate_companies(c)

    def _add_new_columns(self, c: sa.Connection) -> None:
        """A database made by an older version gets the columns it lacks. They have a default, so the older version keeps working too."""
        there = sa.inspect(c).get_multi_columns()
        for table in meta.sorted_tables:
            names = {x["name"] for x in there[(None, table.name)]}
            for column in table.columns:
                if column.name not in names:
                    kind = column.type.compile(self.engine.dialect)
                    default = sa.literal(column.default.arg, column.type).compile(self.engine, compile_kwargs={"literal_binds": True})
                    c.execute(sa.text(f'ALTER TABLE {table.name} ADD COLUMN "{column.name}" {kind} NOT NULL DEFAULT {default}'))

    def _separate_companies(self, c: sa.Connection) -> None:
        if c.scalar(sa.text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")):
            raise UnsafeDatabaseRole("Connect as a Postgres role that is neither superuser nor BYPASSRLS. See scripts/postgres-init.sh.")
        done = set(c.scalars(sa.text("SELECT tablename FROM pg_policies WHERE policyname = 'own_company' AND schemaname = current_schema()")))
        for table in PRIVATE:
            if table.name in done:
                continue
            c.execute(sa.text(f"ALTER TABLE {table.name} ENABLE ROW LEVEL SECURITY"))
            c.execute(sa.text(f"ALTER TABLE {table.name} FORCE ROW LEVEL SECURITY"))  # the owner too, which is us
            c.execute(sa.text(f"CREATE POLICY own_company ON {table.name} "
                              "USING (company_id = NULLIF(current_setting('tresen.company', true), '')::int)"))

    @contextmanager
    def shared(self) -> Iterator[sa.Connection]:
        """For sign-in, companies and jobs. On Postgres it cannot see any company's data."""
        with self.engine.begin() as c:
            yield c

    @contextmanager
    def company(self, company_id: int) -> Iterator[Company]:
        with self.engine.begin() as c:
            if self.postgres:
                c.execute(sa.text("SELECT set_config('tresen.company', :id, true)"), {"id": str(int(company_id))})
            yield Company(c, company_id)

    def count(self, source: str, what: str) -> None:
        with self.shared() as c:
            c.execute(sa.text("INSERT INTO demo_counts (day, source, what, n) VALUES (:day, :source, :what, 1) "
                              "ON CONFLICT (day, source, what) DO UPDATE SET n = demo_counts.n + 1"), {"day": iso(now())[:10], "source": source, "what": what})

    def erase_old_demos(self, at_most: int = 20) -> None:
        """A few at a time, because a visitor waits for it."""
        with self.shared() as c:
            old = c.scalars(sa.select(companies.c.id).where(companies.c.demo_until != "", companies.c.demo_until < iso(now())).order_by(companies.c.demo_until).limit(at_most)).all()
        for company_id in old:
            with self.company(company_id) as t:
                people = t.c.scalars(sa.select(members.c.user_id).where(members.c.company_id == company_id)).all()
                for table in (messages, bookings, outbox, conversations, contacts, services, facts, spending, calendars, log, jobs, members):
                    t.c.execute(table.delete().where(table.c.company_id == company_id))
                t.c.execute(companies.delete().where(companies.c.id == company_id))
                t.c.execute(sessions.delete().where(sessions.c.user_id.in_(people)))
                t.c.execute(users.delete().where(users.c.id.in_(people)))

    # ---------- jobs ----------

    def claim(self, *which, lease: timedelta = timedelta(minutes=5)) -> dict | None:
        """Take the next due job, or the next one of `which`. If this process dies, the job is due again after the lease."""
        with self.shared() as c:
            job = c.execute(sa.select(jobs).where(jobs.c.due_at <= iso(now()), *which).order_by(jobs.c.due_at).limit(1)
                            .with_for_update(skip_locked=True)).mappings().first()
            if job is None:
                return None
            leased = iso(now() + lease)
            c.execute(jobs.update().where(jobs.c.id == job["id"]).values(due_at=leased, tries=job["tries"] + 1))
            return {**job, "due_at": leased, "tries": job["tries"] + 1}

    def finish(self, job: dict, retry_in: timedelta | None = None) -> None:
        """Rescheduling replaces a job's row, so a job that came in again meanwhile is left alone."""
        with self.shared() as c:
            mine = jobs.c.id == job["id"], jobs.c.due_at == job["due_at"]
            if retry_in is None:
                c.execute(jobs.delete().where(*mine))
            else:
                c.execute(jobs.update().where(*mine).values(due_at=iso(now() + retry_in)))


def with_own_role(admin_url: str, secret: str) -> str:
    """Hosted databases hand out an owner role that skips row-level security. This makes a role that cannot, and returns its address."""
    admin = sa.make_url(admin_url).set(drivername="postgresql+psycopg")
    password = hmac.new(secret.encode(), b"database role", hashlib.sha256).hexdigest()
    mine = admin.set(username="tresen_app", password=password)
    try:
        engine = sa.create_engine(mine, poolclass=sa.pool.NullPool)
        with engine.connect():
            return mine.render_as_string(hide_password=False)
    except sa.exc.OperationalError:
        pass  # first start, or the secret has changed
    with sa.create_engine(admin, poolclass=sa.pool.NullPool).begin() as c:
        c.execute(sa.text("SELECT pg_advisory_xact_lock(0)"))
        verb = "ALTER" if c.scalar(sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'tresen_app'")) else "CREATE"
        c.execute(sa.text(f"{verb} ROLE tresen_app LOGIN PASSWORD '{password}'"))  # hex only
        c.execute(sa.text("CREATE SCHEMA IF NOT EXISTS tresen"))
        c.execute(sa.text("GRANT ALL ON SCHEMA tresen TO tresen_app"))
        c.execute(sa.text("ALTER ROLE tresen_app SET search_path = tresen"))
    return mine.render_as_string(hide_password=False)


class CompanyBudget:
    """The monthly limit on model costs for one company. All demos together also have a limit per day."""

    def __init__(self, db: Database, company_id: int):
        self.db, self.company_id = db, company_id

    def reserve(self, usd: float) -> int:
        with self.db.company(self.company_id) as t:
            t.lock()
            company = t.profile()
            if spent(t) + usd > company["cap_usd"]:
                raise CapReached
            if company["demo_until"]:
                today = {"day": iso(now())[:10]}
                t.c.execute(sa.text("INSERT INTO demo_days (day, usd) VALUES (:day, 0) ON CONFLICT DO NOTHING"), today)
                room = demo_days.c.day == today["day"], demo_days.c.usd + usd <= self.db.demo_usd
                if not t.c.execute(demo_days.update().where(*room).values(usd=demo_days.c.usd + usd)).rowcount:
                    raise CapReached
            return t.add(spending, month=iso(now())[:7], usd=usd)

    def settle(self, reservation: int, usd: float) -> None:
        with self.db.company(self.company_id) as t:
            unused = t.one(spending, reservation)["usd"] - usd
            t.change(spending, reservation, usd=usd, settled=True)
            if t.profile()["demo_until"]:
                t.c.execute(demo_days.update().where(demo_days.c.day == iso(now())[:10]).values(usd=demo_days.c.usd - unused))


def spent(t: Company) -> float:
    return sum(r["usd"] for r in t.rows(spending, spending.c.month == iso(now())[:7]))


