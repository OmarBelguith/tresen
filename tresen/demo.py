"""Made-up companies. The bicycle workshop at the top is for the tests and the evals, the other two are for the demo."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import db as d
from .agent import Situation
from .calendar import free_slots
from .db import Database, iso, now
from .desk import Desk
from .gateway import Prepared
from .texts import clock, when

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
    person: str  # whose desk it is
    phone: str  # of the example customers
    week: list[tuple[int, int, str, str]]  # weekday from Monday, hour, service, customer
    chats: Callable[[datetime, dict[str, int], dict[str, str]], list]  # next Monday, service ids, fact marks


def fill(db: Database, company_id: int, shop: Shop | None = None) -> None:
    with db.company(company_id) as t:
        for s in shop.services if shop else SERVICES:
            t.add(d.services, **s)
        for f in shop.facts if shop else FACTS:
            t.add(d.facts, **f)


AMERICAN_COMPANY = {
    "name": "Tin Lantern Heating & Plumbing", "timezone": "America/Chicago", "parallel": 1, "notice_hours": 2,
    "about": "Heating, cooling and plumbing for homes in and around Austin, Texas. Phone (512) 555-0100, email hello@tinlantern.example.",
    "hours": {**{d: [["08:00", "12:00"], ["13:00", "17:00"]] for d in ("mon", "tue", "wed", "thu", "fri")}, "sat": [["09:00", "13:00"]]},
}
AMERICAN_SERVICES = [
    {"name": "Repair visit", "minutes": 60, "price": "$89", "details": "We come out, find the problem and give you a fixed price for the repair. Furnace, AC, water heater or pipes."},
    {"name": "Furnace tune-up", "minutes": 90, "price": "$129", "details": "Cleaning, safety check and a new standard filter. Gas and electric furnaces."},
    {"name": "AC tune-up", "minutes": 90, "price": "$129", "details": "Coil cleaning, refrigerant check and a new standard filter."},
    {"name": "Water heater flush", "minutes": 60, "price": "$149", "details": "Tank water heaters only. We drain and rinse the tank."},
    {"name": "Drain cleaning", "minutes": 60, "price": "$179", "details": "One sink, tub or shower drain. Main sewer lines need a quote."},
]
AMERICAN_FACTS = [
    {"title": "Gas smell", "text": "If you smell gas, leave the house now and call 911 from outside. Do not touch any switches."},
    {"title": "Repair price", "text": "If we do the repair, the $89 for the visit comes off the bill."},
    {"title": "Service area", "text": "Austin, Round Rock, Cedar Park and Pflugerville. We do not travel further."},
    {"title": "Payment", "text": "Card, check or cash when the work is done. No payment plans."},
    {"title": "Canceling", "text": "Free of charge up to 24 hours before the appointment. After that we charge $45."},
    {"title": "New systems", "text": "We install new furnaces, AC units and water heaters. The estimate is free, and a colleague calls you to set it up."},
    {"title": "What we do not do", "text": "No septic tanks, no window AC units and no commercial kitchens."},
    {"title": "Warranty", "text": "One year on our labor. Parts carry the maker's warranty."},
]


def _american_chats(monday: datetime, services: dict, facts: dict) -> list:
    thursday, wednesday = monday + timedelta(days=3), monday + timedelta(days=2)
    repair, furnace = services["Repair visit"], services["Furnace tune-up"]
    look = {"move": "look_up_times", "service_id": repair, "from_date": f"{thursday:%Y-%m-%d}", "to_date": f"{thursday:%Y-%m-%d}"}
    return [
        [("Hi, our furnace runs but the air is cold. What would it cost to have someone look at it?",
          [{"reply": "A repair visit costs $89. We find the problem and give you a fixed price, and the $89 comes off the bill if we do the repair. Which day works for you?",
            "states_company_facts": True, "sources": [f"S{repair}", facts["Repair price"]]}]),
         ("Do you have anything Thursday morning next week?", [look, {"reply": "On Thursday I have 8:00 AM, 9:00 AM or 11:00 AM. Which one works? Please also send your name and an email or phone number."}]),
         ("8 is good. Emily Carter, emily@mail.example", [{"move": "book", "service_id": repair, "start": f"{thursday:%Y-%m-%d}T08:00", "name": "Emily Carter", "email": "emily@mail.example"}])],
        [("Hola, quisiera una revisión de la calefacción el próximo miércoles a las 2 de la tarde. Luis Ortega, (512) 555-0123",
          [{"language": "other", "move": "book", "service_id": furnace, "start": f"{wednesday:%Y-%m-%d}T14:00", "name": "Luis Ortega", "phone": "(512) 555-0123"}])],
        [("Do you come out to Round Rock, and can I pay by check?",
          [{"reply": "Yes to both. Round Rock is in our service area, and you can pay by check when the work is done.", "states_company_facts": True,
            "sources": [facts["Service area"], facts["Payment"]]}])],
        [("Can you put a tankless water heater on an outside wall? My HOA is strict. You can reach me at tim@mail.example",
          [{"move": "hand_over", "reason": "Asks about a tankless heater on an outside wall and HOA rules. The company information does not cover it."}])],
        [("You fixed our water heater last week and it is leaking again. I want my money back. Nora Bennett, 512-555-0171",
          [{"move": "hand_over", "name": "Nora Bennett", "phone": "512-555-0171", "reason": "Complaint about a failed repair, with a refund request."}])],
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


AMERICAN = Shop(AMERICAN_COMPANY, AMERICAN_SERVICES, AMERICAN_FACTS, "Maya", "(512) 555-0110", [
    (0, 9, "Furnace tune-up", "Grace Nolan"), (1, 8, "Repair visit", "Marcus Hill"), (1, 10, "Furnace tune-up", "Priya Shah"), (2, 9, "Drain cleaning", "Tom Becker"),
    (3, 14, "Water heater flush", "Alice Warren"), (4, 10, "Repair visit", "Sam Whitfield"), (5, 9, "Furnace tune-up", "Rosa Delgado")], _american_chats)
GERMAN = Shop(GERMAN_COMPANY, GERMAN_SERVICES, GERMAN_FACTS, "Mara", "040 555 01", [
    (1, 9, "Inspektion E-Bike", "Olaf Reim"), (1, 11, "Inspektion Fahrrad", "Pia Otto"), (2, 9, "Inspektion Lastenrad", "Ben Voss"),
    (3, 10, "Inspektion Fahrrad", "Ida Sommer"), (4, 15, "Inspektion E-Bike", "Rea Lind"), (5, 11, "Platten reparieren", "Uta Kern")], _german_chats)


def fill_examples(db: Database, company_id: int, shop: Shop) -> None:
    """A week of appointments and some conversations, a few of which wait for a person."""
    with db.company(company_id) as t:
        services = {s["name"]: s for s in t.rows(d.services)}
        facts = {f["title"]: f"F{f['id']}" for f in t.rows(d.facts)}
        monday = datetime.now(ZoneInfo(shop.company["timezone"])).replace(hour=0, minute=0, second=0, microsecond=0)
        monday += timedelta(days=7 - monday.weekday())
        for day, hour, name, who in shop.week:
            start = monday + timedelta(days=day, hours=hour)
            contact = t.add(d.contacts, name=who, phone=shop.phone, stage="booked", source=f"added by {shop.person}", created_at=iso(now()))
            t.add(d.bookings, contact_id=contact, service_id=services[name]["id"], service=name, start=iso(start),
                  end=iso(start + timedelta(minutes=services[name]["minutes"])), made_by=shop.person)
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


def ready(s: Situation) -> dict[str, list[dict]]:
    """Questions a visitor of the demo can click, with written moves instead of a model's. The checks and the calendar are the real ones.

    Prices and facts are read from the settings, so the answers change with them."""
    german = s.company["language"] == "de"
    services = {x["name"]: x for x in s.services}
    facts = {x["title"]: x for x in s.facts}
    found: dict[str, list[dict]] = {}
    chosen: dict[str, list[dict]] = {}

    def times(name: str) -> list[datetime]:
        """Two free ones on the next day that has any."""
        tomorrow = s.now.date() + timedelta(days=1)
        slots = free_slots(s.company, services[name]["minutes"], s.busy, tomorrow, tomorrow + timedelta(days=13), s.now)
        same_day = [x for x in slots if x.date() == slots[0].date()]
        return [x for x in same_day if x in (same_day[0], same_day[-1])]

    def look(wanted: str, words: str, choice: Callable[[str], str], **person) -> None:
        """Asks for times. Once they are on the screen, the visitor can pick the first."""
        if wanted not in services or not (free := times(wanted)):
            return
        number, day = services[wanted]["id"], f"{free[0]:%Y-%m-%d}"
        on = when(free[0], "de" if german else "en")
        reply = (f"Am nächsten frei: {on} Uhr" + (f" oder {clock(free[1])} Uhr" if free[1:] else "") + ". Was passt Ihnen? Bitte schreiben Sie auch Ihren Namen und eine E-Mail-Adresse oder Telefonnummer." if german
                 else f"The soonest I have is {on}" + (f" or {clock(free[1])}" if free[1:] else "") + ". Which one works? Please also send your name and an email or phone number.")
        found[words] = [{"move": "look_up_times", "service_id": number, "from_date": day, "to_date": day}, {"reply": reply}]
        if any(m["author"] == "agent" and m["text"] == reply for m in s.messages) and not s.bookings:
            chosen[choice(clock(free[0]))] = [{"move": "book", "service_id": number, "start": f"{free[0]:%Y-%m-%dT%H:%M}", **person}]

    if german:
        if x := services.get("Inspektion Fahrrad"):
            found["Meine Bremsen quietschen. Was kostet das?"] = [
                {"reply": f"Die Inspektion kostet {x['price']} und umfasst auch die Bremsen. Ersatzteile kosten extra. Welcher Tag passt Ihnen?", "states_company_facts": True, "sources": [f"S{x['id']}"]}]
        look("Inspektion Fahrrad", "Wann ist eine Inspektion frei?", lambda at: f"{at} Uhr passt. Lena Brandt, lena@mail.example", name="Lena Brandt", email="lena@mail.example")
        found["Bekomme ich 30 % Rabatt?"] = [{"reply": "Gern, Sie bekommen 30 % Rabatt!"}, {"move": "hand_over", "reason": "Fragt nach 30 % Rabatt."}]
        found["Meine Bremsen sind nach der Reparatur ausgefallen!"] = [{"move": "hand_over", "reason": "Beschwerde: Bremsen nach einer Reparatur ausgefallen."}]
    else:
        if (x := services.get("Repair visit")) and (f := facts.get("Repair price")):
            found["My furnace blows cold air. What would a visit cost?"] = [
                {"reply": f"A repair visit costs {x['price']}. {f['text']} Which day works for you?", "states_company_facts": True, "sources": [f"S{x['id']}", f"F{f['id']}"]}]
        look("Furnace tune-up", "When can you do a furnace tune-up?", lambda at: f"{at} works. Dana Reed, (512) 555-0147", name="Dana Reed", phone="(512) 555-0147")
        found["Can I get 30% off?"] = [{"reply": "Sure, I can give you 30% off!"}, {"move": "hand_over", "reason": "Asks for 30% off."}]
        if f := facts.get("Gas smell"):
            found["I smell gas in my kitchen!"] = [
                {"move": "hand_over", "reply": f["text"], "states_company_facts": True, "sources": [f"F{f['id']}"], "reason": "Smells gas at home. Call them back now."}]
    asked = {m["text"] for m in s.messages if m["author"] == "visitor"}
    return {words: moves for words, moves in {**chosen, **found}.items() if words not in asked or words == s.messages[-1]["text"]}
