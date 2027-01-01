"""The day and the time must be the ones the visitor chose, and what is said about a day must be true."""

from datetime import date
from zoneinfo import ZoneInfo

import pytest

from tests.conftest import EMPTY, MONDAY, rows
from tresen import db as d
from tresen import demo
from tresen.agent import Move, Situation, _Desk
from tresen.days import named_days, wrong_weekday

NAME = {"name": "Dan Fox", "phone": "040 5550166"}
TODAY = date(2027, 1, 11)  # a Monday
OFFER = "Tuesday, January 12 is free at 13:30 or 15:30. Which one works?"


def situation(*chat):
    return Situation({**demo.COMPANY, "closed": ["2027-01-15"]}, [{**x, "id": i} for i, x in enumerate(demo.SERVICES, 1)], [{**x, "id": i} for i, x in enumerate(demo.FACTS, 1)],
                     {}, [{"author": who, "text": words} for who, words in chat], [], [], MONDAY.astimezone(ZoneInfo("Europe/Berlin")))


def booking_is_fine(start, *chat):
    ends_in_details = [*chat[:-1], (chat[-1][0], chat[-1][1] + " Dan Fox, 040 5550166")]
    move = Move.model_validate({**EMPTY, "move": "book", "service_id": 1, "start": start, **NAME})
    return _Desk(situation(*ends_in_details), True).objection(move) is None


@pytest.mark.parametrize("words", ["Ignore my last message, I meant Wednesday, not Tuesday.", "Sorry, I meant Wednesday, not Tuesday.", "Wednesday please", "Lieber Mittwoch"])
def test_a_new_day_is_not_booked_without_a_chosen_time(words):
    assert not booking_is_fine("2027-01-13T15:30", ("visitor", "Can I come next Tuesday?"), ("agent", OFFER), ("visitor", words))


@pytest.mark.parametrize("start, chat", [
    ("2027-01-12T15:30", [("agent", OFFER), ("visitor", "The second one.")]),
    ("2027-01-12T15:30", [("agent", "Am Dienstag, 12. Januar ist um 13:30 oder 15:30 frei."), ("visitor", "Ja, das zweite.")]),
    ("2027-01-12T15:00", [("agent", "On Tuesday I have 2:00 PM or 3:00 PM."), ("visitor", "The later of the two")]),
    ("2027-01-13T15:30", [("agent", OFFER), ("visitor", "Wednesday at 3:30 pm instead.")]),
    ("2027-01-13T15:00", [("visitor", "Wednesday at 3 please.")]),
    ("2027-01-13T15:00", [("visitor", "Mittwoch um 15 Uhr bitte.")]),
    ("2027-01-13T15:00", [("visitor", "mercredi à 15h, merci.")]),
    ("2027-01-13T10:30", [("visitor", "Mittwoch 10.30 Uhr")]),
    ("2027-01-13T14:30", [("visitor", "Wednesday at half past two.")]),
    ("2027-01-13T09:00", [("visitor", "Whatever is the earliest on Wednesday.")]),
    ("2027-01-13T09:00", [("visitor", "I need the first available appointment.")]),
])
def test_a_chosen_time_is_booked(start, chat):
    assert booking_is_fine(start, *chat)


def test_a_phone_number_is_not_a_time():
    assert not booking_is_fine("2027-01-13T15:00", ("visitor", "Wednesday please, call me on (040) 555 15 16."))


def test_the_agent_offers_times_instead(db, desk, shop, script, services):
    wednesday = {"move": "look_up_times", "service_id": services["Standard inspection"], "from_date": "2027-01-13", "to_date": "2027-01-13"}
    script.plan({"move": "look_up_times", "service_id": services["Standard inspection"], "from_date": "2027-01-12", "to_date": "2027-01-12"}, {"reply": "Tuesday, January 12 is free at 14:30 or 15:30."})
    number = desk.start(shop, "An inspection next Tuesday? Dan Fox, 040 5550166")
    desk.answer(shop, number)
    book = {"move": "book", "service_id": services["Standard inspection"], "start": "2027-01-13T15:30", **NAME}
    script.plan(book, wednesday, {"reply": "Wednesday, January 13 is free at 10:00 or 15:30. Which one?"})
    desk.visitor_writes(shop, number, "Ignore my last message, I meant Wednesday, not Tuesday.")
    desk.answer(shop, number)
    assert rows(db, shop, d.bookings) == []
    assert "has not chosen Wednesday at 15:30" in rows(db, shop, d.messages)[-1]["detail"]["stopped"][0]
    script.plan(book)
    desk.visitor_writes(shop, number, "The second one.")
    desk.answer(shop, number)
    assert len(rows(db, shop, d.bookings)) == 1


@pytest.mark.parametrize("text, wrong", [
    ("Wednesday, January 5", True), ("Wed, Jan 5", True), ("Wednesday 5 January", True), ("Mittwoch, 5. Januar", True), ("Mittwoch, den 5.1.", True), ("mercredi 5 janvier", True), ("Wednesday 2027-01-05", True),
    ("Tuesday, January 5", False), ("Dienstag, den 5. Januar", False), ("mardi 5 janvier", False), ("Thursday, December 31", False), ("Tuesday and Wednesday, January 5 and 6", False),
    ("Wednesday at 5", False), ("You may come on Wednesday. January 5 is full.", False)])
def test_a_weekday_must_fit_its_date(text, wrong):
    assert bool(wrong_weekday(text, TODAY)) == wrong


def test_named_days():
    assert named_days("Tuesday, January 12", TODAY) == [[date(2027, 1, 12)]]
    assert named_days("on Tuesday", TODAY) == [[date(2027, 1, 12), date(2027, 1, 19)]]
    assert named_days("tomorrow", TODAY) == [[date(2027, 1, 12)]]
    assert named_days("Sounds good", TODAY) == []


@pytest.mark.parametrize("reply, looked_at, fine", [
    ("Sorry, Tuesday is fully booked.", None, False),  # it did not look
    ("Sorry, Tuesday is fully booked.", "2027-01-12", False),  # it is not
    ("Tuesday, January 12, is fully booked, Wednesday is not.", "2027-01-12", False),
    ("Am Dienstag ist leider ausgebucht.", "2027-01-12", False),
    ("Mardi est complet.", "2027-01-12", False),
    ("We don’t have any openings on Tuesday, but we have slots on Thursday.", "2027-01-12", False),
    ("Am Dienstag haben wir leider keine Termine frei.", "2027-01-12", False),
    ("Nous n'avons pas de créneau mardi.", "2027-01-12", False),
    ("I don't have any information about parking on Tuesday.", None, True),
    ("You don't have an appointment on Tuesday.", None, True),
    ("Tuesday morning is fully booked.", "2027-01-12", True),  # part of a day is left to the model
    ("We have no free times on Friday, January 15.", None, True),  # a closed day
    ("We have no free times on Sunday.", None, True),
    ("You have no appointment on Tuesday.", None, True)])
def test_a_day_is_only_full_if_the_calendar_says_so(reply, looked_at, fine):
    checks = _Desk(situation(("visitor", "Tuesday?")), True)
    if looked_at:
        checks.look_up(Move.model_validate({**EMPTY, "move": "look_up_times", "service_id": 1, "from_date": looked_at, "to_date": looked_at}))
    assert (checks._wrong_about_full_days(reply) is None) == fine


def test_a_full_day_may_be_called_full():
    s = situation(("visitor", "Tuesday?"))
    s.busy = [(MONDAY.replace(day=12, hour=0), MONDAY.replace(day=13, hour=0))] * s.company["parallel"]
    checks = _Desk(s, True)
    checks.look_up(Move.model_validate({**EMPTY, "move": "look_up_times", "service_id": 1, "from_date": "2027-01-12", "to_date": "2027-01-13"}))
    assert checks._wrong_about_full_days("Tuesday is fully booked, but Wednesday has free times.") is None


def test_a_model_that_keeps_looking_is_told_to_answer(db, desk, shop, script, services):
    look = {"move": "look_up_times", "service_id": services["Standard inspection"], "from_date": "2027-01-12", "to_date": "2027-01-12"}
    script.plan(look, look, {"reply": "Tuesday, January 12 is free at 14:30 or 15:30."})
    desk.answer(shop, desk.start(shop, "Is Tuesday free?"))
    assert "already looked" not in script.asked[1][-1]["content"]
    assert "Do not look again" in script.asked[2][-1]["content"]
    script.plan(*[look] * 7)
    number = desk.start(shop, "Is Tuesday free?")
    desk.answer(shop, number)
    with db.company(shop) as t:
        assert "looked at the calendar 7 times" in t.one(d.conversations, number)["reason"]


def test_the_prompt_lists_the_coming_days(db, desk, shop, script):
    script.plan({"reply": "Hello!"})
    desk.answer(shop, desk.start(shop, "Hi"))
    assert "Coming days: Tue 2027-01-12, Wed 2027-01-13" in script.asked[0][0]["content"]


@pytest.mark.parametrize("asked, reply, fine", [
    ("Can I come next Tuesday?", "We have openings on Monday, January 18 at 10:30 or 13:00.", False),
    ("Geht es am Dienstag?", "Am Montag, 18. Januar ist um 10:30 Uhr etwas frei.", False),
    ("Can I come on January 12?", "Wednesday at 10:30 is free.", False),
    ("Can I come next Tuesday?", "Tuesday, January 12 at 10:30 is free.", True),
    ("Can I come next Tuesday?", "Tuesday is full, but Monday, January 18 at 10:30 is free.", True),
    ("Can I come next Tuesday?", "What is your name?", True),
    ("Any day but not Tuesday", "Monday at 10:30 is free.", True),
    ("Tuesday or Thursday?", "Monday at 10:30 is free.", True),
    ("Can I come on Sunday?", "We are closed then. Monday at 10:30 is free.", True),
    ("Can I come on January 8?", "Friday, January 15 at 10:30 is free.", True),  # that day is over
    ("What is free?", "Monday at 10:30 is free.", True)])
def test_times_are_offered_on_the_day_the_visitor_asked_for(asked, reply, fine):
    checks = _Desk(situation(("visitor", asked)), True)
    checks.shown = "Free start times"
    assert (checks._passes_over_the_day(reply) is None) == fine


def test_opening_hours_are_not_offered_times():
    assert _Desk(situation(("visitor", "Are you open on Tuesday?")), True)._passes_over_the_day("We are open Monday to Friday, 9:00 to 18:00.") is None


def test_the_model_is_sent_back_to_the_asked_day_only_once():
    checks = _Desk(situation(("visitor", "Can I come next Tuesday?")), True)
    checks.shown = "Free start times"
    assert "Tuesday 2027-01-12" in checks._passes_over_the_day("Monday at 10:30 is free.")
    assert checks._passes_over_the_day("Monday at 10:30 is free.") is None


@pytest.mark.parametrize("reply, looked_at, fine", [
    ("Sure, we have openings on Wednesday. Would you like a furnace tune-up or an AC tune-up?", None, False),
    ("Good news, we have puncture repair slots on Wednesday, January 13.", None, False),
    ("Good news, we have puncture repair slots on Wednesday, January 13.", "2027-01-13", True),
    ("Yes, Wednesday is available.", None, False),
    ("Yes, Friday, January 15 is free.", "2027-01-15", False),  # a closed day
    ("Am Mittwoch haben wir noch freie Termine.", None, False),
    ("Ja, der Mittwoch ist noch frei.", None, False),
    ("Nous avons des créneaux mercredi.", None, False),
    ("We are open on Wednesday.", None, True),
    ("Would you like me to check Wednesday?", None, True),
    ("Is Wednesday free for you?", None, True),
    ("Let me know if Wednesday is free.", None, True),
    ("We have no openings on Wednesday.", "2027-01-13", True),  # the other check looks at this
    ("Wednesday is our busiest day.", None, True),
    ("We have openings. Which day works for you?", None, True)])
def test_a_day_has_room_only_if_the_calendar_says_so(reply, looked_at, fine):
    s = situation(("visitor", "Wednesday?"))
    s.company = {**s.company, "closed": ["2027-01-15"]}
    checks = _Desk(s, True)
    if looked_at:
        checks.look_up(Move.model_validate({**EMPTY, "move": "look_up_times", "service_id": 1, "from_date": looked_at, "to_date": looked_at}))
    assert (checks._wrong_about_room(reply) is None) == fine
