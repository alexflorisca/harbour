"""Who is waiting for a reply, with a pretend AI."""

import json
import re

import pytest
from test_mail_inbox import client, drain, gmail, install, know, page  # noqa: F401


@pytest.fixture
def asked(monkeypatch):
    """The AI says yes to any conversation with "please answer" in it; what it was asked is kept."""
    from app import ai

    calls = []

    def answer(**kw):
        if "waiting for the reader to reply" not in kw["system"]:
            return {"points": []}
        calls.append(kw)
        found = re.findall(r'<conversation n="(\d+)">\n(.*?)\n</conversation>', kw["content"], re.DOTALL)
        return {"conversations": [
            {"n": int(n), "reply": "yes" if "please answer" in json.loads(text)["messages"][-1]["text"] else "no",
             "about": json.loads(text)["subject"] + "."} for n, text in found]}

    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "elsewhere", lambda: True)
    monkeypatch.setattr(ai, "ask_json", answer)
    return calls


def add(gmail, mid, who, body, to=None, **more):  # noqa: F811
    gmail.add(mid, f"From {who}", sender=f"{who.title()} <{who}@uni.edu>", body=body, **more)
    if to:
        next(h for h in gmail.messages[mid]["payload"]["headers"] if h["name"] == "To")["value"] = to


def refresh(client):  # noqa: F811
    client.post("/api/mail/refresh")
    drain()


def waiting(client):  # noqa: F811
    return [p["name"] for p in client.get("/api/mail/waiting").json()["people"]]


def picks(client):  # noqa: F811
    return {p["id"]: p for p in client.get("/api/mail/waiting/picks").json()["picks"]}


def test_nobody_is_named_until_the_picks_were_checked(gmail, client, asked):  # noqa: F811
    know("bea@uni.edu")
    add(gmail, "1", "bea", "Friday at six, please answer", days_ago=1)
    # Someone who never wrote before counts too, and waited longer.
    add(gmail, "2", "cy", "Can I borrow a ladder? please answer", days_ago=3)
    add(gmail, "3", "dee", "Thanks for the ladder", days_ago=1)
    refresh(client)

    found = client.get("/api/mail/waiting/picks").json()
    assert (found["shown"], found["reading"], waiting(client)) == (False, 0, [])
    assert {p["id"]: (p["waiting"], p["new"], p["about"]) for p in found["picks"]} == {
        "a1": (True, False, "From bea"), "a2": (True, True, "From cy"), "a3": (False, True, "From dee")}

    client.put("/api/mail/waiting/shown", json={"shown": True})
    assert waiting(client) == ["Cy", "Bea"]
    assert client.get("/api/mail/threads/a1").json()["waiting"] is True
    client.put("/api/mail/waiting/shown", json={"shown": False})
    assert waiting(client) == []


def test_only_unanswered_mail_sent_to_you_is_read(gmail, client, asked):  # noqa: F811
    add(gmail, "1", "bea", "please answer", days_ago=3)
    gmail.add("1r", "Re", sender="Me <me@example.com>", labels=("SENT",), thread="a1", days_ago=2)
    add(gmail, "2", "cy", "copied in, please answer", to="team@uni.edu")
    add(gmail, "3", "dee", "long ago, please answer", days_ago=20)
    add(gmail, "4", "eve", "The door code is 48213, please answer")
    gmail.add("5", "Weekly news", sender="News <news@letters.io>", body="please answer",
              headers={"List-Unsubscribe": "<https://letters.io/u>"})
    refresh(client)
    assert asked == []
    found = client.get("/api/mail/waiting/picks").json()
    assert (found["picks"], found["private"], found["reading"]) == ([], 1, 0)


def test_a_conversation_is_read_again_only_when_another_email_comes(gmail, client, asked):  # noqa: F811
    client.put("/api/mail/waiting/shown", json={"shown": True})
    add(gmail, "1", "bea", "Friday? please answer\n\nOn Mon, 1 Dec 2026 at 10:00, Me <me@example.com> wrote:\n> an old secret plan",
        days_ago=2)
    refresh(client)
    refresh(client)
    assert len(asked) == 1 and "secret plan" not in asked[0]["content"]
    # Answered by phone: they aren't waiting any more, and the AI isn't told it was wrong.
    client.put("/api/mail/threads/a1/waiting", json={"waiting": False})
    refresh(client)
    assert waiting(client) == [] and len(asked) == 1
    add(gmail, "1b", "bea", "And Saturday? please answer", thread="a1", days_ago=1)
    refresh(client)
    assert waiting(client) == ["Bea"] and len(asked) == 2
    assert "put these earlier judgements right" not in asked[1]["system"]


def test_what_the_person_puts_right_is_told_to_the_ai(gmail, client, asked):  # noqa: F811
    add(gmail, "1", "bea", "please answer", days_ago=2)
    refresh(client)
    client.put("/api/mail/threads/a1/waiting", json={"waiting": False, "checked": True})
    assert (picks(client)["a1"]["waiting"], picks(client)["a1"]["checked"]) == (False, True)
    add(gmail, "2", "cy", "Hello", days_ago=1)
    refresh(client)
    assert "- From bea: no" in asked[1]["system"]


def test_reply_later_is_waiting_without_the_ai(gmail, client, monkeypatch):  # noqa: F811
    client.put("/api/mail/waiting/shown", json={"shown": True})
    add(gmail, "1", "bea", "The notes", days_ago=2)
    page(client)
    assert waiting(client) == []
    client.put("/api/mail/threads/a1/later", json={"later": True})
    assert waiting(client) == ["Bea"]
    client.put("/api/mail/threads/a1/later", json={"later": True, "until": "2099-01-01T09:00:00+00:00"})
    assert waiting(client) == []


def test_an_ai_that_fails_is_asked_again_after_the_next_refresh(gmail, client, asked, monkeypatch):  # noqa: F811
    from app import ai

    works = ai.ask_json

    def fails(**kw):
        raise RuntimeError("offline")

    monkeypatch.setattr(ai, "ask_json", fails)
    add(gmail, "1", "bea", "please answer")
    refresh(client)
    assert client.get("/api/mail/waiting/picks").json()["reading"] == 1
    monkeypatch.setattr(ai, "ask_json", works)
    refresh(client)
    assert picks(client)["a1"]["waiting"] is True


def test_the_ai_is_told_what_gives_a_sales_email_away(gmail, client, asked):  # noqa: F811
    know("cy@uni.edu")
    add(gmail, "1", "bea", "Do you have 15 minutes on Monday?", days_ago=2)
    add(gmail, "2", "cy", "Do you have 15 minutes on Monday?", days_ago=1, headers={"List-Unsubscribe": "<https://uni.edu/u>"})
    refresh(client)
    told = {json.loads(t)["subject"]: json.loads(t) for t in re.findall(r"^\{.*\}$", asked[0]["content"], re.MULTILINE)}
    assert {k: (v["first_email"], v["can_unsubscribe"]) for k, v in told.items()} == {
        "From bea": (True, False), "From cy": (False, True)}


def test_when_the_rules_change_those_said_to_wait_are_read_again(gmail, client, asked):  # noqa: F811
    from app.db import kv_set

    add(gmail, "1", "bea", "please answer", days_ago=3)
    add(gmail, "2", "cy", "please answer", days_ago=2)
    add(gmail, "3", "dee", "Thanks", days_ago=1)
    refresh(client)
    client.put("/api/mail/threads/a2/waiting", json={"waiting": False, "checked": True})
    kv_set("mail_waiting_rules", None)
    refresh(client)
    assert len(asked) == 2 and "From bea" in asked[1]["content"]
    assert "From cy" not in asked[1]["content"] and "From dee" not in asked[1]["content"]
    assert picks(client)["a2"]["waiting"] is False
