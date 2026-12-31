"""Requests read at once, without an AI. What matters most is what isn't: anything that could mean something else waits."""

from datetime import date, timedelta

import pytest

from app import gcal, plain, tasks
from test_typed import note, reader  # noqa: F401
from test_voice import client  # noqa: F401

TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def next_day(n):
    """The next Monday (0) to Sunday (6) after today."""
    return (date.today() + timedelta(days=(n - date.today().weekday() - 1) % 7 + 1)).isoformat()


@pytest.fixture(autouse=True)
def connected(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(gcal, "connected", lambda: True)
    monkeypatch.setattr(gcal, "choices", list)


@pytest.mark.parametrize(("said", "text"), [
    ("add a note to tell me to look after my dog", "Look after my dog"),
    ("add a note that the spare key is under the blue pot", "The spare key is under the blue pot"),
    ("Please make a note: paint is called railings, and i liked it", "Paint is called railings, and I liked it"),
    ("note to self, the boiler makes a noise when it rains", "The boiler makes a noise when it rains"),
    ("new note sam likes the green one", "Sam likes the green one"),
])
def test_a_note_in_their_own_words(said, text):
    assert plain.read(said) == [{"type": "note", "text": text}]


@pytest.mark.parametrize(("said", "text", "due", "at"), [
    ("remind me to call the plumber tomorrow", "Call the plumber", TOMORROW, None),
    ("i need to fix the garden gate", "Fix the garden gate", None, None),
    ("tomorrow remind me to call the plumber", None, None, None),
    ("call mum on friday at 5", "Call Mum", next_day(4), "17:00"),
    ("Task: water the ferns", "Water the ferns", None, None),
    ("remind me to put the bins out every tuesday", "Put the bins out", next_day(1), None),
    ("ring priya tomorrow", "Ring Priya", TOMORROW, None),
])
def test_something_to_do(said, text, due, at):
    found = plain.read(said)
    if text is None:
        assert found is None
        return
    assert [(a["type"], a["text"], a["due"], a["time"]) for a in found] == [("task", text, due, at)]


@pytest.mark.parametrize(("said", "text", "day", "at"), [
    ("lunch with sam on friday at 1", "Lunch with Sam", next_day(4), "13:00"),
    ("dentist tuesday 3.30pm", "Dentist", next_day(1), "15:30"),
    ("schedule a meeting with Sam and Jo tomorrow at 10", "Meeting with Sam and Jo", TOMORROW, "10:00"),
])
def test_an_event_with_its_day_and_time(said, text, day, at):
    [found] = plain.read(said)
    assert (found["kind"], found["text"], found["day"], found["at"]) == ("event", text, day, at)


def test_shopping():
    found = plain.read("add milk, eggs and mac and cheese to the shopping list")
    assert [a["text"] for a in found] == ["Milk", "Eggs", "Mac and cheese"]


@pytest.mark.parametrize("said", [
    "add space jam to my list of films to watch",
    "add a note to the garden one",
    "add a note about the boiler",
    "add a note to call the plumber",
    "add a note that the party is on friday",
    "add a note to remind me to ring the vet tomorrow",
    "add a note that the key is in the pot and remind me to get another cut",
    "remind me to ask Jo whether friday works for dinner",
    "remind me to book a table for friday",
    "remind me to call mum and pay the window cleaner",
    "remind me to call mum tomorrow morning",
    "remind me to buy milk",
    "pay the window cleaner every other week",
    "call mum tonight",
    "remind me to call the vet if the cat is still ill",
    "remind me about the party",
    "remind me to plan the 40th",
    "urgent: renew my passport",
    "phone charger is broken",
    "text size is too small",
    "email Jo that I'm running late",
    "finished booking the dentist",
    "move the dentist to monday",
    "lunch with Sam on friday",
    "lunch with Sam at Orchard Cafe on friday at 1",
    "lunch with Sam on friday at 1 and pick up the cake",
    "lunch with Sam at 1 on friday from the 3rd",
    "dinner was lovely",
    "book club on saturday at 7",
    "risotto on wednesday",
    "did my stretching",
    "what time is lunch on friday?",
    "lisbon from 3 to 7 march",
    "mum would like a teapot",
])
def test_what_could_mean_something_else_waits_for_the_ai(said):
    assert plain.read(said) is None


def test_a_task_there_already_may_be_the_one_meant():
    tasks.add("Call the plumber")
    assert plain.read("call the plumber tomorrow") is None


def test_an_existing_note_that_is_named_waits(client):  # noqa: F811
    note("Garden")
    assert plain.read("add a note to my garden note that the fence is loose") is None


def test_nothing_is_sent_for_it(client, reader):  # noqa: F811
    found = client.post("/api/typed/plan", json={"text": "add a note to tell me to look after my dog"}).json()
    assert [a["text"] for a in found["actions"]] == ["Look after my dog"]
    assert "by_rules" not in found
    assert not reader.sent
