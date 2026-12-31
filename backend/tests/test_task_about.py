"""What a task is about: who and what its words name, and the emails that go with it."""

import pytest
from test_contacts import client, note, set_header, setup  # noqa: F401
from test_drive_and_trash import install  # noqa: F401

NORTHWIND = "Northwind Insurance <no-reply@mail.northwind.co.uk>"


@pytest.fixture
def inbox(setup, client):  # noqa: F811
    from app import gmail_index

    days = iter(range(1, 28))

    def add(mid, subject, body, sender=NORTHWIND, to=None, thread=None):
        setup.add(mid, subject, body, sender=sender, thread=thread)
        setup.messages[mid]["internalDate"] = str(1764000000000 + next(days) * 86_400_000)
        if to:
            set_header(setup, mid, "To", to)

    add("n1", "Your policy renews soon", "Your car insurance renews on 3 May.")
    add("n2", "Adding a driver", "To add Priya Shah we need a licence number.")
    add("n3", "How did we do?", "Tell us what you think.")
    add("x1", "Next steps for your order", "Next week we will send it.", sender="Next <orders@next.example>")
    for n in range(4):
        add(f"w{n}", f"Plan {n}", "See you next week, and the next.", sender="Kim Roe <kim@gmail.com>")
    gmail_index.sync()
    return add


def about(text, **more):
    from app import task_about, tasks

    return task_about.of(tasks.add(text, **more))


def found(text, **more):
    from app import task_about

    return {e.subject: e.why for e in task_about.mail(about(text, **more))}


def test_a_task_names_people_organisations_and_what_it_does(inbox):
    a = about("Add Priya to Northwind car insurance")
    assert [p["name"] for p in a.people] == ["Priya Shah"]
    assert [(s.name, s.addresses, s.own) for s in a.senders] == [
        ("Northwind", ["no-reply@mail.northwind.co.uk"], ["no-reply@mail.northwind.co.uk"])]
    assert a.words == ["car", "insurance"]


@pytest.mark.parametrize("text", ["ring northwind", "Northwind renewal", "Sort Northwind’s bill", "Chase Northwind Insurance"])
def test_an_organisation_is_known_however_it_is_written(inbox, text):
    assert len(about(text).senders) == 1


@pytest.mark.parametrize("text", ["Plan next holiday", "Next: paint the shed", "NEXT WEEK PAINT", "Shop for shoes", "Paint the shed"])
def test_an_everyday_word_is_not_an_organisation(inbox, text):
    assert about(text).senders == []


def test_a_capital_in_the_middle_makes_it_the_shop(inbox):
    assert [s.addresses for s in about("Return the coat to Next").senders] == [["orders@next.example"]]


def test_two_words_that_are_one_in_the_address(inbox):
    # dave.smith@britishgas.co.uk
    assert [s.name for s in about("Pay british gas").senders] == ["british gas"]


def test_emails_say_why_they_match(inbox):
    assert found("Add Priya to Northwind") == {
        "How did we do?": "sender", "Adding a driver": "words", "Your policy renews soon": "sender"}
    # Whichever of her names each of them uses.
    inbox("n4", "Her licence", "Pri is on the policy.")
    from app import gmail_index

    gmail_index.sync()
    assert found("Add Priya to Northwind")["Her licence"] == "words"
    assert found("Paint the shed") == {}


def test_an_email_with_someone_matches_only_when_it_says_what_the_task_does(inbox):
    assert found("Get a present for Dave Smith") == {"Boiler service": "person", "Re: Boiler service": "person"}
    assert found("Get a new boiler with Dave Smith") == {"Boiler service": "words", "Re: Boiler service": "words"}


def test_part_of_a_word_is_not_the_word(inbox):
    inbox("n4", "Your card", "A new card is on its way.")
    from app import gmail_index

    gmail_index.sync()
    assert found("Northwind car")["Your card"] == "sender"


def test_the_conversation_it_was_made_from(inbox):
    from app import gmail_index

    assert found("Paint the shed", link=gmail_index.web_link("t-n1")) == {"Your policy renews soon": "thread"}
    assert about("Read", link="https://example.com/t-n1").threads == []


def test_only_since_a_time(inbox):
    from app import task_about

    what = about("Ring Northwind")
    all_ = task_about.mail(what)
    assert [e.id for e in task_about.mail(what, since=all_[1].sent_at)] == ["n3", "n2"]
    assert [e.id for e in task_about.mail(what, limit=1)] == ["n3"]
    assert not all_[0].mine


def test_a_task_someone_else_wrote_has_none_of_the_readers_links(inbox, client):  # noqa: F811
    from app import gmail_index, task_about, tasks

    t = tasks.add("Northwind", link=gmail_index.web_link("t-n1"), item_id=note(client, "Paint is in the shed today."))
    a = task_about.of({**t, "shared_by": "Kim"})
    assert (a.threads, a.items) == ([], []) and a.senders


def test_made_from_an_email_kept_as_an_item(inbox):
    from app.db import connect

    with connect() as c:
        item = c.execute("SELECT item_id FROM gmail_messages WHERE id = 'n1'").fetchone()[0]
    assert found("Paint the shed", item_id=item) == {"Your policy renews soon": "thread"}
