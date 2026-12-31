"""Input no page of Harbour means to send, but a browser, another app or an AI agent can."""
import re
from datetime import date, timedelta

import pytest
from test_search import client  # noqa: F401

from app import gmail_index
from app.web import DAY


def test_half_an_emoji_is_replaced_rather_than_refused(client):  # noqa: F811
    def titled(escaped):
        made = client.post("/api/items", content='{"title": "%s"}' % escaped, headers={"Content-Type": "application/json"})
        assert made.status_code == 201
        return made.json()["title"]

    assert titled(r"Regatta \ud83d") == "Regatta �"
    assert titled(r"\udea3 Regatta") == "� Regatta"
    # Whole ones, and a backslash that only looks like the start of one, are left as they are.
    assert titled(r"Regatta \ud83d\udea3 day") == "Regatta 🚣 day"
    assert titled(r"C:\\ud83d") == r"C:\ud83d"


def test_only_days_there_are_count_as_days(client):  # noqa: F811
    days = {(date(1900, 1, 1) + timedelta(n)).isoformat() for n in range((date(2200, 1, 1) - date(1900, 1, 1)).days)}
    written = {f"{y}-{m:02}-{d:02}" for y in range(1899, 2201) for m in range(14) for d in range(33)}
    assert {d for d in written if re.match(DAY, d)} == days
    assert client.get("/api/calendar/days", params={"start": "2026-02-29", "days": 1}).status_code == 422


@pytest.mark.parametrize("stamp", ["99999999999999999", "4102444800000"])
def test_an_email_dated_far_ahead_is_dated_now(stamp):
    assert gmail_index.sent_at({"internalDate": stamp}).date() <= date.today() + timedelta(days=1)
