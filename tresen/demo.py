"""A made-up bicycle workshop, used by the demo, the tests and the evals. The German one is for the demo only."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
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


@dataclass
class Shop:
    company: dict
    services: list[dict]
    facts: list[dict]
    week: list[tuple[int, int, str, str]]  # weekday from Monday, hour, service, customer
    chats: Callable[[datetime, dict[str, int], dict[str, str]], list]  # next Monday, service ids, fact marks


def fill(db: Database, company_id: int, shop: Shop | None = None) -> None:
    shop = shop or ENGLISH
    with db.company(company_id) as t:
        for s in shop.services:
            t.add(d.services, **s)
        for f in shop.facts:
            t.add(d.facts, **f)


class Prepared(Gateway):
    """Plays written moves, so that filling a demo costs nothing. They pass the same checks as a model's."""

    def __init__(self, moves: list[dict], language: str = "en"):
        self.model, self.moves, self.language = "prepared", moves, language

    def complete(self, messages, schema_name, schema, model=None) -> Reply:
        empty = dict.fromkeys(("service_id", "booking_id", "from_date", "to_date", "start", "name", "email", "phone", "reply", "reason"))
        return Reply(json.dumps({**empty, "language": self.language, "move": "reply", "states_company_facts": False, "sources": [], "calculation": [], **self.moves.pop(0)}), "prepared", 0.0, 0)


def _english_chats(monday: datetime, services: dict, facts: dict) -> list:
    thursday, wednesday = monday + timedelta(days=3), monday + timedelta(days=2)
    standard, ebike = services["Standard inspection"], services["E-bike inspection"]
    look = {"move": "look_up_times", "service_id": standard, "from_date": f"{thursday:%Y-%m-%d}", "to_date": f"{thursday:%Y-%m-%d}"}
    return [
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


GERMAN_COMPANY = {
    **COMPANY, "language": "de",
    "about": "Fahrradwerkstatt am Beispielweg 12, 22765 Hamburg. Telefon 040 5550 123, E-Mail hallo@radwerk.example.",
}
GERMAN_SERVICES = [
    {"name": "Inspektion Fahrrad", "minutes": 60, "price": "75 €", "details": "Bremsen, Schaltung, Reifen, Schrauben und Licht. Ersatzteile kosten extra."},
    {"name": "Inspektion E-Bike", "minutes": 90, "price": "95 €", "details": "Wie beim Fahrrad, dazu Akkuprüfung und Software-Update. Nur Motoren von Bosch und Shimano."},
    {"name": "Inspektion Lastenrad", "minutes": 90, "price": "95 €", "details": "Nur Lastenräder mit zwei Rädern. Nicht für Lastenräder mit Motor, dafür bitte vorher nachfragen."},
    {"name": "Platten reparieren", "minutes": 30, "price": "18 € plus Schlauch", "details": "Sie können darauf warten."},
    {"name": "Bremsen einstellen", "minutes": 30, "price": "25 €", "details": "Neue Beläge kosten extra."},
]
GERMAN_FACTS = [
    {"title": "Abgabe und Abholung", "text": "Sie können das Rad bis zu 30 Minuten vor dem Termin abgeben. Wir rufen an, wenn es fertig ist, meistens am selben Tag."},
    {"title": "Zahlung", "text": "Karte, bar und PayPal. Keine Ratenzahlung."},
    {"title": "Ersatzteile", "text": "Ein Schlauch kostet 8 €, eine neue Kette ab 25 €, ein Satz Bremsbeläge ab 12 €. Bei Teilen über 40 € fragen wir vor dem Einbau."},
    {"title": "Größere Reparaturen", "text": "Rechnen wir nach Zeit ab, 72 € pro Stunde. Ab 150 € bekommen Sie vorher einen verbindlichen Kostenvoranschlag."},
    {"title": "E-Bike-Motoren", "text": "Wir arbeiten nur an E-Bikes mit Motoren von Bosch und Shimano, nicht an anderen Marken."},
    {"title": "Räder aus anderen Läden", "text": "Wir reparieren auch Räder, die nicht bei uns gekauft wurden, auch aus dem Internet."},
    {"title": "Leihräder", "text": "Wir haben drei Leihräder für 10 € pro Tag. Man kann sie nicht reservieren."},
    {"title": "Absagen", "text": "Bis 24 Stunden vor dem Termin kostenlos. Danach berechnen wir 20 €."},
    {"title": "Was wir nicht reparieren", "text": "Motorroller, E-Scooter und Lastenräder mit mehr als zwei Rädern."},
    {"title": "Garantie", "text": "12 Monate auf unsere Arbeit. Bei Problemen nach einer Reparatur bitte Rad und Rechnung mitbringen."},
]


def _german_chats(monday: datetime, services: dict, facts: dict) -> list:
    thursday, wednesday = monday + timedelta(days=3), monday + timedelta(days=2)
    bike, ebike = services["Inspektion Fahrrad"], services["Inspektion E-Bike"]
    look = {"move": "look_up_times", "service_id": bike, "from_date": f"{thursday:%Y-%m-%d}", "to_date": f"{thursday:%Y-%m-%d}"}
    return [
        [("Moin, meine Bremsen quietschen und die Schaltung springt. Was kostet das ungefähr?",
          [{"reply": "Die Inspektion kostet 75 € und umfasst auch Bremsen und Schaltung. Ersatzteile kosten extra, bei Teilen über 40 € fragen wir vorher. Welcher Tag passt Ihnen?",
            "states_company_facts": True, "sources": [f"S{bike}", facts["Ersatzteile"]]}]),
         ("Was ist nächste Woche Donnerstagvormittag frei?", [look, {"reply": "Am Donnerstag sind 09:00, 11:00 und 12:00 Uhr frei. Was passt Ihnen? Bitte schreiben Sie mir auch Ihren Namen und eine E-Mail-Adresse oder Telefonnummer."}]),
         ("9 Uhr ist gut. Jule Brandt, jule@mail.example", [{"move": "book", "service_id": bike, "start": f"{thursday:%Y-%m-%d}T09:00", "name": "Jule Brandt", "email": "jule@mail.example"}])],
        [("Hello, I'd like the e-bike inspection next Wednesday at 14:00. It has a Bosch motor. Karin Dale, 040 777 1234",
          [{"language": "en", "move": "book", "service_id": ebike, "start": f"{wednesday:%Y-%m-%d}T14:00", "name": "Karin Dale", "phone": "040 777 1234"}])],
        [("Macht ihr auch E-Bikes mit Brose-Motor? Das Rad ist aus dem Internet.",
          [{"reply": "Leider nein. Wir arbeiten nur an E-Bikes mit Motoren von Bosch und Shimano. Dass das Rad aus dem Internet ist, wäre kein Problem.",
            "states_company_facts": True, "sources": [facts["E-Bike-Motoren"], facts["Räder aus anderen Läden"]]}])],
        [("Können Sie einen alten Stahlrahmen neu lackieren? Peugeot von 1978. Sie erreichen mich unter tim@mail.example",
          [{"move": "hand_over", "reason": "Fragt nach einer Rahmenlackierung. Dazu steht nichts in den Angaben der Firma."}])],
        [("Letzte Woche haben Sie meine Bremsen repariert, heute sind sie ausgefallen. Ich möchte mein Geld zurück. Nora Falk, 0171 5554433",
          [{"move": "hand_over", "name": "Nora Falk", "phone": "0171 5554433", "reason": "Beschwerde nach einer Reparatur, möchte das Geld zurück."}])],
    ]


ENGLISH = Shop(COMPANY, SERVICES, FACTS, [
    (1, 9, "E-bike inspection", "Olaf Reim"), (1, 11, "Standard inspection", "Pia Otto"), (2, 9, "Bike fitting", "Ben Voss"),
    (3, 10, "Standard inspection", "Ida Sommer"), (4, 15, "E-bike inspection", "Rea Lind"), (5, 11, "Puncture repair", "Uta Kern")], _english_chats)
GERMAN = Shop(GERMAN_COMPANY, GERMAN_SERVICES, GERMAN_FACTS, [
    (1, 9, "Inspektion E-Bike", "Olaf Reim"), (1, 11, "Inspektion Fahrrad", "Pia Otto"), (2, 9, "Inspektion Lastenrad", "Ben Voss"),
    (3, 10, "Inspektion Fahrrad", "Ida Sommer"), (4, 15, "Inspektion E-Bike", "Rea Lind"), (5, 11, "Platten reparieren", "Uta Kern")], _german_chats)


def fill_examples(db: Database, company_id: int, shop: Shop | None = None) -> None:
    """A week of appointments and some conversations, a few of which wait for a person."""
    shop = shop or ENGLISH
    with db.company(company_id) as t:
        services = {s["name"]: s for s in t.rows(d.services)}
        facts = {f["title"]: f"F{f['id']}" for f in t.rows(d.facts)}
        monday = datetime.now(ZoneInfo(shop.company["timezone"])).replace(hour=0, minute=0, second=0, microsecond=0)
        monday += timedelta(days=7 - monday.weekday())
        for day, hour, name, who in shop.week:
            start = monday + timedelta(days=day, hours=hour)
            contact = t.add(d.contacts, name=who, phone="040 555 01", stage="booked", source="added by Mara", created_at=iso(now()))
            t.add(d.bookings, contact_id=contact, service_id=services[name]["id"], service=name, start=iso(start),
                  end=iso(start + timedelta(minutes=services[name]["minutes"])), made_by="Mara")
    for chat in shop.chats(monday, {name: s["id"] for name, s in services.items()}, facts):
        player = Prepared([m for _, moves in chat for m in moves], shop.company.get("language", "en"))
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
