"""Taking away something that doesn't belong: it stays away, from both sides, until it is put back."""

import pytest
from test_contacts import client, note, setup  # noqa: F401
from test_drive_and_trash import install  # noqa: F401
from test_related import JONES, SMITH, SMITH_MAIL, event, titles, with_person
from test_task_about import inbox  # noqa: F401
from test_task_needs import needs


def say(client, a, b, undo=False):  # noqa: F811
    r = client.post("/api/unrelated" + ("/undo" if undo else ""), json={"a": a, "b": b})
    assert r.status_code == 204, r.text


def again(client, task_id):  # noqa: F811
    return client.get(f"/api/tasks/{task_id}/needs").json()


def add(client, text):  # noqa: F811
    return client.post("/api/tasks", json={"text": text}).json()["id"]


def test_each_thing_a_task_shows_can_be_taken_away_and_put_back(inbox, client):  # noqa: F811
    named = client.post("/api/items", json={"title": "Northwind login", "body_html": "<p>x</p>"}).json()["id"]
    task = add(client, "Ring Dave Smith about Northwind")
    before = again(client, task)
    email = before["emails"][0]
    assert before["people"] and titles(before["notes"]) == ["Northwind login"]
    for key, kind in ((f"item:{named}", "notes"), ("person:" + SMITH, "people"), ("mail:" + email["link"].split("/")[-1], "emails")):
        say(client, f"task:{task}", key)
        assert len(again(client, task)[kind]) < len(before[kind]) or before[kind][0] not in again(client, task)[kind], kind
        say(client, key, f"task:{task}", undo=True)
        assert again(client, task) == before, kind
    say(client, f"task:{task}", "org:northwind")
    assert not any("Northwind" in e["from"] for e in again(client, task)["emails"])


def test_it_holds_from_both_sides_and_for_nobody_else(client):  # noqa: F811
    task = add(client, "Ring Dave Smith and Dave Jones")
    say(client, f"task:{task}", "person:" + SMITH)
    assert with_person(client, SMITH)["tasks"] == []
    assert len(with_person(client, JONES)["tasks"]) == 1
    # Opened by an address rather than from the contacts, it is the same person.
    assert with_person(client, "mail:" + SMITH_MAIL)["tasks"] == []


def test_a_note_taken_from_one_person_stays_with_the_other(client):  # noqa: F811
    from app import related

    both = note(client, "We agreed the quote.", title="Dave Smith and Priya Shah")
    say(client, "person:people/3", f"item:{both}")
    assert with_person(client, "people/3")["notes"] == [] and with_person(client, SMITH)["notes"]
    assert related.with_event("Lunch with Pri", [SMITH_MAIL], None, None, "lunch")["notes"]
    say(client, "event:lunch", f"item:{both}")
    assert related.with_event("Lunch with Pri", [SMITH_MAIL], None, None, "lunch")["notes"] == []


def test_every_time_of_a_repeating_event_is_told_at_once(client):  # noqa: F811
    from app import related

    event("weekly_20270101T120000Z", "Catch-up with Dave", 3)
    event("weekly_20270108T120000Z", "Catch-up with Dave", 10)
    assert with_person(client, SMITH)["events"]
    say(client, "event:weekly_20270101T120000Z", "person:" + SMITH)
    assert with_person(client, SMITH)["events"] == []
    assert related.with_event("Catch-up with Dave", [], "weekly", None, "weekly_20270108T120000Z")["named"] == []


@pytest.mark.parametrize("key", ["nonsense", "secret:1", "task:", "item:" + "x" * 600])
def test_only_known_kinds_are_kept(client, key):  # noqa: F811
    assert client.post("/api/unrelated", json={"a": "task:1", "b": key}).status_code == 422


def test_needs_are_unchanged_by_what_was_said_of_another_task(inbox, client):  # noqa: F811
    first = needs(client, "Ring Northwind")
    say(client, "task:other", "org:Northwind")
    assert needs(client, "Ring Northwind") == first
