"""Asking about old tasks: one a day, only ones nobody has touched, and never the same one again soon."""

from datetime import date, timedelta

import pytest

from app import ai, old_tasks
from app.db import connect
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401

TODAY = date.today()


def add(client, text, weeks=8, **more):
    """A task added, and last touched, that many weeks ago."""
    t = client.post("/api/tasks", json={"text": text, **more}).json()
    at = f"{(TODAY - timedelta(weeks=weeks)).isoformat()}T12:00:00+00:00"
    with connect() as c:
        c.execute("UPDATE tasks SET created_at = ?, updated_at = ? WHERE id = ?", (at, at, t["id"]))
    return t["id"]


def asked(days=0):
    found = old_tasks.to_ask_about(TODAY + timedelta(days=days))
    return found and found["id"]


def test_the_oldest_is_asked_about_all_day_and_another_the_next(client):
    newer, older = add(client, "Learn Welsh", 5), add(client, "Fix the gate", 9)
    add(client, "Just added", 0)
    got = client.get("/api/tasks/old").json()
    assert got == {"id": older, "since": (TODAY - timedelta(weeks=9)).isoformat()}
    assert asked() == older
    # Left unanswered, it makes way for the next, then both are left alone for a while.
    assert asked(1) == newer
    assert asked(2) is None
    assert asked(22) == older


def test_an_answer_ends_it_for_the_day(client):
    first, second = add(client, "Fix the gate", 9), add(client, "Learn Welsh", 8)
    assert asked() == first
    assert client.patch(f"/api/tasks/{first}", json={"kept": True}).status_code == 200
    assert asked() is None
    assert asked(1) == second
    client.delete(f"/api/tasks/{second}")
    assert asked(1) is None


def test_planned_repeating_and_started_tasks_are_left_alone(client):
    add(client, "Dentist", due=(TODAY + timedelta(days=30)).isoformat())
    add(client, "Bins", repeat="1w")
    add(client, "Planned long ago for today", due=TODAY.isoformat())
    started = add(client, "Paint the hall")
    client.post("/api/tasks", json={"text": "Buy paint", "parent_id": started})
    assert asked() is None


@pytest.mark.parametrize("field", ["waiting", "asks"])
def test_one_waiting_on_someone_or_already_asking_is_left_alone(client, monkeypatch, field):
    add(client, "Hear back from the council")
    every = old_tasks.tasks.list_tasks
    monkeypatch.setattr(old_tasks.tasks, "list_tasks", lambda **k: [{**t, field: {"for": "x"}} for t in every(**k)])
    assert asked() is None


def test_one_put_off_day_after_day_is_asked_about_and_a_day_of_its_own_ends_that(client):
    first = (TODAY - timedelta(weeks=4)).isoformat()
    t = add(client, "Sort the loft", due=first)
    moved = client.patch(f"/api/tasks/{t}", json={"due": TODAY.isoformat(), "put_off": first}).json()
    assert (moved["due"], moved["put_off"]) == (TODAY.isoformat(), first)
    assert asked() == t
    # Editing the words says nothing about when.
    assert client.patch(f"/api/tasks/{t}", json={"text": "Sort out the loft"}).json()["put_off"] == first
    assert client.patch(f"/api/tasks/{t}", json={"due": TODAY.isoformat()}).json()["put_off"] is None
    assert asked() is None


def test_steps_come_from_the_ai_and_nothing_is_added(client, monkeypatch):
    t = add(client, "Sort the loft", list="House")
    client.post("/api/tasks", json={"text": "Find the ladder", "parent_id": t})
    assert client.post(f"/api/tasks/{t}/steps").json() == {"steps": []}
    sent = []
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "elsewhere", lambda: True)
    monkeypatch.setattr(ai, "ask_json", lambda **k: sent.append(k["content"]) or {"steps": [" Fill  one box ", "", "Book the tip"]})
    assert client.post(f"/api/tasks/{t}/steps").json() == {"steps": ["Fill one box", "Book the tip"]}
    assert "Sort the loft" in sent[0] and "Find the ladder" in sent[0]
    assert len(client.get("/api/tasks").json()) == 2


def test_a_task_with_a_password_in_it_is_not_sent(client, monkeypatch):
    t = add(client, "Change the wifi, password: hunter2-Quay")
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "elsewhere", lambda: True)
    monkeypatch.setattr(ai, "ask_json", lambda **k: pytest.fail("sent"))
    assert client.post(f"/api/tasks/{t}/steps").json() == {"steps": []}
