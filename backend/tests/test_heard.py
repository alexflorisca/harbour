"""What spoken words name: people, lists and the notes there already are."""

import pytest

from app import contacts, heard, items, tasks, voice
from app.db import transaction
from test_voice import client  # noqa: F401


@pytest.fixture
def known(client, monkeypatch):  # noqa: F811
    """Three people called Sarah, two called Tom who nobody stands out from, and some who aren't quite people."""

    def person(name, sent, given=None, nicknames=()):
        first, _, family = name.partition(" ")
        return {"id": name, "ids": [name], "source": "google", "name": name, "given": given or first, "family": family,
                "nicknames": list(nicknames), "org": "", "title": "", "phones": "", "emails": [], "photo": None, "birthday": "",
                "sent": sent, "received": 0, "last_at": ""}

    people = [person("Sarah Jones", 2), person("Sarah Whitfield", 40), person("Sarah Okoro", 0), person("Tom Reed", 0),
              person("Tom Vale", 0), person("Jane Moss", 5, nicknames=["Mum"]), person("Will Hart", 9), person("Ngozi Bello", 3),
              person("Bristol Parking", 8), person("Taxi Dave", 3), person("Stephen Lund", 3)]
    monkeypatch.setattr(contacts, "known", lambda: people)
    return people


@pytest.mark.parametrize("said, written", [
    ("Call Sarah about the boiler", "Call Sarah Whitfield about the boiler"),
    ("Sarah's birthday present", "Sarah Whitfield's birthday present"),
    ("Dinner with sarah and Will", "Dinner with Sarah Whitfield and Will Hart"),
    # Said in full, whoever is written to most; and with a surname that was misheard.
    ("Call Sarah Jones", "Call Sarah Jones"),
    ("Call Sarah Witfield", "Call Sarah Whitfield"),
    ("Ring Sara and Steven", "Ring Sarah Whitfield and Stephen Lund"),
    ("Call Ngozi", "Call Ngozi Bello"),
    # Someone else, or nobody at all.
    ("Call Sarah Pemberton", "Call Sarah Pemberton"),
    ("Call mum", "Call mum"),
    ("Will it rain", "Will it rain"),
    ("Trip to Bristol", "Trip to Bristol"),
    ("Taxi to the airport", "Taxi to the airport"),
    ("Book the taxi", "Book the taxi"),
    ("Call Tom", "Call Tom"),
])
def test_a_first_name_is_whoever_is_written_to_most(known, said, written):
    assert heard.with_people(said)[0] == written


def test_who_was_meant_can_be_changed(known):
    assert heard.with_people("Call Sarah, then Sarah again")[1] == [
        {"said": "Sarah", "name": "Sarah Whitfield", "options": ["Sarah Whitfield", "Sarah Jones", "Sarah Okoro"]}]
    # Nobody stands out, so it's left as said, with both to choose from.
    assert heard.with_people("Call Tom")[1] == [{"said": "Tom", "name": "Tom", "options": ["Tom Reed", "Tom Vale"]}]
    assert heard.with_people("Call Sarah Jones")[1] == []


def test_people_are_written_in_full_in_tasks_and_notes_but_not_the_journal(known):
    def text(said):
        return [a["text"] for a in voice.plan(said)]

    assert text("Remind me to call Sarah tomorrow") == ["Call Sarah Whitfield"]
    assert text("Add a note that Sarah has the key") == ["Sarah Whitfield has the key"]
    assert text("Add a journal entry: lunch with Sarah") == ["Lunch with Sarah"]


def note(title, body="<p>First line.</p>"):
    with transaction() as c:
        return items.create_item(c, kind="note", title=title, body_html=body)


@pytest.fixture
def garden(client):  # noqa: F811
    note("Garage clear-out")
    return note("Garden plans")


@pytest.mark.parametrize("said, text", [
    ("add that the fence needs painting to my garden note", "The fence needs painting"),
    ("Can you add buy more seeds to the note about the garden plans?", "Buy more seeds"),
    ("add to my garden note that the fence needs painting", "The fence needs painting"),
    ("Add to my garden note. The fence needs painting. It was blue.", "The fence needs painting. It was blue."),
    ("add to the garden note the fence needs painting", "The fence needs painting"),
    ("add a note to my garden note saying the fence needs painting", "The fence needs painting"),
    ("add to the note called garden plans: the fence needs painting", "The fence needs painting"),
    ("add to my note about the garden plans the fence needs painting", "The fence needs painting"),
    ("in my garden note, write that the fence needs painting", "The fence needs painting"),
    ("update my garden note with the fence needs painting", "The fence needs painting"),
    ("add the fence needs painting to garden plans", "The fence needs painting"),
    ("add to garden plans, the fence needs painting", "The fence needs painting"),
    # Misheard.
    ("add the fence needs painting to my gardens note", "The fence needs painting"),
    ("add the fence needs painting to my gardin note", "The fence needs painting"),
])
def test_speaking_can_add_to_a_note_there_already_is(client, garden, said, text):  # noqa: F811
    [action] = client.post("/api/voice/plan", json={"text": said}).json()["actions"]
    assert (action["type"], action["text"], action["into"]["id"]) == ("note", text, garden)
    assert action["detail"] == "Adds to “Garden plans”"


ODD_TITLES = ["Quote (kitchen), £3,500.50", "Dr. Patel: questions", "Trip to the coast – July [draft]", "Sam's ideas, notes & plans",
              "Rent, bills, food and everything else we pay for each and every month", "What next?", "50% off (sale!)"]


@pytest.mark.parametrize("title", ODD_TITLES)
@pytest.mark.parametrize("how", [
    "add the fence needs painting to my {} note", "Add to my {} note that the fence needs painting",
    "add to the note called {}: the fence needs painting", "in my {} note, write the fence needs painting",
    "add the fence needs painting to {}", "Add to {}: the fence needs painting",
])
def test_a_title_is_found_with_its_punctuation_or_without(client, title, how):  # noqa: F811
    note("Garden, kitchen and coast")
    wanted = note(title)
    bare = " ".join(heard._TOKEN.findall(title.replace("'", "")))
    for name in (title, title.lower(), bare):
        if name == bare and "'" in title:
            continue
        said = how.format(name)
        [action] = voice.plan(said)
        assert (action["type"], action["text"]) == ("note", "The fence needs painting"), said
        assert action["into"]["id"] == wanted and voice.asks_to_add(said), said


def test_the_start_of_an_odd_title_is_enough_and_other_requests_stay_as_said(client):  # noqa: F811
    quote = note("Quote (kitchen), £3,500.50")
    note("Paris, Rome")
    assert voice.plan("add it went up to my quote (kitchen) note")[0]["into"]["id"] == quote
    # A sentence with a title in it is only a request for that note when it says so.
    assert [a["text"] for a in voice.plan("Add a note that we fly to Paris, Rome")] == ["We fly to Paris, Rome"]
    assert [(a["type"], a["text"]) for a in voice.plan("Write to Paris, Rome and Oslo")] == [("task", "Write to Paris, Rome and Oslo")]
    assert voice._sentences("Add milk to my Quote. Kitchen note. Call Sam.") == ["Add milk to my Quote. Kitchen note.", "Call Sam."]


def test_what_is_added_goes_at_the_end_and_the_note_before_is_kept(client, garden):  # noqa: F811
    actions = voice.plan("add 5 < 6 to my garden note")
    made = client.post("/api/voice/apply", json={"actions": actions}).json()
    assert made["added"] == [{"id": garden, "title": "Garden plans"}] and made["notes"] == []
    assert items.get_item(garden)["body_html"] == "<p>First line.</p><p>5 &lt; 6</p>"
    assert [items.get_revision(garden, r["id"])["body_html"] for r in items.list_revisions(garden)] == ["<p>First line.</p>"]

    # Binned since it was offered: said to have failed, so the words aren't lost.
    items.trash_item(garden)
    assert client.post("/api/voice/apply", json={"actions": actions}).json()["failed"] == ["5 < 6"]


def test_words_for_a_note_that_isnt_there_start_a_new_one(client, garden):  # noqa: F811
    [action] = voice.plan("add that the roof leaks to my attic note")
    assert action["into"] is None and action["text"] == "The roof leaks" and "attic" in action["detail"]
    made = client.post("/api/voice/apply", json={"actions": [action]}).json()
    assert len(made["notes"]) == 1 and made["added"] == []


def test_a_note_is_found_by_what_it_says_when_no_title_fits(client, garden):  # noqa: F811
    boiler = note("Tuesday", "<p>The boiler man came.</p>")
    assert voice.plan("add that it broke again to my note about the boiler")[0]["into"]["id"] == boiler


def test_the_last_note_is_the_one_changed_last(client, garden):  # noqa: F811
    items.update_item(garden, {"body_html": "<p>Changed.</p>"})
    assert voice.plan("add that it rained to my last note")[0]["into"]["id"] == garden


@pytest.mark.parametrize("said, first", [
    ("add a task to check my notes", "task"),
    ("write a note to the school", "task"),
    ("write to the council about the garden notes", "task"),
])
def test_only_words_for_a_note_go_in_one(client, garden, said, first):  # noqa: F811
    [action] = voice.plan(said)
    assert action["type"] == first and "into" not in action


def test_other_requests_beside_it_are_kept_apart(client, garden):  # noqa: F811
    actions = voice.plan("Add buy seeds to my garden note. Call the vet. And remind me to add salt to the dishwasher")
    assert [(a["type"], a["text"]) for a in actions] == [
        ("note", "Buy seeds"), ("task", "Call the vet"), ("task", "Add salt to the dishwasher")]


TICKS = '<p>Trip</p><ul data-type="taskList"><li data-type="taskItem" data-checked="true"><p>Tent</p></li></ul>'


@pytest.mark.parametrize("body, text, added", [
    (TICKS + "<p></p>", "stove, mugs and rope", ["Stove", "Mugs", "Rope"]),
    (TICKS, "salt and vinegar", ["Salt and vinegar"]),
])
def test_a_note_that_ends_with_a_list_gets_more_of_it(body, text, added):
    lines = "".join(f'<li data-type="taskItem" data-checked="false"><p>{t}</p></li>' for t in added)
    assert heard.written_in(body, text) == TICKS.removesuffix("</ul>") + lines + "</ul>"


def test_a_paragraph_stays_one_even_after_a_list():
    said = "We decided on the lake. It is closer, and the site has showers."
    assert heard.written_in(TICKS, said) == f"{TICKS}<p>{said}</p>"


def test_a_list_is_found_however_it_was_heard(client):  # noqa: F811
    tasks.add("Rice", list_name="Food shopping")
    tasks.add("Hinges", list_name="Home improvements")
    note("Packing list", TICKS)

    def lists(said):
        return [(a["text"], a.get("list")) for a in voice.plan(said)]

    assert lists("add milk and eggs to the shopping list") == [("Milk", "Food shopping"), ("Eggs", "Food shopping")]
    assert lists("add paint to my home improvement list") == [("Paint", "Home improvements")]
    assert lists("add screws to home improvements") == [("Screws", "Home improvements")]
    # One there isn't yet is made, as before, unless a note has that name.
    assert lists("add a stamp to the errands list") == [("A stamp", "errands")]
    [packing] = voice.plan("add sunscreen to my packing list")
    assert packing["into"]["title"] == "Packing list" and packing["text"] == "Sunscreen"


def test_the_speech_model_is_told_the_names_it_will_hear(known, garden):
    tasks.add("Rice", list_name="Food shopping")
    said = heard.hints()
    assert said.startswith("People: Sarah Whitfield, Will Hart,") and "Lists: Food shopping." in said and "Garden plans" in said
    assert len(said) < 500


# ---------- telling a question from something to add ----------


@pytest.mark.parametrize("said", [
    "remind me to call Sam on Friday", "Can you add milk to my shopping list?", "note that the wifi is slow", "make a note that it rained",
    "remind me about the dentist on Friday", "add the fence needs painting to my garden note", "add a journal entry: a good day",
    "don't forget to post the letter", "please remind me tomorrow to ring the bank",
])
def test_ask_knows_something_to_add(client, garden, said):  # noqa: F811
    assert voice.asks_to_add(said) and not voice.is_question(said)


@pytest.mark.parametrize("said", [
    "when does my car insurance renew", "What did the boiler engineer say?", "remind me what Sam said", "Do I have a spare key?",
    "remind me about the trip to Rome", "is the car taxed", "how much did I spend on food", "Which notes mention the garden?",
    "Can you tell me when the bins go out",
])
def test_ask_answers_a_question(client, garden, said):  # noqa: F811
    assert not voice.asks_to_add(said)


@pytest.mark.parametrize("said", [
    "Summarise my notes on the house move", "write a note to the school", "make a note summarising the trip", "the boiler",
    "I need to find the boiler manual",
])
def test_ask_leaves_anything_unsure_to_the_ai(client, garden, said):  # noqa: F811
    assert not voice.asks_to_add(said)


@pytest.mark.parametrize("said, question", [
    ("When does my car insurance renew", True), ("Do I have a spare key?", True), ("Is the car taxed", True),
    ("can you remind me what Sam said", True), ("When I get home, call mum", False), ("Do the washing", False),
    ("Have the soup for dinner on Friday", False), ("What a lovely day", False), ("Can you remind me to call Sam?", False),
    ("Call Sam. When does the car insurance renew?", False), ("When is the MOT? And remind me to book it", False),
])
def test_a_question_spoken_to_speak_is_for_ask(client, said, question):  # noqa: F811
    assert client.post("/api/voice/plan", json={"text": said}).json()["question"] is question


def test_ask_offers_what_was_asked_for_without_an_answer(client, monkeypatch):  # noqa: F811
    from app import ask
    from test_ask_local import events

    monkeypatch.setattr(ask, "mode", lambda: "claude")
    monkeypatch.setattr(ask, "answer_stream", lambda q, h: iter([ask._event("text", "An answer")]))
    got = dict(events(client, "remind me to call the vet"))
    assert got["actions"]["actions"][0]["text"] == "Call the vet" and "text" not in got
    assert {"kinds", "notes"} <= got["actions"].keys()
    assert tasks.list_tasks() == []
    assert dict(events(client, "when is the vet open?")) == {"text": "An answer"}
    asked = client.post("/api/ask", json={"question": "remind me to call the vet", "answer_only": True}).text
    assert "An answer" in asked and "actions" not in asked
