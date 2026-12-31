import json

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app.config import get_settings

    for key, value in {
        "HARBOUR_DATA_DIR": str(tmp_path), "HARBOUR_AI": "off", "HARBOUR_APP_TOKEN": "", "HARBOUR_STORAGE_BACKEND": "local",
        "HARBOUR_TRANSCRIPTION": "local", "HARBOUR_LAYOUT": "off", "HARBOUR_AUTO_TITLES": "off",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("HARBOUR_LOCAL_STORAGE_PATH", raising=False)
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app

    init_db()
    yield TestClient(app)
    get_settings.cache_clear()


def test_habits_keep_days_without_streaks(client):
    h = client.post("/api/habits", json={"name": "Stretch", "cue": "coffee", "per_week": 3}).json()
    assert h["per_week"] == 3 and h["total"] == 0
    for day in ("2026-12-01", "2026-12-08", "2026-12-10"):
        assert client.put(f"/api/habits/{h['id']}/days/{day}").status_code == 204
    client.put(f"/api/habits/{h['id']}/days/2026-12-10")
    client.delete(f"/api/habits/{h['id']}/days/2026-12-08")

    [got] = client.get("/api/habits", params={"since": "2026-12-07"}).json()
    assert got["days"] == ["2026-12-10"] and got["total"] == 2 and got["cue"] == "coffee"
    assert got["started"] == "2026-12-01"

    client.patch(f"/api/habits/{h['id']}", json={"archived": True})
    assert client.get("/api/habits", params={"since": "2026-12-07"}).json() == []
    client.patch(f"/api/habits/{h['id']}", json={"archived": False})
    assert client.get("/api/habits", params={"since": "2026-12-07"}).json()[0]["total"] == 2


def test_the_weeks_before_come_counted(client):
    h = client.post("/api/habits", json={"name": "Stretch", "time": "morning,evening"}).json()
    client.post("/api/habits", json={"name": "Walk"})
    # A Sunday, the Monday after, and later in that week; then a day on or after `since`.
    for day in ("2026-11-29", "2026-11-30", "2026-12-04", "2026-12-07"):
        client.put(f"/api/habits/{h['id']}/days/{day}")
    client.put(f"/api/habits/{h['id']}/days/2026-12-06", params={"time": "evening"})

    stretch, walk = client.get("/api/habits", params={"since": "2026-12-07"}).json()
    assert stretch["earlier"] == {"2026-11-23": 1, "2026-11-30": 2.5}
    assert stretch["days"] == ["2026-12-07"] and walk["earlier"] == {}


def test_deleting_a_habit_takes_its_days_and_leaves_the_rest(client):
    from app.db import connect

    gone = client.post("/api/habits", json={"name": "Stretch"}).json()["id"]
    kept = client.post("/api/habits", json={"name": "Walk"}).json()["id"]
    for habit in (gone, kept):
        client.put(f"/api/habits/{habit}/days/2026-12-10")

    assert client.delete(f"/api/habits/{gone}").status_code == 204
    [left] = client.get("/api/habits", params={"since": "2026-12-01"}).json()
    assert left["id"] == kept and left["days"] == ["2026-12-10"]
    with connect() as c:
        assert [r["habit_id"] for r in c.execute("SELECT habit_id FROM habit_days")] == [kept]

    def found(word):
        return [r["title"] for r in client.get("/api/search/records", params={"q": word}).json()]

    assert (found("stretch"), found("walk")) == ([], ["Walk"])
    assert client.delete(f"/api/habits/{gone}").status_code == 404


def test_habits_reject_bad_input(client):
    assert client.post("/api/habits", json={"name": "", "per_week": 7}).status_code == 422
    assert client.post("/api/habits", json={"name": "x", "per_week": 8}).status_code == 422
    h = client.post("/api/habits", json={"name": "x"}).json()
    assert client.put(f"/api/habits/{h['id']}/days/tomorrow").status_code == 422
    assert client.put("/api/habits/nope/days/2026-12-10").status_code == 404
    assert client.put("/api/habits/x/days/9999-99-99").status_code == 422
    assert client.get("/api/habits").status_code == 422


def test_daily_focus_habits_are_adopted(client):
    from app.db import kv_get, kv_set

    kv_set("daily_focus", json.dumps({"habits": [{"id": "a", "text": "Walk"}, {"id": "b", "text": "Read"}],
                                      "day": "2026-12-10", "done": ["b"]}))
    got = client.get("/api/habits", params={"since": "2026-12-01"}).json()
    assert [(h["name"], h["days"]) for h in got] == [("Walk", []), ("Read", ["2026-12-10"])]
    assert kv_get("daily_focus") is None
    assert len(client.get("/api/habits", params={"since": "2026-12-01"}).json()) == 2


def test_adding_a_habit_twice_keeps_one(client):
    first = client.post("/api/habits", json={"name": "Read", "cue": "", "per_week": 7}).json()
    client.put(f"/api/habits/{first['id']}/days/2026-12-01")
    again = client.post("/api/habits", json={"name": "read ", "cue": "", "per_week": 7}).json()
    assert again["id"] == first["id"] and again["total"] == 1
    assert len(client.get("/api/habits", params={"since": "2026-12-01"}).json()) == 1

    # Once stopped, the name is free for a fresh start.
    client.patch(f"/api/habits/{first['id']}", json={"archived": True})
    assert client.post("/api/habits", json={"name": "Read", "cue": "", "per_week": 7}).json()["id"] != first["id"]


def test_a_habit_keeps_its_time_of_day(client):
    h = client.post("/api/habits", json={"name": "Stretch", "time": "morning"}).json()
    assert h["time"] == "morning"
    client.patch(f"/api/habits/{h['id']}", json={"time": "evening"})
    client.patch(f"/api/habits/{h['id']}", json={"name": "Stretch well"})
    walk = client.post("/api/habits", json={"name": "Walk"}).json()
    # The form sends every field, with no time while none was chosen.
    assert client.patch(f"/api/habits/{walk['id']}", json={"name": "Walk", "time": ""}).status_code == 200
    got = client.get("/api/habits", params={"since": "2026-12-01"}).json()
    assert [(x["name"], x["time"]) for x in got] == [("Stretch well", "evening"), ("Walk", "")]
    assert client.post("/api/habits", json={"name": "x", "time": "noon"}).status_code == 422


def test_a_habit_is_ticked_by_saying_it_was_done(client):
    from datetime import date

    client.post("/api/habits", json={"name": "Morning stretches"})
    client.post("/api/habits", json={"name": "Read a book"})

    def heard(text):
        return client.post("/api/voice/plan", json={"text": text}).json()["actions"]

    [action] = heard("I did my stretches")
    assert (action["kind"], action["text"], action["detail"]) == ("habit", "Morning stretches", "Done today")
    assert heard("mark read a book as done yesterday")[0]["detail"] == "Done yesterday"
    client.post("/api/voice/apply", json={"actions": [action]})
    done = {h["name"]: h["days"] for h in client.get("/api/habits", params={"since": "2026-12-01"}).json()}
    assert done == {"Morning stretches": [date.today().isoformat()], "Read a book": []}


def test_a_day_counts_once_every_time_is_ticked(client):
    h = client.post("/api/habits", json={"name": "Stretch", "time": "evening,morning"}).json()
    assert h["time"] == "morning,evening"
    day = f"/api/habits/{h['id']}/days/2026-12-10"

    def now():
        [got] = client.get("/api/habits", params={"since": "2026-12-01"}).json()
        return got["days"], got["parts"], got["total"]

    client.put(day, params={"time": "morning"})
    client.put(day, params={"time": "morning"})
    assert now() == ([], {"2026-12-10": ["morning"]}, 0)
    client.put(day, params={"time": "evening"})
    assert now() == (["2026-12-10"], {}, 1)
    client.delete(day, params={"time": "morning"})
    assert now() == ([], {"2026-12-10": ["evening"]}, 0)

    from app import records
    [found] = [r for r in records.find("stretch") if r["kind"] == "habit"]
    assert found["date"] == "2026-12-10" and "2026-12-10 (evening)" in found["text"]

    # Dropping the time that was missed leaves nothing undone, and adding one back takes no day away.
    client.patch(f"/api/habits/{h['id']}", json={"time": "evening"})
    assert now() == (["2026-12-10"], {}, 1)
    client.patch(f"/api/habits/{h['id']}", json={"time": "morning,afternoon,evening"})
    assert now() == (["2026-12-10"], {}, 1)
    client.delete(day)
    assert now() == ([], {}, 0)
    for bad in ("morning,noon", "morning,any", "morning,morning", ","):
        assert client.post("/api/habits", json={"name": "x", "time": bad}).status_code == 422


def test_saying_a_habit_was_done_ticks_the_time_it_was(client, monkeypatch):
    from datetime import datetime

    from app import modules

    client.post("/api/habits", json={"name": "Stretch", "time": "morning,evening"})
    read = next(m for m in modules.on() if m.name == "habits").spoken.read

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 10, hour)

    monkeypatch.setitem(read.__globals__, "datetime", Clock)
    for hour, said, time in ((9, "I did stretch", "morning"), (14, "I did stretch", "morning"),
                             (20, "I did stretch", "evening"), (20, "I did stretch this morning", "morning"),
                             (9, "I did stretch tonight", "evening"), (20, "I did stretch yesterday", "")):
        assert read(said)[0]["time"] == time, (hour, said)

    hour = 20
    [action] = client.post("/api/voice/plan", json={"text": "I did stretch this morning"}).json()["actions"]
    assert action["detail"] == "Done this morning"
    client.post("/api/voice/apply", json={"actions": [action]})
    [got] = client.get("/api/habits", params={"since": "2026-12-01"}).json()
    assert got["days"] == [] and list(got["parts"].values()) == [["morning"]]
