"""Passwords, sign-in sessions and rate limits."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

import sqlalchemy as sa

from . import db as d
from .db import Database, iso, now

SESSION = timedelta(days=14)
MIN_PASSWORD = 10


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return base64.b64encode(salt + _scrypt(password, salt)).decode()


def check_password(password: str, stored: str) -> bool:
    raw = base64.b64decode(stored)
    return hmac.compare_digest(raw[16:], _scrypt(password, raw[:16]))


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=5, maxmem=64 * 1024 * 1024)


_NOBODY = hash_password(secrets.token_hex(16))  # an unknown email takes as long as a wrong password


def sign_in(db: Database, email: str, password: str) -> str | None:
    with db.shared() as c:
        user = c.execute(sa.select(d.users).where(d.users.c.email == email.strip().lower())).mappings().first()
    if not check_password(password, user["password"] if user else _NOBODY) or user is None:
        return None
    return open_session(db, user["id"])


def open_session(db: Database, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with db.shared() as c:
        c.execute(d.sessions.delete().where(d.sessions.c.until < iso(now())))
        c.execute(d.sessions.insert().values(token_hash=_hash(token), user_id=user_id, until=iso(now() + SESSION)))
    return token


def close_session(db: Database, token: str) -> None:
    with db.shared() as c:
        c.execute(d.sessions.delete().where(d.sessions.c.token_hash == _hash(token)))


def set_password(db: Database, user_id: int, password: str, keep: str = "") -> None:
    """Signs the person out everywhere, except in the session `keep`."""
    with db.shared() as c:
        c.execute(d.users.update().where(d.users.c.id == user_id).values(password=hash_password(password)))
        c.execute(d.sessions.delete().where(d.sessions.c.user_id == user_id, d.sessions.c.token_hash != _hash(keep)))


def user_of(db: Database, token: str) -> dict | None:
    with db.shared() as c:
        row = c.execute(sa.select(d.users.c.id, d.users.c.name, d.users.c.email).join(d.sessions, d.sessions.c.user_id == d.users.c.id)
                        .where(d.sessions.c.token_hash == _hash(token), d.sessions.c.until > iso(now()))).mappings().first()
        return dict(row) if row else None


def role_in(db: Database, user_id: int, company_id: int) -> str | None:
    with db.shared() as c:
        return c.scalar(sa.select(d.members.c.role).where(d.members.c.user_id == user_id, d.members.c.company_id == company_id))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class RateLimit:
    """Counts in this process. Run several processes and each one counts for itself."""

    def __init__(self, times: int, seconds: int):
        self.times, self.seconds = times, seconds
        self.seen: dict[str, deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def allows(self, key: str) -> bool:
        with self.lock:
            at = time.monotonic()
            if len(self.seen) > 10_000:
                self.seen = defaultdict(deque, {k: v for k, v in self.seen.items() if v and v[-1] > at - self.seconds})
            times = self.seen[key]
            while times and times[0] <= at - self.seconds:
                times.popleft()
            if len(times) >= self.times:
                return False
            times.append(at)
            return True
