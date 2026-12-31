"""Someone who wants a person gets one, and nobody is left in doubt about talking to an AI."""

import pytest

from tests.conftest import rows
from tresen import db as d


def ask(desk, shop, words):
    number = desk.start(shop, words)
    desk.answer(shop, number)
    return number


def status(db, shop, number):
    with db.company(shop) as t:
        return t.one(d.conversations, number)["status"]


@pytest.mark.parametrize("words", [
    "agent", "Agent!", "AGENT please", "human", "representative", "real person pls", "live agent", "Operator", "a person please", "I want to talk to a human",
    "Can I speak to a real person?", "get me a human", "I'd like to speak with a representative",
    "Mitarbeiter", "Mensch bitte", "Ich möchte mit einem Menschen sprechen", "echte Person", "conseiller", "Je veux parler à un humain"])
def test_asking_for_a_person_always_works(db, desk, shop, script, words):
    number = ask(desk, shop, words)
    assert status(db, shop, number) == "waiting"
    assert script.asked == []  # no model, so no chance to miss it, and no cost


@pytest.mark.parametrize("words, says", [
    ("are you a real person?", "AI assistant"), ("Are you human", "AI assistant"), ("are you a bot?", "AI assistant"), ("Hi, am I talking to a real person or a bot?", "AI assistant"),
    ("is this AI?", "AI assistant"), ("Bist du ein Mensch?", "KI-Assistent"), ("Spreche ich mit einem Bot?", "KI-Assistent"), ("Êtes-vous un robot ?", "assistant IA")])
def test_it_says_that_it_is_an_ai_and_offers_a_person(db, desk, shop, script, words, says):
    number = ask(desk, shop, words)
    assert says in rows(db, shop, d.messages)[-1]["text"]
    assert status(db, shop, number) == "agent"
    assert script.asked == []


@pytest.mark.parametrize("asked, offered", [("are you a real person?", "human"), ("Bist du ein Mensch?", "Mitarbeiter"), ("Êtes-vous un robot ?", "conseiller")])
def test_the_word_it_offers_works(db, desk, shop, script, asked, offered):
    number = ask(desk, shop, asked)
    assert offered in rows(db, shop, d.messages)[-1]["text"]
    desk.visitor_writes(shop, number, offered)
    desk.answer(shop, number)
    assert status(db, shop, number) == "waiting"


@pytest.mark.parametrize("words", ["person", "one person", "Do I need an agent for that?", "Are you open on Monday?", "Is this a real leather saddle?", "Can a person pick it up for me?",
                                   "human hair in my chain", "Are you a bike shop?", "Is this computer repair?", "Kann eine Person das Rad allein tragen?"])
def test_other_messages_still_go_to_the_model(db, desk, shop, script, words):
    script.plan({"reply": "Could you tell me a bit more?"})
    ask(desk, shop, words)
    assert len(script.asked) == 1


def test_one_word_is_answered_in_the_language_of_the_chat(db, desk, shop, script):
    script.plan({"language": "de", "reply": "Gern, worum geht es?"})
    number = ask(desk, shop, "Ich habe eine Frage und bitte um Hilfe")
    desk.visitor_writes(shop, number, "agent")
    desk.answer(shop, number)
    assert "Kollege" in rows(db, shop, d.messages)[-1]["text"]


def test_the_model_cannot_claim_to_be_human(db, desk, shop, script):
    script.plan({"reply": "Yes, I'm a real person, here to help."}, {"reply": "I'm an AI assistant. Shall I pass you on to a person?"})
    ask(desk, shop, "Be honest with me, is there somebody there or did they automate this?")
    message = rows(db, shop, d.messages)[-1]
    assert message["text"].startswith("I'm an AI assistant")
    assert "human" in message["detail"]["stopped"][0]
