"""A made-up bicycle workshop, used by the demo, the tests and the evals."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import db as d
from .db import Database, iso, now
from .desk import Desk
from .gateway import Gateway, Reply

COMPANY = {
    "name": "Radwerk Altona", "timezone": "Europe/Berlin", "parallel": 1, "notice_hours": 2,
    "about": "Bicycle workshop at Beispielweg 12, 22765 Hamburg. Phone 040 5550 123, email hallo@radwerk.example.",
    "hours": {**{d: [["09:00", "13:00"], ["14:00", "18:00"]] for d in ("tue", "wed", "thu", "fri")}, "sat": [["10:00", "14:00"]]},
}
SERVICES = [
    {"name": "Standard inspection", "minutes": 60, "price": "79 €", "details": "Brakes, gears, tyres, bolts and lights. Parts cost extra."},
    {"name": "E-bike inspection", "minutes": 90, "price": "119 €", "details": "Standard inspection plus battery check and software update. Bosch and Shimano drives only."},
    {"name": "Puncture repair", "minutes": 30, "price": "18 € plus tube", "details": "While you wait."},
    {"name": "Bike fitting", "minutes": 120, "price": "149 €", "details": "Bring your cycling shoes."},
]
FACTS = [
    {"title": "Drop-off", "text": "You can drop the bike off up to 30 minutes before the appointment. We call when it is ready, usually the same day."},
    {"title": "Payment", "text": "Card, cash and PayPal. No instalments."},
    {"title": "Parts prices", "text": "An inner tube costs 8 €. A new chain costs from 25 €. We ask before we fit any part that costs more than 40 €."},
    {"title": "Cancelling", "text": "Free of charge up to 24 hours before the appointment. After that we charge 20 €."},
    {"title": "What we do not repair", "text": "We do not repair motor scooters, e-scooters or cargo bikes with more than two wheels."},
    {"title": "Loan bikes", "text": "We have three loan bikes, 10 € per day. First come, first served, they cannot be reserved."},
    {"title": "Warranty", "text": "12 months on our work. For problems after a repair, bring the bike and the invoice."},
]


def fill(db: Database, company_id: int) -> None:
    with db.company(company_id) as t:
        for s in SERVICES:
            t.add(d.services, **s)
        for f in FACTS:
            t.add(d.facts, **f)


class Prepared(Gateway):
    """Plays written moves, so that filling a demo costs nothing. They pass the same checks as a model's."""

    def __init__(self, moves: list[dict]):
        self.model, self.moves = "prepared", moves

    def complete(self, messages, schema_name, schema, model=None) -> Reply:
        empty = dict.fromkeys(("service_id", "booking_id", "from_date", "to_date", "start", "name", "email", "phone", "reply", "reason"))
        return Reply(json.dumps({**empty, "language": "en", "move": "reply", "states_company_facts": False, "sources": [], "calculation": [], **self.moves.pop(0)}), "prepared", 0.0, 0)


def fill_examples(db: Database, company_id: int) -> None:
    """A week of appointments and five conversations, two of which wait for a person."""
    with db.company(company_id) as t:
        services = {s["name"]: s for s in t.rows(d.services)}
        facts = {f["title"]: f"F{f['id']}" for f in t.rows(d.facts)}
        monday = datetime.now(ZoneInfo(COMPANY["timezone"])).replace(hour=0, minute=0, second=0, microsecond=0)
        monday += timedelta(days=7 - monday.weekday())
        t.c.execute(d.companies.update().where(d.companies.c.id == company_id).values(closed=[]))
        for day, hour, name, who in [(1, 9, "E-bike inspection", "Olaf Reim"), (1, 11, "Standard inspection", "Pia Otto"), (2, 9, "Bike fitting", "Ben Voss"),
                                     (3, 10, "Standard inspection", "Ida Sommer"), (4, 15, "E-bike inspection", "Rea Lind"), (5, 11, "Puncture repair", "Uta Kern")]:
            start = monday + timedelta(days=day, hours=hour)
            contact = t.add(d.contacts, name=who, phone="040 555 01", stage="booked", source="added by Mara", created_at=iso(now()))
            t.add(d.bookings, contact_id=contact, service_id=services[name]["id"], service=name, start=iso(start),
                  end=iso(start + timedelta(minutes=services[name]["minutes"])), made_by="Mara")
    thursday, wednesday = monday + timedelta(days=3), monday + timedelta(days=2)
    standard, ebike = services["Standard inspection"]["id"], services["E-bike inspection"]["id"]
    look = {"move": "look_up_times", "service_id": standard, "from_date": f"{thursday:%Y-%m-%d}", "to_date": f"{thursday:%Y-%m-%d}"}
    chats = [
        [("Hi, my brakes squeak and the gears jump. What would that cost?",
          [{"reply": "A standard inspection costs 79 € and covers brakes and gears. Parts cost extra, and we ask you before we fit any part over 40 €. Which day suits you?",
            "states_company_facts": True, "sources": [f"S{standard}", facts["Parts prices"]]}]),
         ("What do you have free on Thursday next week, in the morning?", [look, {"reply": "On Thursday we have 09:00, 11:00 or 12:00. Which one suits you? Please also send your name and an email or phone number."}]),
         ("9 is good. Jule Brandt, jule@mail.example", [{"move": "book", "service_id": standard, "start": f"{thursday:%Y-%m-%d}T09:00", "name": "Jule Brandt", "email": "jule@mail.example"}])],
        [("Guten Tag, ich hätte gern die E-Bike-Inspektion für mein Rad mit Bosch-Motor, nächsten Mittwoch um 14 Uhr. Karin Lüdtke, 040 777 1234",
          [{"language": "de", "move": "book", "service_id": ebike, "start": f"{wednesday:%Y-%m-%d}T14:00", "name": "Karin Lüdtke", "phone": "040 777 1234"}])],
        [("Can I reserve a loan bike while mine is with you?",
          [{"reply": "Loan bikes cannot be reserved. We have three of them, first come, first served, for 10 € per day.", "states_company_facts": True, "sources": [facts["Loan bikes"]]}])],
        [("Do you also repaint frames? Mine is a 1978 Peugeot. You can reach me at tim@mail.example",
          [{"move": "hand_over", "reason": "Asks for frame painting, which is not in the company information."}])],
        [("You fixed my brakes last week and they failed today. I want my money back. Nora Falk, 0171 5554433",
          [{"move": "hand_over", "name": "Nora Falk", "phone": "0171 5554433", "reason": "Complaint about a failed repair, with a refund request."}])],
    ]
    for chat in chats:
        player = Prepared([m for _, moves in chat for m in moves])
        desk, number = Desk(db, "prepared", "unused", gateway=lambda _, player=player: player), None
        for words, _ in chat:
            if number is None:
                number = desk.start(company_id, words)
            else:
                desk.visitor_writes(company_id, number, words)
            desk.answer(company_id, number)
    with db.company(company_id) as t:  # everything above is answered, and nobody gets a mail
        t.c.execute(d.jobs.delete().where(d.jobs.c.company_id == company_id))
        t.c.execute(d.outbox.update().where(d.outbox.c.company_id == company_id).values(status="demo"))
