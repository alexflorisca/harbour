"""An open email made into tasks or an event, with a pretend AI."""

from datetime import date, timedelta

import pytest
from test_mail_inbox import client, gmail, install  # noqa: F401

SOON = date.today() + timedelta(days=9)
GONE = date.today() - timedelta(days=2)


@pytest.fixture
def says(monkeypatch):
    """What the AI answers, in `says.answer`, and what it was asked."""
    from app import ai

    says = type("Says", (), {"answer": {"tasks": [], "event": None}, "asked": []})()

    def ask(**kw):
        says.asked.append(kw["content"])
        if isinstance(says.answer, Exception):
            raise says.answer
        return says.answer

    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "elsewhere", lambda: True)
    monkeypatch.setattr(ai, "ask_json", ask)
    return says


def event(client, thread="a1"):  # noqa: F811
    r = client.get(f"/api/mail/threads/{thread}/event")
    assert r.status_code == 200, r.text
    return r.json()


def make(client, thread="a1"):  # noqa: F811
    r = client.post(f"/api/mail/threads/{thread}/task")
    assert r.status_code == 201, r.text
    return r.json()


def on_the_list(client):  # noqa: F811
    return {t["text"]: t for t in client.get("/api/tasks").json()}


def test_several_things_asked_become_subtasks_of_one_linked_to_the_email(gmail, client, says):  # noqa: F811
    gmail.add("1", "Re: The flat", body="Can you send the lease by Friday? Viewing at 6.", days_ago=1)
    gmail.add("1b", "Re: The flat", sender="Me <me@example.com>", labels=("SENT",), thread="a1", body="Will do")
    later = SOON + timedelta(days=3)
    says.answer = {
        "summary": "Get the flat ready  for Sam", "event": None,
        "tasks": [{"text": "Paint the hall", "due": later.isoformat(), "time": None},
                  {"text": "Send Sam  the lease", "due": SOON.isoformat(), "time": "17:00"},
                  {"text": "Bring keys", "due": GONE.isoformat(), "time": "09:00"}, {"text": " ", "due": None, "time": None},
                  {"text": "Ring the agent", "due": "Friday", "time": "5pm"}]}
    got = make(client)
    assert (got["task"]["text"], got["under"], got["private"]) == ("Get the flat ready for Sam", 4, False)
    assert "Can you send the lease" in says.asked[0] and '"from": "the reader"' in says.asked[0]
    tasks = on_the_list(client)
    main = tasks.pop("Get the flat ready for Sam")
    # For the day the first of them is due, so that isn't missed.
    assert (main["due"], main["parent_id"], main["link_title"]) == (SOON.isoformat(), None, "Re: The flat")
    # A date that has gone, or isn't one, is left off rather than guessed at.
    assert {t["text"]: (t["due"], t["time"]) for t in tasks.values()} == {
        "Paint the hall": (later.isoformat(), None), "Send Sam the lease": (SOON.isoformat(), "17:00"),
        "Bring keys": (None, None), "Ring the agent": (None, None)}
    assert {(t["parent_id"], t["link"]) for t in tasks.values()} == {(main["id"], None)}
    # The email shows the one task, and taking it back takes back what's under it.
    assert [t["id"] for t in client.get("/api/gmail/made", params={"thread": "a1"}).json()["tasks"]] == [main["id"]]
    client.delete(f"/api/tasks/{main['id']}")
    assert on_the_list(client) == {}


def test_one_thing_asked_is_one_task(gmail, client, says):  # noqa: F811
    gmail.add("1", "Re: The flat", body="Can you send the lease?")
    says.answer = {"summary": "Sort out the flat", "event": None,
                   "tasks": [{"text": "Send Sam the lease", "due": SOON.isoformat(), "time": "17:00"}]}
    assert make(client)["under"] == 0
    [task] = on_the_list(client).values()
    assert (task["text"], task["due"], task["time"], task["link_title"]) == ("Send Sam the lease", SOON.isoformat(), "17:00", "Re: The flat")


BOILER = "Re: Fwd: Boiler service"


@pytest.mark.parametrize(("subject", "answer", "text"), [
    (BOILER, None, "Boiler service"), (BOILER, RuntimeError("no connection"), "Boiler service"),
    (BOILER, {"summary": " ", "tasks": [], "event": None}, "Boiler service"), ("", None, None),
    (BOILER, {"summary": "Read about the boiler service", "tasks": [], "event": None}, "Read about the boiler service")])
def test_an_email_that_asks_for_nothing_still_makes_a_task(gmail, client, says, subject, answer, text):  # noqa: F811
    gmail.add("1", subject, body="All fine")
    says.answer = answer
    assert make(client)["under"] == 0
    [made] = on_the_list(client)
    assert made == text or not text


def test_half_made_tasks_are_not_left_behind(gmail, client, says, monkeypatch):  # noqa: F811
    from app import tasks

    gmail.add("1", "The flat", body="Two things")
    says.answer = {"summary": "Sort out the flat", "event": None,
                   "tasks": [{"text": "Send the lease", "due": None, "time": None}, {"text": "Bring keys", "due": None, "time": None}]}
    add = tasks.add

    def breaks(text, *a, **kw):
        if text == "Bring keys":
            raise ValueError("no room")
        return add(text, *a, **kw)

    monkeypatch.setattr(tasks, "add", breaks)
    with pytest.raises(ValueError, match="no room"):
        client.post("/api/mail/threads/a1/task")
    assert on_the_list(client) == {}


def test_the_event_is_offered_and_nothing_is_added(gmail, client, says):  # noqa: F811
    gmail.add("1", "Re: The flat", body="Viewing at 6.")
    says.answer = {"summary": "See the flat", "tasks": [{"text": "See the flat", "due": None, "time": None}], "event": {
        "title": "Flat viewing", "day": SOON.isoformat(), "at": "18:00", "minutes": None, "last": None, "location": "4 Quay St"}}
    assert event(client) == {"event": says.answer["event"], "private": False}
    assert on_the_list(client) == {}


def test_an_email_with_a_password_isnt_sent_but_its_date_still_counts(gmail, client, says):  # noqa: F811
    gmail.add("1", "Your appointment", body=f"The door code is 48213. See you on {SOON.day} {SOON:%B %Y} at 2.30pm.")
    got = event(client)
    assert got["private"] is True
    assert (got["event"]["title"], got["event"]["day"], got["event"]["at"]) == ("Appointment", SOON.isoformat(), "14:30")
    made = make(client)
    assert (made["task"]["text"], made["private"], says.asked) == ("Appointment", True, [])
