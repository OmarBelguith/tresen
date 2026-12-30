"""What the team writes to one customer can become an answer for all, once the owner says so."""

import pytest

from tresen import db as d
from tresen.app import create_user
from tresen.desk import MAX_FACTS

from .conftest import rows


@pytest.fixture
def answered(desk, shop, script):
    """Someone asked what the agent does not know, and a colleague has answered. Returns the conversation and that message."""
    script.plan({"move": "hand_over", "reason": "Not covered."})
    number = desk.start(shop, "Do you also repair cargo bikes? I am Tim Koch, tim@mail.example, 0170 1234567")
    desk.answer(shop, number)
    desk.person_writes(shop, number, "Mara", "Yes, up to 60 kg. That is 85 euros, Tim Koch.")
    with desk.db.company(shop) as t:
        t.change(d.contacts, t.one(d.conversations, number)["contact_id"], name="Tim Koch")
        return number, t.rows(d.messages, d.messages.c.author == "person")[-1]["id"]


def signed_in(client, email="mara@radwerk.example"):
    assert client.post("/api/signin", json={"email": email, "password": "a long password"}).status_code == 200


def teach(client, shop, answered, title="Cargo bikes", text="We repair cargo bikes up to 60 kg. That is 85 euros.", **more):
    number, message = answered
    return client.post(f"/api/c/{shop}/conversations/{number}/learn", json={"message": message, "title": title, "text": text, **more})


def test_the_next_visitor_gets_the_answer(client, db, desk, shop, script, answered):
    signed_in(client)
    before = len(rows(db, shop, d.facts))
    reply = {"reply": "Yes, up to 60 kg, for 85 euros.", "states_company_facts": True}
    script.plan(*[{**reply, "sources": ["ABOUT"]}] * 3)  # nobody has told the agent this price
    second = desk.start(shop, "Do you repair cargo bikes?")
    desk.answer(shop, second)
    assert "85" not in rows(db, shop, d.messages)[-1]["text"]

    assert teach(client, shop, answered).status_code == 200
    fact = rows(db, shop, d.facts)[-1]
    assert (fact["title"], len(rows(db, shop, d.facts))) == ("Cargo bikes", before + 1)
    seen = client.get(f"/api/c/{shop}/conversations/{answered[0]}").json()
    assert seen["messages"][-1]["detail"] == {"name": "Mara", "fact": fact["id"]} and f"F{fact['id']}" in seen["facts"]
    assert [x["actor"] for x in rows(db, shop, d.log) if x["action"] == "learn"] == ["Mara"]

    script.plan({**reply, "sources": [f"F{fact['id']}"]})
    third = desk.start(shop, "Do you repair cargo bikes?")
    desk.answer(shop, third)
    assert rows(db, shop, d.messages)[-1]["text"] == reply["reply"]


def test_nothing_is_learnt_by_itself(db, desk, shop, answered):
    assert not any("60 kg" in f["text"] for f in rows(db, shop, d.facts))


@pytest.mark.parametrize("words", ["Yes, up to 60 kg, Tim Koch.", "Write to TIM@mail.example", "We called you at 0170-123 45 67."])
def test_the_customer_is_not_in_the_answer(client, db, shop, answered, words):
    signed_in(client)
    for given in ({"text": words}, {"title": words}):
        refused = teach(client, shop, answered, **given)
        assert refused.status_code == 409 and "customer's name" in refused.json()["detail"]
    assert teach(client, shop, answered, text="Time slots are 170 minutes.").status_code == 200  # only looks a little like it


def test_what_is_refused(client, db, desk, shop, answered):
    signed_in(client)
    number, message = answered
    taken = rows(db, shop, d.facts)[0]["title"]
    assert "already an answer" in teach(client, shop, answered, title=taken.upper()).json()["detail"]
    assert "both fields" in teach(client, shop, answered, title=" ").json()["detail"]
    theirs = rows(db, shop, d.messages)[-2 if rows(db, shop, d.messages)[-1]["author"] == "person" else -1]["id"]
    assert "your team wrote" in teach(client, shop, (number, theirs)).json()["detail"]
    other = desk.start(shop, "Hello")
    assert "your team wrote" in teach(client, shop, (other, message)).json()["detail"]
    with db.company(shop) as t:
        for i in range(MAX_FACTS - len(t.rows(d.facts))):
            t.add(d.facts, title=f"Topic {i}", text="x")
    assert "room for 100" in teach(client, shop, answered).json()["detail"]


def test_only_an_owner_teaches(client, db, shop, answered):
    create_user(db, "Eve", "eve@other.example", "a long password")
    signed_in(client, "eve@other.example")
    assert teach(client, shop, answered).status_code in (403, 404)
    signed_in(client)
    client.post(f"/api/c/{shop}/team", json={"name": "Jo", "email": "jo@radwerk.example"})
    with db.shared() as c:
        jo, mara = (c.execute(d.users.select().where(d.users.c.email == f"{x}@radwerk.example")).mappings().one() for x in ("jo", "mara"))
        c.execute(d.users.update().where(d.users.c.id == jo["id"]).values(password=mara["password"]))
    signed_in(client, "jo@radwerk.example")
    assert client.get(f"/api/c/{shop}/settings").status_code == 200 and teach(client, shop, answered).status_code == 403
