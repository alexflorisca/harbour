"""What a second review of the mail servers' side found: hiccups that hid mail, moves done twice, letters shown wrong."""

import base64
import contextlib
import json
import threading
import time

import pytest
from imapclient import exceptions
from test_mail_imap import (  # noqa: F401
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
)
from test_mail_imap_trouble import refusing, shown
from test_mail_inbox import client, connect_google, drain, gmail, ids, install, know  # noqa: F401

# ---------- hiccups ----------


@pytest.mark.parametrize("said", ["[SERVERBUG] internal error", "cannot do that", None])
def test_one_that_couldnt_be_read_is_asked_for_again_soon(mail, client, monkeypatch, said):  # noqa: F811
    from app import mailboxes
    from app.mailboxes import imap_places, imap_server

    page(client)
    monkeypatch.setattr(imap_places, "ODD_FOR", (0.5, 60, 300, 1800, 6 * 3600))

    def marker():
        return tell(mail, lambda: mailboxes.of(mail.account).state().marker)

    mail.add("Dinner?")
    if said:
        with refusing(monkeypatch, "fetch", said):
            assert shown(page(client)) == []
    else:
        real = imap_server._Client.fetch
        with monkeypatch.context() as m:
            # Yes, it says, and leaves it out.
            m.setattr(imap_server._Client, "fetch", lambda self, *a, **k: {} if real(self, *a, **k) else {})
            assert shown(page(client)) == []
    before = marker()
    time.sleep(0.6)
    # Which is what the page goes by to look again.
    assert marker() != before and shown(page(client)) == ["Dinner?"]


def test_a_folder_that_cant_be_read_doesnt_make_its_mail_gone(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_places

    [uid] = [mail.add("Boiler service")]
    sync(mail, client)
    before = rows("SELECT id, item_id FROM gmail_messages")
    mail.move([uid], "Projects")
    real = imap_places.open_folder

    def closed(s, name, *a, **k):
        if name == "Projects":
            raise exceptions.IMAPClientError("select failed: [LIMIT] slow down")
        return real(s, name, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(imap_places, "open_folder", closed)
        sync(mail, client)
        assert rows("SELECT id, item_id FROM gmail_messages") == before
    sync(mail, client)
    assert rows("SELECT id, item_id FROM gmail_messages") == before and found(client, "boiler") == ["Boiler service"]


def test_one_really_gone_leaves_the_search(mail, client):  # noqa: F811
    [uid] = [mail.add("Boiler service")]
    sync(mail, client)
    mail.client.select_folder("INBOX")
    mail.client.add_flags([uid], [b"\\Deleted"])
    mail.client.uid_expunge([uid])
    sync(mail, client)
    assert not rows("SELECT id FROM gmail_messages")


def turning_away(monkeypatch, said):
    from app.mailboxes import imap_server

    tries = []

    def no(self, *a):
        tries.append(1)
        raise exceptions.LoginError(said)

    monkeypatch.setattr(imap_server._Client, "login", no)
    return tries


@pytest.mark.parametrize("said", ["b'[LIMIT] too many logins'", "b'not now'"])
def test_a_server_that_turns_harbour_away_isnt_asked_over_and_over(mail, client, monkeypatch, said):  # noqa: F811
    from app import mailboxes
    from app.mailboxes import imap_server

    page(client)
    tell(mail, imap_server.forget)
    tries = turning_away(monkeypatch, said)
    for _ in range(10):
        with pytest.raises(imap_server.Busy):
            tell(mail, mailboxes.of(mail.account).state)
    assert len(tries) == 1


def test_a_second_connection_is_tried_again_later(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    lanes = imap_server._Lanes()
    lanes.alone_until = time.monotonic() + 5
    assert lanes.alone
    lanes.alone_until = time.monotonic() - 1
    assert not lanes.alone


# ---------- moving ----------


@pytest.mark.parametrize("server", ["whole", "copies"], indirect=True)
def test_two_moves_of_one_email_at_once_leave_one(mail, client):  # noqa: F811
    from app import mailboxes
    from app.importers import gdrive

    for n in range(6):
        mail.add(f"Dinner {n}")
    page(client)
    ours = [i for (i,) in rows("SELECT id FROM mail_places WHERE folder = 'INBOX'")]
    ready = threading.Barrier(4)

    def go(to):
        with gdrive.using(mail.account):
            ready.wait()
            for i in ours:
                mailboxes.current().move([i], to)

    busy = [threading.Thread(target=go, args=(to,)) for to in ("archive", "trash", "trash", "archive")]
    [t.start() for t in busy]
    [t.join(60) for t in busy]
    assert sorted(mail.everything()) == [f"Dinner {n}" for n in range(6)]


@pytest.mark.parametrize("server", ["copies"], indirect=True)
def test_one_that_wont_leave_isnt_copied_again_and_again(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    mail.add("Dinner?")
    page(client)
    mine = thread(client, "Dinner?")
    with monkeypatch.context() as m:
        m.setattr(imap_server._Client, "add_flags", lambda *a, **k: None)
        m.setattr(imap_server._Client, "uid_expunge", lambda *a, **k: None)
        for _ in range(3):
            assert client.post("/api/mail/archive", json={"threads": [mine], "batch": "b"}).status_code >= 400
    assert mail.subjects() == ["Dinner?"] == mail.subjects("Archive")
    archive(client, "Dinner?")
    assert mail.everything() == ["Dinner?"] == mail.subjects("Archive")


@pytest.mark.parametrize("server", ["copies"], indirect=True)
def test_a_connection_lost_between_marking_and_taking_out(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    mail.add("Dinner?")
    other = mail.add("Marked by another app")
    mail.client.select_folder("INBOX")
    mail.client.add_flags([other], [b"\\Deleted"])
    page(client)
    real, lost = imap_server._Client.uid_expunge, []

    def expunge(self, uids):
        if not lost:
            lost.append(1)
            raise exceptions.IMAPClientAbortError("lost")
        return real(self, uids)

    monkeypatch.setattr(imap_server._Client, "uid_expunge", expunge)
    archive(client, "Dinner?")
    # What another app marked is that app's business.
    assert mail.subjects() == ["Marked by another app"] and mail.subjects("Archive") == ["Dinner?"]
    assert undo(client).status_code == 200
    assert sorted(mail.subjects()) == ["Dinner?", "Marked by another app"]


def half_archived(client, monkeypatch, method="_settle"):  # noqa: F811
    """An archive cut short once its copy was made."""
    from app.mailboxes import imap

    def lost(*a):
        raise exceptions.IMAPClientAbortError("lost")

    with monkeypatch.context() as m:
        m.setattr(imap, method, lost)
        r = client.post("/api/mail/archive", json={"threads": [thread(client, "Dinner?")], "batch": "b"})
        assert r.status_code >= 400


def marked_elsewhere(mail, folder):  # noqa: F811
    mail.client.select_folder(folder)
    mail.client.add_flags(mail.client.search(["SUBJECT", "Dinner?"]), [b"\\Deleted"])


def expunged_elsewhere(mail, folder):  # noqa: F811
    mail.client.select_folder(folder)
    mail.client.expunge()


@pytest.mark.parametrize("server", ["copies"], indirect=True)
def test_a_copy_someone_threw_away_doesnt_stand_for_the_email(mail, client, monkeypatch):  # noqa: F811
    mail.add("Dinner?")
    page(client)
    half_archived(client, monkeypatch)
    marked_elsewhere(mail, "Archive")
    archive(client, "Dinner?")
    expunged_elsewhere(mail, "Archive")
    assert mail.everything() == ["Dinner?"]


@pytest.mark.parametrize("server", ["copies"], indirect=True)
def test_one_harbour_couldnt_mark_isnt_taken_out_later(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    mail.add("Dinner?")
    mail.add("Lunch?")
    page(client)
    with monkeypatch.context() as m:
        def no(*a, **k):
            raise exceptions.IMAPClientError("store failed: no")

        m.setattr(imap_server._Client, "add_flags", no)
        r = client.post("/api/mail/archive", json={"threads": [thread(client, "Dinner?")], "batch": "b"})
        assert r.status_code >= 400
    marked_elsewhere(mail, "Archive")
    expunged_elsewhere(mail, "Archive")
    marked_elsewhere(mail, "INBOX")
    archive(client, "Lunch?")
    assert sorted(mail.everything()) == ["Dinner?", "Lunch?"]


@pytest.mark.parametrize("server", ["copies"], indirect=True)
def test_one_left_marked_stays_if_its_copy_has_gone(mail, client, monkeypatch):  # noqa: F811
    mail.add("Dinner?")
    mail.add("Lunch?")
    page(client)
    half_archived(client, monkeypatch, "_take_out")
    assert b"\\Deleted" in mail.flags("Dinner?")
    marked_elsewhere(mail, "Archive")
    expunged_elsewhere(mail, "Archive")
    archive(client, "Lunch?")
    assert mail.subjects() == ["Dinner?"] and b"\\Deleted" not in mail.flags("Dinner?")


@pytest.mark.parametrize("server", ["whole"], indirect=True)
def test_a_folder_slow_to_show_what_came_can_still_be_undone(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap

    mail.add("Dinner?")
    page(client)
    with monkeypatch.context() as m:
        m.setattr(imap, "A_MOMENT", 0)
        m.setattr(imap, "_settle", lambda *a: ([], []))
        archive(client, "Dinner?")
    assert undo(client).status_code == 200 and mail.subjects() == ["Dinner?"]


@pytest.mark.parametrize("server", ["whole"], indirect=True)
def test_a_move_refused_is_said_even_if_the_folder_was_numbered_again(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap, imap_server

    mail.add("Dinner?")
    page(client)
    mine = thread(client, "Dinner?")
    real = imap._still_in

    def numbered_again(source, asked):
        from dataclasses import replace

        return real(source, [replace(p, validity=p.validity - 1) for p in asked])

    monkeypatch.setattr(imap, "_still_in", numbered_again)
    monkeypatch.setattr(imap_server._Client, "move", lambda *a: (_ for _ in ()).throw(exceptions.IMAPClientError("move failed: no")))
    assert client.post("/api/mail/archive", json={"threads": [mine], "batch": "b"}).status_code >= 400
    assert mail.subjects() == ["Dinner?"]


def test_a_conversation_partly_moved_on_the_phone_is_whole(mail, client):  # noqa: F811
    mail.add("Dinner?", message_id="<one@example.com>")
    uid = mail.add("Re: Dinner?", folder="Projects", message_id="<two@example.com>", headers={"References": "<one@example.com>"})
    page(client)
    sync(mail, client)
    mine = thread(client, "Dinner?")
    assert len(client.get(f"/api/mail/threads/{mine}").json()["messages"]) == 2
    mail.move([uid], "Archive")
    assert len(client.get(f"/api/mail/threads/{mine}").json()["messages"]) == 2


def test_marking_one_that_has_just_moved(mail, client):  # noqa: F811
    from app import mailboxes

    uid = mail.add("Dinner?")
    page(client)
    [(ours,)] = rows("SELECT id FROM mail_places")
    mail.move([uid], "Projects")
    tell(mail, lambda: mailboxes.of(mail.account).mark([ours], read=True))
    assert b"\\Seen" in mail.flags("Dinner?", "Projects")


@pytest.mark.parametrize("server", ["plain", "whole"], indirect=True)
def test_only_older_mail_that_was_asked_about_is_archived(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap, imap_places

    mail.add("Old one", days_ago=300, flags=(b"\\Seen",))
    starred = mail.add("Starred since", days_ago=200, flags=(b"\\Seen",))
    page(client)
    monkeypatch.setattr(imap, "MOST_OLDER", 1)
    monkeypatch.setattr(imap_places, "RECHECKED", 0)
    asked, real = [], imap_places.marks_of

    def marks(s, folder, validity, uids):
        asked.extend(uids)
        real(s, folder, validity, uids)

    monkeypatch.setattr(imap_places, "marks_of", marks)
    mail.client.select_folder("INBOX")
    mail.client.add_flags([starred], [b"\\Flagged"])
    from app import mailboxes

    refs = tell(mail, lambda: mailboxes.of(mail.account).older_read(90))
    old = {i for (i,) in rows("SELECT id FROM mail_places WHERE uid IN (SELECT value FROM json_each(?))", json.dumps(asked))}
    assert starred in asked and {r["id"] for r in refs} <= old and not refs


def test_what_an_undo_did_bring_back_shows(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    mail.add("Dinner?")
    mail.add("Lunch?")
    page(client)
    archive(client, "Dinner?", "Lunch?")
    real = getattr(imap_server._Client, "move" if "MOVE" in str(mail.client.capabilities()) else "copy")

    def half(self, uids, folder):
        real(self, uids[:1], folder)
        raise exceptions.IMAPClientError("move failed: [OVERQUOTA] full")

    with monkeypatch.context() as m:
        m.setattr(imap_server._Client, real.__name__, half)
        assert undo(client).status_code >= 400
    [back] = mail.subjects()
    assert shown(page(client)) == [back]
    assert undo(client).status_code == 200 and sorted(mail.subjects()) == ["Dinner?", "Lunch?"]


@pytest.mark.parametrize("server", ["whole", "copies"], indirect=True)
def test_whatever_goes_wrong_no_email_is_lost(mail, client, monkeypatch):  # noqa: F811
    """Answers of no and lost connections at every step, before and after the server acted, with another app at it too."""
    import os
    import random

    from app import mailboxes
    from app.importers import gdrive
    from app.mailboxes import imap, imap_server

    luck = random.Random(int(os.environ.get("SEED", "7")))
    monkeypatch.setattr(imap, "A_MOMENT", 0)
    monkeypatch.setattr(imap_server, "WAITS", (0,))
    trouble = {"on": False}

    def shaky(name):
        real = getattr(imap_server._Client, name)

        def go(self, *a, **k):
            if not trouble["on"] or luck.random() > 0.12:
                return real(self, *a, **k)
            how = luck.choice(["no", "lost before", "lost after"])
            if how == "no":
                raise exceptions.IMAPClientError(f"{name} failed: [LIMIT] slow down" if luck.random() < 0.5 else f"{name} failed: no")
            if how == "lost after":
                real(self, *a, **k)
            raise exceptions.IMAPClientAbortError("lost")

        monkeypatch.setattr(imap_server._Client, name, go)

    for name in ("move", "copy", "add_flags", "remove_flags", "uid_expunge", "fetch", "select_folder", "search"):
        shaky(name)
    every = [f"Dinner {n}" for n in range(4)]
    for subject in every:
        mail.add(subject)
    page(client)
    ours = {s: i for i, s in rows("SELECT id, subject FROM mail_places")}
    places = ("INBOX", "Archive", "Trash", "Projects")

    def at(folder):
        mail.client.select_folder(folder)
        return {mail.client.fetch([u], ["ENVELOPE"])[u][b"ENVELOPE"].subject.decode(): u for u in mail.client.search("UNDELETED")}

    def elsewhere():
        """Another app moves one, or throws away what is there twice, first marking it and only later taking it out."""
        folder, subject = luck.choice(places), luck.choice(every)
        there = {f: at(f) for f in places}
        if subject not in there[folder]:
            return
        if sum(subject in t for t in there.values()) > 1:
            mail.client.select_folder(folder)
            mail.client.add_flags([there[folder][subject]], [b"\\Deleted"])
        else:
            mail.move([there[folder][subject]], luck.choice(places))
        if luck.random() < 0.3:
            mail.client.select_folder(folder)
            mail.client.expunge()

    box, was = mailboxes.of(mail.account), {}
    for _ in range(int(os.environ.get("TURNS", "25"))):
        some = luck.sample([*ours.values()], 2)
        trouble["on"] = luck.random() < 0.8
        with gdrive.using(mail.account), contextlib.suppress(gdrive.DriveError, mailboxes.PartlyMoved):
            what = luck.choice(["archive", "trash", "undo", "inbox"])
            if what == "undo":
                box.put_back(list(was), None, [], was)
            elif what == "inbox":
                box.to_inbox([{"id": i, "labelIds": []} for i in some])
            else:
                try:
                    was = box.move(some, what)
                except mailboxes.PartlyMoved as e:
                    was = e.was
                    raise
        trouble["on"] = False
        if luck.random() < 0.4:
            elsewhere()
        # One another app may still throw out doesn't count.
        left = {s for f in places for s in at(f)}
        assert left == set(every)


# ---------- large ones ----------


def test_emails_too_large_together_are_read_a_few_at_a_time(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    monkeypatch.setattr(imap_server, "LARGEST", 300_000)
    monkeypatch.setattr(imap_server._Careful, "_left", 300_000)
    for n in range(6):
        mail.add(f"Boiler {n}", body=f"tuesday{n} " + "word " * 20_000)
    for _ in range(3):
        with contextlib.suppress(Exception):
            sync(mail, client)
    assert [found(client, f"tuesday{n}") for n in range(6)] == [[f"Boiler {n}"] for n in range(6)]


def test_a_file_is_read_a_piece_at_a_time(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap

    monkeypatch.setattr(imap, "A_PIECE", 1000)
    for size in (2193, 2000):
        content = bytes(range(256)) * 20
        packed = base64.encodebytes(content[:size]).replace(b"\n", b"\r\n")
        mail.put(TOP.replace(b"Message-ID: <", b"Message-ID: <%d" % size) + b"Subject: File %d\r\nContent-Type: multipart/mixed; boundary=A\r\n\r\n--A\r\nContent-Type: text/plain\r\n\r\nhi\r\n"
                 b"--A\r\nContent-Type: application/pdf; name=a.pdf\r\nContent-Transfer-Encoding: base64\r\n\r\n" % size + packed + b"\r\n--A--\r\n")
        page(client)
        [m] = client.get(f"/api/mail/threads/{thread(client, f'File {size}')}").json()["messages"]
        r = client.get(f"/api/mail/messages/{m['id']}/attachments/2")
        assert r.content == content[:size]


# ---------- reading what people write ----------


@pytest.mark.parametrize("written,read", [
    ("noreply@shop.example <noreply@shop.example>", [("noreply@shop.example", "noreply@shop.example")]),
    ("Jane Doe [Acme] <a@b.example>", [("Jane Doe [Acme]", "a@b.example")]),
    ("'sam@example.com' <sam@example.com>, Ann <ann@example.com>", [("'sam@example.com'", "sam@example.com"), ("Ann", "ann@example.com")]),
    ('"Lee, Sam" <sam@example.com>, x@y.example <x@y.example>', [("Lee, Sam", "sam@example.com"), ("x@y.example", "x@y.example")]),
    ("nobody", [("", "nobody")]),
    ('<e@evil.example> "s <b@bank.example>"', [("", "e@evil.example")]),
])
def test_people_written_in_common_wrong_ways(written, read):
    from app.addresses import getaddresses, parseaddr

    assert [p for p in getaddresses([written]) if p[1]] == read
    assert parseaddr(written)[1] == read[0][1]


def test_a_shop_that_writes_its_address_as_its_name(mail, client):  # noqa: F811
    mail.put(TOP.replace(b"Sam <sam@example.com>", b"noreply@shop.example <noreply@shop.example>") + b"Subject: Order\r\n\r\nhi\r\n")
    page(client)
    [m] = client.get(f"/api/mail/threads/{thread(client, 'Order')}").json()["messages"]
    assert "noreply@shop.example" in json.dumps(m)


@pytest.mark.parametrize("content,charset,read", [
    ("Café, déjà vu".encode() + b"\xff!", "utf-8", "Café, déjà vu\ufffd!"),
    ("Café".encode("cp1252"), "utf-8", "Café"),
    ("Café".encode("cp1252"), "", "Café"),
    (b"It\x92s", "iso-8859-1", "It’s"),
    ("髙橋①".encode("cp932"), "shift_jis", "髙橋①"),
    ("髙橋".encode("cp932"), "x-sjis", "髙橋"),
    ("朱镕基".encode("gbk"), "gb2312", "朱镕基"),
    ("똠방각하".encode("cp949"), "ks_c_5601-1987", "똠방각하"),
    ("שלום".encode("iso-8859-8"), "iso-8859-8-i", "שלום"),
    ("漢字".encode("cp932")[:-1], "shift_jis", "漢"),
    ("Grüße".encode()[:4], "utf-8", "Grü"),
    (b"9a" * 1000, "punycode", "9a" * 1000),
    (b"hello", "hex", "hello"),
    (b"hello", "no such thing", "hello"),
])
def test_letters_are_read_as_they_were_meant(content, charset, read):
    from app.mailboxes import rfc822

    assert rfc822.in_utf8(content, charset).decode() == read


def test_a_subject_with_a_word_that_cant_be_read_keeps_the_rest():
    from app.mailboxes import rfc822

    assert rfc822.words("Re: =?utf-8?q?Caf=C3=A9?= =?utf-8?b?a?= end") == "Re: Café =?utf-8?b?a?= end"
    assert rfc822.words("=?utf-8?q?a=0D=0ABcc:_b?=") == "a Bcc: b"
    assert rfc822.words("Hi =?gb2312?B?" + base64.b64encode("朱镕基".encode("gbk")).decode() + "?=") == "Hi 朱镕基"
    assert rfc822.words("=?utf-8?b?w6k=?= =?utf-8?b?w6k=?=") == "éé"


def test_an_odd_id_doesnt_stop_an_answer(mail, client):  # noqa: F811
    mail.put(b"Date: Thu, 31 Dec 2026 09:00:00 +0000\r\nFrom: Sam <sam@example.com>\r\nTo: me@mail.example\r\nSubject: Odd\r\n"
             b"Message-ID: =?utf-8?q?=3Ca=0D=0Ab=40example=2Ecom=3E?=\r\nReferences: <a@b> =?utf-8?q?=0D=0A?= <c@d>\r\n\r\nhi\r\n")
    page(client)
    r = client.post(f"/api/mail/threads/{thread(client, 'Odd')}/reply", json={"text": "ok"})
    assert r.status_code == 200, r.text


def test_words_after_a_file_are_shown_and_found(mail, client):  # noqa: F811
    mail.put(TOP + b"Subject: Bill\r\nContent-Type: multipart/mixed; boundary=A\r\n\r\n--A\r\nContent-Type: text/plain\r\n\r\nHere it is\r\n"
             b"--A\r\nContent-Type: application/pdf; name=a.pdf\r\n\r\nx\r\n--A\r\nContent-Type: text/plain\r\n\r\nPlease pay by zeppelin\r\n--A--\r\n")
    page(client)
    sync(mail, client)
    assert found(client, "zeppelin") == ["Bill"]
    assert "zeppelin" in client.get(f"/api/mail/threads/{thread(client, 'Bill')}").text


def test_an_email_said_twice_is_shown_once():
    from app.gmail_index import words_of

    def part(kind, text=None, *parts, **more):
        body = {"data": base64.urlsafe_b64encode(text.encode()).decode()} if text else {}
        return {"mimeType": kind, "body": body, "parts": list(parts), **more}

    both = part("multipart/alternative", None, part("text/plain", "Hi"), part("text/html", "<p>Hi</p>"))
    assert words_of(both) == ("Hi", "<p>Hi</p>")
    assert words_of(part("multipart/mixed", None, both, part("text/plain", "x", filename="a.txt"))) == ("Hi", "<p>Hi</p>")
    plain, html = words_of(part("multipart/mixed", None, both, part("text/plain", "<b>The list</b>")))
    # Pages one after the other, as Apple Mail makes them.
    pages = [part("text/html", f"<!DOCTYPE html><html><head><title>x</title><style>p{{}}</style></head><body dir=auto><p>{t}</p></body></html>")
             for t in ("First half", "Second half")]
    _, whole = words_of(part("multipart/mixed", None, pages[0], part("application/pdf", "x", filename="a.pdf"), pages[1]))
    from app.modules.mail.backend import render

    assert all(t in render.clean_html(whole) for t in ("First half", "Second half"))
    # The same twice, side by side.
    twice = words_of(part("multipart/mixed", None, part("text/plain", "Hello there Sam"), part("text/html", "<p>Hello there Sam</p>")))
    assert twice == ("Hello there Sam", "<p>Hello there Sam</p>")
    assert plain == "Hi\n\n<b>The list</b>" and "<p>Hi</p>" in html and "&lt;b&gt;The list" in html
    inner = part("message/rfc822", None, part("text/plain", "Forwarded"))
    assert words_of(part("multipart/mixed", None, part("text/plain", "See below"), inner)) == ("See below", "")
    assert words_of(part("multipart/mixed", None, inner)) == ("Forwarded", "")


# ---------- who it is from ----------


def said(*headers):
    from app.gmail_index import checked

    return checked({"payload": {"headers": [{"name": k, "value": v} for k, v in headers]}})


def test_two_senders_dont_pass_for_one():
    ok = ("Authentication-Results", "mx.example; dmarc=pass header.from=evil.example")
    assert said(ok, ("From", "a@evil.example"), ("From", "me@mail.example")) == "forged"
    assert said(ok, ("From", "me@mail.example")) == "forged"
    assert said(ok, ("From", "a@evil.example")) == said(ok, ("From", "a@news.evil.example")) == "theirs"


def test_a_long_sender_isnt_cut_down_to_another():
    from app.addresses import parseaddr, sender_within

    long = "Support <support@bank.example> " + "A " * 1000 + "<e@evil.example>"
    assert parseaddr(sender_within(long, 1000))[1] == "e@evil.example" and len(sender_within(long, 1000)) <= 1000
    assert parseaddr(sender_within("Support <support@bank.example> " + "A " * 200_000, 1000))[1] == ""


def test_a_domain_in_other_letters():
    ok = "Authentication-Results", "mx.example; dmarc=pass header.from={}"
    assert said((ok[0], ok[1].format("evil.example")), ("From", "b@bаnk.example")) == "forged"
    assert said((ok[0], ok[1].format("xn--mnchen-3ya.example")), ("From", "b@münchen.example")) == "theirs"


def test_leaving_a_list_writes_to_nobody_else(gmail, client):  # noqa: F811
    from app.modules.mail.backend import unsubscribe

    for wrong in ("leave@list.example,victim@x.example", "leave@list.example, Ann <ann@x.example>", "nobody", "a@b.example%0ABcc: c@d.example"):
        with pytest.raises(unsubscribe.Refused):
            unsubscribe._send_mail(f"mailto:{wrong}?subject=x")


def test_checks_said_in_several_headers():
    def one(kind, result):
        return "Authentication-Results", f"{kind}.icloud.com; {kind}={result}"

    came, sender = ("Received", "from a"), ("From", "sam@example.com")
    assert said(one("bimi", "skipped"), one("dmarc", "fail"), came, sender) == "forged"
    assert said(one("bimi", "skipped"), one("dmarc", "pass"), came, sender) == "theirs"
    # The sender's own, below.
    assert said(one("bimi", "skipped"), one("dmarc", "fail"), one("dmarc", "pass"), came, sender) == "forged"
    assert said(one("bimi", "skipped"), came, one("dmarc", "pass"), sender) == "unknown"
    assert said(("Authentication-Results", "mx.example; spf=none"), one("dmarc", "pass"), sender) == "unknown"
