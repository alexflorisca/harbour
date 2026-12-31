"""Meetings: spotting them in the calendar, telling voices apart, and the note made from a recording."""

import io
import os
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import gcal, meetings, speakers


def test_an_event_with_other_people_or_a_call_is_a_meeting():
    plain = {"id": "a", "summary": "Dentist", "start": {"dateTime": "2026-12-21T10:00:00Z"}, "end": {}}
    assert gcal.meeting_of(plain) == {"meeting": False}
    invited = {**plain, "attendees": [{"email": "me@x.com", "self": True}, {"email": "sam@x.com", "displayName": "Sam"},
                                      {"email": "room@x.com", "resource": True}, {"email": "no@x.com", "responseStatus": "declined"}]}
    assert gcal.meeting_of(invited) == {"meeting": True, "attendees": ["Sam"], "call_url": None}
    zoom = {**plain, "location": "https://us02web.zoom.us/j/123?pwd=abc"}
    assert gcal.meeting_of(zoom)["call_url"] == "https://us02web.zoom.us/j/123?pwd=abc"
    meet = {**plain, "hangoutLink": "https://meet.google.com/abc-defg-hij"}
    assert gcal.meeting_of(meet)["meeting"]


@pytest.mark.parametrize("said, call", [
    ('<a href="https://teams.microsoft.com/l/meetup-join/19%3ameeting?a=1&amp;b=2">Join</a>', "https://teams.microsoft.com/l/meetup-join/19%3ameeting?a=1&b=2"),
    ("Join at https://teams.cloud.microsoft/meet/123?p=abc.", "https://teams.cloud.microsoft/meet/123?p=abc"),
    ('<a href="https://eur01.safelinks.protection.outlook.com/ap/t-1/?url=https%3A%2F%2Fteams.microsoft.com%2Fl%2Fmeetup-join%2F19%253ameeting&amp;data=05%7C01">Join</a>',
     "https://teams.microsoft.com/l/meetup-join/19%3ameeting"),
    ("The plan is at https://example.com/teams.microsoft.com", None),
])
def test_a_call_is_found_in_an_invitations_words(said, call):
    event = {"id": "a", "description": said, "start": {"dateTime": "2026-12-21T10:00:00Z"}}
    assert gcal.meeting_of(event).get("call_url") == call


def test_declined_and_all_day_events_arent_meetings():
    base = {"id": "a", "attendees": [{"email": "me@x.com", "self": True, "responseStatus": "declined"}, {"email": "sam@x.com"}],
            "start": {"dateTime": "2026-12-21T10:00:00Z"}}
    assert not gcal.meeting_of(base)["meeting"]
    assert not gcal.meeting_of({**base, "attendees": [{"email": "sam@x.com"}], "start": {"date": "2026-12-21"}})["meeting"]


def _voices(pattern: list[int], seed: int = 1) -> np.ndarray:
    """Voiceprints near one direction per speaker, as the model gives for one voice."""
    rng = np.random.default_rng(seed)
    centres = rng.normal(size=(max(pattern) + 1, 256))
    prints = np.array([centres[p] + rng.normal(scale=0.25, size=256) for p in pattern])
    return prints / np.linalg.norm(prints, axis=1, keepdims=True)


def test_voices_are_grouped_and_numbered_in_the_order_heard():
    pattern = [2] * 8 + [0] * 10 + [2] * 5 + [1] * 7
    assert speakers.cluster(_voices(pattern)) == [0] * 8 + [1] * 10 + [0] * 5 + [2] * 7


def test_a_lone_window_takes_its_neighbours_speaker_and_the_cap_holds():
    pattern = [0] * 10 + [1] + [0] * 10 + [1] * 10
    assert speakers.cluster(_voices(pattern)) == [0] * 21 + [1] * 10
    assert set(speakers.cluster(_voices([0] * 10 + [1] * 10 + [2] * 10), most=2)) == {0, 1}


def test_words_become_turns_at_each_change_of_speaker():
    windows = [(0.0, 2.0), (1.0, 3.0), (2.0, 4.0), (3.0, 5.0)]
    labels = [0, 0, 1, 1]
    words = [(0.1, 0.5, " Hello"), (0.6, 1.0, " there."), (3.2, 3.6, " Hi,"), (3.7, 4.0, " Sam.")]
    turns = speakers.turns(words, windows, labels)
    assert [(t.speaker, t.text) for t in turns] == [(0, "Hello there."), (1, "Hi, Sam.")]


def test_long_speech_is_cut_into_overlapping_windows():
    found = speakers.windows_over([(0.0, 5.0), (6.0, 6.3), (7.0, 8.0)])
    assert found[0] == (0.0, 2.0) and found[-2] == (3.0, 5.0) and found[-1] == (7.0, 8.0)
    assert (6.0, 6.3) not in found


def test_filterbank_has_80_bins_every_10_ms():
    feats = speakers.fbank(np.sin(np.arange(16000) / 5).astype(np.float32))
    assert feats.shape == (98, 80)
    assert abs(float(feats.mean())) < 1e-3


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("meetings"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app

    init_db()
    return TestClient(app)


@pytest.fixture
def heard(monkeypatch):
    """A two-person conversation, with the recorder on the left channel and the call on the right."""
    from app import extract

    rate = extract.SAMPLE_RATE
    left = np.zeros(rate * 6, dtype=np.float32)
    right = np.zeros(rate * 6, dtype=np.float32)
    left[: rate * 3] = 0.3
    right[rate * 3:] = 0.3
    monkeypatch.setattr(extract, "decode_audio", lambda source, headers=None, channels=1: np.stack([left, right], 1).reshape(-1))
    monkeypatch.setattr(extract, "transcribe_words", lambda samples, progress=None: [
        (0.2, 0.8, " Morning"), (0.9, 1.5, " Sam,"), (1.6, 2.5, " shall we start?"),
        (3.2, 3.8, " Yes,"), (3.9, 5.5, " I'll send the plan by Friday."),
    ])
    monkeypatch.setattr(extract, "speech", lambda samples, min_silence_ms=0: [(0.2, 2.5), (3.2, 5.5)])
    monkeypatch.setattr(speakers, "available", lambda: True)
    monkeypatch.setattr(speakers, "voiceprints", lambda samples, windows: _voices([0 if s < 3 else 1 for s, _ in windows]))


def _post(client, **body):
    item = client.post("/api/meetings", json=body)
    assert item.status_code == 201, item.text
    r = client.post(f"/api/meetings/{item.json()['id']}/recording",
                    files={"file": ("Meeting.webm", io.BytesIO(b"audio"), "audio/webm")})
    assert r.status_code == 200, r.text
    return r


def test_a_recording_becomes_a_note_with_the_conversation(client, heard):
    from app.jobs import reading

    event = {"id": "ev1", "title": "Weekly plan", "start": "2026-12-21T10:00:00+00:00", "end": "2026-12-21T10:30:00+00:00",
             "attendees": ["Sam Jones"]}
    item = _post(client, event=event).json()
    assert item["title"] == "Weekly plan" and item["status"] == "processing" and item["tags"] == ["meeting"]
    reading.meeting(item["id"], {"file_id": item["files"][0]["id"]})
    done = client.get(f"/api/items/{item['id']}").json()
    assert done["status"] == "ready"
    body = done["body_html"]
    assert "<h2>Conversation</h2>" in body
    # The left channel is the person recording; the other voice is numbered.
    assert "<strong>Me</strong>" in body and "<strong>Speaker 1</strong>" in body
    assert "Morning Sam, shall we start?" in body and "I&#x27;ll send the plan by Friday." in body
    assert "with Sam Jones" in body
    assert body.index("Morning") < body.index("Friday")
    assert done["files"][0]["processed"] and not done["files"][0]["text"]

    today = meetings.recorded_for([meetings._ref(meetings._clean_event(event))])
    assert today == {"ev1@2026-12-21T10:00:00+00:00"}


def test_a_meeting_outside_the_calendar_gets_a_dated_title(client, heard):
    item = _post(client).json()
    assert item["title"].startswith("Meeting ") and item["title_is_auto"]
    named = _post(client, title="Chat with Jo").json()
    assert named["title"] == "Chat with Jo" and not named["title_is_auto"]


def test_the_ai_names_speakers_and_writes_the_summary(client, heard, monkeypatch):
    from app.jobs import reading

    monkeypatch.setattr(meetings.ai, "available", lambda: True)
    monkeypatch.setattr(meetings, "_ask_ai", lambda *a: {
        "speakers": {"1": "Sam"}, "title": "Planning the week", "summary": "They agreed on the plan.",
        "key_points": ["The plan"], "decisions": [], "action_items": [{"who": "Sam", "what": "Send the plan", "when": "Friday"}],
    })
    item = _post(client).json()
    reading.meeting(item["id"], {})
    done = client.get(f"/api/items/{item['id']}").json()
    body = done["body_html"]
    assert done["title"] == "Planning the week"
    assert "<h2>Summary</h2>" in body and "They agreed on the plan." in body and "<h2>Decisions</h2>" not in body
    assert 'data-type="taskItem"' in body and "<strong>Sam</strong>: Send the plan (Friday)" in body
    assert "<strong>Sam</strong> <span>0:03</span>" in body


def test_notes_typed_during_the_meeting_are_kept(client, heard):
    from app.jobs import reading

    item = client.post("/api/meetings", json={}).json()
    client.patch(f"/api/items/{item['id']}", json={"body_html": "<p>My own notes</p>"})
    client.post(f"/api/meetings/{item['id']}/recording", files={"file": ("m.webm", io.BytesIO(b"audio"), "audio/webm")})
    reading.meeting(item["id"], {})
    body = client.get(f"/api/items/{item['id']}").json()["body_html"]
    assert body.startswith("<p>My own notes</p>") and "<h2>Conversation</h2>" in body


def test_slides_added_to_a_meeting_are_still_found_after_the_write_up(client, heard):
    from app.db import transaction
    from app.jobs import reading

    item = _post(client).json()
    with transaction() as c:
        c.execute("""INSERT INTO files (id, item_id, filename, mime, size, sha256, storage_key, role, created_at, text, processed)
                     VALUES ('s1', ?, 'Slides.pdf', 'application/pdf', 1, '', 'none', 'original', '2026-01-01', 'Kumquat forecast', 1)""",
                  (item["id"],))
    reading.meeting(item["id"], {"file_id": item["files"][0]["id"]})
    assert client.get(f"/api/items/{item['id']}").json()["extracted_text"] == "Kumquat forecast"
    assert [i["id"] for i in client.get("/api/items", params={"q": "kumquat"}).json()["items"]] == [item["id"]]


def test_todays_meetings_leave_out_the_ended_and_say_which_are_recorded(client, monkeypatch):
    from datetime import datetime, timedelta

    now = datetime.now().astimezone()
    at = lambda minutes: (now + timedelta(minutes=minutes)).isoformat()  # noqa: E731
    events = [
        {"id": "over", "title": "Done", "start": at(-90), "end": at(-30), "meeting": True, "attendees": ["A"]},
        {"id": "soon", "title": "Soon", "start": at(5), "end": at(35), "meeting": True, "attendees": ["A"]},
        {"id": "solo", "title": "Gym", "start": at(5), "end": at(35), "meeting": False},
    ]
    monkeypatch.setattr(gcal, "connected", lambda: True)
    monkeypatch.setattr(gcal, "events", lambda days=1: events)
    found = client.get("/api/meetings/today").json()["meetings"]
    assert [(m["id"], m["recorded"]) for m in found] == [("soon", False)]


def _tone(seconds: float, freq: int) -> bytes:
    import subprocess

    return subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}",
                           "-ar", "16000", "-f", "wav", "pipe:1"], capture_output=True, check=True).stdout


def test_the_calls_sound_sent_apart_is_joined_as_the_right_channel(client, monkeypatch):
    from app import extract
    from app.jobs import reading

    seen = {}

    def words(samples, progress=None):
        seen["samples"] = samples
        return [(0.1, 0.5, " Hello")]

    real_decode = extract.decode_audio

    def decode(source, headers=None, channels=1):
        out = real_decode(source, headers, channels)
        seen["stereo"] = out.reshape(-1, 2) if channels == 2 else out
        return out

    monkeypatch.setattr(extract, "decode_audio", decode)
    monkeypatch.setattr(extract, "transcribe_words", words)
    monkeypatch.setattr(extract, "speech", lambda samples, min_silence_ms=0: [(0.1, 0.5)])
    item = client.post("/api/meetings", json={}).json()
    r = client.post(f"/api/meetings/{item['id']}/call", files={"file": ("Call.wav", io.BytesIO(_tone(1, 440)), "audio/wav")})
    assert r.status_code == 200, r.text
    # Only the recording shows in the note; the call's sound waits for it.
    shown = client.get(f"/api/items/{item['id']}").json()["files"]
    assert shown == []
    rec = client.post(f"/api/meetings/{item['id']}/recording", data={"call_offset": "1.0"},
                      files={"file": ("Meeting.wav", io.BytesIO(_tone(1, 220)), "audio/wav")}).json()
    reading.meeting(item["id"], {"file_id": rec["files"][-1]["id"], "call_offset": 1.0})
    done = client.get(f"/api/items/{item['id']}").json()
    assert [(f["role"], f["filename"]) for f in done["files"]] == [("original", "Meeting.m4a")]
    stereo = seen["stereo"]
    rate = extract.SAMPLE_RATE
    # Two seconds: the microphone for the first, then the call, started a second later, on the right.
    assert abs(len(stereo) / rate - 2.0) < 0.15
    first, second = stereo[: rate - 1600], stereo[rate + 1600:]
    assert np.abs(first[:, 0]).mean() > 0.04 and np.abs(first[:, 1]).mean() < 0.01
    assert np.abs(second[:, 1]).mean() > 0.04 and np.abs(second[:, 0]).mean() < 0.01


def test_join_command_trims_a_call_that_started_first():
    cmd = meetings.join_command("mic", "call", -2.5, 60, "out.m4a")
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "atrim=start=2.500" in graph and "adelay" not in graph


def test_a_password_read_out_in_a_meeting_is_not_sent(monkeypatch):
    from app.speakers import Turn

    sent = []
    monkeypatch.setattr(meetings.ai, "ask_json", lambda **kw: sent.append(kw["content"]) or {})
    turns = [Turn(1, 0, 2, "Shall we start?"), Turn(2, 2, 5, "The door code is 4821.")]
    meetings._ask_ai(turns, {}, "", [], "", None)
    assert "Shall we start?" in sent[0] and "4821" not in sent[0]
    assert meetings._ask_ai(turns[1:], {}, "", [], "", None) is None and len(sent) == 1


def _note(client, body, event=None):
    item = client.post("/api/meetings", json={"event": event} if event else {}).json()
    client.patch(f"/api/items/{item['id']}", json={"body_html": body})
    return item["id"]


def _offered(client, note):
    return client.get(f"/api/meetings/{note}/to-do").json()["actions"]


def test_action_items_are_offered_as_tasks_until_dealt_with(client, monkeypatch):
    monkeypatch.setattr(meetings, "_owner", lambda: "Robin Vale")
    event = {"id": "ev9", "title": "Kitchen", "start": "2027-03-03T10:00:00+00:00", "end": "2027-03-03T10:30:00+00:00"}
    # Written by Harbour, then by the editor once someone has typed in the note, with a box under another.
    note = _note(client, meetings.to_html([speakers.Turn(0, 0.0, 60.0, "Hello")], {0: "Robin"}, {"action_items": [
        {"who": "Robin", "what": "order the tiles", "when": "by Friday"}, {"who": "Sam", "what": "Ring the plumber", "when": ""},
        {"who": "", "what": "Measure the wall (north side)", "when": ""}]}, event, []) + """
        <ul data-type="taskList"><li data-checked="true" data-type="taskItem"><label><input type="checkbox"></label><div><p>Done already</p></div></li>
        <li data-checked="false" data-type="taskItem"><label><input type="checkbox"></label><div><p>Pick paint</p>
        <ul data-type="taskList"><li data-checked="false" data-type="taskItem"><div><p>Get samples</p></div></li></ul></div></li></ul>""", event)
    offered = _offered(client, note)
    assert [(a["text"], a["due"], a["keep"]) for a in offered] == [
        ("Order the tiles", "2027-03-05", True), ("Sam: Ring the plumber", None, False),
        ("Measure the wall (north side)", None, True), ("Pick paint", None, True), ("Get samples", None, True)]
    assert not [t for t in client.get("/api/tasks").json() if t["item_id"] == note]

    made = client.post("/api/voice/apply", json={"actions": [{**offered[0], "item_id": note}]}).json()
    assert made["failed"] == [] and made["tasks"][0]["item_id"] == note and made["tasks"][0]["item_title"] == "Kitchen"
    client.post(f"/api/meetings/{note}/to-do/dealt-with", json={"keys": [a["key"] for a in offered[:4]]})
    assert [a["text"] for a in _offered(client, note)] == ["Get samples"]


def test_only_meeting_notes_offer_action_items(client):
    note = client.post("/api/items", json={"title": "List", "body_html": '<ul data-type="taskList"><li data-type="taskItem" data-checked="false"><p>Milk</p></li></ul>'}).json()
    assert client.get(f"/api/meetings/{note['id']}/to-do").status_code == 404


def _event(start, name="call"):
    return {"id": name, "title": "Kitchen plans", "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat()}


def test_a_meeting_tried_out_days_before_can_still_be_recorded_in_the_same_note(client):
    event = _event(datetime.now(UTC) + timedelta(days=3))
    first = client.post("/api/meetings", json={"event": event})
    again = client.post("/api/meetings", json={"event": event})
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.json()["id"] == again.json()["id"]
    # The meeting itself is still to come, so it's still offered.
    assert meetings.recorded_for([meetings._ref(event)]) == set()


def test_a_meeting_whose_note_is_in_the_trash_gets_a_new_one(client):
    event = _event(datetime.now(UTC), "binned")
    first = client.post("/api/meetings", json={"event": event}).json()["id"]
    assert client.delete(f"/api/items/{first}").is_success
    assert client.post("/api/meetings", json={"event": event}).json()["id"] != first


def test_a_planned_meeting_is_recorded_by_one_device_and_then_no_longer_planned(client):
    event = _event(datetime.now(UTC), "planned")
    client.put("/api/meetings/planned", json={"event_id": "other", "on": True})
    assert client.put("/api/meetings/planned", json={"event_id": "planned", "on": True}).json() == {"events": ["other", "planned"]}
    assert client.post("/api/meetings", json={"event": event, "by_itself": True}).status_code == 201
    assert client.get("/api/meetings/planned").json() == {"events": ["other"]}
    assert client.post("/api/meetings", json={"event": event, "by_itself": True}).status_code == 409
    # Someone who presses Transcribe means it.
    assert client.post("/api/meetings", json={"event": event}).status_code == 201
    assert client.put("/api/meetings/planned", json={"event_id": "other", "on": False}).json() == {"events": []}
