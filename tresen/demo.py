"""A made-up bicycle workshop, used by the demo, the tests and the evals."""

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


def fill(db, company_id: int) -> None:
    from . import db as d
    with db.company(company_id) as t:
        for s in SERVICES:
            t.add(d.services, **s)
        for f in FACTS:
            t.add(d.facts, **f)
