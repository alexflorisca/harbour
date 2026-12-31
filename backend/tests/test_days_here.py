"""Times are kept in UTC. A day is the one it was here: in the UK in summer, half past midnight is still yesterday in UTC."""
import time

import pytest

from app.db import connect, day_of, day_starts

from test_search import client, ids, note  # noqa: F401


@pytest.fixture
def london(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/London")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_a_time_after_midnight_belongs_to_the_new_day(london):
    assert day_of("2026-07-09T23:30:00+00:00") == "2026-07-10"
    assert day_of("2026-12-09T23:30:00+00:00") == "2026-12-09"
    assert day_of("2026-07-09") == "2026-07-09"
    assert (day_starts("2026-07-10"), day_starts("2026-12-10")) == ("2026-07-09T23:00:00+00:00", "2026-12-10T00:00:00+00:00")


def test_a_search_by_day_goes_by_the_day_here(client, london):  # noqa: F811
    item = note(client, "Quokka sighting", "Just after midnight")
    with connect() as c:
        c.execute("UPDATE items SET created_at = '2026-07-09T23:30:00+00:00' WHERE id = ?", (item,))
    assert ids(client, "quokka after:2026-07-09") == [item]
    assert ids(client, "quokka before:2026-07-10") == []
