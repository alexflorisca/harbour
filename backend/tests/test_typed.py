"""What someone types in plain words, read by an AI (a pretend one here), checked, and saved."""

from datetime import date, timedelta

import pytest

from app import ai, contacts, items, tasks, typed, voice
from app.db import connect, transaction
from test_voice import client  # noqa: F401

TODAY = date.today()
SOON = (TODAY + timedelta(days=3)).isoformat()


class Reader:
    """Stands in for the AI: keeps what it was sent, and answers with the actions it is given."""

    def __init__(self):
        self.sent, self.says, self.question = [], [], False

    def ask_quick(self, **asked):
        self.sent.append(asked)
        if isinstance(self.says, Exception):
            raise self.says
        says = [self.says(asked["content"])] if callable(self.says) else self.says
        return {"question": self.question, "actions": says}

    @property
    def content(self):
        return self.sent[-1]["content"]


@pytest.fixture
def reader(client, monkeypatch):  # noqa: F811
    contacts.forget()  # Those of the test before are kept in memory.
    r = Reader()
    monkeypatch.setattr(ai, "ask_quick", r.ask_quick)
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "elsewhere", lambda: True)
    return r


def note(title, body="<p>First line.</p>", pinned=False):
    with transaction() as c:
        made = items.create_item(c, kind="note", title=title, body_html=body)
        c.execute("UPDATE items SET pinned = ? WHERE id = ?", (int(pinned), made))
    return made


def number_of(content, line):
    """The number the AI is given for a note or a task."""
    return next(int(x.split(".")[0]) for x in content.splitlines() if x.partition(". ")[2].startswith(line))


def ask(client, text):  # noqa: F811
    answer = client.post("/api/typed/plan", json={"text": text})
    assert answer.status_code == 200, answer.text
    return answer.json()


def save(client, planned):  # noqa: F811
    made = client.post("/api/voice/apply", json={"actions": planned["actions"]}).json()
    assert made["failed"] == []
    return made


def test_a_film_goes_on_the_films_note_that_is_meant(client, reader):  # noqa: F811
    films = note("Films", "<ul><li><p>Alien</p></li></ul>", pinned=True)
    for n in range(30):
        note(f"Unrelated {n}")
    reader.says = lambda content: {"kind": "note", "note": number_of(content, "Films"), "text": "Space Jam"}
    planned = ask(client, "add space jam to my list of films to watch")
    assert planned["actions"][0]["into"] == {"id": films, "title": "Films"}
    assert "by_rules" not in planned
    # Nothing is written until it has been checked.
    assert "Space Jam" not in items.get_item(films)["body_html"]
    assert save(client, planned)["added"] == [{"id": films, "title": "Films"}]
    assert items.get_item(films)["body_html"] == "<ul><li><p>Alien</p></li><li><p>Space Jam</p></li></ul>"


def test_a_pinned_note_is_offered_even_when_no_word_matches(client, reader):  # noqa: F811
    note("Cinema", pinned=True)
    for n in range(typed.MOST_NOTES):
        note(f"Unrelated {n}")
    ask(client, "add space jam to my list of films to watch")
    assert ". Cinema" in reader.content


def test_a_task_has_its_day_time_list_and_repeat(client, reader):  # noqa: F811
    tasks.add("Bread", list_name="Food shopping")
    reader.says = [{"kind": "task", "text": "pay the window cleaner", "day": SOON, "time": "09:00", "repeat": "2w", "list": "food shopping",
                    "priority": 1}]
    save(client, ask(client, "pay the window cleaner every other week"))
    made = next(t for t in tasks.list_tasks() if t["text"] == "Pay the window cleaner")
    assert (made["due"], made["time"], made["repeat"], made["list"], made["priority"]) == (SOON, "09:00", "2w", "Food shopping", 1)


@pytest.mark.parametrize("odd", [
    {"kind": "task", "text": "Post the parcel", "day": "2026-02-31", "time": "25:00", "repeat": "often", "priority": 9, "note": "x"},
    {"kind": "nonsense", "text": "Post the parcel"},
    {"kind": "event", "text": "Post the parcel"},
    {"kind": "habit", "name": "No such habit", "text": "Post the parcel"},
    {"kind": "task_done", "task": 99, "text": "Post the parcel"},
    {"kind": "task", "text": "Post the parcel", "people": None, "list": 4},
])
def test_what_makes_no_sense_is_still_a_task_to_check(client, reader, odd):  # noqa: F811
    reader.says = [odd]
    action, = ask(client, "post the parcel")["actions"]
    assert action == {"type": "task", "text": "Post the parcel", "due": None, "time": None, "repeat": None, "list": None, "priority": 0}


def test_an_open_task_is_ticked_or_moved(client, reader):  # noqa: F811
    plumber, dentist = tasks.add("Call the plumber"), tasks.add("Book the dentist", time="10:00")
    reader.says = lambda content: {"kind": "task_done", "task": number_of(content, "Call the plumber")}
    save(client, ask(client, "I've called the plumber"))
    assert tasks.get(plumber["id"])["done"]

    reader.says = lambda content: {"kind": "task_move", "task": number_of(content, "Book the dentist"), "day": SOON}
    planned = ask(client, "move the dentist to later this week")
    assert "10:00" in planned["actions"][0]["detail"]
    save(client, planned)
    assert (tasks.get(dentist["id"])["due"], tasks.get(dentist["id"])["time"]) == (SOON, "10:00")


def test_a_repeating_task_finished_twice_moves_on_once(client, reader):  # noqa: F811
    bins = tasks.add("Put the bins out", due=TODAY.isoformat(), repeat="1w")
    reader.says = lambda content: {"kind": "task_done", "task": number_of(content, "Put the bins out")}
    planned = ask(client, "bins are out")
    save(client, planned)
    save(client, planned)
    assert tasks.get(bins["id"])["due"] == (TODAY + timedelta(days=7)).isoformat()


def test_a_new_note_has_a_title(client, reader):  # noqa: F811
    reader.says = [{"kind": "note", "title": "Paint colours", "text": "Hall: sage\nKitchen: white"}]
    made, = save(client, ask(client, "note the paint colours"))["notes"]
    assert (made["title"], made["body_html"]) == ("Paint colours", "<p>Hall: sage</p><p>Kitchen: white</p>")


def test_a_contact_needs_something_to_reach_them_by(client, reader):  # noqa: F811
    from app import contacts

    reader.says = [{"kind": "contact", "name": "Ana Example", "phone": "01632 960123", "email": "not an address"}]
    planned = ask(client, "ana example is 01632 960123")
    assert planned["actions"][0]["detail"] == "01632 960123"
    save(client, planned)
    assert next(p for p in contacts.known() if p["name"] == "Ana Example")["phones"] == "01632 960123"
    reader.says = [{"kind": "contact", "name": "Ana Example"}]
    assert ask(client, "ana example")["actions"][0]["type"] == "task"


def test_habits_plants_and_trips(client, reader):  # noqa: F811
    reader.says = [
        {"kind": "new_habit", "text": "Stretch", "per_week": 3, "times": ["morning"]},
        {"kind": "new_plant", "text": "Boston fern"},
        {"kind": "trip", "text": "Lisbon", "day": SOON, "last_day": (TODAY + timedelta(days=6)).isoformat()},
    ]
    made = save(client, ask(client, "start stretching, I bought a fern, and we're off to Lisbon"))
    trip = next(o for o in made["others"] if o["kind"] == "trip")
    assert client.get("/api/calendar" + trip["open"]).json()["title"] == "Lisbon"
    habit, = client.get("/api/habits", params={"since": SOON}).json()
    assert (habit["name"], habit["per_week"], habit["time"]) == ("Stretch", 3, "morning")

    reader.says = [{"kind": "habit", "name": "Stretch"}, {"kind": "plant", "name": "Boston fern"}]
    save(client, ask(client, "did my stretches and watered the fern"))
    assert "Stretch" in reader.content and "Boston fern" in reader.content
    assert client.get("/api/plants").json()[0]["last_watered"] == TODAY.isoformat()
    with connect() as c:
        assert c.execute("SELECT day FROM habit_days").fetchone()["day"] == TODAY.isoformat()


def test_only_what_is_connected_is_offered(client, reader):  # noqa: F811
    ask(client, "lunch with Ana on friday")
    kinds = reader.sent[-1]["schema"]["properties"]["actions"]["items"]["properties"]["kind"]["enum"]
    assert "event" not in kinds and "email" not in kinds and "trip" in kinds


def test_an_event_has_its_place_length_and_repeat(client, reader, monkeypatch):  # noqa: F811
    from app import gcal
    from app.modules.calendar.backend import change

    made = []
    monkeypatch.setattr(gcal, "connected", lambda: True)
    monkeypatch.setattr(gcal, "choices", lambda: [{"id": "", "name": "Main"}])
    monkeypatch.setattr(change, "create", lambda fields, tell=False: made.append((fields, tell)))
    reader.says = [{"kind": "event", "text": "Choir", "day": SOON, "time": "19:30", "minutes": 90, "repeat": "1w", "place": "Town hall"},
                   {"kind": "event", "text": "Fair", "day": SOON, "last_day": (TODAY + timedelta(days=5)).isoformat()}]
    planned = ask(client, "choir and the fair")
    assert planned["actions"][0]["detail"].endswith("19:30 for 90 min · Weekly · Town hall")
    save(client, planned)
    (choir, told), (fair, _) = made
    assert (choir["at"], choir["minutes"], choir["repeat"], choir["location"], told) == ("19:30", 90, "weekly", "Town hall", False)
    assert (fair["at"], fair["last"]) == (None, (TODAY + timedelta(days=5)).isoformat())


def test_an_email_is_only_ever_a_draft(client, reader, monkeypatch):  # noqa: F811
    from app import contacts
    from app.modules.mail.backend import drafts, inbox

    ana = {"name": "Ana Example", "emails": ["ana@example.com"]}
    monkeypatch.setattr(inbox, "accounts", lambda: [""])
    monkeypatch.setattr(inbox, "can_act", lambda: True)
    monkeypatch.setattr(contacts, "meant_by", lambda name, book=None: ana if name == "Ana" else None)
    monkeypatch.setattr(drafts, "send", lambda *a: pytest.fail("sent"))
    reader.says = [{"kind": "email", "people": ["Ana", "Zed"], "title": "Running late", "text": "Hi Ana,\n\nI'm <10 minutes late."}]
    planned = ask(client, "email ana and zed that I'm running late")
    assert planned["actions"][0]["detail"] == "Draft to Ana Example · no address for Zed · Running late"
    # The address stays here: the AI only had the name that was typed.
    assert "ana@example.com" not in reader.content
    opens = save(client, planned)["others"][0]["open"]
    draft = drafts.get(opens.removeprefix("/mail?compose="))
    assert (draft["to"], draft["subject"], draft["status"]) == ([{"name": "Ana Example", "address": "ana@example.com"}], "Running late", "draft")
    assert draft["html"] == "<p>Hi Ana,</p><p></p><p>I&#x27;m &lt;10 minutes late.</p>"


@pytest.mark.parametrize("said, entry", [
    ("journal: a calm day by the sea", "A calm day by the sea"),
    ("Today was lovely. We went to the sea. Put that in my journal", "Today was lovely. We went to the sea"),
    ("add a journal entry saying I felt better", "I felt better"),
])
def test_journal_entries_never_reach_the_ai(client, reader, said, entry):  # noqa: F811
    action, = ask(client, said)["actions"]
    assert (action["kind"], action["text"]) == ("journal", entry)
    assert reader.sent == []


def test_only_the_rest_of_a_request_with_a_journal_entry_in_it_is_sent(client, reader):  # noqa: F811
    reader.says = [{"kind": "task", "text": "Call Ana"}]
    planned = ask(client, "journal entry: felt low all week. And remind me to call Ana")
    assert [a["text"] for a in planned["actions"]] == ["Felt low all week", "Call Ana"]
    assert "felt low" not in reader.content.lower()


def test_private_details_are_read_here(client, reader):  # noqa: F811
    planned = ask(client, "put with my notes that the wifi password is hunter22x")
    assert reader.sent == []
    assert "private" in planned["by_rules"]
    assert "hunter22x" in planned["actions"][0]["text"]


def test_a_note_named_as_private_is_not_listed(client, reader):  # noqa: F811
    note("Passwords", pinned=True)
    note("Films", pinned=True)
    ask(client, "add dune to films")
    assert "Films" in reader.content and "Passwords" not in reader.content


def test_without_the_ai_it_is_read_as_speech_is_and_says_so(client, reader, monkeypatch):  # noqa: F811
    reader.says = RuntimeError("down")
    planned = ask(client, "can we call the plumber and the vet tomorrow")
    assert planned["actions"][0]["text"] .startswith("Call the plumber") and planned["by_rules"]
    monkeypatch.setattr(ai, "available", lambda: False)
    planned = ask(client, "can we call the plumber and the vet tomorrow")
    assert planned["actions"][0]["due"] == (TODAY + timedelta(days=1)).isoformat() and "No AI" in planned["by_rules"]


def test_a_question_goes_to_ask(client, reader):  # noqa: F811
    assert ask(client, "when is my dentist appointment?") == {
        "text": "when is my dentist appointment?", "actions": [], "question": True, **voice.choices()}
    assert reader.sent == []
    reader.question = True
    assert ask(client, "the date of my next dentist appointment")["question"]


def test_every_field_is_sent_in_a_form_every_provider_takes(client, reader):  # noqa: F811
    ask(client, "x")
    action = reader.sent[-1]["schema"]["properties"]["actions"]["items"]
    assert sorted(action["required"]) == sorted(action["properties"])
    assert all(isinstance(f["type"], str) for f in action["properties"].values())


def test_thinking_aloud_is_a_note_that_never_reaches_the_ai(client, reader):  # noqa: F811
    said = "It was a long day and the light on the water was lovely. " * 8
    thought = client.post("/api/typed/plan", json={"text": said, "spoken": True}).json()
    assert [a["type"] for a in thought["actions"]] == ["note"]
    assert thought["actions"][0]["text"] == said.strip()
    assert not reader.sent
    client.post("/api/typed/plan", json={"text": "Add milk to my list", "spoken": True})
    assert len(reader.sent) == 1


def test_a_long_request_is_read_to_its_end_without_the_ai(client, reader, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ai, "available", lambda: False)
    monkeypatch.setattr(voice.get_settings(), "voice_commands", "rules")
    said = "".join(f"The paint in the hall is colour number {n}. " for n in range(80)) + "The last one is green."
    assert len(said) > voice.MAX_INPUT_CHARS
    found = client.post("/api/typed/plan", json={"text": said}).json()["actions"]
    assert "last one is green" in " ".join(a["text"] for a in found)
