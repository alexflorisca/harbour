"""An older notebook of notes comes into the journal whole, and says so when something didn't."""

import io

import pytest
from test_journal import client  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n" + b"picture" * 10


def note(title, body, created="2014-10-10T09:00:00+00:00", files=(), notebook="Journal", auto=False):
    from app import items
    from app.db import transaction

    with transaction() as c:
        item = items.create_item(c, kind="note", title=title, body_html=body, notebook_id=items.ensure_notebook(c, notebook))
        c.execute("UPDATE items SET created_at = ?, title_is_auto = ? WHERE id = ?", (created, auto, item))
    for name, mime, data in files:
        stored = items.put_file(item, name, io.BytesIO(data), mime)
        with transaction() as c:
            items.record_file(c, stored)
    return item


def bring_in():
    from app.modules.journal.backend import from_notes

    return from_notes.bring_in("Journal")


def entries(client):  # noqa: F811
    return {e["id"]: e for e in client.get("/api/journal").json()["entries"]}


def test_notes_arrive_with_their_words_dates_and_files(client):  # noqa: F811
    walk = note("Long walk", "<div>Up the <b>ridge</b>.</div><ul><li><p>cold</p></li><li>still</li></ul>"
                             '<p>See <a href="https://example.com/a">the map</a></p>')
    picture = note("Untitled", "", "2016-01-02T10:00:00+00:00", [("ridge.png", "image/png", PNG)])
    note("Shopping", "<p>milk</p>", notebook="Lists")
    assert bring_in() == {"notes": 2, "arrived": 2, "problems": {}}

    got = entries(client)
    assert got.keys() == {walk, picture}
    assert got[walk]["day"] == "2014-10-10"
    assert got[walk]["text"] == "Long walk\n\nUp the ridge.\n• cold\n• still\nSee the map (https://example.com/a)"
    [f] = got[picture]["files"]
    served = client.get(f"/api/journal/files/{f['id']}")
    assert served.content == PNG and served.headers["content-type"] == "image/png" and served.headers["cache-control"] == "no-store"

    # Its files are its own: emptying the notebook out for good leaves them, and deleting the entry takes them.
    client.delete(f"/api/items/{picture}")
    client.delete(f"/api/items/{picture}?permanent=true")
    assert client.get(f"/api/journal/files/{f['id']}").content == PNG
    assert client.patch(f"/api/journal/{picture}", json={"day": "2016-01-03", "text": ""}).status_code == 204
    client.delete(f"/api/journal/{picture}")
    assert client.get(f"/api/journal/files/{f['id']}").status_code == 404


def test_lists_within_lists_and_numbers_arrive_whole(client):  # noqa: F811
    nested = note("", "<ul><li>Garden<ul><li>beans</li><li>shed<ol><li>door</li><li>roof</li></ol></li></ul></li><li>Work</li></ul>")
    assert bring_in()["problems"] == {}
    assert entries(client)[nested]["text"] == "• Garden\n• beans\n• shed\n1. door\n2. roof\n• Work"


def test_a_title_is_kept_unless_it_says_nothing_new(client):  # noqa: F811
    kept = note("Lisbon", "<p>Hot.</p>")
    repeated = note("Slept badly", "<p>Slept badly again.</p>")
    made_up = note("Thoughts on work", "<p>Busy.</p>", auto=True)
    only = note("Call Mum", "")
    bring_in()
    got = entries(client)
    assert [got[i]["text"] for i in (kept, repeated, made_up, only)] == ["Lisbon\n\nHot.", "Slept badly again.", "Busy.", "Call Mum"]


def test_running_it_again_leaves_entries_alone(client):  # noqa: F811
    first = note("", "<p>One</p>")
    bring_in()
    client.patch(f"/api/journal/{first}", json={"text": "One, and more"})
    assert bring_in()["problems"] == {}
    assert entries(client)[first]["text"] == "One, and more"


@pytest.mark.parametrize("harm, says", [
    ("UPDATE journal_entries SET text = 'Up'", "some of its text is missing"),
    ("UPDATE journal_entries SET day = '2014-10-11'", "its date is different"),
    ("UPDATE journal_files SET data = x'00'", "a file is missing or different"),
    ("DELETE FROM journal_files", "a file is missing or different"),
])
def test_a_note_that_did_not_arrive_whole_is_reported(client, harm, says):  # noqa: F811
    from app.db import transaction

    hurt = note("", "<p>Up the ridge</p>", files=[("ridge.png", "image/png", PNG)])
    bring_in()
    with transaction() as c:
        c.execute(harm)
    assert bring_in()["problems"] == {hurt: says}


def test_a_file_missing_from_storage_is_reported(client):  # noqa: F811
    from app.db import connect
    from app.storage import get_storage

    lost = note("", "<p>x</p>", files=[("ridge.png", "image/png", PNG)])
    with connect() as c:
        get_storage().delete(c.execute("SELECT storage_key FROM files").fetchone()[0])
    assert bring_in()["problems"] == {lost: "a file is missing or different"}
