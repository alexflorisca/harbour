"""The journal keeps private entries, keeps them out of everything else, and finds patterns only when asked."""

import uuid

import pytest
from fastapi.testclient import TestClient

SECRET = "zephyrine"


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app.config import get_settings

    for key, value in {
        "HARBOUR_DATA_DIR": str(tmp_path), "HARBOUR_AI": "off", "HARBOUR_APP_TOKEN": "", "HARBOUR_STORAGE_BACKEND": "local",
        "HARBOUR_SEMANTIC": "off", "HARBOUR_TRANSCRIPTION": "off", "HARBOUR_LAYOUT": "off", "HARBOUR_AUTO_TITLES": "off",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("HARBOUR_LOCAL_STORAGE_PATH", raising=False)
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app

    init_db()
    yield TestClient(app)
    get_settings.cache_clear()


def write(client, day, text, at="T21:00:00Z", **headers):
    entry = {"id": uuid.uuid4().hex, "day": day, "text": text, "written_at": day + at}
    assert client.post("/api/journal", json=entry, headers=headers).status_code == 204
    return entry["id"]


def shown(client, **params):
    return [(e["day"], e["text"]) for e in client.get("/api/journal", params=params).json()["entries"]]


class FakeAI:
    """Stands in for the chosen AI, and keeps what it was sent."""

    def __init__(self, monkeypatch, answer):
        from app import ai

        self.asked = []

        def ask_json(**request):
            self.asked.append(request)
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(ai, "available", lambda: True)
        monkeypatch.setattr(ai, "ask_json", ask_json)


def test_entries_are_kept_by_day_newest_first(client):
    write(client, "2026-12-20", "First", "T09:00:00Z")
    write(client, "2026-12-20", "Later that day", "T22:00:00+01:00")
    moved = write(client, "2026-12-21", " Yesterday, written today \n")
    assert shown(client) == [("2026-12-21", "Yesterday, written today"), ("2026-12-20", "Later that day"), ("2026-12-20", "First")]

    assert client.patch(f"/api/journal/{moved}", json={"day": "2026-12-19", "text": "Rewritten"}).status_code == 204
    assert shown(client)[-1] == ("2026-12-19", "Rewritten")
    assert client.get("/api/journal", params={"limit": 2}).json()["more"] is True
    assert client.get("/api/journal", params={"limit": 3}).json()["more"] is False


def test_an_entry_sent_twice_is_kept_once(client):
    entry = {"id": uuid.uuid4().hex, "day": "2026-12-20", "text": "Once", "written_at": "2026-12-20T09:00:00Z"}
    for _ in range(2):
        assert client.post("/api/journal", json=entry).status_code == 204
    assert shown(client) == [("2026-12-20", "Once")]


@pytest.mark.parametrize("wrong", [{"text": "  "}, {"day": "2026-02-30"}, {"day": "today"}, {"id": "x"}, {"written_at": "noon"}])
def test_bad_entries_are_refused(client, wrong):
    entry = {"id": uuid.uuid4().hex, "day": "2026-12-20", "text": "x", "written_at": "2026-12-20T09:00:00Z"}
    assert client.post("/api/journal", json={**entry, **wrong}).status_code == 422
    assert shown(client) == []


def test_a_deleted_entry_is_gone_from_the_whole_database(client):
    from app.db import connect

    entry = write(client, "2026-12-20", SECRET, **{"Idempotency-Key": "k1"})
    client.patch(f"/api/journal/{entry}", json={"text": f"{SECRET} again"}, headers={"Idempotency-Key": "k2"})
    assert client.delete(f"/api/journal/{entry}").status_code == 204
    assert client.delete(f"/api/journal/{entry}").status_code == 404
    with connect() as c:
        assert SECRET not in "\n".join(str(tuple(r)) for t in c.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND sql NOT LIKE '%VIRTUAL%'").fetchall()
            for r in c.execute(f'SELECT * FROM "{t["name"]}"'))


def test_nothing_else_in_harbour_sees_an_entry(client):
    from app import records

    before = client.get("/api/stats").json()
    write(client, "2026-12-20", f"Told {SECRET} about the boiler")
    assert client.get("/api/items", params={"q": SECRET}).json()["items"] == []
    assert SECRET not in client.get("/api/search/records", params={"q": SECRET}).text.replace(f'"{SECRET}"', "")
    # What Ask is given, and what the meaning index is made from.
    assert records.find(f"What did I tell {SECRET}?") == []
    assert SECRET not in str([provider([]) for _, provider in records._providers()])
    assert client.get("/api/stats").json() == before
    assert SECRET not in client.get("/api/brief").text
    assert SECRET not in client.get("/api/tasks").text


def test_patterns_rest_on_real_entries_from_different_days(client, monkeypatch):
    days = ["2026-12-01", "2026-12-08", "2026-12-15", "2026-12-15", "2026-12-16"]
    ids = [write(client, day, f"entry {n}", f"T{10 + n}:00:00Z") for n, day in enumerate(days)]
    ai = FakeAI(monkeypatch, {"hard": False, "patterns": [
        {"title": "Tuesdays are long", "detail": "Three times.", "entries": [1, 2, 3, 3, 99]},
        {"title": "One day only", "detail": "No.", "entries": [3, 4]},
        {"title": "Made up", "detail": "No.", "entries": [40, 41]},
    ]})
    got = client.post("/api/journal/patterns").json()
    assert [p["title"] for p in got["patterns"]] == ["Tuesdays are long"]
    assert [e["id"] for e in got["patterns"][0]["entries"]] == [ids[2], ids[1], ids[0]]
    assert (got["read"], got["since"], got["looking"]) == (5, "2026-12-01", False)
    [asked] = ai.asked
    assert "[1] Tuesday 1 December 2026\nentry 0" in asked["content"]

    # Kept until the next look, and a pattern goes once there is too little left behind it.
    client.delete(f"/api/journal/{ids[0]}")
    assert len(client.get("/api/journal/patterns").json()["patterns"][0]["entries"]) == 2
    client.delete(f"/api/journal/{ids[1]}")
    assert client.get("/api/journal/patterns").json()["patterns"] == []
    assert len(ai.asked) == 1


def test_entries_go_to_the_ai_only_when_asked_and_when_there_are_enough(client, monkeypatch):
    ai = FakeAI(monkeypatch, {"hard": False, "patterns": []})
    for n in range(4):
        write(client, f"2026-12-0{n + 1}", "x")
    client.get("/api/journal/patterns")
    assert client.post("/api/journal/patterns").status_code == 400
    assert ai.asked == []


def test_a_long_journal_is_read_from_its_latest_entries(client, monkeypatch):
    from app.modules.journal.backend import patterns

    monkeypatch.setattr(patterns, "MOST_CHARS", 60)
    ai = FakeAI(monkeypatch, {"hard": False, "patterns": []})
    for n in range(1, 10):
        write(client, f"2026-12-0{n}", f"day{n} ".ljust(10, "."))
    assert client.post("/api/journal/patterns").json()["since"] == "2026-12-04"
    assert "day9" in ai.asked[0]["content"] and "day3" not in ai.asked[0]["content"]


@pytest.mark.parametrize("answer", [None, ValueError("cut off"), ["odd"]])
def test_a_failed_look_keeps_the_last_one_and_can_be_tried_again(client, monkeypatch, answer):
    for n in range(1, 6):
        write(client, f"2026-12-0{n}", "x")
    FakeAI(monkeypatch, {"hard": True, "patterns": [{"title": "Kept", "detail": "Yes.", "entries": [1, 2]}]})
    client.post("/api/journal/patterns")
    FakeAI(monkeypatch, answer)
    assert client.post("/api/journal/patterns").status_code == 502
    got = client.get("/api/journal/patterns").json()
    assert [p["title"] for p in got["patterns"]] == ["Kept"] and got["hard"] and not got["looking"]


def test_patterns_say_when_no_ai_is_set_up(client):
    assert client.get("/api/journal/patterns").json()["reader"] is None
    assert client.post("/api/journal/patterns").status_code == 400


def test_entries_with_a_password_stay_here_unless_the_ai_does_too(client, monkeypatch):
    from app import ai as app_ai

    ai = FakeAI(monkeypatch, {"hard": False, "patterns": []})
    for n in range(1, 6):
        write(client, f"2026-12-0{n}", f"Day {n}")
    write(client, "2026-12-06", "New phone. PIN: 4821")
    assert client.post("/api/journal/patterns").json()["read"] == 5
    assert "4821" not in ai.asked[0]["content"]
    monkeypatch.setattr(app_ai, "elsewhere", lambda: False)
    assert client.post("/api/journal/patterns").json()["read"] == 6


def test_a_spoken_entry_is_kept_as_said_and_goes_nowhere_else(client, monkeypatch):
    from app import voice

    monkeypatch.setitem(voice.PLANNERS, voice.get_settings().voice_commands, lambda text: pytest.fail(f"sent on: {text}"))
    said = f"can you add a journal entry I met {SECRET} today and I need to call them"
    planned = client.post("/api/voice/plan", json={"text": said}).json()
    text = f"I met {SECRET} today and I need to call them"
    assert planned["actions"] == [{"type": "module", "kind": "journal", "label": "Journal", "text": text}]
    assert {"kind": "journal", "label": "Journal"} in planned["kinds"]

    made = client.post("/api/voice/apply", json={"actions": planned["actions"]}).json()
    assert made == {"tasks": [], "notes": [], "added": [], "others": [{"kind": "journal", "label": "Journal"}], "failed": []}
    assert [t for _, t in shown(client)] == [text]
    assert client.get("/api/items").json()["items"] == []


@pytest.mark.parametrize("said, text", [
    ("Journal: slept badly.", "slept badly."), ("dear diary, slept badly", "slept badly"),
    ("write in my journal that I slept badly", "I slept badly"), ("add slept badly to my journal", "slept badly"),
    ("journal club is on Thursday", None), ("buy a new journal", None),
])
def test_asking_for_an_entry(said, text):
    from app.modules.journal.backend.spoken import spoken

    assert [a["text"] for a in spoken.read(said)] == ([text] if text else [])


def test_an_edit_of_an_entry_changed_elsewhere_keeps_both(client):
    entry = write(client, "2026-12-20", "Rain")
    edit = lambda text, was, day="2026-12-20": client.patch(
        f"/api/journal/{entry}", json={"text": text, "day": day, "was": was}).status_code
    assert edit("Rain, then sun", "Rain") == 204
    # Made on another device, from the first text.
    assert edit("Rain all day", "Rain") == 204
    assert sorted(shown(client)) == [("2026-12-20", "Rain all day"), ("2026-12-20", "Rain, then sun")]
    # Sent twice, and changed again on that device before it heard.
    assert edit("Rain all day", "Rain") == 204
    assert edit("Rain all day long", "Rain all day") == 204
    assert sorted(shown(client)) == [("2026-12-20", "Rain all day long"), ("2026-12-20", "Rain, then sun")]
    # Only moved: the words are not this edit's to change, nor to empty.
    assert edit("Rain", "Rain", "2026-12-19") == 204
    assert ("2026-12-19", "Rain, then sun") in shown(client)


def test_words_added_to_an_entry_deleted_elsewhere_are_kept(client):
    entry = write(client, "2026-12-20", "Rain")
    client.delete(f"/api/journal/{entry}")
    assert client.patch(f"/api/journal/{entry}", json={"text": "Rain", "day": "2026-12-19", "was": "Rain"}).status_code == 404
    assert client.patch(f"/api/journal/{entry}", json={"text": "Rain and wind", "day": "2026-12-20", "was": "Rain"}).status_code == 204
    assert shown(client) == [("2026-12-20", "Rain and wind")]


def test_a_search_of_the_journal_finds_entries_with_every_word(client):
    write(client, "2026-12-01", f"Saw {SECRET} by the Pier")
    write(client, "2026-12-02", f"Nothing but {SECRET}")
    write(client, "2026-12-03", "100% tired")
    assert shown(client, q=f"pier {SECRET.upper()}") == [("2026-12-01", f"Saw {SECRET} by the Pier")]
    assert [day for day, _ in shown(client, q=SECRET)] == ["2026-12-02", "2026-12-01"]
    # A sign that means something to the database is only a letter here.
    assert [day for day, _ in shown(client, q="0%")] == ["2026-12-03"]
    assert shown(client, q="absent") == []
