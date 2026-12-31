"""Searching from the Calendar page: what's coming first, and a repeating event once."""

from datetime import UTC, datetime, timedelta

import pytest
from test_calendar_days import client  # noqa: F401


@pytest.fixture
def calendar(client):  # noqa: F811
    from app.db import kv_set, transaction

    now = datetime.now(UTC)

    def at(days):
        return (now + timedelta(days=days)).isoformat(timespec="seconds")

    rows = [("y1", "Yoga", at(-7)), ("y2", "Yoga", at(7)), ("y3", "Yoga", at(14)), ("retreat", "Yoga retreat", at(3)),
            ("old", "Yoga taster", at(-300)), ("older", "Yoga open day", (now - timedelta(days=400)).date().isoformat()),
            ("other", "Dentist", at(1))]
    with transaction() as c:
        for id_, title, start in rows:
            c.execute("INSERT INTO calendar_events (id, title, start, all_day) VALUES (?, ?, ?, ?)", (id_, title, start, len(start) == 10))
    kv_set("calendar_synced_at", now.isoformat())
    return client


def find(client, q, **params):  # noqa: F811
    return [e["id"] for e in client.get("/api/calendar/search", params={"q": q, **params}).json()]


def test_the_next_to_come_is_first_and_a_repeating_event_is_listed_once(calendar):
    assert find(calendar, "yoga") == ["retreat", "y2", "old", "older"]
    assert find(calendar, "yoga", limit=1) == ["retreat"]


def test_every_result_opens_in_the_calendar(calendar):
    [found] = calendar.get("/api/calendar/search", params={"q": "dentist"}).json()
    assert found["link"].startswith("/calendar?event=other")


def test_nothing_to_look_for_finds_nothing(calendar):
    assert find(calendar, "") == [] and find(calendar, "the") == [] and find(calendar, "zebra") == []
