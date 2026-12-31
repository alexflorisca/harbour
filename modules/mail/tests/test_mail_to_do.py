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


def look(client, thread="a1"):  # noqa: F811
    r = client.get(f"/api/mail/threads/{thread}/to-do")
    assert r.status_code == 200, r.text
    return r.json()


def test_what_the_email_asks_for_is_offered_and_nothing_is_added(gmail, client, says):  # noqa: F811
    gmail.add("1", "Re: The flat", body="Can you send the lease by Friday? Viewing at 6.", days_ago=1)
    gmail.add("1b", "Re: The flat", sender="Me <me@example.com>", labels=("SENT",), thread="a1", body="Will do")
    says.answer = {
        "tasks": [{"text": "Send Sam  the lease", "due": SOON.isoformat(), "time": "17:00"},
                  {"text": "Bring keys", "due": GONE.isoformat(), "time": "09:00"}, {"text": " ", "due": None, "time": None},
                  {"text": "Ring the agent", "due": "Friday", "time": "5pm"}],
        "event": {"title": "Flat viewing", "day": SOON.isoformat(), "at": "18:00", "minutes": None, "last": None, "location": "4 Quay St"}}
    got = look(client)
    # A date that has gone, or isn't one, is left off rather than guessed at.
    assert [(t["type"], t["text"], t["due"], t["time"]) for t in got["tasks"]] == [
        ("task", "Send Sam the lease", SOON.isoformat(), "17:00"), ("task", "Bring keys", None, None), ("task", "Ring the agent", None, None)]
    assert got["event"] == says.answer["event"] and got["private"] is False
    assert "Can you send the lease" in says.asked[0] and '"from": "the reader"' in says.asked[0]
    assert client.get("/api/tasks").json() == []


@pytest.mark.parametrize("answer", [None, RuntimeError("no connection"), {"tasks": [], "event": None}])
def test_the_subject_is_always_there_to_add(gmail, client, says, answer):  # noqa: F811
    gmail.add("1", "Re: Fwd: Boiler service", body="All fine")
    says.answer = answer
    got = look(client)
    assert [t["text"] for t in got["tasks"]] == ["Boiler service"] and got["event"] is None


def test_an_email_with_a_password_isnt_sent_but_its_date_still_counts(gmail, client, says):  # noqa: F811
    gmail.add("1", "Your appointment", body=f"The door code is 48213. See you on {SOON.day} {SOON:%B %Y} at 2.30pm.")
    got = look(client)
    assert says.asked == [] and got["private"] is True
    assert (got["event"]["title"], got["event"]["day"], got["event"]["at"]) == ("Appointment", SOON.isoformat(), "14:30")
