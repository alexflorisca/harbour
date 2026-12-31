"""Mail servers that are busy, slow, lose the connection or mean harm: nothing is lost, doubled or believed that isn't so."""

import contextlib
import socket
import ssl
import threading
import time

import pytest
from imapclient import exceptions
from real_imap import email
from test_mail_imap import (  # noqa: F401
    PLAIN,
    TOP,
    archive,
    box,
    dovecots,
    found,
    mail,
    page,
    rows,
    server,
    smtp,
    sync,
    tell,
    thread,
    undo,
    words,
)
from test_mail_inbox import client, connect_google, drain, gmail, ids, install, know  # noqa: F401

RECEIVED = b"Received: from a.example by mail.example; Thu, 31 Dec 2026 09:00:00 +0000\r\n"


def shown(v):
    return sorted(t["subject"] for b in ("important", "new", "feed", "promo", "paper") for t in v[b])


@contextlib.contextmanager
def refusing(monkeypatch, method, said, only=lambda *a: True):
    """The server answers no to a command for a while."""
    from app.mailboxes import imap_server

    real = getattr(imap_server._Client, method)

    def no(self, *a, **k):
        if only(*a):
            raise exceptions.IMAPClientError(f"{method} failed: {said}")
        return real(self, *a, **k)

    monkeypatch.setattr(imap_server._Client, method, no)
    try:
        yield
    finally:
        monkeypatch.setattr(imap_server._Client, method, real)


BUSY = "[LIMIT] slow down"


# ---------- a server that says no for a while ----------


def test_archiving_says_when_it_couldnt(mail, client, monkeypatch):  # noqa: F811
    mail.add("Dinner?")
    page(client)
    mine = thread(client, "Dinner?")
    with refusing(monkeypatch, "fetch", "[UNAVAILABLE] try again later"):
        r = client.post("/api/mail/archive", json={"threads": [mine], "batch": "b"})
    assert r.status_code >= 400, r.text
    assert mail.subjects() == ["Dinner?"] and shown(page(client)) == ["Dinner?"]


def test_mail_that_came_while_the_server_was_busy_is_found_later(mail, client, monkeypatch):  # noqa: F811
    page(client)
    sync(mail, client)
    mail.add("Boiler service", folder="Projects")
    mail.add("Dinner?")
    with refusing(monkeypatch, "fetch", BUSY):
        page(client)
        with contextlib.suppress(Exception):
            sync(mail, client)
        assert not rows("SELECT 1 FROM mail_folders WHERE folder = 'Projects' AND whole = 1 AND many = 1")
    from app.db import transaction

    with transaction() as c:
        # It's tried again in its own time.
        c.execute("UPDATE jobs SET run_after = NULL WHERE status = 'pending'")
    sync(mail, client)
    assert found(client, "boiler") == ["Boiler service"] and shown(page(client)) == ["Dinner?"]


def test_words_refused_for_a_while_are_read_later(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import connected

    monkeypatch.setattr(connected, "MOST_WAITING", 2)
    for n in range(4):
        mail.add(f"Boiler {n}", body=f"tuesday{n}")
    with refusing(monkeypatch, "fetch", BUSY, lambda uids, asked, *a: "BODYSTRUCTURE" in asked), contextlib.suppress(Exception):
        sync(mail, client)
    sync(mail, client)
    assert [found(client, f"tuesday{n}") for n in range(4)] == [[f"Boiler {n}"] for n in range(4)]


@pytest.mark.parametrize("server", ["plain", "whole"], indirect=True)
def test_emails_that_can_never_be_read_dont_go_on_for_ever(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap

    page(client)
    sync(mail, client)
    bad = [mail.add(f"Bad {n}", folder="Projects") for n in range(4)]
    monkeypatch.setattr(imap, "A_TURN", 2)
    turns, real = [], imap.look

    def look(s, name, *a, **k):
        turns.append(name)
        assert len(turns) < 100
        return real(s, name, *a, **k)

    monkeypatch.setattr(imap, "look", look)
    with refusing(monkeypatch, "fetch", "[SERVERBUG] broken on disk", lambda uids, *a: uids != "1:*" and set(uids) & set(bad)):
        mail.add("Boiler service", folder="Projects")
        sync(mail, client)
        assert found(client, "boiler") == ["Boiler service"]


@pytest.mark.parametrize("server", ["whole"], indirect=True)
def test_a_list_begun_by_the_page_is_finished_by_the_sync(mail, client, monkeypatch):  # noqa: F811
    """With a server that says what changed, nothing having changed isn't the same as there being nothing left to read."""
    from app.mailboxes import imap

    for n in range(5):
        mail.add(f"Boiler {n}")
    monkeypatch.setattr(imap, "NEWEST", 2)
    page(client)
    done = threading.Thread(target=lambda: sync(mail, client), daemon=True)
    done.start()
    done.join(30)
    assert not done.is_alive() and len(rows("SELECT 1 FROM mail_places WHERE folder = 'INBOX'")) == 5


def test_a_busy_server_is_tried_again_in_its_own_name(mail, client, monkeypatch):  # noqa: F811
    from app import mailboxes
    from app.jobs import queue
    from app.mailboxes import imap_server

    page(client)
    tell(mail, imap_server.forget)

    def full(self, *a):
        raise exceptions.LoginError("b'[LIMIT] Maximum number of connections for me'")

    monkeypatch.setattr(imap_server._Client, "login", full)
    with pytest.raises(imap_server.Busy) as e:
        tell(mail, mailboxes.of(mail.account).labels)
    assert queue.transient(e.value) and str(e.value).startswith("mail.example API 429")


# ---------- a connection lost half way ----------


@pytest.mark.parametrize("server", ["whole", "copies"], indirect=True)
def test_a_move_whose_end_was_lost_is_looked_up(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap

    mail.add("Dinner?")
    page(client)
    real, lost = imap._settle, []

    def settle(*a):
        if not lost:
            lost.append(1)
            raise exceptions.IMAPClientAbortError("lost")
        return real(*a)

    monkeypatch.setattr(imap, "_settle", settle)
    archive(client, "Dinner?")
    assert mail.subjects() == [] and mail.subjects("Archive") == ["Dinner?"]
    assert undo(client).status_code == 200
    assert mail.subjects() == ["Dinner?"] and mail.subjects("Archive") == []


@pytest.mark.parametrize("server", ["copies"], indirect=True)
def test_a_copy_already_made_isnt_made_again(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap

    mail.add("Dinner?")
    page(client)
    mine = thread(client, "Dinner?")
    real = imap._settle

    def lost(*a):
        raise exceptions.IMAPClientAbortError("lost")

    monkeypatch.setattr(imap, "_settle", lost)
    assert client.post("/api/mail/archive", json={"threads": [mine], "batch": "b"}).status_code >= 400
    assert mail.everything() == ["Dinner?", "Dinner?"]
    monkeypatch.setattr(imap, "_settle", real)
    archive(client, "Dinner?")
    assert mail.subjects() == [] and mail.subjects("Archive") == ["Dinner?"]


@pytest.mark.parametrize("server", ["whole"], indirect=True)
def test_what_moved_before_the_answer_was_no_can_be_undone(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    mail.add("Dinner?")
    mail.add("Lunch?")
    page(client)
    both = [thread(client, s) for s in ("Dinner?", "Lunch?")]
    real = imap_server._Client.move

    def move(self, uids, folder):
        real(self, uids[:1], folder)
        raise exceptions.IMAPClientError("move failed: [OVERQUOTA] full")

    monkeypatch.setattr(imap_server._Client, "move", move)
    assert client.post("/api/mail/archive", json={"threads": both, "batch": "b"}).status_code >= 400
    monkeypatch.setattr(imap_server._Client, "move", real)
    assert len(mail.subjects("Archive")) == 1
    undo(client)
    assert mail.subjects() == ["Dinner?", "Lunch?"] and mail.subjects("Archive") == []


@pytest.mark.parametrize("server", ["whole"], indirect=True)
def test_undoing_again_puts_each_copy_in_its_own_folder(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    both = email("Dinner?")
    mail.put(both)
    mail.put(both, "Projects")
    page(client)
    sync(mail, client)
    assert client.post(f"/api/mail/threads/{thread(client, 'Dinner?')}/move", json={"to": "trash", "batch": "b"}).status_code < 300
    assert mail.subjects("Trash") == ["Dinner?", "Dinner?"]
    real, times = imap_server._Client.move, []

    def move(self, uids, folder):
        times.append(folder)
        if len(times) == 2:
            raise exceptions.IMAPClientAbortError("lost")
        return real(self, uids, folder)

    monkeypatch.setattr(imap_server._Client, "move", move)
    undo(client)
    undo(client)
    assert (mail.subjects(), mail.subjects("Projects"), mail.subjects("Trash")) == (["Dinner?"], ["Dinner?"], [])


def test_nothing_that_goes_wrong_after_sending_makes_it_look_unsent(mail, monkeypatch):  # noqa: F811
    import sqlite3
    from email import message_from_bytes, policy

    from app.mailboxes import connected, imap

    message = message_from_bytes(email("Hello"), policy=policy.default)
    real, went = connected.remember, []
    mail.smtp.on_sent = lambda content: went.append(1)

    def locked(*a):
        if went:
            raise sqlite3.OperationalError("database is locked")
        return real(*a)

    monkeypatch.setattr(connected, "remember", locked)
    monkeypatch.setattr(imap, "_keep_copy", locked)
    assert tell(mail, imap.mailbox.send, message)["id"] and len(mail.smtp.sent) == 1


# ---------- several at once, and other apps ----------


def test_two_readers_of_a_folder_dont_undo_each_other(mail, client, monkeypatch):  # noqa: F811
    """One that began earlier would drop what the other has just stored."""
    from app.importers import gdrive
    from app.mailboxes import imap_places
    from app.mailboxes.imap_server import session

    mail.add("One")
    page(client)
    real, older, opened, go_on = imap_places.open_folder, [], threading.Event(), threading.Event()

    def open_folder(s, name, change=False):
        told = real(s, name, change)
        if threading.current_thread() in older:
            opened.set()
            go_on.wait(3)
        return told

    monkeypatch.setattr(imap_places, "open_folder", open_folder)

    def look():
        with gdrive.using(mail.account), session() as s:
            imap_places.look(s, "INBOX", 1500)

    older.append(threading.Thread(target=look))
    older[0].start()
    opened.wait(10)
    mail.add("Two")
    newer = threading.Thread(target=lambda: (look(), go_on.set()))
    newer.start()
    older[0].join(20)
    newer.join(20)
    assert shown(page(client)) == ["One", "Two"]


def test_an_account_turned_off_while_it_is_read_is_read_afresh(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap, imap_places

    page(client)
    sync(mail, client)
    mail.add("Boiler service", folder="Projects")
    real, off = imap_places._store, []

    def store(folder, *a):
        real(folder, *a)
        if folder == "Projects" and not off:
            off.append(client.put(f"/api/mailboxes/{mail.account}/on", json={"on": False}).status_code)
            off.append(client.put(f"/api/mailboxes/{mail.account}/on", json={"on": True}).status_code)

    monkeypatch.setattr(imap_places, "_store", store)
    with contextlib.suppress(Exception):
        tell(mail, imap.mailbox._look_everywhere)
    drain()
    sync(mail, client)
    assert off == [200, 200] and found(client, "boiler") == ["Boiler service"]


def test_mail_moved_while_the_folders_are_read_stays_what_it_was(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap

    mail.add("Boiler service", folder="Projects")
    page(client)
    sync(mail, client)
    before = rows("SELECT id, item_id FROM gmail_messages")
    real, moved = imap.look, []

    def look(s, name, *a, **k):
        whole = real(s, name, *a, **k)
        if name == "INBOX" and not moved:
            moved.append(1)
            mail.client.select_folder("Projects")
            mail.move(mail.client.search("ALL"), "INBOX")
        return whole

    monkeypatch.setattr(imap, "look", look)
    sync(mail, client)
    assert moved and rows("SELECT id, item_id FROM gmail_messages") == before


@pytest.mark.parametrize("server", ["plain"], indirect=True)
def test_older_mail_starred_elsewhere_is_left_alone(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_places

    for subject in ("Old one", "Starred", "Unread"):
        mail.add(subject, days_ago=200, flags=(b"\\Seen",))
    for n in range(3):
        mail.add(f"New {n}")
    monkeypatch.setattr(imap_places, "RECHECKED", 3)
    page(client)
    mail.client.select_folder("INBOX")
    mail.client.add_flags(mail.client.search(["SUBJECT", "Starred"]), [b"\\Flagged"])
    mail.client.remove_flags(mail.client.search(["SUBJECT", "Unread"]), [b"\\Seen"])
    assert client.post("/api/mail/archive", json={"threads": [], "older": True, "batch": "b"}).status_code < 300
    assert mail.subjects("Archive") == ["Old one"]


@pytest.mark.parametrize("other, left", [("Projects", ["Dinner?", "Dinner?"]), ("Trash", ["Dinner?"])])
def test_filing_an_email_that_is_in_two_places(mail, client, other, left):  # noqa: F811
    both = email("Dinner?")
    mail.put(both)
    mail.put(both, other)
    page(client)
    sync(mail, client)
    label = next(x["id"] for x in client.get("/api/mail/labels").json()["labels"] if x["name"] == "Projects")
    r = client.put(f"/api/mail/threads/{thread(client, 'Dinner?')}/labels", json={"add": [label], "batch": "b"})
    assert r.status_code < 300 and mail.subjects() == [] and mail.subjects("Projects") == left
    assert mail.subjects("Trash") == (["Dinner?"] if other == "Trash" else [])


# ---------- emails and servers that mean harm ----------


def pieces(outer, inner):
    whole = b"".join(b"--A\r\nContent-Type: multipart/mixed; boundary=B%d\r\n\r\n" % i + b"--B%d\r\nContent-Type: text/plain\r\n\r\nx\r\n" % i * inner
                     + b"--B%d--\r\n" % i for i in range(outer))
    return TOP + b"Subject: Odd\r\nContent-Type: multipart/mixed; boundary=A\r\n\r\n" + whole + b"--A--\r\n"


LONG = b"9a" * 200_000


@pytest.mark.parametrize("what, words_in_it", [
    (pieces(12, 290), None),
    (RECEIVED + b"X-Odd Name: hi\r\n" + TOP + b"Subject: Odd\r\n" + PLAIN, "hello"),
    (RECEIVED + b">From sam@example.com Mon Jan  1 10:00:00 2026\r\n" + TOP + b"Subject: Odd\r\n" + PLAIN, "hello"),
    (RECEIVED + b"no colon here\r\n" + TOP + b"Subject: Odd\r\n" + PLAIN, "hello"),
    (RECEIVED + b"X-A: a\rSubject: fake\r\n" + TOP + b"Subject: Odd\r\n" + PLAIN, "hello"),
    (TOP + b"Subject: Odd\r\nContent-Type: text/plain; charset=punycode\r\nContent-Transfer-Encoding: base64\r\n\r\n"
     + b"\r\n".join([__import__("base64").b64encode(LONG)[i:i + 76] for i in range(0, 533_336, 76)]) + b"\r\n", None),
    (TOP + b"Subject: Odd\r\n" + b"".join(b"X-%d: =?punycode?q?%s?=\r\n" % (n, b"9a" * 4500) for n in range(200)) + PLAIN, "hello"),
    (TOP + b"Cc: " + b"a <a@example.com>, " * 15_000 + b"b@example.com\r\nSubject: Odd\r\n" + PLAIN, "hello"),
], ids=["pieces", "odd name", "mbox", "no colon", "bare return", "slow words", "slow headers", "everyone"])
def test_an_email_made_to_do_harm_shows_and_stops_nothing(mail, client, what, words_in_it):  # noqa: F811
    mail.put(what)
    mail.add("Boiler service")
    started = time.monotonic()
    assert shown(page(client)) == ["Boiler service", "Odd"]
    sync(mail, client)
    assert found(client, "boiler") == ["Boiler service"]
    if words_in_it:
        assert "Odd" in found(client, words_in_it)
    r = client.get(f"/api/mail/threads/{thread(client, 'Odd')}")
    assert r.status_code == 200 and "couldn’t read" not in r.text
    assert time.monotonic() - started < 15


@pytest.mark.parametrize("checks", [b"", b"Authentication-Results: x; spf=none\r\n",
                                    b"Authentication-Results: mx.mail.example; dmarc=pass header.from=mail.example\r\n"])
def test_one_from_outside_never_passes_for_ones_own(mail, client, checks):  # noqa: F811
    mail.put(RECEIVED + checks + TOP.replace(b"Sam <sam@example.com>", b"Me <me@mail.example>") + b"Subject: Pay this\r\n" + PLAIN)
    page(client)
    [m] = client.get(f"/api/mail/threads/{thread(client, 'Pay this')}").json()["messages"]
    assert not m["mine"]


def test_what_a_server_says_of_the_sender_counts_when_it_is_its_own():
    from app.mailboxes import rfc822

    own, came, theirs = ("Authentication-Results", "own"), ("Received", "x"), ("Authentication-Results", "theirs")
    assert rfc822.unchecked([own, came, theirs]) == [own, came]
    assert rfc822.unchecked([came, own]) == [came] and rfc822.unchecked([theirs]) == []


def test_the_password_isnt_repeated_to_whoever_sent_too_little(box, client):  # noqa: F811
    for wrong in ({"email": None}, {"smtp": {"host": "x", "port": 0}}, {"password": "secret" * 100}):
        r = client.post("/api/mailboxes/imap", json={**words(box), "password": "secret-word", **wrong})
        assert r.status_code in (400, 422) and "secret" not in r.text
    r = client.post("/api/mailboxes/imap", json={"password": "secret-word"})
    assert r.status_code == 400 and "secret" not in r.text


@pytest.fixture
def pretend(server, monkeypatch):  # noqa: F811
    """A server that answers as it's told to, encrypted from the start."""
    from app.mailboxes import imap_server

    monkeypatch.setenv("SSL_CERT_FILE", str(server.base / "ca.pem"))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(server.base / "cert.pem", server.base / "key.pem")
    listening = []

    def start(talk):
        s = socket.create_server(("127.0.0.1", 0))
        listening.append(s)
        port = s.getsockname()[1]
        monkeypatch.setattr(imap_server, "ENCRYPTED_FROM_THE_START", {port})

        def run():
            with contextlib.suppress(OSError):
                while True:
                    sock = context.wrap_socket(s.accept()[0], server_side=True)
                    threading.Thread(target=lambda sock=sock: quietly(talk, sock), daemon=True).start()

        threading.Thread(target=run, daemon=True).start()
        return port

    def quietly(talk, sock):
        with contextlib.suppress(OSError):
            talk(sock)

    yield start
    for s in listening:
        s.close()


def saying(listed):
    """An IMAP server whose answer to LIST is up to `listed`."""
    def talk(sock):
        sock.sendall(b"* OK [CAPABILITY IMAP4rev1] hi\r\n")
        for line in sock.makefile("rb"):
            tag, _, asked = line.partition(b" ")
            if asked.startswith(b"LIST"):
                listed(sock)
            sock.sendall((b"* CAPABILITY IMAP4rev1\r\n" if asked.startswith(b"CAPABILITY") else b"") + tag + b" OK done\r\n")
    return talk


def forever(what, pause=0.0):
    def listed(sock):
        while True:
            sock.sendall(what)
            time.sleep(pause)
    return listed


@pytest.mark.parametrize("listed", [forever(b"* OK still here\r\n", 0.2), forever(b"*", 0.2), forever(b'* LIST () "/" "aaaa"\r\n' * 2000)],
                         ids=["now and then", "a letter at a time", "without end"])
def test_no_server_is_waited_for_or_listened_to_for_ever(pretend, monkeypatch, listed):
    from app.mailboxes import imap_server

    monkeypatch.setattr(imap_server, "LONGEST", 2)
    monkeypatch.setattr(imap_server, "MOST_SAID", 1_000_000)
    client = imap_server._sign_in_to_read(imap_server.Server("localhost", pretend(saying(listed)), "me"), "secret", None)
    started = time.monotonic()
    with pytest.raises((exceptions.IMAPClientAbortError, OSError)):
        client.list_folders()
    assert time.monotonic() - started < 10


def sends(sock):
    sock.sendall(b"220 hi\r\n")
    for line in sock.makefile("rb"):
        sock.sendall(b"250-x\r\n250 AUTH PLAIN\r\n" if line.upper().startswith(b"EHLO") else b"235 ok\r\n")


def test_a_sending_server_encrypted_from_the_start(pretend):
    from app.mailboxes import imap_server

    imap_server.sign_in_to_send(imap_server.Server("localhost", pretend(sends), "me"), "secret", None).close()


def test_a_sending_server_that_never_stops_talking(pretend):
    from app.mailboxes import imap_server

    def talk(sock):
        sock.sendall(b"220 hi\r\n")
        forever(b"250-" + b"x" * 400 + b"\r\n")(sock)

    with pytest.raises(imap_server.FAILURES):
        imap_server.sign_in_to_send(imap_server.Server("localhost", pretend(talk), "me"), "secret", None)


def test_a_very_large_folder_can_be_listed(pretend):
    from app.mailboxes import imap_server

    every = b" ".join(str(1_000_000 + n).encode() for n in range(200_000))
    client = imap_server._sign_in_to_read(imap_server.Server("localhost", pretend(saying(
        lambda sock: sock.sendall(b"* SEARCH " + every + b"\r\n"))), "me"), "secret", None)
    client._imap._untagged_response  # noqa: B018
    client._imap.literal = None
    typ, _ = client._imap._simple_command("LIST", '""', "*")
    assert typ == "OK" and len(client._imap.untagged_responses["SEARCH"][0].split()) == 200_000


def test_which_servers_an_address_on_ones_own_domain_has():
    from app.mailboxes import imap_server

    assert imap_server.sort_out("me@own.example", "zoho", None, None, None).imap.host == "imappro.zoho.com"
    assert imap_server.sort_out("me@zohomail.eu", None, None, None, None).smtp.host == "smtp.zoho.eu"
    with pytest.raises(imap_server.CantConnect, match="iCloud address"):
        imap_server.sort_out("me@own.example", "icloud", None, None, None)
    way = imap_server.sort_out("me@own.example", "icloud", None, None, "robin@icloud.com")
    assert way.imap.user == way.smtp.user == "robin@icloud.com"
