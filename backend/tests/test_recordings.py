"""Recordings from a phone's recorder app: one note each, with what was said and the recording attached."""

import io
import os

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import extract, recordings, speakers
from app.speakers import Turn


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("recordings"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="heuristic",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app

    init_db()
    return TestClient(app)


@pytest.fixture
def heard(monkeypatch):
    """What the recording says, and by how many voices."""
    said = {"words": [(0.2, 0.8, " Book"), (0.9, 1.5, " the"), (1.6, 2.5, " boat trip.")], "voices": 1}
    monkeypatch.setattr(extract, "transcription_available", lambda: True)
    monkeypatch.setattr(extract, "decode_audio", lambda source, headers=None, channels=1: np.zeros(16000, dtype=np.float32))
    monkeypatch.setattr(extract, "transcribe_words", lambda samples, progress=None: said["words"])
    monkeypatch.setattr(extract, "speech", lambda samples, min_silence_ms=0: [(0.0, 3.0)])
    monkeypatch.setattr(speakers, "diarise", lambda samples, words, speech, most=None: (
        [Turn(i % said["voices"], w[0], w[1], w[2].strip()) for i, w in enumerate(words)] if said["voices"] > 1
        else speakers.turns(words, [], []), [], []))
    return said


def send(client, name="Dec 9 at 10-15.m4a", data=b"sound", at="2026-12-09T10:15:00+01:00", **more):
    return client.post("/api/recordings", files={"file": (name, io.BytesIO(data), "audio/mp4")}, data={"recorded_at": at, **more})


def read(client, item_id):
    recordings.process(item_id, {})
    return client.get(f"/api/items/{item_id}").json()


def test_a_recording_becomes_a_note_dated_when_it_was_made(client, heard):
    sent = send(client).json()
    assert sent["added"]
    waiting = client.get(f"/api/items/{sent['id']}").json()
    assert waiting["status"] == "processing" and waiting["title"] == "Recording 2026-12-09 10.15"
    note = read(client, sent["id"])
    assert note["status"] == "ready" and note["kind"] == "note"
    assert note["body_html"] == "<p>Book the boat trip.</p>"
    assert note["created_at"] == "2026-12-09T09:15:00+00:00"
    [file] = note["files"]
    assert client.get(file["url"]).content == b"sound"
    # Said once in the note, not again under the recording.
    assert not file["text"] and not note["extracted_text"]


def test_an_unnamed_one_is_titled_by_what_was_said_and_a_name_stays(client, heard):
    from app.jobs import reading

    unnamed = send(client, data=b"one").json()["id"]
    named = send(client, "Garden ideas.m4a", b"two").json()["id"]
    for item_id in (unnamed, named):
        read(client, item_id)
        reading.title_item(item_id, {})
    assert client.get(f"/api/items/{unnamed}").json()["title"] == "Book the boat trip"
    note = client.get(f"/api/items/{named}").json()
    assert note["title"] == "Garden ideas" and not note["title_is_auto"]


def test_the_same_recording_never_makes_a_second_note(client, heard):
    first = send(client).json()
    assert send(client, "Renamed since.m4a").json() == {"id": first["id"], "added": False}
    client.delete(f"/api/items/{first['id']}")
    assert send(client).json() == {"id": first["id"], "added": False}
    # Shared to Harbour by hand before this was turned on.
    shared = client.post("/api/upload", files={"files": ("Shared.m4a", io.BytesIO(b"by hand"), "audio/mp4")}).json()["ids"][0]
    assert send(client, data=b"by hand").json() == {"id": shared, "added": False}


def test_a_conversation_is_written_voice_by_voice(client, heard):
    heard["voices"] = 2
    heard["words"] = [(0.0, 1.0, " Is <this> on?"), (61.0, 62.0, " Yes.")]
    body = read(client, send(client).json()["id"])["body_html"]
    assert "<strong>Speaker 1</strong> <span>0:00</span><br>Is &lt;this&gt; on?" in body
    assert "<strong>Speaker 2</strong> <span>1:01</span><br>Yes." in body


def test_silence_keeps_the_recording_and_says_nothing(client, heard):
    heard["words"] = []
    note = read(client, send(client).json()["id"])
    assert note["status"] == "ready" and not note["body_html"] and len(note["files"]) == 1


def test_a_long_talk_is_cut_into_paragraphs_between_sentences(client):
    sentence = "This is one of the sentences in a long talk about boats."
    html = recordings.to_html([Turn(0, 0, 600, " ".join([sentence] * 40))])
    paragraphs = html.split("\n")
    assert len(paragraphs) > 3 and all(p.startswith("<p>This") and p.endswith("boats.</p>") for p in paragraphs)
    assert html.count(sentence) == 40


def test_older_ones_wait_behind_everything_else(client):
    from app.db import connect

    new, old = send(client, data=b"new").json()["id"], send(client, data=b"old", older="true").json()["id"]
    with connect() as c:
        order = {r["item_id"]: r["priority"] for r in c.execute("SELECT item_id, priority FROM jobs WHERE type = 'recording'")}
    assert order[new] > 0 > order[old]


def test_only_recordings_are_taken(client):
    r = client.post("/api/recordings", files={"file": ("a.pdf", io.BytesIO(b"%PDF"), "application/pdf")},
                    data={"recorded_at": "2026-12-09T10:15:00+00:00"})
    assert r.status_code == 415
