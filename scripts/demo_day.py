"""Fill a new database with the example workshop and a few conversations, answered by the real model (costs about one cent).

    OPENROUTER_API_KEY=... python scripts/demo_day.py        then sign in as mara@radwerk.example / radwerk-demo
"""

import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from tresen import db as d
from tresen import demo
from tresen.app import DEFAULT_MODEL, create_company, create_user
from tresen.db import Database, iso, now
from tresen.desk import Desk, SlotTaken

CHATS = [
    ["Hi, my brakes squeak and the gears jump. What would that cost?", "OK. What do you have free on {thu} in the morning?", "The first one please. Jule Brandt, jule@mail.example"],
    ["Bonjour, j'ai un pneu crevé. Avez-vous une place {fr_fri} matin ?", "Le premier créneau, s'il vous plaît. Luc Moreau, luc@mail.example"],
    ["Guten Tag, ich hätte gern die E-Bike-Inspektion für mein Cube mit Bosch-Motor, am besten {de_wed} nachmittags. Karin Lüdtke, 040 777 1234", "Die erste Zeit passt."],
    ["Do you also repaint frames? Mine is a 1978 Peugeot. You can reach me at tim@mail.example"],
    ["You fixed my brakes last week and they failed today. I want my money back. Nora Falk, 0171 5554433"],
    ["Can I reserve a loan bike while mine is with you?"],
]


def main() -> None:
    db = Database(os.environ.get("TRESEN_DB", "sqlite:///tresen.db"))
    owner = create_user(db, "Mara", "mara@radwerk.example", "radwerk-demo")
    company_id = create_company(db, owner_id=owner, **demo.COMPANY, closed=["2026-12-25", "2026-12-26", "2027-01-01"], mode="live")
    demo.fill(db, company_id)
    desk = Desk(db, os.environ.get("TRESEN_MODEL", DEFAULT_MODEL), os.environ.get("TRESEN_SECRET", "demo"))
    zone = ZoneInfo(demo.COMPANY["timezone"])
    monday = datetime.now(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    monday += timedelta(days=7 - monday.weekday())
    with db.company(company_id) as t:
        for day, hour, service, name in [(1, 9, 1, "Olaf Reim"), (1, 11, 0, "Pia Otto"), (2, 9, 3, "Ben Voss"), (3, 10, 0, "Ida Sommer"), (4, 15, 1, "Rea Lind"), (5, 11, 2, "Uta Kern")]:
            s = t.rows(d.services)[service]
            start = monday + timedelta(days=day, hours=hour)
            try:
                desk.check_free(t, s["minutes"], start)
            except SlotTaken:
                continue
            contact = t.add(d.contacts, name=name, phone="040 555 01", stage="booked", source="added by Mara", created_at=iso(now()))
            t.add(d.bookings, contact_id=contact, service_id=s["id"], service=s["name"], start=iso(start), end=iso(start + timedelta(minutes=s["minutes"])), made_by="Mara")
    days = {"thu": f"{monday + timedelta(days=3):%A %d %B}", "fr_fri": f"jeudi {monday + timedelta(days=3):%d.%m.%Y}", "de_wed": f"am Mittwoch, {monday + timedelta(days=2):%d.%m.%Y}"}
    for chat in CHATS:
        number = desk.start(company_id, chat[0].format(**days))
        desk.answer(company_id, number)
        for line in chat[1:]:
            desk.visitor_writes(company_id, number, line.format(**days))
            desk.answer(company_id, number)
    with db.shared() as c:  # everything above is answered
        c.execute(d.jobs.delete())
    with db.company(company_id) as t:
        print(f"{len(CHATS)} conversations, ${sum(c['cost_usd'] for c in t.rows(d.conversations)):.4f}")


if __name__ == "__main__":
    main()
