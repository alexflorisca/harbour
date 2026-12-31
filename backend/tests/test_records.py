"""Calendar events, tasks and module records are found by search and used by Ask. Google is faked."""

import pytest

from app import ask, gcal, records, titles
from app.importers import gdrive
from test_ask_local import events
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


@pytest.fixture
def calendar(monkeypatch):
    asked = []
    stored = [
        {"id": "cream", "summary": "Stopped Mia’s steroid cream", "start": {"date": "2026-11-02"},
         "end": {"date": "2026-11-03"}, "htmlLink": "https://calendar.google.com/cream"},
        {"id": "dentist", "summary": "Dentist", "description": "Check-up for Mia", "start": {"dateTime": "2026-12-06T09:30:00Z"},
         "end": {"dateTime": "2026-12-06T10:00:00Z"}},
    ]

    def call(method, url, **kw):
        q = kw["params"].get("q", "")
        asked.append(q)
        # Google matches whole words in the title and description.
        return FakeResponse({"items": [e for e in stored if q in records._tokens(f"{e['summary']} {e.get('description', '')}")]})

    monkeypatch.setattr(gdrive, "call", call)
    monkeypatch.setattr(gcal, "accounts", lambda: [gdrive.MAIN])
    gcal._cache.clear()
    return asked


def test_words_are_matched_by_their_base():
    words = records.keywords("When did we stop Mia's steroid cream?")
    assert words == ["stop", "mia", "steroid", "cream"]
    assert records.score(words, "Stopped Mia’s steroid creams") == 1
    assert records.score(["stero"], "steroid cream") == 1
    assert records.score(words, "Mia's swimming lesson") == 0.25


def test_a_calendar_event_answers_a_question(client, calendar, monkeypatch):
    found = records.find("when did we stop Mia's steroid cream?")
    assert found[0]["kind"] == "event" and found[0]["title"] == "Stopped Mia’s steroid cream"
    assert found[0]["score"] == 1 and "When: 2026-11-02 (all day)" in found[0]["text"]
    assert "dentist" not in [r["id"] for r in found]

    seen = []

    def fake_stream(messages, max_new_tokens):
        seen.append(messages)
        yield "You stopped it on 2 November 2026 [1]."

    monkeypatch.setattr(ask, "mode", lambda: "local")
    monkeypatch.setattr(titles, "generate_stream", fake_stream)
    got = events(client, "When did we stop Mia's steroid cream?")
    assert got[0][1][0]["kind"] == "event" and got[0][1][0]["link"] == "/calendar?event=cream"
    assert "Type: calendar event" in seen[0][-1]["content"] and "2026-11-02" in seen[0][-1]["content"]
    assert got[-1] == ("done", {"cited": [1], "people": []})


def test_done_tasks_are_found_and_search_lists_records(client, calendar):
    t = client.post("/api/tasks", json={"text": "Book Mia's dentist"}).json()
    client.patch(f"/api/tasks/{t['id']}", json={"done": True})
    found = client.get("/api/search/records", params={"q": "mia dentist"}).json()
    kinds = {r["kind"]: r for r in found}
    assert kinds["task"]["title"] == "Book Mia's dentist" and kinds["task"]["link"] == f"/tasks?task={t['id']}"
    assert kinds["event"]["title"] == "Dentist"
    # A search narrowed to notes finds no records.
    assert client.get("/api/search/records", params={"q": "tag:health dentist"}).json() == []


def test_a_failing_provider_is_left_out(client, monkeypatch):
    def broken(words):
        raise RuntimeError("no calendar")

    monkeypatch.setattr(records, "events", broken)
    client.post("/api/tasks", json={"text": "Renew passport"})
    assert [r["title"] for r in records.find("when to renew my passport")] == ["Renew passport"]


def test_rare_words_count_for_more(client, monkeypatch):
    from app.search.vocabulary import vocabulary

    monkeypatch.setattr(records, "events", lambda words: [])
    for n in range(6):
        client.post("/api/items", json={"title": f"Note {n}", "body_html": "<p>A new way to do things.</p>"})
    # "new" is in many notes, "dentist" in none.
    monkeypatch.setattr(vocabulary(), "get", lambda: ([], {"new": 6}))
    client.post("/api/tasks", json={"text": "Look for a dentist"})
    client.post("/api/tasks", json={"text": "Buy new shoes"})
    found = [r["title"] for r in records.find("did I ever find a new dentist")]
    assert found == ["Look for a dentist"]


def test_calendar_is_kept_here_and_records_are_found_by_meaning(client, calendar, monkeypatch):
    import numpy as np

    from app import embeddings, record_index

    # Two meanings: eyewear, and everything else. "sunnies" and "sunglasses" share no words but one meaning.
    def embed(texts):
        out = np.array([[1.0, 0.0] if any(w in t.lower() for w in ("sunnies", "sunglasses")) else [0.0, 1.0]
                        for t in texts], dtype=np.float32)
        return out

    monkeypatch.setattr(embeddings, "semantic_available", lambda: True)
    monkeypatch.setattr(embeddings, "embed", embed)
    monkeypatch.setattr(embeddings, "query_vector", lambda q: embed([q])[0])
    monkeypatch.setattr(gcal, "_between", lambda begin, finish, limit, description=False: [
        {"id": "e1", "title": "Stopped Mia’s steroid cream", "all_day": True, "start": "2026-11-02", "end": "2026-11-03",
         "location": None, "link": "https://calendar.google.com/e1", "description": "", "addresses": [], "made_from": ""}])
    assert gcal.sync() == 1 and gcal.synced()
    calendar.clear()
    assert records.find("mia steroid cream")[0]["id"] == "e1"
    assert calendar == []  # found here, without asking Google

    client.post("/api/tasks", json={"text": "Buy sunglasses"})
    assert record_index.refresh() >= 2
    found = records.find("need new sunnies")
    assert [r["title"] for r in found] == ["Buy sunglasses"] and found[0]["score"] == records.MEANING_SCORE
    # Nothing changed, so nothing is embedded again.
    assert record_index.refresh() == 0
    # An address left by an older version is put right without embedding anything.
    from app.db import connect, transaction
    with transaction() as c:
        c.execute("UPDATE record_index SET link = 'https://calendar.google.com/e1' WHERE id = 'e1'")
    assert record_index.refresh() == 0
    with connect() as c:
        assert c.execute("SELECT link FROM record_index WHERE id = 'e1'").fetchone()[0] == "/calendar?event=e1"

    monkeypatch.setattr(gcal, "accounts", lambda: [])
    gcal.sync()
    with __import__("app.db", fromlist=["connect"]).connect() as c:
        assert c.execute("SELECT COUNT(*) FROM calendar_events").fetchone()[0] == 0


def test_meaning_breaks_ties_and_rescues_a_near_record(monkeypatch):
    from app import record_index

    rows = [
        {"kind": "event", "id": "golf", "title": "Quay Court Golf", "date": "2026-06-01", "text": "", "link": None},
        {"kind": "transaction", "id": "courts", "title": "Northcourts-Svc", "date": "2025-03-21", "text": "", "link": None},
        {"kind": "transaction", "id": "cp", "title": "QUAY MOTOR REPAIRS LTD", "date": "2026-09-02",
         "text": "Description: VOLVO AB12 CDE", "link": None},
    ]
    monkeypatch.setattr(records, "_providers", lambda: [("fake", lambda words: rows)])
    monkeypatch.setattr(records, "weights", lambda words: dict.fromkeys(words, 1.0))
    monkeypatch.setattr(record_index, "by_meaning", lambda text, most=8: [])
    sims = {("event", "golf"): 0.40, ("transaction", "courts"): 0.68, ("transaction", "cp"): 0.525}
    monkeypatch.setattr(record_index, "similarities", lambda text: sims)

    # "court" and "courts" tie on words; meaning puts the courts payment first.
    found = records.find("the courts")
    assert [r["id"] for r in found][:2] == ["courts", "golf"]
    assert records.prominent(found[0])
    # Only "volvo" of three words matches, but it is the closest record by meaning.
    assert [r["id"] for r in records.find("how much did the volvo repair cost")] == ["cp"]


def test_repeated_titles_leave_room_and_the_closest_records_are_shown(monkeypatch):
    from app import record_index

    rows = [{"kind": "event", "id": f"s{n}", "title": "Flight to Lisbon", "date": f"2026-0{n + 1}-01", "text": "",
             "link": None} for n in range(5)]
    rows.append({"kind": "event", "id": "back", "title": "Flight to London (HA 1364)", "date": "2026-01-08",
                 "text": "From Lisbon", "link": None})
    monkeypatch.setattr(records, "_providers", lambda: [("fake", lambda words: rows)])
    monkeypatch.setattr(records, "weights", lambda words: dict.fromkeys(words, 1.0))
    sims = {("event", r["id"]): 0.74 for r in rows[:5]} | {("event", "back"): 0.66}
    monkeypatch.setattr(record_index, "similarities", lambda text: sims)
    monkeypatch.setattr(record_index, "by_meaning", lambda text, most=8: [])
    found = [r["id"] for r in records.find("flight lisbon")]
    assert found.count("back") == 1 and sum(i.startswith("s") for i in found) == 2

    assert records.prominent({"score": 0.6, "similarity": 0.62, "meaning_rank": 0})
    assert not records.prominent({"score": 0.6, "similarity": 0.62, "meaning_rank": 4})


def test_a_list_shows_events_by_date_and_a_repeating_one_once(monkeypatch):
    from datetime import UTC, datetime, timedelta

    from app import records

    now = datetime.now(UTC)
    days = {"far": 40, "next": 3, "yoga-later": 10, "yoga-next": 5, "lately": -2, "old": -900, "older": -2000, "mention": 1}
    titles = {"yoga-later": "Pilates class", "yoga-next": "Pilates class", "mention": "Lunch"}
    found = [{"kind": "event", "id": i, "title": titles.get(i, f"Pilates {i}"), "date": (now + timedelta(days=n)).isoformat(),
              "text": "After pilates", "link": "/"} for i, n in sorted(days.items(), key=lambda d: -d[1])]
    monkeypatch.setattr(records, "_providers", lambda: [("events", lambda words: found)])
    # The oldest is the closest by meaning, which decides nothing here.
    monkeypatch.setattr(records, "_similarities", lambda text: {("event", "older"): 0.9})
    monkeypatch.setattr("app.record_index.by_meaning", lambda text: [])
    listed = [r["id"] for r in records.find("pilates", per_kind=10, by_date=True)]
    assert listed == ["next", "yoga-next", "far", "lately", "old", "older", "mention"]
    assert records.find("pilates")[0]["id"] == "older"
