"""Not every model service enforces the schema, so an answer may be incomplete."""

import json

import pytest
from pydantic import ValidationError

from tests.conftest import EMPTY, rows
from tresen import db as d
from tresen.agent import read_move
from tresen.gateway import Gateway, Reply

LOOK = {"move": "look_up_times", "service_id": 1, "from_date": "2027-01-12", "to_date": "2027-01-12"}


@pytest.mark.parametrize("text", [json.dumps(LOOK), "```json\n" + json.dumps(LOOK) + "\n```", json.dumps({**EMPTY, **LOOK})])
def test_empty_fields_may_be_left_out(text):
    move = read_move(text)
    assert (move.move, move.service_id, move.reply, move.sources) == ("look_up_times", 1, None, [])


@pytest.mark.parametrize("text", ["Sure, Tuesday works!", "[]", "{}", json.dumps({"action": "look_up_times"}), json.dumps({"move": "fly"}),
                                  json.dumps({"move": "reply", "reply": "It costs 79 €."}),  # does not say whether these are facts
                                  json.dumps({**LOOK, "price": 1})])
def test_what_matters_must_be_there(text):
    with pytest.raises(ValidationError):
        read_move(text)


def test_the_model_is_shown_the_form_and_the_team_the_reason(db, desk, shop):
    class Careless(Gateway):
        asked: list = []

        def __init__(self):
            pass

        def complete(self, messages, schema_name, schema, model=None):
            self.asked.append(messages[-1]["content"])
            return Reply('{"action": "my secret words"}', "careless-1", 0.0, 1)

    desk.gateway = lambda _: Careless()
    number = desk.start(shop, "Is Tuesday free?")
    desk.answer(shop, number)
    assert '"states_company_facts"' in Careless.asked[1]
    with db.company(shop) as t:
        reason = t.one(d.conversations, number)["reason"]
    assert "careless-1" in reason and "move missing" in reason and "secret" not in reason
    assert rows(db, shop, d.messages)[-1]["author"] == "agent"
