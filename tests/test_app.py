import os

import pytest
from fastapi.testclient import TestClient

from tests.conftest import rows
from tresen import db as d
from tresen import demo
from tresen.app import create_app, create_company, create_user
from tresen.db import Database, with_own_role
from tresen.worker import Mailer, Worker

PASSWORD = "a long password"


def sign_in(client, email="mara@radwerk.example"):
    assert client.post("/api/signin", json={"email": email, "password": PASSWORD}).status_code == 200


@pytest.fixture
def rival(db):
    owner = create_user(db, "Rolf", "rolf@rival.example", PASSWORD)
    return create_company(db, "Rival", owner)


def test_first_start_creates_the_owner_then_closes_the_door(client):
    form = {"email": "a@b.example", "password": PASSWORD, "name": "A", "company": "Bäckerei Süß"}
    assert client.get("/api/start").json() == {"signup": True, "demo": False}
    assert client.post("/api/signup", json=form).status_code == 200
    assert client.get("/api/me").json()["companies"][0]["slug"] == "baeckerei-suess"
    assert client.post("/api/signup", json={**form, "email": "c@d.example"}).status_code == 403


def test_a_hosted_service_lets_every_company_sign_up(db, desk):
    with TestClient(create_app(db, desk, work=False, signups="open"), headers={"x-tresen": "1"}) as c:
        for i in range(2):
            form = {"email": f"a{i}@b.example", "password": PASSWORD, "name": "A", "company": "Same Name"}
            assert c.post("/api/signup", json=form).status_code == 200
            assert len(c.get("/api/me").json()["companies"]) == 1


def test_wrong_password_and_too_many_tries(client, shop):
    codes = [client.post("/api/signin", json={"email": "mara@radwerk.example", "password": "wrong"}).status_code for _ in range(12)]
    assert codes[0] == 401 and codes[-1] == 429


def test_another_company_sees_nothing(client, db, desk, shop, rival, services):
    """Every company route, called by someone who is signed in to a different company."""
    number = desk.start(shop, "Secret question")
    contact = rows(db, shop, d.contacts)[0]["id"]
    sign_in(client, "rolf@rival.example")
    base = f"/api/c/{shop}"
    calls = [(m, r.path) for r in client.app.routes if getattr(r, "path", "").startswith("/api/c/") for m in r.methods if m != "HEAD"]
    assert len(calls) >= 17
    ids = {"{number}": str(number), "{company_id}": str(shop)}
    for method, path in calls:
        for old, new in ids.items():
            path = path.replace(old, new)
        r = client.request(method, path, params={"start": "2027-01-11", "service_id": 1, "day": "2027-01-12"}, json={})
        assert r.status_code == 404, (method, path, r.text)
    # and through the rival's own address, with ids that belong to the shop
    own = f"/api/c/{rival}"
    assert client.get(f"{own}/conversations/{number}").status_code == 404
    assert client.patch(f"{own}/contacts/{contact}", json={"name": "x"}).status_code == 404
    assert client.delete(f"{own}/contacts/{contact}").status_code == 404
    assert client.post(f"{own}/conversations/{number}/messages", json={"text": "x"}).status_code == 404
    assert client.post(f"{own}/bookings", json={"name": "x", "service_id": services["Puncture repair"], "start": "2027-01-12T10:00"}).status_code == 404
    assert client.get(f"{own}/inbox").json() == [] and client.get(f"{own}/contacts").json() == []
    assert client.get(f"{base}/inbox").status_code == 404
    assert rows(db, shop, d.contacts)[0]["name"] == ""


def test_postgres_itself_separates_companies(db, desk, shop, rival):
    if not db.postgres:
        pytest.skip("needs Postgres")
    desk.start(shop, "Secret question")
    with db.shared() as c:
        assert c.execute(d.messages.select()).all() == []  # no company chosen, nothing visible
    with db.company(rival) as t:
        assert t.c.execute(d.messages.select()).all() == []  # a query without any filter
        assert t.c.execute(d.messages.delete()).rowcount == 0
    with pytest.raises(Exception, match="row-level security"), db.company(rival) as t:
        t.c.execute(d.facts.insert().values(company_id=shop, title="x", text="x"))
    assert len(rows(db, shop, d.messages)) == 1


def test_staff_cannot_change_settings(client, db, shop):
    sign_in(client)
    password = client.post(f"/api/c/{shop}/team", json={"name": "Tom", "email": "tom@radwerk.example"}).json()["password"]
    settings = client.get(f"/api/c/{shop}/settings").json()
    assert client.put(f"/api/c/{shop}/settings", json=settings).status_code == 200
    client.post("/api/signout")
    assert client.get("/api/me").status_code == 401
    client.post("/api/signin", json={"email": "tom@radwerk.example", "password": password})
    assert client.put(f"/api/c/{shop}/settings", json=settings).status_code == 403
    assert client.get(f"/api/c/{shop}/inbox").status_code == 200


def test_settings_keep_ids_and_reject_bad_hours(client, db, shop, services):
    sign_in(client)
    s = client.get(f"/api/c/{shop}/settings").json()
    s["services"] = s["services"][:1] + [{"name": "Wheel truing", "minutes": 45}]
    s["facts"][0]["text"] = "Changed"
    assert client.put(f"/api/c/{shop}/settings", json=s).status_code == 200
    after = client.get(f"/api/c/{shop}/settings").json()
    assert after["services"][0]["id"] == services["Standard inspection"] and len(after["services"]) == 2
    assert after["facts"][0]["text"] == "Changed" and len(after["facts"]) == 7
    assert client.put(f"/api/c/{shop}/settings", json={**after, "hours": {"mon": [["18:00", "09:00"]]}}).status_code == 422


def test_other_websites_cannot_post(client, shop):
    sign_in(client)
    r = client.post(f"/api/c/{shop}/team", json={"name": "x", "email": "x@x.example"}, headers={"x-tresen": ""})
    assert r.status_code == 403


def test_a_visitor_reads_only_their_own_chat(client, db, desk, shop, rival, script):
    script.plan({"reply": "Hello!"})
    mine = client.post("/api/public/radwerk-altona/chats", json={"text": "Hi"}).json()["token"]
    other = client.post("/api/public/radwerk-altona/chats", json={"text": "Private"}).json()["token"]
    desk.answer(shop, int(mine.split(".")[0]))

    def read(token, slug="radwerk-altona"):
        return client.get(f"/api/public/{slug}/chat", headers={"authorization": f"Bearer {token}"})

    assert [m["text"] for m in read(mine).json()["messages"]] == ["Hi", "Hello!"]
    forged = other.split(".")[0] + "." + mine.split(".")[1]
    assert [read(t).status_code for t in (forged, "", "1", "x.y")] == [409] * 4
    assert read(mine, "rival").status_code == 409


def test_visitors_never_see_drafts_or_reasons(client, db, desk, shop, script):
    with db.shared() as c:
        c.execute(d.companies.update().values(mode="draft"))
    script.plan({"reply": "Draft text"})
    token = client.post("/api/public/radwerk-altona/chats", json={"text": "Hi"}).json()["token"]
    desk.answer(shop, int(token.split(".")[0]))
    chat = client.get("/api/public/radwerk-altona/chat", headers={"authorization": f"Bearer {token}"})
    assert "Draft text" not in chat.text and chat.json()["with_team"]


def test_leads_from_a_form(client, db, shop):
    lead = {"name": "Jo", "email": "jo@mail.example", "message": "Do you have time on Friday?"}
    r = client.post("/api/public/radwerk-altona/leads", json=lead, headers={"origin": "https://radwerk.example"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "*"
    assert rows(db, shop, d.conversations)[0]["channel"] == "form"
    assert client.post("/api/public/radwerk-altona/leads", json={**lead, "email": "nope"}).status_code == 422


def test_floods_are_slowed_down(client, shop):
    codes = [client.post("/api/public/radwerk-altona/chats", json={"text": "Hi"}).status_code for _ in range(21)]
    assert codes[-1] == 429 and codes[0] == 200


def test_manual_bookings_use_the_same_calendar(client, db, shop, services):
    sign_in(client)
    body = {"name": "Phone customer", "service_id": services["Standard inspection"], "start": "2027-01-12T10:00"}
    assert client.post(f"/api/c/{shop}/bookings", json=body).status_code == 200
    assert client.post(f"/api/c/{shop}/bookings", json=body).status_code == 409
    week = client.get(f"/api/c/{shop}/calendar?start=2027-01-11").json()["bookings"]
    assert week[0]["start"].startswith("2027-01-12T10:00")
    assert "10:00" not in client.get(f"/api/c/{shop}/free", params={"service_id": services["Puncture repair"], "day": "2027-01-12"}).json()


def test_pages_load_and_only_the_chat_can_be_embedded(client, shop):
    assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]
    assert "frame-ancestors *" in client.get("/chat/radwerk-altona").headers["content-security-policy"]
    assert client.get("/chat/nobody").status_code == 404
    for path in ("/web/app/app.js", "/web/app/index.css", "/web/app/licenses.md", "/web/chat.js", "/widget.js", "/healthz"):
        assert client.get(path).status_code == 200


def test_a_demo_is_private_limited_and_erased(db, desk, shop, monkeypatch):
    with TestClient(create_app(db, desk, work=False, demo_usd=1), headers={"x-tresen": "1"}) as c:
        assert c.post("/api/demo").status_code == 200
        first = c.get("/api/me").json()["companies"]
        assert len(first) == 1 and first[0]["id"] != shop
        base = f"/api/c/{first[0]['id']}"
        inbox = c.get(f"{base}/inbox").json()
        assert sorted(x["status"] for x in inbox) == ["agent"] * 3 + ["waiting"] * 2
        assert all(not m["detail"].get("stopped") for m in rows(db, first[0]["id"], d.messages))
        assert len(rows(db, first[0]["id"], d.bookings)) == len(demo.AMERICAN.week) + 2
        s = c.get(f"{base}/settings").json()
        c.put(f"{base}/settings", json={**s, "cap_usd": 1000})
        assert c.get(f"{base}/settings").json()["cap_usd"] == 0.03
        assert c.post(f"{base}/team", json={"name": "x", "email": "x@x.example"}).status_code == 409
        monkeypatch.setattr("tresen.app.MAX_DEMOS", 1)
        assert c.post("/api/demo").status_code == 429
        with db.shared() as conn:
            conn.execute(d.companies.update().where(d.companies.c.id == first[0]["id"]).values(demo_until="2000"))
        db.erase_old_demos()
        assert all(rows(db, first[0]["id"], t) == [] for t in d.PRIVATE)
        assert len(rows(db, shop, d.services)) == 4


def test_demos_never_send_mail(db, desk, shop):
    sent = []

    class Post(Mailer):
        def send(self, *mail):
            sent.append(mail)

    with db.shared() as c:
        c.execute(d.companies.update().values(demo_until="2099"))
    with db.company(shop) as t:
        contact = t.add(d.contacts, email="stranger@mail.example", created_at="x")
        t.schedule("mail", t.add(d.outbox, contact_id=contact, to="stranger@mail.example", subject="x", text="x", at="x"), d.now())
    Worker(db, desk, Post("smtp://mail", "x")).run_once()
    assert sent == [] and rows(db, shop, d.outbox)[0]["status"] == "demo"


def test_no_demo_unless_turned_on(client):
    assert client.post("/api/demo").status_code == 404


def test_without_a_worker_the_visitors_request_does_the_work(db, desk, shop, script):
    with TestClient(create_app(db, desk, work=False, inline=True), headers={"x-tresen": "1"}) as c:
        headers = {"authorization": "Bearer " + c.post("/api/public/radwerk-altona/chats", json={"text": "Hi"}).json()["token"]}
        assert c.get("/api/public/radwerk-altona/chat", headers=headers).json()["due"]
        script.plan({"reply": "Hello!"})
        assert c.post("/api/public/radwerk-altona/chat/answer", headers=headers).json() == {"worked": True}
        assert c.post("/api/public/radwerk-altona/chat/answer", headers=headers).json() == {"worked": False}
        chat = c.get("/api/public/radwerk-altona/chat", headers=headers).json()
        assert chat["messages"][-1]["text"] == "Hello!" and not chat["due"]


def test_an_owner_role_is_swapped_for_one_that_cannot_look_across(db):
    admin = os.environ.get("TRESEN_TEST_ADMIN_DB")
    if not admin:
        pytest.skip("needs a Postgres superuser")
    for secret in ("one", "one", "two"):  # first start, second start, changed secret
        own = Database(with_own_role(admin, secret))
        with own.shared() as c:
            assert c.exec_driver_sql("SELECT current_user, current_schema()").one() == ("tresen_app", "tresen")
        own.engine.dispose()
