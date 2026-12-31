import os
import threading
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import voice

TOMORROW = (date.today() + timedelta(days=1)).isoformat()


@pytest.mark.parametrize("said, drafts", [
    ("can you remind me to call John tomorrow", [{"type": "task", "text": "call John tomorrow"}]),
    ("add milk, eggs and bread to my shopping list", [
        {"type": "task", "text": "milk #shopping"},
        {"type": "task", "text": "eggs #shopping"},
        {"type": "task", "text": "bread #shopping"},
    ]),
    ("I need to book the dentist. Make a note that the spare key is under the blue pot", [
        {"type": "task", "text": "book the dentist"},
        {"type": "note", "text": "the spare key is under the blue pot"},
    ]),
    ("hey recall please pay the gas bill and then call mum", [
        {"type": "task", "text": "pay the gas bill"},
        {"type": "task", "text": "call mum"},
    ]),
])
def test_rules_split_common_phrasings(said, drafts):
    assert voice.rule_drafts(said) == drafts


def test_model_reply_is_read_line_by_line(monkeypatch):
    reply = "Sure!\nTASK: call John tomorrow\n- TASK: add bread to the shopping list\nNOTE: The key is under the pot.\n"
    monkeypatch.setattr(voice.titles, "generate", lambda *a, **k: reply)
    assert voice.model_drafts("…") == [
        {"type": "task", "text": "call John tomorrow"},
        {"type": "task", "text": "bread #shopping"},
        {"type": "note", "text": "The key is under the pot."},
    ]


@pytest.mark.parametrize("reply", ["I can't help with that.", RuntimeError("model failed")])
def test_rules_take_over_when_the_model_gives_nothing_usable(monkeypatch, reply):
    def generate(*a, **k):
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(voice.titles, "generate", generate)
    assert voice.local_drafts("remind me to call John") == [{"type": "task", "text": "call John"}]


@pytest.fixture
def planner(client, monkeypatch):
    """Stands in for the model: whatever it is given is a task. Keeps what it was given."""
    asked = []
    monkeypatch.setitem(voice.PLANNERS, "rules", lambda text: asked.append(text) or [{"type": "task", "text": text}])
    return asked


def said(text):
    return [(a["type"], a["text"]) for a in voice.plan(text)]


def test_asking_for_a_note_makes_one_note_of_everything_said(planner):
    assert said("can we add a note to say the hall needs painting and I will pick a colour") == [
        ("note", "The hall needs painting and I will pick a colour")]
    assert said("Add a note. The boiler man comes at 9 and I need to be in.") == [
        ("note", "The boiler man comes at 9 and I need to be in.")]
    assert said("add a note") == []
    assert planner == []

    assert said("book the dentist, and make a note that the key is under the pot and remind me to call mum") == [
        ("task", "Book the dentist"), ("note", "The key is under the pot"), ("task", "Remind me to call mum")]
    # Words that only begin like a request for a note, and something to do rather than to write down here.
    assert said("notebooks for school") == [("task", "Notebooks for school")]
    assert said("write a note to the school") == [("task", "Write a note to the school")]


def test_thinking_aloud_becomes_one_note(planner):
    long = "I was thinking about the garden and how the light falls in the evening. " * 6
    assert said(long) == [("note", long.strip())]
    # A long list of things to do isn't.
    assert said("remind me to " + long)[0][0] == "task"


def test_the_request_itself_is_not_a_task(monkeypatch):
    reply = "TASK: Add a note\nTASK: create a new task.\nTASK: write a note to the school\nNOTE: The hall needs painting."
    monkeypatch.setattr(voice.titles, "generate", lambda *a, **k: reply)
    assert voice.model_drafts("…") == [
        {"type": "task", "text": "write a note to the school"}, {"type": "note", "text": "The hall needs painting."}]


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("voice"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off", HARBOUR_VOICE_COMMANDS="rules")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app

    init_db()
    yield TestClient(app)
    os.environ.pop("HARBOUR_VOICE_COMMANDS")
    get_settings.cache_clear()


def test_a_command_is_planned_then_saved_as_confirmed(client):
    planned = client.post("/api/voice/plan", json={
        "text": "remind me to call John tomorrow. Add oat milk to the shopping list. Note that the wifi password is on the router",
    }).json()
    assert planned["actions"] == [
        {"type": "task", "text": "Call John", "due": TOMORROW, "time": None, "repeat": None, "list": None, "priority": 0},
        {"type": "task", "text": "Oat milk", "due": None, "time": None, "repeat": None, "list": "Shopping", "priority": 0},
        {"type": "note", "text": "The wifi password is on the router"},
    ]

    # The person unticks nothing but edits the first task before saving.
    planned["actions"][0]["text"] = "Call John about the boiler"
    made = client.post("/api/voice/apply", json={"actions": planned["actions"]}).json()
    assert [t["text"] for t in made["tasks"]] == ["Call John about the boiler", "Oat milk"]
    assert made["tasks"][0]["due"] == TOMORROW
    assert made["tasks"][1]["list"].lower() == "shopping"
    assert made["notes"][0]["body_text"].strip() == "The wifi password is on the router"


def test_an_action_that_cant_be_saved_leaves_the_others_saved_and_is_named(client, monkeypatch):
    from app import tasks

    real = tasks.add
    monkeypatch.setattr(tasks, "add", lambda text, *a, **k: (_ for _ in ()).throw(ValueError("bad")) if text == "Broken"
                        else real(text, *a, **k))
    made = client.post("/api/voice/apply", json={"actions": [
        {"type": "task", "text": "Broken"}, {"type": "task", "text": "Water the plants"},
        {"type": "note", "text": "Gate code is 4412"}]}).json()
    assert [t["text"] for t in made["tasks"]] == ["Water the plants"]
    assert len(made["notes"]) == 1 and made["failed"] == ["Broken"]


def test_nothing_is_planned_from_silence(client):
    assert client.post("/api/voice/plan", json={"text": "   "}).json()["actions"] == []


def test_commands_can_be_turned_off(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("HARBOUR_VOICE_COMMANDS", "off")
    get_settings.cache_clear()
    try:
        assert client.post("/api/voice/plan", json={"text": "call John"}).status_code == 400
        assert client.get("/api/settings").json()["voice_commands"] == "off"
    finally:
        monkeypatch.setenv("HARBOUR_VOICE_COMMANDS", "rules")
        get_settings.cache_clear()


@pytest.fixture
def speaking(monkeypatch):
    """A stand-in recording, where each byte is a hundredth of a second, with the speech in `said`."""
    import numpy as np

    from app import extract, voice

    said: list[tuple[float, float, str]] = []
    contexts, planned = [], []
    live = voice._Live(None)
    monkeypatch.setattr(extract, "decode_bytes", lambda data: np.zeros(len(data) * extract.SAMPLE_RATE // 100))

    def heard(rest):
        start = live.done_until
        end = start + len(rest) / extract.SAMPLE_RATE
        return [(s - start, min(e, end) - start, t) for s, e, t in said if s >= start - 0.01 and s < end]

    def fake_segments(rest, context="", language=None):
        contexts.append(context)
        return heard(rest)

    monkeypatch.setattr(extract, "speech", lambda rest, min_silence_ms=0: [(s, e) for s, e, _ in heard(rest)])
    monkeypatch.setattr(extract, "segments", fake_segments)
    monkeypatch.setattr(voice, "_read", lambda text: planned.append(text) or [{"type": "task", "text": text}])
    state = {"tried": None}

    def at(seconds, final=False):
        state["tried"] = voice._pass(live, b"x" * int(seconds * 100), final, state["tried"])
        live.todo.put(None)
        voice._plan_each(live)
        return voice._state(live)

    return said, at, contexts, planned


def test_each_sentence_is_acted_on_when_the_speaker_pauses(speaking):
    said, at, contexts, planned = speaking
    said += [(0.2, 2.0, "Remind me to call John tomorrow.")]
    # A short gap within speech isn't a pause.
    assert at(2.1)["actions"] == []
    first = at(2.5)
    assert first["text"] == "Remind me to call John tomorrow." and len(first["actions"]) == 1
    at(2.6)
    assert planned == ["Remind me to call John tomorrow."]

    # Several sentences heard together are planned one by one, and Whisper hears what came before.
    said += [(3.0, 5.0, "Add milk. And nuts. And let's go swimming.")]
    at(5.5)
    assert planned[1:] == ["Add milk.", "And nuts.", "And let's go swimming."]
    assert contexts[-1] == "Remind me to call John tomorrow."

    # A sentence that hasn't finished waits through a short pause, but not a long one.
    said += [(6.0, 7.0, "Note that the wifi")]
    assert at(7.5)["text"].endswith("Note that the wifi") and len(planned) == 4
    at(8.3)
    assert planned[-1] == "Note that the wifi"


def test_what_follows_a_request_for_a_note_joins_it_until_something_else_is_asked_for(speaking, monkeypatch):
    heard, at, _, planned = speaking
    monkeypatch.setattr(voice, "_read", lambda text: planned.append(text) or (
        [{"type": "note", "text": "", "dictated": True}] if text == "Add a note." else [{"type": "task", "text": text}]))
    heard += [(0.0, 1.0, "Add a note.")]
    # Nothing to show until there are words in it.
    assert at(1.5)["actions"] == []
    heard += [(2.0, 5.0, "The hall needs painting. I like the blue. And remind me to buy brushes. Two of them.")]
    assert at(6.5)["actions"] == [
        {"type": "note", "text": "The hall needs painting. I like the blue."},
        {"type": "task", "text": "And remind me to buy brushes."},
        {"type": "task", "text": "Two of them."},
    ]


def test_someone_talking_on_without_pausing_still_sees_actions(speaking):
    said, at, _, planned = speaking
    said += [(0.0, 3.0, "Call the vet."), (3.0, 7.0, "Then book the car in for its service")]
    at(7.0)
    assert planned == ["Call the vet."]
    done = at(7.0, final=True)
    assert planned[-1] == "Then book the car in for its service" and len(done["actions"]) == 2


def test_a_piece_sent_twice_is_kept_once_and_a_gap_is_refused(client, monkeypatch):
    from app import extract, tenant, voice


    monkeypatch.setattr(extract, "decode_bytes", lambda data: [])
    voice.listen("two", b"abc", 0)
    assert voice.listen("two", b"cde", 2)["received"] == 5
    assert tenant.state("voice_live", dict)["two"].audio == b"abcde"
    with pytest.raises(voice.OutOfStep):
        voice.listen("two", b"z", 9)


def test_the_recording_can_be_sent_in_pieces(client, monkeypatch):
    import io
    import wave

    from app import extract

    monkeypatch.setattr(extract, "transcription_available", lambda: True)
    monkeypatch.setattr("app.core.voice.transcription_available", lambda: True)
    monkeypatch.setattr(extract, "segments", lambda rest, context="", language=None: [(0.1, 1.0, "Call the vet on friday.")])
    monkeypatch.setattr(extract, "speech", lambda rest, min_silence_ms=0: [(0.1, 1.0)])
    audio = io.BytesIO()
    with wave.open(audio, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000), w.writeframes(b"\0\0" * 16000 * 3)
    data = audio.getvalue()
    first = client.post("/api/voice/listen", data={"session": "s1", "start": 0},
                        files={"file": ("piece", data[:20000], "audio/wav")}).json()
    assert first["received"] == 20000
    got = client.post("/api/voice/listen", data={"session": "s1", "start": 20000, "final": True},
                      files={"file": ("piece", data[20000:], "audio/wav")}).json()
    assert [a["text"] for a in got["actions"]] == ["Call the vet"] and got["received"] == len(data)
    # After a restart the server has nothing, and asks for the whole recording.
    assert client.post("/api/voice/listen", data={"session": "new", "start": 500},
                       files={"file": ("piece", data[500:], "audio/wav")}).status_code == 409


def test_one_library_cannot_hold_everyones_jobs_for_long(monkeypatch):
    from app import worker as jobs

    clock = [1000.0]
    monkeypatch.setattr(jobs.time, "monotonic", lambda: clock[0])
    w = jobs.Worker()
    w.hold(15, "a")
    assert w._held_until() == 1015
    for _ in range(20):
        clock[0] += 10
        w.hold(15, "a")
    assert w._held_until() <= clock[0]
    clock[0] += 30
    w.hold(15, "a")
    assert w._held_until() <= clock[0]
    clock[0] += w.HOLD_REST_SECONDS + 1
    w.hold(15, "a")
    assert w._held_until() == clock[0] + 15
    w.hold(0, "a")
    assert w._held_until() <= clock[0]


@pytest.fixture
def quiet():
    """No recording from another test is still being followed, before or after: each holds one of the few places."""
    from app import tenant

    def stop():
        sessions = tenant.state("voice_live", dict)
        for live in sessions.values():
            voice._drop(live)
        sessions.clear()
        for thread in [t for t in threading.enumerate() if t.name == "recall-voice"]:
            thread.join(10)
            assert not thread.is_alive()

    stop()
    yield
    stop()


def test_dropped_recordings_stop_and_too_many_at_once_are_refused(client, quiet, monkeypatch, tmp_path):
    from app import extract, tenant, voice

    monkeypatch.setattr(extract, "decode_bytes", lambda data: [0.0] * 1600)
    monkeypatch.setattr(extract, "speech", lambda rest, min_silence_ms=0: [])
    sessions = tenant.state("voice_live", dict)
    monkeypatch.setattr(voice, "_following", voice.threading.BoundedSemaphore(3))
    voice.listen("a", b"x", 0)
    first = sessions["a"]
    voice.listen("b", b"x", 0)
    # A third recording from the same person drops their oldest, and can start once that has stopped.
    with pytest.raises(voice.Busy):
        voice.listen("c", b"x", 0)
    assert first.dropped
    first.thread.join(5)
    assert not first.thread.is_alive() and not first.slot
    voice.listen("c", b"x", 0)
    assert set(sessions) == {"b", "c"}

    # Someone else gets the last place; after that there is none.
    with tenant.use(tenant.User(id="other", email="o@example.com", name="O", dir=tmp_path / "other", owner=False)):
        voice.listen("d", b"x", 0)
        with pytest.raises(voice.Busy):
            voice.listen("e", b"x", 0)
        voice._drop(tenant.state("voice_live", dict)["d"])


def test_a_spoken_question_is_written_down_but_not_planned(client, monkeypatch):
    from app import extract, voice

    # Works with spoken commands turned off: only the speech model is needed.
    monkeypatch.setattr(voice, "available", lambda: False)
    monkeypatch.setattr(voice, "plan", lambda text: pytest.fail("a question was planned"))
    monkeypatch.setattr("app.core.voice.transcription_available", lambda: True)
    monkeypatch.setattr(extract, "decode_bytes", lambda data: [0] * extract.SAMPLE_RATE * 3)
    monkeypatch.setattr(extract, "speech", lambda rest, min_silence_ms=0: [(0.1, 1.0)])
    monkeypatch.setattr(extract, "segments",
                        lambda rest, context="", language=None: [(0.1, 1.0, "When does my car insurance renew?")])

    def send(**data):
        return client.post("/api/voice/listen", data={"session": "q", "final": True, **data},
                           files={"file": ("piece", b"abc", "audio/webm")})

    got = send(planning=False).json()
    assert got["text"] == "When does my car insurance renew?" and got["actions"] == [] and not got["planning"]
    assert send().status_code == 400
