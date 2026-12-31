"""The shopping list: always there, each thing on it once, and easy to add to however it is said."""

import json
from pathlib import Path

import pytest

from app import items, quickadd, shopping, tasks, typed, voice
from app.db import transaction
from app.shopping_words import aisle_of, thing, things, together
from test_typed import reader  # noqa: F401
from test_voice import client  # noqa: F401


def on_list(name="Shopping"):
    return {t["text"] for t in tasks.list_tasks(list_name=name)}


def said(text):
    """What Speak and Ask would put on which list."""
    return {(a["text"], a.get("list")) for a in voice.plan(text)}


def test_there_is_always_one_and_what_people_call_it_leads_to_it(client):  # noqa: F811
    assert [(l["name"], l["open"]) for l in client.get("/api/tasks/lists").json() if l["shopping"]] == [("Shopping", 0)]
    tasks.add("Rice", list_name="Groceries")
    tasks.add("Bread", list_name="shopping")
    client.post("/api/tasks", json={"text": "Milk #shopping", "quick": True})
    assert [l["name"] for l in tasks.lists()] == ["Groceries"] and on_list("Groceries") == {"Rice", "Bread", "Milk"}
    # Still the one when everything on it is bought.
    for t in tasks.list_tasks():
        tasks.update(t["id"], {"done": True})
    assert shopping.the_list()["name"] == "Groceries"


def test_each_thing_is_on_it_once(client):  # noqa: F811
    first = tasks.add("Onions", list_name="Shopping")
    again = client.post("/api/tasks", json={"text": "some onion", "list": "shopping"}).json()
    assert again["id"] == first["id"] and again["already"] is True
    # An amount goes on the line there is.
    assert tasks.add("3 onions", list_name="Shopping")["id"] == first["id"]
    tasks.add("Red onions", list_name="Shopping")
    assert on_list() == {"3 onions", "Red onions"}
    # Bought is bought: wanting more of it is a new line. Other lists hold whatever they are given.
    tasks.update(first["id"], {"done": True})
    tasks.add("Milk", list_name="Shopping")
    tasks.update(tasks.add("milk", list_name="Shopping")["id"], {"done": True})
    assert "already" not in tasks.add("Milk", list_name="Shopping")
    assert tasks.add("Call Sam", list_name="Home")["id"] != tasks.add("Call Sam", list_name="Home")["id"]


def test_an_amount_is_added_to_what_is_there(client):  # noqa: F811
    first = tasks.add("3 onions", list_name="Shopping")
    for more, total in [("an onion", "4 onions"), ("two more onions", "6 onions"), ("6 onions", "12 onions")]:
        again = client.post("/api/tasks", json={"text": more, "list": "Shopping"}).json()
        assert (again["id"], again["text"], again["added_to"]) == (first["id"], total, True)
    assert tasks.add("onions", list_name="Shopping")["already"] and on_list() == {"12 onions"}
    # Said to Speak, and sent twice because the first answer was lost.
    [action] = voice.plan("Add an onion to the shopping list")
    for _ in range(2):
        client.post("/api/voice/apply", json={"actions": [action]}, headers={"Idempotency-Key": "k"})
    assert on_list() == {"13 onions"}
    # One for a certain day is apart, and what was bought isn't added to.
    tasks.update(first["id"], {"done": True})
    dated = tasks.add("2 onions", due="2030-01-01", list_name="Shopping")
    tasks.add("an onion", list_name="Shopping")
    assert on_list() == {"2 onions", "an onion"} and tasks.get(dated["id"])["text"] == "2 onions"


@pytest.mark.parametrize("line, more, expected", [
    ("An onion", "another onion", "2 onions"),
    ("Onions", "5 onions", "5 onions"),
    ("3 onions", "400 g onions", "3 + 400 g onions"),
    ("3 + 400 g onions", "an onion", "4 + 400 g onions"),
    ("1.7 kg potatoes", "1 kg of potatoes", "2.7 kg potatoes"),
    ("500 g flour", "1 kg flour", "1.5 kg flour"),
    ("a pint of milk", "2 pints of milk", "1.4 litres milk"),
    ("¼ tsp hing", "¼ tsp asafoetida", "½ tsp asafoetida"),
    ("a loaf of bread", "a loaf of bread", "2 loaves of bread"),
    ("A birthday card for Sam", "a birthday card for Sam", "2 birthday cards for Sam"),
    ("400g tin tomatoes", "2 tins of tomatoes", "3 tins tomatoes"),
    ("3 garlic cloves", "a clove of garlic", "4 cloves garlic"),
    ("half a dozen eggs", "a dozen eggs", "18 eggs"),
    ("2% milk", "2% milk", "2% milk"),
])
def test_amounts_are_added_up(line, more, expected):
    assert thing(line) == thing(more) == thing(expected) and together(line, more) == expected


@pytest.mark.parametrize("request_, expected", [
    ("Add onions to the shopping list.", {"Onions"}),
    ("can you put some milk, eggs and bread on my shopping list please", {"Milk", "Eggs", "Bread"}),
    ("add onions to shopping", {"Onions"}),
    ("add an onion and two more limes to the shopping list", {"An onion", "2 limes"}),
    ("add extra virgin olive oil to the shopping list", {"Extra virgin olive oil"}),
    ("add to the shopping list olive oil and pasta", {"Olive oil", "Pasta"}),
    ("shopping-onions", {"Onions"}),
    ("Shopping list: onions, salt and vinegar crisps", {"Onions", "Salt and vinegar crisps"}),
    ("We're out of washing up liquid", {"Washing up liquid"}),
    ("we've nearly run out of dishwasher tablets", {"Dishwasher tablets"}),
])
def test_it_can_be_asked_for_in_many_ways(client, request_, expected):  # noqa: F811
    assert said(request_) == {(t, "Shopping") for t in expected}
    assert voice.asks_to_add(request_)


def test_other_things_people_say_stay_what_they_were(client):  # noqa: F811
    for text in ("I'm out of the office on Friday", "book a shopping trip with Sam", "we're out of time", "take the shopping-list home"):
        assert {where for _, where in said(text)} == {None}, text
    assert said("add onions to the shopping list. Remind me to call Sam") == {("Onions", "Shopping"), ("Call Sam", None)}
    assert said("Add onions to the shopping list. Call the plumber") == {("Onions", "Shopping"), ("Call the plumber", None)}
    with transaction() as c:
        items.create_item(c, kind="note", title="Garden plans", body_html="<p>Seeds</p>")
    [to_note] = voice.plan("add onions to my garden note")
    assert to_note["into"]["title"] == "Garden plans"


@pytest.mark.parametrize("case", json.loads((Path(__file__).parent / "quickadd_shopping.json").read_text()), ids=lambda c: c["said"])
def test_it_can_be_typed_where_tasks_are_added(case):
    """quickadd.test.ts goes through the same list."""
    read = quickadd.parse(case["said"])
    assert (read["text"], read["list"]) == (case["text"], case["list"])


def test_what_is_typed_for_the_list_can_have_a_day():
    read = quickadd.parse("shopping-bread tomorrow")
    assert (read["text"], read["list"]) == ("bread", "Shopping") and read["due"]


def test_several_things_typed_at_once_on_a_phone_are_a_line_each(client):  # noqa: F811
    client.post("/api/tasks", json={"text": "shopping- milk, fish and chips, eggs", "quick": True})
    assert on_list() == {"milk", "fish and chips", "eggs"}


def test_the_ai_isnt_asked_about_what_is_plain(client, reader):  # noqa: F811
    assert [a["text"] for a in typed.plan("shopping-onions")["actions"]] == ["Onions"] and not reader.sent


def test_things_are_told_apart():
    assert thing("3 onions") == thing("an onion") == thing("Onions") != thing("red onions")
    assert thing("400 g chicken thighs") == thing("chicken thigh")
    assert thing("牛奶") == "牛奶"
    assert things("ham and cheese and some milk") == ["ham and cheese", "milk"]


@pytest.mark.parametrize("aisle, lines", [
    ("Fruit and vegetables", ["3 onions", "1 inch ginger root", "a handful of cilantro leaves", "red peppers", "2 lemons"]),
    ("Meat and fish", ["400 g chicken thighs", "salmon fillets"]),
    ("Dairy, eggs and chilled", ["Milk", "6 eggs", "250 g butter"]),
    ("Pasta, rice and pulses", ["185 g basmati rice", "red lentils"]),
    ("Tins and stock", ["500 ml chicken stock", "2 tins chopped tomatoes", "coconut milk"]),
    ("Herbs and spices", ["2 tsp ground cumin", "black pepper", "dried basil", "coriander seeds"]),
    ("Oils, sauces and spreads", ["olive oil", "soy sauce", "peanut butter"]),
    ("Household", ["toilet roll", "washing up liquid"]),
    ("Everything else", ["A present for Sam"]),
])
def test_each_thing_is_in_its_aisle(aisle, lines):
    assert {line: aisle_of(line) for line in lines} == dict.fromkeys(lines, aisle)


def test_only_what_is_to_buy_has_an_aisle(client):  # noqa: F811
    tasks.add("Milk", list_name="Shopping")
    tasks.add("Buy milk", list_name="Home")
    found = {t["text"]: t.get("aisle") for t in client.get("/api/tasks").json()}
    assert found["Milk"]["name"] == "Dairy, eggs and chilled" and found["Milk"]["thing"] == "milk"
    assert found["Buy milk"] is None
