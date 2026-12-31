"""'We do not do that' needs a fact that says so. What the company information leaves open goes to a person."""

import pytest

from tresen import db as d
from tresen import demo
from tresen.agent import _Desk

from .conftest import rows
from .test_days import situation

FACTS = [{"id": 1, "title": "What we do not repair", "text": "We do not repair e-scooters."}, {"id": 2, "title": "Warranty", "text": "12 months on our work."},
         {"id": 3, "title": "Was wir nicht machen", "text": "Keine Lackierungen."}]


@pytest.mark.parametrize("reply, sources, fine", [
    ("We only service tank water heaters, so we don’t work on tankless units like a Rinnai.", ["S1"], False),
    ("Sorry, we don't install solar panels.", [], False),
    ("Sorry, we do not repair hoverboards.", ["F2"], False),  # that fact says nothing about it
    ("Unfortunately we're unable to repair hoverboards.", ["ABOUT"], False),
    ("Wir reparieren leider keine Lastenräder.", ["S1"], False),
    ("Leider bieten wir das nicht an.", ["S1"], False),
    ("Nous ne réparons pas les trottinettes.", ["S1"], False),
    ("Sorry, we do not repair e-scooters.", ["F1"], True),
    ("Wir lackieren leider nicht, das machen wir nicht.", ["F3"], True),
    ("Our standard inspection is for bicycles only, so we can't offer it for a scooter.", ["S1"], True),
    ("We're closed on Sundays, so we can't repair it on Sunday.", ["HOURS"], True),
    ("We don't have a free time at 10:00.", ["S1"], True),
    ("I don't know whether we repair hoverboards.", [], True),
    ("Yes, we repair e-bikes.", ["S1"], True)])
def test_no_needs_a_fact(reply, sources, fine):
    s = situation(("visitor", "?"))
    s.facts, s.services = FACTS, [{"id": 1, **demo.SERVICES[0]}]
    assert _Desk(s, True)._says_no_without_a_fact(reply, sources) != fine


def test_it_ends_with_a_person_and_without_the_no(db, desk, shop, script, services):
    wrong = "We only work on bicycles, so we don't repair wheelchairs."
    cited = {"states_company_facts": True, "sources": [f"S{services['Standard inspection']}"]}
    script.plan({"reply": wrong, **cited}, {"move": "hand_over", "reply": wrong, "reason": "Asks about wheelchairs.", **cited}, {"move": "hand_over", "reason": "Asks about wheelchairs."})
    desk.answer(shop, desk.start(shop, "Do you repair wheelchairs?"))
    assert rows(db, shop, d.conversations)[-1]["status"] == "waiting"
    assert "wheelchairs" not in rows(db, shop, d.messages)[-1]["text"]
    assert "Do not say no".casefold() in script.asked[1][-1]["content"].casefold()
