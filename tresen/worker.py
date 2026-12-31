"""Background work: answering, follow-ups and email. The jobs live in the database, so a restart loses nothing."""

from __future__ import annotations

import logging
import smtplib
import ssl
import threading
from datetime import timedelta
from email.message import EmailMessage
from functools import partial
from urllib.parse import unquote, urlsplit

import sqlalchemy as sa

from . import db as d
from .db import Database, NotFound
from .desk import Desk

log = logging.getLogger(__name__)
MAX_TRIES = 5
TIDY_EVERY = 3600  # seconds


class Mailer:
    """smtp://user:password@host:587 (STARTTLS) or smtps://user:password@host:465."""

    def __init__(self, url: str | None, sender: str):
        self.url, self.sender = urlsplit(url) if url else None, sender

    def send(self, to: str, subject: str, text: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self.sender, to, subject
        message.set_content(text)
        secure = self.url.scheme == "smtps"
        checked = ssl.create_default_context()  # smtplib does not check the server's certificate by itself
        address = self.url.hostname, self.url.port or (465 if secure else 587)
        with smtplib.SMTP_SSL(*address, timeout=20, context=checked) if secure else smtplib.SMTP(*address, timeout=20) as server:
            if not secure and self.url.hostname not in ("localhost", "127.0.0.1", "mail"):
                server.starttls(context=checked)
            if self.url.username:
                server.login(unquote(self.url.username), unquote(self.url.password or ""))
            server.send_message(message)


class Worker:
    def __init__(self, db: Database, desk: Desk, mailer: Mailer, threads: int = 4):
        self.db, self.desk, self.mailer = db, desk, mailer
        self.stopping = threading.Event()
        self.threads = [threading.Thread(target=self._loop, daemon=True) for _ in range(threads)]
        self.threads.append(threading.Thread(target=self._tidy_loop, daemon=True))

    def start(self) -> None:
        for thread in self.threads:
            thread.start()

    def stop(self) -> None:
        self.stopping.set()
        for thread in self.threads:
            thread.join(timeout=5)

    def _loop(self) -> None:
        while not self.stopping.is_set():
            try:
                worked = self.run_once()
            except Exception:
                log.exception("worker")
                worked = False
            if not worked:
                self.stopping.wait(0.5)

    def _tidy_loop(self) -> None:
        while not self.stopping.is_set():
            try:
                self.tidy()
            except Exception:
                log.exception("tidy")
            self.stopping.wait(TIDY_EVERY)

    def tidy(self) -> None:
        """Erase what is past its date, and compare calendars. One company's trouble must not keep the others' data."""
        with self.db.shared() as c:
            limited = c.scalars(sa.select(d.companies.c.id).where(d.companies.c.keep_days > 0)).all()
            real = c.scalars(sa.select(d.companies.c.id).where(d.companies.c.demo_until == "")).all() if self.desk.outside.ready else []
        for task in [self.db.erase_old_demos, *(partial(self.desk.forget_old_contacts, i) for i in limited), *(partial(self.desk.outside.refresh, i) for i in real)]:
            try:
                task()
            except Exception:
                log.exception("tidy")

    def answer_now(self, company_id: int, conversation_id: int) -> bool:
        """For hosts without background work: the visitor's own request does the job."""
        return self.run_once(d.jobs.c.company_id == company_id, d.jobs.c.kind == "answer", d.jobs.c.ref == conversation_id)

    def run_once(self, *which) -> bool:
        job = self.db.claim(*which)
        if job is None:
            return False
        try:
            {"answer": self.desk.answer, "followup": self.desk.follow_up, "mail": self._mail, "summary": self._summary, "calendar": self.desk.outside.write}[job["kind"]](job["company_id"], job["ref"])
        except NotFound:
            self.db.finish(job)  # deleted meanwhile
        except Exception:
            log.exception("job %s failed (try %s)", job["kind"], job["tries"])
            if job["tries"] >= MAX_TRIES:
                self._give_up(job)
                self.db.finish(job)
            else:
                self.db.finish(job, retry_in=timedelta(seconds=10 * 2 ** job["tries"]))
        else:
            self.db.finish(job)
        return True

    def _mail(self, company_id: int, mail_id: int) -> None:
        with self.db.company(company_id) as t:
            mail, demo = t.one(d.outbox, mail_id), t.profile()["demo_until"]
        if mail["status"] == "sent":
            return
        if demo:
            status = "demo"  # a public demo must not send mail to strangers
        elif self.mailer.url is None:
            status = "no mail server"
        else:
            self.mailer.send(mail["to"], mail["subject"], mail["text"])
            status = "sent"
        with self.db.company(company_id) as t:
            t.change(d.outbox, mail_id, status=status)

    def _summary(self, company_id: int, user_id: int) -> None:
        self.desk.send_summary(company_id, user_id, self.mailer.send if self.mailer.url else None)

    def _give_up(self, job: dict) -> None:
        """Nobody should wait for an answer that will not come."""
        with self.db.company(job["company_id"]) as t:
            if job["kind"] == "answer":
                t.change(d.conversations, job["ref"], status="waiting", reason="The agent failed. Please answer yourself.")
            elif job["kind"] == "mail":
                t.change(d.outbox, job["ref"], status="failed")
            elif job["kind"] == "summary":
                self.desk.plan_summary(t, job["ref"])  # tomorrow is another day
