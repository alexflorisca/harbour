"""What the Email page does with a mailbox that isn't Gmail: one with folders, where undoing a move needs to know where
each message was, and where a move can stop part way."""

import re
from pathlib import Path

import pytest
from test_mail_inbox import client, connect_google, gmail, ids, install, know, page  # noqa: F401

from app import mailboxes
from app.importers import gdrive
from app.mailboxes import gmail as gmailbox


@pytest.fixture
def folders(gmail, monkeypatch):  # noqa: F811
    """The pretend Gmail, made to tell where its messages were and to remember what it was told."""
    said = {"moves": [], "back": [], "fail_after": None}
    box = gmailbox.mailbox
    move, put_back = box.move, box.put_back

    def moved(wanted, to):
        done = wanted if said["fail_after"] is None else wanted[:said["fail_after"]]
        move(done, to)
        was = {i: f"folder-of-{i}" for i in done}
        said["moves"].append((sorted(done), to))
        if len(done) < len(wanted):
            raise mailboxes.PartlyMoved(was, gdrive.DriveError("Mail API 503: gone away"))
        return was

    def back(*args):
        said["back"].append(args)
        put_back(*args)

    monkeypatch.setattr(box, "move", moved)
    monkeypatch.setattr(box, "put_back", back)
    return said


def test_undo_says_where_each_message_was(gmail, client, folders):  # noqa: F811
    know("sam@example.com")
    gmail.add("u1", "Dinner?")
    gmail.add("u2", "Lunch?")
    page(client)
    for thread in ("au1", "au2"):
        assert client.post("/api/mail/archive", json={"threads": [thread], "batch": "b"}).status_code == 200
    assert client.post("/api/mail/undo", json={"batch": "b"}).json() == {"restored": 2}
    moved, away, inbox, was = folders["back"][0]
    assert (moved, away, sorted(inbox)) == ([], None, ["u1", "u2"])
    assert was == {"u1": "folder-of-u1", "u2": "folder-of-u2"}


def test_a_message_moved_twice_goes_back_to_where_it_began(gmail, client, folders):  # noqa: F811
    know("sam@example.com")
    gmail.add("u1", "Dinner?")
    page(client)
    from app.modules.mail.backend import inbox

    rows = {"inbox": [], "older": [], "attached": [], "later": []}
    inbox._remember_undo({"": ["u1"]}, rows, "b", {}, None, {"": {"u1": "began here"}})
    inbox._remember_undo({"": ["u1"]}, rows, "b", {"": ["u1"]}, "TRASH", {"": {"u1": "archive"}})
    inbox.undo("b")
    assert folders["back"] == [(["u1"], "trash", ["u1"], {"u1": "began here"})]


def test_a_move_that_stops_part_way_can_be_undone_and_finished(gmail, client, folders):  # noqa: F811
    know("sam@example.com")
    for i in range(3):
        gmail.add(f"p{i}", f"Letter {i}", thread="t")
    page(client)
    folders["fail_after"] = 1
    assert client.post("/api/mail/archive", json={"threads": ["t"], "batch": "b"}).status_code == 502
    first = folders["moves"][0][0]
    shown = client.get("/api/mail").json()["important"]
    # What didn't go is still on the page.
    assert ids(shown) == ["t"]
    folders["fail_after"] = None
    assert client.post("/api/mail/archive", json={"threads": ["t"], "batch": "b"}).json() == {"archived": 2}
    assert not client.get("/api/mail").json()["important"]
    # Undo brings back all three, though they went in two goes.
    assert client.post("/api/mail/undo", json={"batch": "b"}).json() == {"restored": 3}
    assert set(folders["back"][0][3]) == {"p0", "p1", "p2"} and first[0] in folders["back"][0][3]
    assert all("INBOX" in m["labelIds"] for m in gmail.messages.values())


def test_an_undo_kept_by_an_older_version_still_works(gmail, client):  # noqa: F811
    import json

    from app.db import kv_get, kv_set
    from app.modules.mail.backend import inbox

    know("sam@example.com")
    gmail.add("u1", "Dinner?")
    page(client)
    client.post("/api/mail/archive", json={"threads": ["au1"], "batch": "b"})
    kept = json.loads(kv_get(inbox.UNDO_KEY))
    for b in kept:
        del b["was"]
    kv_set(inbox.UNDO_KEY, json.dumps(kept))
    assert client.post("/api/mail/undo", json={"batch": "b"}).json() == {"restored": 1}
    assert "INBOX" in gmail.messages["u1"]["labelIds"]


def test_an_email_that_may_have_gone_says_so(gmail, client, monkeypatch):  # noqa: F811
    know("sam@example.com")
    gmail.add("u1", "Dinner?")
    page(client)

    def lost(*a, **kw):
        raise mailboxes.MaybeSent

    monkeypatch.setattr(gmailbox.mailbox, "send", lost)
    r = client.post("/api/mail/threads/au1/reply", json={"text": "Yes"})
    assert r.status_code == 502 and "may have gone" in r.json()["detail"]


def test_only_the_gmail_mailbox_knows_gmails_addresses_and_searches():
    root = Path(__file__).resolve().parents[3]
    # Its search terms, its API and the calls under it. gdrive.py holds Google's sign-in, permissions included, and query.py
    # reads the search terms people type for the mailboxes that have no such language.
    particular = re.compile(r"gmail\.googleapis|mail\.google\.com|in:inbox|is:unread|newer_than:|older_than:|batchModify"
                            r"|historyId|gmailbox\._|gmail\._get")
    found = [f"{p.relative_to(root)}: {line.strip()}" for folder in ("backend/app", "modules")
             for p in (root / folder).rglob("*.py") if "tests" not in p.parts and p.name not in ("gmail.py", "query.py")
             for line in p.read_text().splitlines() if particular.search(line)]
    assert not found
