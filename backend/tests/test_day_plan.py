"""What fits today. Home has the same rules: day_plans.json is also run by frontend/src/pages/home/plan.test.ts."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app import day_plan
from app.db import transaction
from test_drive_and_trash import install  # noqa: F401
from test_glance import add, event, events, texts  # noqa: F401
from test_gmail import client  # noqa: F401

CASES = json.loads((Path(__file__).parent / "day_plans.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[c["about"] for c in CASES])
def test_the_plan(case):
    now = datetime.fromisoformat(case["now"]).astimezone()
    day = case["now"][:10]
    events = [{"all_day": False, "start": f"{day}T{a}:00", "end": f"{day}T{b}:00"} for a, b in case["events"]]
    events.append({"all_day": True, "start": day, "end": day})
    assert day_plan.room(events, now) == case["room"]
    entries = [{"due": day, **e} for e in case["entries"]]
    kept = day_plan.plan(entries, events, now)
    assert (kept and [entries[n]["id"] for n in kept]) == case["today"]


@pytest.mark.parametrize("text, minutes", [
    ("Call the plumber", 15), ("please ring Sam", 15), ("Pay the water bill", 15), ("Bins", 15), ("Post parcel", 15),
    ("Write the report", 90), ("Sort out the loft", 90), ("Read for 20 minutes", 20), ("Call Sam for 1 hour", 60),
    ("Buy a birthday card", 30), ("Calligraphy practice", 30), ("Signage for the shop", 30), ("Fix 3 shelves", 30),
])
def test_how_long_a_task_takes(text, minutes):
    assert day_plan.minutes(text) == minutes


def test_the_widget_has_what_fits_first(client, events):  # noqa: F811
    tomorrow = date.today() + timedelta(days=1)
    start = datetime.combine(tomorrow, datetime.min.time()).astimezone()
    for text in ["Write the report", "Paint the fence", "Plan the party", "Pay the gardener"]:
        add(client, text, tomorrow)
    with transaction() as c:  # The newest comes first, by the second.
        c.execute("UPDATE tasks SET created_at = '2020-01-01T09:00:00+00:00' WHERE text = 'Pay the gardener'")
    before = texts(client, tomorrow)
    assert before[0] != "Pay the gardener"
    events.append(event("work", start + timedelta(hours=8), minutes=11 * 60))
    # Two hours are left, and half of one goes on tasks.
    assert texts(client, tomorrow)[0] == "Pay the gardener"
    assert sorted(texts(client, tomorrow)) == sorted(before)
    [thing] = [t for t in client.get("/api/today", params={"day": date.today().isoformat()}).json()["days"][tomorrow.isoformat()]["things"]
               if t["text"] == "Pay the gardener"]
    assert "plan" not in thing


def test_the_brief_says_how_long_each_takes(client):  # noqa: F811
    add(client, "Call the plumber")
    [t] = client.get("/api/brief").json()["tasks"]
    assert (t["minutes"], t["call"]) == (15, True)
