"""The agent can write, book, move and cancel. It must not promise an email or a call that nobody makes."""

import pytest

from tresen import db as d
from tresen.agent import Move, _Desk

from .conftest import EMPTY, rows
from .test_days import situation


@pytest.mark.parametrize("reply, fine", [
    ("Yes, we are insured. I can also email the certificate, would you like that?", False),
    ("Yes, we're insured. If you like, I can email you the certificate.", False),
    ("We install those; a colleague will then call you to arrange it.", False),
    ("Great, we'll get back to you soon.", False),
    ("Would you like me to send you the invoice?", False),
    ("Wir können Ihnen die Unterlagen gern zuschicken.", False),
    ("Wenn Sie möchten, rufe ich Sie an.", False),
    ("Ein Kollege wird Sie anrufen.", False),
    ("Eine Kollegin meldet sich bei Ihnen.", False),
    ("Un collègue vous rappellera.", False),
    ("We can send a technician on Tuesday.", True),
    ("We can send you someone on Tuesday.", True),
    ("We will call you when the bike is ready.", True),
    ("We call when it is ready, usually the same day.", True),
    ("Wir rufen Sie an, sobald das Rad fertig ist.", True),
    ("You can call us or send us an email.", True),
    ("Sie können uns anrufen oder eine E-Mail schicken.", True),
    ("Das kann ich Ihnen leider nicht schicken.", True),
    ("I can't email you from here.", True),
    ("Which time can I offer you?", True)])
def test_what_counts_as_a_promise(reply, fine):
    checks = _Desk(situation(("visitor", "?")), True)
    checks.language = None
    problem = checks._reply(Move.model_validate({**EMPTY, "reply": reply})) or ""
    assert ("nobody is told about this promise" not in problem) == fine
    assert "promise" not in (checks._reply(Move.model_validate({**EMPTY, "move": "hand_over", "reply": reply})) or "")


def test_a_promise_becomes_a_handover(db, desk, shop, script):
    script.plan({"reply": "I can email you the certificate."}, {"move": "hand_over", "reason": "Wants the certificate."})
    number = desk.start(shop, "Are you insured? I need the certificate.")
    desk.answer(shop, number)
    assert rows(db, shop, d.conversations)[-1]["status"] == "waiting"
    assert "email you" not in rows(db, shop, d.messages)[-1]["text"]
