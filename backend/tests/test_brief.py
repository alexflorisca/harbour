"""The morning brief gathers today from everywhere."""

from datetime import date, timedelta

from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


def test_the_brief_gathers_today(client):
    today = date.today()
    client.post("/api/tasks", json={"text": "Call the plumber", "due": today.isoformat()})
    client.post("/api/tasks", json={"text": "Someday: learn Welsh"})
    note = client.post("/api/items", json={"title": "Car", "body_html": "<p>MOT</p>"}).json()
    client.post(f"/api/items/{note['id']}/reminders", json={"due": (today + timedelta(days=3)).isoformat(), "text": "MOT due"})
    client.post(f"/api/items/{note['id']}/reminders", json={"due": (today + timedelta(days=30)).isoformat(), "text": "Insurance"})

    got = client.get("/api/brief").json()
    assert got["date"] == today.isoformat()
    assert [t["text"] for t in got["tasks"]] == ["Call the plumber"] and got["open_tasks"] == 2
    assert [r["text"] for r in got["reminders"]] == ["MOT due"]


def test_the_days_order_is_kept(client):
    assert client.get("/api/today-order").json() == {"day": None, "keys": []}
    client.put("/api/today-order", json={"day": "2026-12-10", "keys": ["t:b", "r:a", "t:c"]})
    assert client.get("/api/today-order").json() == {"day": "2026-12-10", "keys": ["t:b", "r:a", "t:c"]}
    assert client.put("/api/today-order", json={"day": "tomorrow", "keys": []}).status_code == 422
