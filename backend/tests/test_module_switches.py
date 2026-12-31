"""Cooking and Habits can be turned off in Settings; core modules can't."""

from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


def test_optional_modules_turn_off_and_on(client):
    assert client.get("/api/settings").json()["modules_off"] == []
    assert "meals" in client.get("/api/brief").json()

    assert client.put("/api/settings/modules/cooking", json={"on": False}).json() == {"modules_off": ["cooking"]}
    assert client.put("/api/settings/modules/habits", json={"on": False}).json() == {"modules_off": ["cooking", "habits"]}
    assert client.get("/api/settings").json()["modules_off"] == ["cooking", "habits"]
    # Turned off, Cooking adds nothing to the brief, but its data and routes stay.
    assert "meals" not in client.get("/api/brief").json()
    assert client.get("/api/habits?since=2026-12-01").status_code == 200

    assert client.put("/api/settings/modules/cooking", json={"on": True}).json() == {"modules_off": ["habits"]}
    assert "meals" in client.get("/api/brief").json()


def test_core_modules_stay_on(client):
    assert client.put("/api/settings/modules/calendar", json={"on": False}).status_code == 404
    assert client.put("/api/settings/modules/nothing", json={"on": False}).status_code == 404
    assert client.get("/api/settings").json()["modules_off"] == []
