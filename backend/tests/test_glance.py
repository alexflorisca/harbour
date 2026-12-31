"""Today for the Android widget: Home's order, the next events, and ticks that can arrive late or twice."""

from datetime import date, datetime, timedelta

import pytest

from app import drive_index, gcal
from app.importers import gdrive
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401

TODAY = date.today()
TOMORROW = TODAY + timedelta(days=1)


def add(client, text, due=TODAY, **more):
    return client.post("/api/tasks", json={"text": text, "due": due.isoformat(), **more}).json()


def glance(client):
    return client.get("/api/today", params={"day": TODAY.isoformat()}).json()


def texts(client, day=TODAY):
    return [t["text"] for t in glance(client)["days"][day.isoformat()]["things"]]


@pytest.fixture
def events(monkeypatch):
    found = []
    monkeypatch.setattr(gcal, "accounts", lambda: [gdrive.MAIN])
    monkeypatch.setattr(gcal, "events", lambda day, days: found)
    return found


def event(id, start, minutes=30, **more):
    return {"id": id, "title": id, "all_day": False, "start": start.isoformat(),
            "end": (start + timedelta(minutes=minutes)).isoformat(), "location": None, "account_id": "", **more}


def test_things_come_in_homes_order(client):
    add(client, "Plain")
    add(client, "Late", TODAY - timedelta(days=2))
    add(client, "Urgent", priority=1)
    add(client, "Tomorrow's", TOMORROW)
    client.post("/api/tasks", json={"text": "Someday"})
    assert texts(client) == ["Urgent", "Late", "Plain"]
    # The phone has tomorrow before tomorrow comes, with what today leaves over.
    assert set(texts(client, TOMORROW)) == {"Urgent", "Late", "Plain", "Tomorrow's"}


def test_the_order_dragged_on_home_wins_and_new_things_join_it(client):
    a, b = add(client, "A"), add(client, "B")
    client.put("/api/today-order", json={"day": TODAY.isoformat(), "keys": [f"t:{b['id']}", f"t:{a['id']}"]})
    add(client, "Urgent", priority=1)
    add(client, "Another")
    assert texts(client) == ["Urgent", "B", "A", "Another"]


def test_only_events_still_to_come_and_never_all_day_ones(client, events):
    now = datetime.now().astimezone().replace(microsecond=0)
    events += [
        event("later", now + timedelta(hours=3), location="12 Mill Lane\nSomewhere"),
        event("over", now - timedelta(hours=2)),
        event("under way", now - timedelta(minutes=10), call_url="https://meet.example/x", account_id="work"),
        {"id": "holiday", "title": "holiday", "all_day": True, "start": TODAY.isoformat(), "end": TOMORROW.isoformat()},
    ]
    got = glance(client)
    assert got["calendar"] and not got["calendar_error"]
    assert [(e["title"], e["place"], e["open"]) for e in got["events"]] == [
        ("under way", "Video call", "/calendar?event=under+way&account=work"),
        ("later", "12 Mill Lane", "/calendar?event=later"),
    ]


def test_a_calendar_that_cannot_be_reached_says_so_and_tasks_still_come(client, events, monkeypatch):
    def refused(*_):
        raise gdrive.DriveError("Drive API 500")

    monkeypatch.setattr(gcal, "events", refused)
    add(client, "Post the parcel")
    got = glance(client)
    assert got["calendar_error"] and got["events"] == [] and texts(client) == ["Post the parcel"]


def test_drive_files_go_by_name(client, monkeypatch):
    monkeypatch.setattr(drive_index, "names", lambda ids: {ids[0]: {"name": "Budget", "mime": "x"}, ids[1]: None})
    add(client, "Read https://docs.google.com/document/d/abcdefghijkl/edit and https://drive.google.com/open?id=zyxwvutsrqpo.")
    assert texts(client) == ["Read Budget and Drive file."]


def tick(client, key, due=TODAY, done=True):
    return client.post("/api/today/tick", json={"key": key, "done": done, "due": due.isoformat()}).status_code


def test_a_repeating_task_ticked_twice_for_a_day_moves_on_once(client):
    t = add(client, "Water the plants", repeat="1w")
    assert tick(client, f"t:{t['id']}") == 204 and tick(client, f"t:{t['id']}") == 204
    [now] = client.get("/api/tasks").json()
    assert now["due"] == (TODAY + timedelta(days=7)).isoformat()
    assert tick(client, f"t:{t['id']}", done=False) == 204
    [now] = client.get("/api/tasks").json()
    assert now["due"] == TODAY.isoformat() and client.get("/api/tasks?done=true").json() == []


def test_a_task_moved_since_the_phone_last_looked_is_still_ticked(client):
    t = add(client, "Call the plumber", TOMORROW)
    tick(client, f"t:{t['id']}", TODAY)
    assert client.get("/api/tasks").json() == []


def test_reminders_are_listed_and_ticked_too(client):
    note = client.post("/api/items", json={"title": "Car", "body_html": "<p>MOT</p>"}).json()
    r = client.post(f"/api/items/{note['id']}/reminders", json={"due": TODAY.isoformat(), "text": "MOT due"}).json()
    assert texts(client) == ["MOT due"]
    tick(client, f"r:{r['id']}")
    assert texts(client) == []


def test_something_deleted_since_is_a_404(client):
    assert tick(client, "t:" + "0" * 32) == 404
