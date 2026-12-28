import json
import os
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from tresen import db as d
from tresen import demo
from tresen.app import create_app, create_company, create_user
from tresen.db import Database
from tresen.desk import Desk
from tresen.gateway import Gateway, Reply

MONDAY = datetime(2027, 1, 11, 9, 0, tzinfo=UTC)  # 10:00 in Hamburg. The workshop is closed on Mondays.
EMPTY = {"language": "en", "move": "reply", "service_id": None, "booking_id": None, "calculation": [], "from_date": None, "to_date": None, "start": None, "name": None, "email": None,
         "phone": None, "reply": None, "states_company_facts": False, "sources": [], "reason": None}


class Script(Gateway):
    """Plays prepared moves instead of calling a model."""

    def __init__(self):
        self.moves, self.asked, self.before = [], [], None

    def plan(self, *moves):
        self.moves += [m if isinstance(m, Exception) else {**EMPTY, **m} for m in moves]

    def complete(self, messages, schema_name, schema, model=None):
        self.asked.append([dict(m) for m in messages])
        if self.before:
            hook, self.before = self.before, None
            hook()
        move = self.moves.pop(0)
        if isinstance(move, Exception):
            raise move
        return Reply(json.dumps(move), "script", 0.001, 5)


class Clock:
    at = MONDAY

    def __call__(self):
        return self.at

    def pass_(self, **time):
        self.at += timedelta(**time)


@pytest.fixture
def db(tmp_path):
    url = os.environ.get("TRESEN_TEST_DB")
    if url:
        engine = sa.create_engine(url)
        d.meta.drop_all(engine)
        engine.dispose()
    made = Database(url or f"sqlite:///{tmp_path}/test.db")
    yield made
    made.engine.dispose()


@pytest.fixture
def script():
    return Script()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def desk(db, script, clock):
    return Desk(db, "script", "test-secret", clock=clock, gateway=lambda _: script)


@pytest.fixture
def shop(db):
    """The id of a live company with an owner."""
    owner = create_user(db, "Mara", "mara@radwerk.example", "a long password")
    company_id = create_company(db, owner_id=owner, **demo.COMPANY, mode="live")
    demo.fill(db, company_id)
    return company_id


@pytest.fixture
def services(db, shop):
    with db.company(shop) as t:
        return {s["name"]: s["id"] for s in t.rows(d.services)}


@pytest.fixture
def client(db, desk):
    with TestClient(create_app(db, desk, work=False), headers={"x-tresen": "1"}) as c:
        yield c


def rows(db, company_id, table):
    with db.company(company_id) as t:
        return t.rows(table)
