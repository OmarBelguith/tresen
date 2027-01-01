"""Someone who gets nowhere reaches a person, without having to ask for one."""

import pytest

from tests.conftest import rows
from tresen import db as d
from tresen.agent import says_it_did_not_help


def talk(desk, shop, script, *words):
    """The model has the same answer for everything. Returns the conversation and how many messages it took until it was handed over."""
    number = None
    for n, text in enumerate(words, 1):
        script.plan({"reply": "Okay?"})  # fits every language
        if number is None:
            number = desk.start(shop, text)
        else:
            desk.visitor_writes(shop, number, text)
        desk.answer(shop, number)
        with desk.db.company(shop) as t:
            if t.one(d.conversations, number)["status"] == "waiting":
                return number, n
    return number, None


@pytest.mark.parametrize("words, after", [
    (("How much is a visit?", "That's not what I asked.", "No, you still don't get it.", "This is the same answer again."), 3),
    (("Can someone come tomorrow?", "Those times don't work.", "None of these work either.", "We're going in circles here."), 4),
    (("Is it open?", "That didn’t answer my question", "Friday maybe", "you didnt answer my question"), 4),
    (("How much?", "You keep saying the same thing"), 2),
    (("How much?", "That doesn't help.", "You don't understand me"), 3),
    (("Was kostet das?", "Das habe ich nicht gefragt.", "Sie verstehen mich nicht!"), 3),
    (("Was kostet das?", "Das war nicht meine Frage.", "Das hilft mir leider nicht."), 3),
    (("Was kostet das?", "Wir drehen uns im Kreis."), 2),
    (("Was kostet das?", "Immer wieder die gleiche Antwort"), 2),
    (("Combien ça coûte ?", "Ce n'est pas ma question.", "Vous ne comprenez pas."), 3),
    (("Combien ça coûte ?", "On tourne en rond"), 2)])
def test_going_in_circles_ends_with_a_person(desk, shop, script, words, after):
    assert talk(desk, shop, script, *words)[1] == after


@pytest.mark.parametrize("words", [
    ("How much is a visit?", "That's not what I asked.", "Ah yes, Tuesday please"),
    ("Can someone come tomorrow?", "Those times don't work.", "None of these work either.", "Do you have Friday?"),
    ("My bike makes the same noise again", "The brakes still don't work"),
    ("We're going in circles on the track, which tyres do you have?",),
    ("My old repair shop didn't understand the problem", "You don't get many of these, do you?", "It doesn't help that it rains"),
    ("Das Rad macht schon wieder Geräusche", "Ich verstehe", "Die Bremse geht nicht")])
def test_ordinary_chats_are_left_alone(desk, shop, script, words):
    assert talk(desk, shop, script, *words)[1] is None


def test_a_chat_given_back_starts_afresh(db, desk, shop, script):
    number, _ = talk(desk, shop, script, "How much?", "That's not what I asked.", "You don't understand me")
    script.moves.clear()
    assert rows(db, shop, d.conversations)[-1]["reason"] == "Gets nowhere with the agent's answers."
    desk.person_writes(shop, number, "Mara", "It is 79 euros.")
    assert [x["asked"] for x in desk.today(shop)["to_learn"]] == ["How much?"]
    desk.set_status(shop, number, "agent", "Mara")
    script.plan({"reply": "Which day works for you?"})
    desk.visitor_writes(shop, number, "That's not what I asked.")
    desk.answer(shop, number)
    assert rows(db, shop, d.conversations)[-1]["status"] == "agent"


@pytest.mark.parametrize("text, no_help", [
    ("this is helpful", False), ("That helps, thanks!", False), ("Does that help?", False), ("Same thing again tomorrow please", False), ("Can I get the same answer by email?", False),
    ("that isn't helpful", True), ("It's not helping", True), ("this still doesnt help me at all", True), ("You already told me that", True), ("Still not answering my question!", True)])
def test_thanks_are_no_complaint(text, no_help):
    assert says_it_did_not_help(text) == no_help


def test_long_messages_hold_more_than_the_complaint():
    assert says_it_did_not_help("That's not what I asked.")
    assert not says_it_did_not_help("That's not what I asked. " + "My furnace is an old one from the eighties. " * 5)
