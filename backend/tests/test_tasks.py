import json
import os
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.quickadd import next_due, parse

WED = date(2026, 12, 2)  # a Wednesday


@pytest.mark.parametrize("text, task, due", [
    ("call the plumber tomorrow", "call the plumber", "2026-12-03"),
    ("call the plumber tomorrow morning about the leak", "call the plumber about the leak", "2026-12-03"),
    ("buy milk today", "buy milk", "2026-12-02"),
    ("pay rent on friday", "pay rent", "2026-12-04"),
    ("book the dentist for friday", "book the dentist", "2026-12-04"),
    ("buy food for the cat", "buy food for the cat", None),
    ("dentist wednesday", "dentist", "2026-12-09"),
    ("book flights next tue", "book flights", "2026-12-08"),
    ("renew passport in 2 weeks", "renew passport", "2026-12-16"),
    ("chase the plumber in 3 days", "chase the plumber", "2026-12-05"),
    ("service the boiler in two months", "service the boiler", "2027-02-02"),
    ("tax return by 31 jan", "tax return", "2027-01-31"),
    ("mum's birthday dec 14th", "mum's birthday", "2026-12-14"),
    ("bins 5/12", "bins", "2026-12-05"),
    ("plan holiday next week", "plan holiday", "2026-12-07"),
    ("clean gutters this weekend", "clean gutters", "2026-12-05"),
    ("report due 2027-03-01", "report", "2027-03-01"),
    ("renew passport end of month", "renew passport", "2026-12-31"),
    ("file accounts by the end of the year", "file accounts", "2026-12-31"),
    ("end of season sale", "end of season sale", None),
    ("call the bank in a fortnight", "call the bank", "2026-12-16"),
    ("bbq next weekend", "bbq", "2026-12-12"),
    ("visit gran the day after tomorrow", "visit gran", "2026-12-04"),
    ("dentist friday morning", "dentist", "2026-12-04"),
    ("good morning email", "good morning email", None),
    ("read about tomorrowland", "read about tomorrowland", None),
    ("fix the mondays playlist", "fix the mondays playlist", None),
])
def test_quick_add_picks_out_dates(text, task, due):
    assert parse(text, WED) == {"text": task, "due": due, "repeat": None, "list": None, "priority": 0, "time": None}


@pytest.mark.parametrize("text, task, due, repeat", [
    ("water plants every day", "water plants", "2026-12-02", "1d"),
    ("stand-up weekdays", "stand-up", "2026-12-02", "wd"),
    ("bins out every tuesday", "bins out", "2026-12-08", "1w"),
    ("team call every wednesday", "team call", "2026-12-02", "1w"),
    ("pay rent on the 1st of every month", "pay rent", "2027-01-01", "1m"),
    ("pay bills on the 2nd of each month", "pay bills", "2026-12-02", "1m"),
    ("invoice every month on the 31st", "invoice", "2026-12-31", "1m"),
    ("yoga every saturday morning", "yoga", "2026-12-05", "1w"),
    ("pay rent monthly on 1 jan", "pay rent", "2027-01-01", "1m"),
    ("clean filter every 3 months", "clean filter", "2026-12-02", "3m"),
    ("payroll every other week fri", "payroll", "2026-12-04", "2w"),
    ("renew insurance yearly", "renew insurance", "2026-12-02", "1y"),
    ("read everyday carry review", "read everyday carry review", None, None),
    ("bins every other tuesday", "bins", "2026-12-08", "2w"),
    ("check every 0 days", "check every 0 days", None, None),
])
def test_quick_add_picks_out_repeats(text, task, due, repeat):
    assert parse(text, WED) == {"text": task, "due": due, "repeat": repeat, "list": None, "priority": 0, "time": None}


@pytest.mark.parametrize("text, task, due", [
    ("buy sun cream", "buy sun cream", None),
    ("fix the sat nav", "fix the sat nav", None),
    ("party on sat", "party", "2026-12-05"),
    ("pay rent this wed", "pay rent", "2026-12-09"),
])
def test_short_day_names_that_are_words(text, task, due):
    assert parse(text, WED) | {"repeat": None, "list": None} == {"text": task, "due": due, "repeat": None, "list": None, "priority": 0, "time": None}


# The app reads times the same way as they're typed: lib/quickadd.test.ts goes through the same list.
TIMES = json.loads((Path(__file__).parent / "quickadd_times.json").read_text())


@pytest.mark.parametrize("case", TIMES, ids=lambda c: c["said"])
def test_quick_add_picks_out_times(case):
    found = parse(case["said"], now=datetime(2026, 12, 2, 14, 10, 20))
    assert {k: found[k] for k in ("text", "due", "time")} == {k: case[k] for k in ("text", "due", "time")}


def test_next_weekend_is_the_one_after_this():
    assert parse("bbq next weekend", date(2026, 12, 19))["due"] == "2026-12-26"  # said on a Saturday
    assert parse("bbq next weekend", date(2026, 12, 20))["due"] == "2026-12-26"  # said on a Sunday


def test_weekday_repeats_start_on_a_weekday():
    assert parse("stand-up weekdays", date(2026, 12, 5))["due"] == "2026-12-07"  # Saturday to Monday
    assert parse("stand-up weekdays", date(2026, 12, 4))["due"] == "2026-12-04"  # Friday is still a weekday


def test_next_dates_for_repeats():
    assert next_due(date(2026, 2, 28), "1m", day=31) == date(2026, 3, 31)
    assert next_due(date(2026, 12, 4), "wd") == date(2026, 12, 7)  # Friday to Monday
    assert next_due(date(2026, 1, 31), "1m") == date(2026, 2, 28)
    assert next_due(date(2024, 2, 29), "1y") == date(2025, 2, 28)
    assert next_due(date(2026, 12, 2), "2w") == date(2026, 12, 16)


def test_quick_add_picks_out_a_list():
    assert parse("get eggs #shopping tomorrow", WED) == {"text": "get eggs", "due": "2026-12-03", "repeat": None, "list": "shopping", "priority": 0, "time": None}
    assert parse("call #home-admin", WED)["list"] == "home admin"
    known = ["Home improvements", "Home", "Next week stuff"]
    assert parse("paint the shed #home improvements tomorrow", WED, known) == {
        "text": "paint the shed", "due": "2026-12-03", "repeat": None, "list": "Home improvements", "priority": 0, "time": None}
    assert parse("fix the tap #home", WED, known)["list"] == "Home"
    assert parse("fix #home-improvements", WED, known)["list"] == "Home improvements"
    assert parse("plan #next week stuff", WED, known) == {"text": "plan", "due": None, "repeat": None, "list": "Next week stuff", "priority": 0, "time": None}
    assert parse("buy paint #garden shed", WED, known)["list"] == "garden"
    assert parse("issue #42 in the tracker", WED) == {"text": "issue #42 in the tracker", "due": None, "repeat": None, "list": None, "priority": 0, "time": None}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("tasks"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app

    init_db()
    yield TestClient(app)
    get_settings.cache_clear()


def test_tasks_are_added_listed_completed_and_deleted(client):
    today = date.today().isoformat()
    a = client.post("/api/tasks", json={"text": "water plants today #Home", "quick": True}).json()
    assert (a["text"], a["due"], a["list"]) == ("water plants", today, "Home")
    b = client.post("/api/tasks", json={"text": "someday sort photos", "list": "home"}).json()
    assert b["list"] == "Home" and b["due"] is None

    assert [t["id"] for t in client.get("/api/tasks").json()] == [a["id"], b["id"]]
    assert client.get("/api/tasks/lists").json() == [
        {"name": "Home", "open": 2, "shared_with": [], "shared_by": None},
        {"name": "Shopping", "open": 0, "shared_with": [], "shared_by": None, "shopping": True, "unused": True}]
    assert client.get("/api/stats").json()["tasks_due"] == 1

    done = client.patch(f"/api/tasks/{a['id']}", json={"done": True}).json()
    assert done["done"] and done["done_at"]
    assert [t["id"] for t in client.get("/api/tasks").json()] == [b["id"]]
    assert [t["id"] for t in client.get("/api/tasks", params={"done": True}).json()] == [a["id"]]

    moved = client.patch(f"/api/tasks/{b['id']}", json={"due": "2030-01-01", "text": "sort photos"}).json()
    assert (moved["due"], moved["text"]) == ("2030-01-01", "sort photos")
    assert client.patch(f"/api/tasks/{b['id']}", json={"due": None}).json()["due"] is None
    assert client.patch(f"/api/tasks/{b['id']}", json={"due": "soon"}).status_code == 400
    assert client.post("/api/tasks", json={"text": "  "}).status_code == 400

    assert client.post("/api/tasks/clear-done").json() == {"deleted": 1}
    client.delete(f"/api/tasks/{b['id']}")
    assert client.get("/api/tasks").json() == []
    assert client.patch(f"/api/tasks/{b['id']}", json={"done": True}).status_code == 404


def test_a_task_can_point_at_an_item(client):
    item = client.post("/api/items", json={"title": "Boiler manual", "body_html": "<p>Model X</p>"}).json()["id"]
    t = client.post("/api/tasks", json={"text": "book boiler service", "item_id": item}).json()
    assert t["item_title"] == "Boiler manual"


def test_dated_tasks_are_in_the_calendar_feed(client):
    client.post("/api/tasks", json={"text": "renew parking permit", "due": "2099-05-01"})
    feed = client.get("/api/calendar.ics").text
    assert "SUMMARY:renew parking permit" in feed and "DTSTART;VALUE=DATE:20990501" in feed


def test_agents_add_and_tick_off_tasks(client):
    from app import mcp_server

    t = mcp_server.add_task("send invoice tomorrow #work")
    assert t["list"] == "work" and t["due"]
    assert t["id"] in [x["id"] for x in mcp_server.list_tasks(list="work")]
    assert mcp_server.update_task(t["id"], done=True, due="")["done"]
    assert mcp_server.list_tasks(list="work") == []


def test_checklists_in_notes_dont_become_tasks(client):
    body = '<ul data-type="taskList"><li data-type="taskItem" data-checked="false"><p>pack wellies</p></li></ul>'
    client.post("/api/items", json={"title": "Skye trip", "body_html": body})
    assert "pack wellies" not in [t["text"] for t in client.get("/api/tasks").json()]


def test_ticking_a_repeating_task_moves_it_on(client):
    t = client.post("/api/tasks", json={"text": "water the plants every day", "quick": True}).json()
    assert t["repeat"] == "1d" and t["due"] == date.today().isoformat()
    after = client.patch(f"/api/tasks/{t['id']}", json={"done": True}).json()
    assert not after["done"] and after["due"] == date.fromordinal(date.today().toordinal() + 1).isoformat()
    done = client.get("/api/tasks", params={"done": True}).json()
    assert any(d["text"] == "water the plants" and d["done"] for d in done)
    # Overdue by weeks: the next date is the first one after today, not the next one after the old date.
    client.patch(f"/api/tasks/{t['id']}", json={"due": "2020-01-01", "repeat": "1w"})
    moved = client.patch(f"/api/tasks/{t['id']}", json={"done": True}).json()
    assert moved["due"] > date.today().isoformat()
    stopped = client.patch(f"/api/tasks/{t['id']}", json={"repeat": None}).json()
    assert stopped["repeat"] is None
    assert client.patch(f"/api/tasks/{t['id']}", json={"repeat": "often"}).status_code == 400
    client.patch(f"/api/tasks/{t['id']}", json={"repeat": "wd"})
    assert "RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR" in client.get(client.get("/api/reminders/feed").json()["url"]).text


def test_monthly_repeat_keeps_its_day(client):
    t = client.post("/api/tasks", json={"text": "pay rent", "due": "2030-01-31", "repeat": "1m"}).json()
    feb = client.patch(f"/api/tasks/{t['id']}", json={"done": True}).json()
    assert feb["due"] == "2030-02-28"
    assert client.patch(f"/api/tasks/{t['id']}", json={"done": True}).json()["due"] == "2030-03-31"


def test_quick_add_picks_out_a_priority():
    assert parse("call the bank !1", WED)["priority"] == 1
    assert (parse("p2 renew insurance", WED)["text"], parse("p2 renew insurance", WED)["priority"]) == ("renew insurance", 2)
    assert parse("buy a p45 form", WED)["priority"] == 0


def test_priorities_sort_within_a_day_and_subtasks_follow_their_parent(client):
    low = client.post("/api/tasks", json={"text": "low", "due": "2030-01-01", "priority": 3}).json()
    top = client.post("/api/tasks", json={"text": "top", "due": "2030-01-01", "priority": 1}).json()
    texts = [t["text"] for t in client.get("/api/tasks").json() if t["due"] == "2030-01-01"]
    assert texts.index("top") < texts.index("low")

    shop = client.post("/api/tasks", json={"text": "IKEA shop", "list": "Personal"}).json()
    sub = client.post("/api/tasks", json={"text": "Nightstand", "parent_id": shop["id"]}).json()
    assert sub["parent_id"] == shop["id"] and sub["list"] == "Personal"
    assert client.post("/api/tasks", json={"text": "deeper", "parent_id": sub["id"]}).status_code == 400

    client.patch(f"/api/tasks/{shop['id']}", json={"done": True})
    assert next(t for t in client.get("/api/tasks", params={"done": True}).json() if t["id"] == sub["id"])["done"]
    client.delete(f"/api/tasks/{shop['id']}")
    assert all(t["id"] != sub["id"] for t in client.get("/api/tasks", params={"done": True}).json())
    for t in (low, top):
        client.delete(f"/api/tasks/{t['id']}")


def test_clearing_done_tasks_keeps_a_parent_with_open_subtasks(client):
    from app.db import connect

    parent = client.post("/api/tasks", json={"text": "Move house"}).json()
    sub = client.post("/api/tasks", json={"text": "Book van", "parent_id": parent["id"]}).json()
    client.patch(f"/api/tasks/{parent['id']}", json={"done": True})
    client.patch(f"/api/tasks/{sub['id']}", json={"done": False})
    client.post("/api/tasks/clear-done")
    with connect() as c:
        ids = {r[0] for r in c.execute("SELECT id FROM tasks")}
    assert sub["id"] in ids and parent["id"] in ids


@pytest.mark.parametrize("due, ok", [("1899-12-31", False), ("1900-01-01", True), ("2200-12-31", True), ("2201-01-01", False), ("soon", False)])
def test_a_date_too_far_off_to_work_with_is_refused(client, due, ok):
    r = client.post("/api/tasks", json={"text": "Water the plants", "due": due})
    assert (r.status_code == 201) == ok and (ok or r.status_code in (400, 422))
    task = client.post("/api/tasks", json={"text": "Feed the cat"}).json()
    assert (client.patch(f"/api/tasks/{task['id']}", json={"due": due}).status_code == 200) == ok


def test_a_monthly_task_moved_to_another_day_keeps_coming_back_on_that_day(client):
    task = client.post("/api/tasks", json={"text": "Pay the rent", "due": "2026-01-31", "repeat": "1m"}).json()
    client.patch(f"/api/tasks/{task['id']}", json={"due": "2026-02-15"})
    client.patch(f"/api/tasks/{task['id']}", json={"done": True})
    (rent,) = [t for t in client.get("/api/tasks").json() if t["text"] == "Pay the rent"]
    assert rent["due"].endswith("-15") and rent["due"] > date.today().isoformat()


def test_taking_back_a_tick_reopens_only_what_it_finished(client):
    from app.db import connect

    parent = client.post("/api/tasks", json={"text": "Paint the fence"}).json()
    early, late = [client.post("/api/tasks", json={"text": t, "parent_id": parent["id"]}).json()["id"] for t in ("Buy paint", "Second coat")]
    client.patch(f"/api/tasks/{early}", json={"done": True})
    with connect() as c:
        c.execute("UPDATE tasks SET done_at = '2026-01-01T09:00:00+00:00' WHERE id = ?", (early,))
    client.patch(f"/api/tasks/{parent['id']}", json={"done": True})
    back = client.post(f"/api/tasks/{parent['id']}/untick", json={"due": None}).json()
    assert not back["done"] and back["done_at"] is None
    is_open = {t["id"] for t in client.get("/api/tasks").json()}
    assert parent["id"] in is_open and late in is_open and early not in is_open


def test_taking_back_a_tick_puts_a_repeating_task_as_it_was(client):
    from app.db import connect

    task = client.post("/api/tasks", json={"text": "Test the alarm", "due": "2026-01-31", "repeat": "1m"}).json()
    path = f"/api/tasks/{task['id']}"
    client.patch(path, json={"done": True})
    client.patch(path, json={"due": "2026-02-28"})
    with connect() as c:
        c.execute("UPDATE tasks SET repeat_day = 31 WHERE id = ?", (task["id"],))
    client.patch(path, json={"done": True})

    def copies():
        return [t["due"] for t in client.get("/api/tasks", params={"done": True}).json() if t["text"] == "Test the alarm"]

    assert sorted(copies()) == ["2026-01-31", "2026-02-28"]
    # Asked twice, it still takes back one tick, and the task keeps coming round on the 31st.
    for _ in range(2):
        back = client.post(f"{path}/untick", json={"due": "2026-02-28"}).json()
        assert back["due"] == "2026-02-28" and back["repeat_day"] == 31 and copies() == ["2026-01-31"]
    # A date it was never ticked on changes nothing.
    assert client.post(f"{path}/untick", json={"due": "2025-05-05"}).json()["due"] == "2026-02-28"


def test_a_task_links_back_to_the_email_it_was_made_from(client):
    email = {"link": "https://mail.google.com/mail/u/0/#all/18c1f0a2b3c4d5e6", "link_title": "Bins"}
    made = client.post("/api/tasks", json={"text": "Bins out", "due": "2027-03-02", "repeat": "1w", **email}).json()
    assert {k: made[k] for k in email} == email
    # The done copy a repeating task leaves has it too.
    client.patch(f"/api/tasks/{made['id']}", json={"done": True})
    done = next(t for t in client.get("/api/tasks", params={"done": True}).json() if t["text"] == "Bins out")
    assert {k: done[k] for k in email} == email
    assert client.post("/api/tasks", json={"text": "x", "link": "javascript:alert(1)"}).status_code == 400
