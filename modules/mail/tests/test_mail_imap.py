"""Mail over IMAP on the Email page, in search and in the settings, against a real mail server (see real_imap)."""

import itertools
import json
import re
from email import message_from_bytes, policy

import pytest
from real_imap import DOVECOT, EVERYTHING, PASSWORD, Dovecot, Mailbox, Smtp, email
from test_mail_inbox import client, connect_google, drain, gmail, ids, install, know  # noqa: F401
from test_mail_outlook import found, new_email, page, reply, sync, tell, thread

if not DOVECOT:
    pytest.skip("Dovecot isn't installed", allow_module_level=True)

KINDS = {
    "whole": EVERYTHING,
    # Moves by copying, and taking out exactly what was copied.
    "copies": EVERYTHING.replace(" MOVE", ""),
    # Can't say what has changed.
    "plain": EVERYTHING.replace(" CONDSTORE QRESYNC", "").replace(" UNSELECT", ""),
    "only reads": EVERYTHING.replace(" MOVE", "").replace(" UIDPLUS", ""),
}
EVERY = pytest.mark.parametrize("server", ["whole", "copies", "plain"], indirect=True)
_users = itertools.count(1)


@pytest.fixture(scope="module")
def dovecots():
    running: dict[str, Dovecot] = {}

    def of(kind: str) -> Dovecot:
        if kind not in running:
            running[kind] = Dovecot(KINDS[kind])
        return running[kind]

    yield of
    for d in running.values():
        d.stop()


@pytest.fixture
def server(request, dovecots):
    return dovecots(getattr(request, "param", "whole"))


@pytest.fixture
def smtp(server):
    s = Smtp(server)
    yield s
    s.stop()


@pytest.fixture
def box(server, smtp, install, monkeypatch):  # noqa: F811
    """A mailbox that isn't connected yet."""
    from app.mailboxes import imap

    monkeypatch.setenv("SSL_CERT_FILE", str(server.base / "ca.pem"))
    monkeypatch.setattr(imap, "WAIT_FOR_COPY", 0)
    b = Mailbox(server, f"user{next(_users)}")
    b.smtp = smtp
    yield b
    b.close()


def words(box, **more):
    return {"email": "me@mail.example", "password": PASSWORD, "user": box.user, "imap": {"host": "localhost", "port": box.server.port},
            "smtp": {"host": "localhost", "port": box.smtp.port}, **more}


@pytest.fixture
def mail(box, client):  # noqa: F811
    """A connected account and nothing else."""
    r = client.post("/api/mailboxes/imap", json=words(box))
    assert r.status_code == 200, r.text
    box.account = r.json()["account"]["id"]
    drain()
    yield box
    from app.mailboxes import imap_server

    tell(box, imap_server.forget)


def archive(client, *subjects, batch="b"):  # noqa: F811
    r = client.post("/api/mail/archive", json={"threads": [thread(client, s) for s in subjects], "batch": batch})
    assert r.status_code in (200, 204), r.text


def undo(client, batch="b"):  # noqa: F811
    return client.post("/api/mail/undo", json={"batch": batch})


def rows(sql, *values):
    from app.db import connect

    with connect() as c:
        return [tuple(r) for r in c.execute(sql, values)]


# ---------- connecting ----------


def test_connecting(box, client):  # noqa: F811
    r = client.post("/api/mailboxes/imap", json=words(box)).json()["account"]
    assert (r["email"], r["kind"], r["name"], r["can_act"], r["error"]) == ("me@mail.example", "imap", "mail.example", True, None)
    assert [a["id"] for a in client.get("/api/mailboxes").json()["accounts"]] == [r["id"]]
    kept = json.dumps(rows("SELECT key, value FROM kv"))
    assert f"mail_secret@{r['id']}" in kept and PASSWORD not in kept
    # Again, with a new password say, it is the same account.
    assert client.post("/api/mailboxes/imap", json=words(box)).json()["account"]["id"] == r["id"]


@pytest.mark.parametrize("wrong,said", [
    ({"password": "wrong"}, "Reading didn’t work: it didn’t accept the password"),
    ({"password": ""}, "Type the password"),
    ({"password": "a\r\nb"}, "Type the password"),
    ({"email": "nobody"}, "whole email address"),
    ({"email": "me@mail.example\r\nX: y"}, "whole email address"),
    ({"imap": {"host": "not a host", "port": 993}}, "isn’t a server name"),
    ({"imap": None}, "Fill in the server names"),
    ({"email": "me@gmail.com"}, "Google"),
    ({"email": "me@hotmail.co.uk"}, "Outlook"),
    ({"imap": {"host": "imap.gmail.com", "port": 993}}, "Google"),
    ({"imap": {"host": "outlook.office365.com", "port": 993}}, "Outlook"),
])
def test_what_cant_be_connected_is_said(box, client, wrong, said):  # noqa: F811
    r = client.post("/api/mailboxes/imap", json=words(box, **wrong))
    assert r.status_code == 400 and said in r.json()["detail"], r.text
    assert client.get("/api/mailboxes").json()["accounts"] == [] and not rows("SELECT 1 FROM kv WHERE key LIKE 'mail_secret%'")


def test_reading_works_but_sending_doesnt(box, client):  # noqa: F811
    box.smtp.password = "another"
    r = client.post("/api/mailboxes/imap", json=words(box))
    assert r.status_code == 400 and r.json()["detail"].startswith("Reading works, but sending didn’t")
    assert client.get("/api/mailboxes").json()["accounts"] == []


def test_a_password_is_never_sent_in_the_open(box, client):  # noqa: F811
    box.smtp.offers_tls = False
    r = client.post("/api/mailboxes/imap", json=words(box))
    assert r.status_code == 400 and "doesn’t offer a safe way in" in r.json()["detail"]


def test_a_server_that_cant_prove_who_it_is(box, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    monkeypatch.delenv("SSL_CERT_FILE")
    monkeypatch.setattr(imap_server, "_on_this_computer", lambda host, port: False)
    r = client.post("/api/mailboxes/imap", json=words(box))
    assert r.status_code == 400 and "couldn’t prove it is who it says" in r.json()["detail"]
    # Nor by claiming to be on this computer.
    r = client.post("/api/mailboxes/imap", json=words(box, certificate="0" * 64))
    assert r.status_code == 400 and "Only an app on this computer" in r.json()["detail"]


def test_an_app_on_this_computer_with_its_own_certificate(box, client, monkeypatch):  # noqa: F811
    monkeypatch.delenv("SSL_CERT_FILE")
    asked = client.post("/api/mailboxes/imap", json=words(box)).json()
    assert asked["account"] is None and re.fullmatch("[0-9a-f]{64}", asked["certificate"])
    assert "another" not in client.post("/api/mailboxes/imap", json=words(box, certificate="0" * 64)).text
    assert client.get("/api/mailboxes").json()["accounts"] == []
    done = client.post("/api/mailboxes/imap", json=words(box, certificate=asked["certificate"])).json()
    assert done["account"]["email"] == "me@mail.example"


def test_only_public_servers_where_harbour_is_shared(box, client, monkeypatch):  # noqa: F811
    from app import accounts
    from app.mailboxes import imap_server

    monkeypatch.setattr(accounts, "enabled", lambda: True)
    with pytest.raises(imap_server.CantConnect, match="port has to be 143 or 993"):
        imap_server.sort_out("me@mail.example", None, ("localhost", 8000), ("localhost", 465), None)
    for host in ("localhost", "127.0.0.1", "10.0.0.8", "169.254.169.254", "::1"):
        way = imap_server.sort_out("me@mail.example", None, (host, 993), (host, 465), None)
        with pytest.raises(imap_server.CantConnect, match="isn’t a mail server on the public internet"):
            imap_server.try_out(way, "x")


def test_a_provider_is_known_by_its_address(install):  # noqa: F811
    from app.mailboxes.imap_server import sort_out

    way = sort_out("me@icloud.com", None, None, None, None)
    assert (way.name, way.imap.host, way.imap.port, way.smtp.host, way.smtp.port) == (
        "iCloud", "imap.mail.me.com", 993, "smtp.mail.me.com", 587)
    # An address of one's own, at a provider that was picked.
    assert sort_out("me@mail.example", "fastmail", None, None, None).imap.host == "imap.fastmail.com"


def test_a_password_that_stops_working(mail, gmail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import connected, imap_server

    gmail.add("g1", "From Gmail")
    mail.add("Dinner?")
    page(client)
    tell(mail, lambda: connected.save_secret({"password": "old"}))
    tell(mail, imap_server.forget)
    tries = []
    real = imap_server._sign_in_to_read
    monkeypatch.setattr(imap_server, "_sign_in_to_read", lambda *a: tries.append(1) or real(*a))
    for _ in range(6):
        v = page(client)
    assert "From Gmail" in [t["subject"] for t in v["new"]]
    [a] = client.get("/api/mailboxes").json()["accounts"]
    assert "Sign in again" in a["error"]
    # A wrong password over and over gets an account locked.
    assert len(tries) <= imap_server.REFUSALS
    assert client.post("/api/mailboxes/imap", json=words(mail)).json()["account"]["error"] is None
    assert "Dinner?" in json.dumps(page(client))


def test_signing_in_again_takes_only_the_password(mail, client):  # noqa: F811
    r = client.post("/api/mailboxes/imap", json={"email": "ME@mail.example", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["account"]["id"] == mail.account, r.text
    assert client.post("/api/mailboxes/imap", json={"email": "me@mail.example", "password": "wrong"}).status_code == 400
    # One that isn't connected has no servers to go by.
    r = client.post("/api/mailboxes/imap", json={"email": "ann@mail.example", "password": PASSWORD})
    assert r.status_code == 400 and "Fill in the server names" in r.json()["detail"]


# ---------- the inbox and reading ----------


@EVERY
def test_the_inbox(mail, client):  # noqa: F811
    know("sam@example.com")
    mail.add("Dinner?", flags=(b"\\Flagged",))
    mail.add("Lunch?", flags=(b"\\Seen",), days_ago=1, message_id="<lunch@mail.example>")
    mail.add("Re: Lunch?", folder="Sent", flags=(b"\\Seen",), sender="me@mail.example", to="sam@example.com",
             headers={"In-Reply-To": "<lunch@mail.example>", "References": "<lunch@mail.example>"}, received=False)
    mail.add("Rubbish", folder="Junk")
    mail.add("Up to 50% off everything", sender="Shop <news@shop.example>", headers={"List-Unsubscribe": "<https://shop.example/u>"})
    v = page(client)
    assert v["granted"] and v["can_act"] and v["address"] == "me@mail.example"
    lunch, dinner = sorted(v["important"], key=lambda t: t["subject"], reverse=True)
    assert (lunch["subject"], lunch["answered"], lunch["unread"]) == ("Lunch?", True, False)
    assert (dinner["starred"], dinner["unread"], dinner["snippet"]) == (True, True, "Hello there")
    assert [t["subject"] for t in v["promo"]] == ["Up to 50% off everything"]
    assert "Rubbish" not in json.dumps(v) and dinner["link"] == f"/email?mail={dinner['id']}"


def test_reading_one_doesnt_mark_it(mail, client):  # noqa: F811
    mail.add("Plans – für dich", sender='"Müller, Jörg" <jorg@example.com>', body="Grüße, naïve plain",
             html='<p>Grüße <b>there</b></p>', files=[("plán.pdf", "application/pdf", b"%PDF" * 1000), ("note.txt", "text/plain", b"by hand")])
    page(client)
    t = client.get(f"/api/mail/threads/{thread(client, 'Plans – für dich')}").json()
    [m] = t["messages"]
    assert m["address"] == "jorg@example.com" and "Müller" in m["from"] and "Grüße" in json.dumps(m, ensure_ascii=False)
    assert [f["name"] for f in m["files"]] == ["plán.pdf", "note.txt"]
    assert [client.get(f["url"]).content for f in m["files"]] == [b"%PDF" * 1000, b"by hand"]
    assert mail.flags("Plans") == set()


def test_an_email_inside_an_email_and_odd_ones(mail, client):  # noqa: F811
    inner = email("The first one", body="as it was")
    mail.put(b"From: Sam <sam@example.com>\r\nSubject: Fwd\r\nDate: Thu, 31 Dec 2026 10:00:00 +0000\r\nMessage-ID: <f@x>\r\nMIME-Version: 1.0\r\n"
             b"Content-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\nContent-Type: text/plain; charset=iso-8859-1\r\n"
             b"Content-Transfer-Encoding: 8bit\r\n\r\ncaf\xe9\r\n--b\r\nContent-Type: message/rfc822\r\n\r\n" + inner + b"\r\n--b--\r\n")
    # No headers to speak of, letters that don't say what they are, and a part that says it's something it isn't.
    mail.put(b"Subject: caf\xe9 =?utf-8?q?broken\r\n\r\nplain \xff words")
    mail.put(b"From: a@example.com\r\nSubject: Unended\r\nContent-Type: multipart/mixed; boundary=zz\r\n\r\nnothing here")
    page(client)
    [m] = client.get(f"/api/mail/threads/{thread(client, 'Fwd')}").json()["messages"]
    assert "café" in json.dumps(m, ensure_ascii=False)
    [f] = m["files"]
    assert f["name"].endswith(".eml") and b"as it was" in client.get(f["url"]).content
    v = client.get("/api/mail").json()
    assert "Unended" in json.dumps(v) and len(tell(mail, lambda: rows("SELECT 1 FROM mail_inbox"))) == 3


@EVERY
def test_what_happens_elsewhere_is_noticed(mail, client):  # noqa: F811
    from app.mailboxes import imap

    def marker():
        return tell(mail, lambda: imap.mailbox.state().marker)

    mail.add("Dinner?")
    mail.add("Lunch?")
    page(client)
    before = marker()
    assert marker() == before
    mail.client.select_folder("INBOX")
    mail.client.add_flags(mail.client.search(["SUBJECT", "Dinner"]), [b"\\Seen", b"\\Flagged"])
    assert marker() != before
    mail.move(mail.client.search(["SUBJECT", "Lunch"]), "Projects")
    new = marker()
    assert new != before
    mail.add("Breakfast?")
    assert marker() != new
    # Shown at once, before the whole inbox is listed again.
    came = tell(mail, lambda: imap.mailbox.arrived(new))
    assert [r["id"] for r in came] == [i for (i,) in rows("SELECT id FROM mail_places WHERE subject = 'Breakfast?'")] != []
    assert tell(mail, lambda: imap.mailbox.arrived("odd")) == []
    v = page(client)
    every = {t["subject"]: t for b in ("important", "new", "feed", "paper") for t in v[b]}
    assert set(every) == {"Dinner?", "Breakfast?"} and every["Dinner?"]["starred"] and not every["Dinner?"]["unread"]


def test_conversations_are_put_together_whatever_comes_first(mail, client):  # noqa: F811
    # The answer to the second is read before the second says that it answers the first.
    mail.add("Trip", message_id="<one@x>", days_ago=3)
    page(client)
    first = thread(client, "Trip")
    client.put(f"/api/mail/threads/{first}/later", json={"later": True})
    mail.add("Re: Trip", message_id="<three@x>", headers={"In-Reply-To": "<two@x>"}, days_ago=1)
    page(client)
    third = thread(client, "Re: Trip")
    assert third != first
    mail.add("Re: Trip", message_id="<two@x>", headers={"In-Reply-To": "<one@x>"}, days_ago=2)
    page(client)
    assert {r[0] for r in rows("SELECT DISTINCT thread_id FROM mail_inbox")} == {first}
    # Whatever still says its old name finds it.
    assert len(client.get(f"/api/mail/threads/{third}").json()["messages"]) == 3
    assert rows("SELECT thread_id, later FROM mail_threads WHERE later = 1") == [(first, 1)]


def test_the_same_subject_doesnt_make_a_conversation_nor_does_mentioning_two(mail, client):  # noqa: F811
    mail.add("Invoice", message_id="<a@x>", days_ago=3)
    mail.add("Invoice", message_id="<b@x>", days_ago=2)
    page(client)
    mail.add("Re: Invoice", message_id="<c@x>", headers={"References": "<a@x> <b@x>"}, days_ago=1)
    page(client)
    assert len({r[0] for r in rows("SELECT DISTINCT thread_id FROM mail_inbox")}) == 2


# ---------- search ----------


@EVERY
def test_search_follows_what_happens_in_the_mailbox(mail, client):  # noqa: F811
    mail.add("Boiler service", body="They come on Tuesday")
    mail.add("Roof quote", folder="Projects")
    mail.add("Rubbish boiler", folder="Junk")
    mail.add("Boiler draft", folder="Drafts")
    sync(mail, client)
    assert found(client, "boiler") == ["Boiler service"] and found(client, "tuesday") == ["Boiler service"]
    assert found(client, "roof") == ["Roof quote"]
    mail.add("Boiler invoice")
    mail.client.select_folder("INBOX")
    mail.move(mail.client.search(["SUBJECT", "service"]), "Trash")
    mail.client.select_folder("Projects")
    mail.move(mail.client.search("ALL"), "Archive")
    sync(mail, client)
    assert found(client, "boiler") == ["Boiler invoice"] and found(client, "roof") == ["Roof quote"]
    mail.client.select_folder("Trash")
    mail.move(mail.client.search("ALL"), "INBOX")
    sync(mail, client)
    assert sorted(found(client, "boiler")) == ["Boiler invoice", "Boiler service"]


def test_a_folder_numbered_again(mail, client):  # noqa: F811
    from app.db import transaction

    mail.add("Boiler service")
    mail.add("Dinner?")
    page(client)
    sync(mail, client)
    before = sorted(rows("SELECT id, item_id FROM gmail_messages"))
    # Every number means something else now: those of Dinner and Boiler have changed places.
    with transaction() as c:
        c.execute("UPDATE mail_places SET validity = validity - 1, uid = 3 - uid WHERE folder = 'INBOX'")
        c.execute("UPDATE mail_folders SET validity = validity - 1 WHERE folder = 'INBOX'")
    archive(client, "Dinner?")
    assert mail.subjects("Archive") == ["Dinner?"] and mail.subjects() == ["Boiler service"]
    sync(mail, client)
    assert sorted(rows("SELECT id, item_id FROM gmail_messages")) == before


def test_a_number_that_now_belongs_to_another_email(mail, client):  # noqa: F811
    from app.db import transaction

    mail.add("Boiler service")
    mail.add("Dinner?")
    page(client)
    with transaction() as c:
        # Boiler's number is said to be Dinner's.
        c.execute("DELETE FROM mail_places WHERE subject LIKE 'Boiler%'")
        c.execute("UPDATE mail_places SET uid = 1 WHERE subject = 'Dinner?'")
    client.post("/api/mail/archive", json={"threads": [thread(client, "Dinner?")], "batch": "b"})
    # Nothing is done to an email that isn't the one meant.
    assert "Boiler service" in mail.subjects() and "Boiler service" not in mail.subjects("Archive")


@pytest.mark.parametrize("q,place,expected", [
    ("boiler", "all", ["Boiler"]), ("tuesday", "all", ["Boiler"]), ("from:ann", "all", ["Roof"]), ("to:kim", "all", ["Roof"]),
    ("subject:roof", "all", ["Roof"]), ("is:unread", "all", ["Boiler", "Roof"]), ("", "starred", ["Lunch"]), ("has:attachment", "all", ["Roof"]),
    ("", "sent", ["Mine"]), ("", "trash", ["Old"]), ("ladder", "trash", ["Old"]), ("nothing", "trash", []), ("", "spam", ["Rubbish"]),
    ("older_than:5d", "all", ["Lunch"]), ('"on Tuesday"', "all", ["Boiler"]), ("100%_", "all", []), ('x") NEAR* ^(', "all", []),
])
def test_finding(mail, client, q, place, expected):  # noqa: F811
    mail.add("Boiler", body="They come on Tuesday")
    mail.add("Roof", folder="Projects", sender="Ann <ann@example.com>", to="Kim <kim@example.com>", files=[("q.pdf", "application/pdf", b"x")],
             days_ago=1)
    mail.add("Lunch", flags=(b"\\Seen", b"\\Flagged"), days_ago=9)
    mail.add("Mine", folder="Sent", flags=(b"\\Seen",), sender="me@mail.example")
    mail.add("Old", folder="Trash", flags=(b"\\Seen",), body="A ladder for sale")
    mail.add("Rubbish", folder="Junk")
    sync(mail, client)
    r = client.get("/api/mail/find", params={"q": q, "place": place})
    assert r.status_code == 200, r.text
    assert [t["subject"] for t in r.json()["threads"]] == expected


def test_finding_a_page_at_a_time_shows_each_conversation_once(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap

    for n in range(7):
        mail.add(f"Note {n}", days_ago=n, message_id=f"<{n}@x>")
    mail.add("Re: Note 5", message_id="<re@x>", headers={"In-Reply-To": "<5@x>"})
    sync(mail, client)
    seen, after = [], None
    while True:
        ids_, after = tell(mail, lambda: imap.mailbox.find("note", "all", None, after, 3))
        seen += ids_
        if not after:
            break
    assert len(seen) == len(set(seen)) == 7
    with pytest.raises(LookupError):
        tell(mail, lambda: imap.mailbox.find("note", "all", None, "[1]", 3))


# ---------- moving ----------


@EVERY
def test_archiving_and_undoing(mail, client):  # noqa: F811
    mail.add("Dinner?")
    # Another app has marked this one to be deleted, and hasn't yet. It has to be there still.
    mail.add("Marked", flags=(b"\\Deleted",))
    mail.add("Lunch?")
    page(client)
    archive(client, "Dinner?")
    assert mail.subjects("Archive") == ["Dinner?"] and mail.subjects() == ["Lunch?", "Marked"]
    assert mail.flags("Dinner?", "Archive") == set()
    undo(client)
    assert mail.subjects() == ["Dinner?", "Lunch?", "Marked"] and mail.subjects("Archive") == []
    assert mail.flags("Marked") == {b"\\Deleted"}


@EVERY
def test_undoing_a_trashed_conversation_puts_each_email_back_where_it_was(mail, client):  # noqa: F811
    mail.add("Dinner?", message_id="<d@x>", days_ago=3)
    more = {"In-Reply-To": "<d@x>"}
    mail.add("Filed", folder="Projects", message_id="<f@x>", headers=more, days_ago=2)
    mail.add("Mine", folder="Sent", message_id="<m@x>", headers=more, sender="me@mail.example", days_ago=1)
    mail.add("Already", folder="Trash", message_id="<a@x>", headers=more)
    page(client)
    sync(mail, client)
    [t] = {r[0] for r in rows("SELECT thread FROM mail_places")}
    assert client.post(f"/api/mail/threads/{t}/move", json={"to": "trash", "batch": "b"}).status_code == 204
    assert mail.subjects("Trash") == ["Already", "Dinner?", "Filed", "Mine"]
    undo(client)
    assert (mail.subjects(), mail.subjects("Projects"), mail.subjects("Sent"), mail.subjects("Trash")) == (
        ["Dinner?"], ["Filed"], ["Mine"], ["Already"])


@EVERY
def test_what_another_app_did_meanwhile_stands(mail, client):  # noqa: F811
    mail.add("Dinner?")
    mail.add("Lunch?")
    page(client)
    dinner, lunch = thread(client, "Dinner?"), thread(client, "Lunch?")
    # Filed there before it is archived here.
    mail.client.select_folder("INBOX")
    mail.move(mail.client.search(["SUBJECT", "Dinner"]), "Projects")
    client.post("/api/mail/archive", json={"threads": [dinner, lunch], "batch": "b"})
    assert mail.subjects("Projects") == ["Dinner?"] and mail.subjects("Archive") == ["Lunch?"]
    # And filed there after.
    mail.client.select_folder("Archive")
    mail.move(mail.client.search("ALL"), "Projects")
    undo(client)
    assert mail.subjects("Projects") == ["Dinner?", "Lunch?"] and mail.subjects() == []


@pytest.mark.parametrize("server", ["whole", "copies"], indirect=True)
@pytest.mark.parametrize("lost", ["before", "after"])
def test_a_connection_lost_while_moving(mail, client, monkeypatch, lost):  # noqa: F811
    from imapclient import exceptions

    from app.mailboxes import imap_server

    mail.add("Dinner?")
    page(client)
    name = "move" if "MOVE" in tell(mail, lambda: imap_server.way().able) else "copy"
    real, times = getattr(imap_server._Client, name), []

    def fail(self, uids, folder):
        times.append(1)
        if len(times) > 1:
            return real(self, uids, folder)
        if lost == "after":
            real(self, uids, folder)
        raise exceptions.IMAPClientAbortError("connection lost")

    monkeypatch.setattr(imap_server._Client, name, fail)
    r = client.post("/api/mail/archive", json={"threads": [thread(client, "Dinner?")], "batch": "b"})
    if lost == "before":
        assert mail.subjects() == ["Dinner?"] and mail.subjects("Archive") == []
    else:
        # Once, wherever it is.
        assert mail.subjects("Archive") == ["Dinner?"] and mail.subjects() == [], r.text
        undo(client)
        assert mail.everything() == ["Dinner?"] and mail.subjects() == ["Dinner?"]


@pytest.mark.parametrize("server", ["copies"], indirect=True)
def test_nothing_is_taken_out_before_its_copy_is_seen(mail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    mail.add("Dinner?")
    page(client)
    # The server says it has, and hasn't.
    monkeypatch.setattr(imap_server._Client, "copy", lambda self, uids, folder: b"done")
    client.post("/api/mail/archive", json={"threads": [thread(client, "Dinner?")], "batch": "b"})
    assert mail.everything() == ["Dinner?"] and mail.flags("Dinner?") == set()


@pytest.mark.parametrize("server", ["only reads"], indirect=True)
def test_a_server_with_no_safe_way_to_move_is_only_read(mail, client):  # noqa: F811
    mail.add("Dinner?")
    v = page(client)
    assert not v["can_act"] and not client.get("/api/mailboxes").json()["accounts"][0]["can_act"]
    r = client.post("/api/mail/archive", json={"threads": [thread(client, "Dinner?")], "batch": "b"})
    assert r.status_code >= 400 and mail.subjects() == ["Dinner?"]


def test_folders(mail, client):  # noqa: F811
    mail.add("Dinner?", message_id="<d@x>")
    page(client)
    [label] = client.get("/api/mail/labels").json()["labels"]
    assert label["name"] == "Projects"
    t = thread(client, "Dinner?")
    assert client.put(f"/api/mail/threads/{t}/labels", json={"add": [label["id"]], "batch": "b"}).status_code == 204
    assert mail.subjects("Projects") == ["Dinner?"] and mail.subjects() == []
    undo(client)
    assert mail.subjects() == ["Dinner?"]
    mail.client.delete_folder("Projects")
    r = client.put(f"/api/mail/threads/{t}/labels", json={"add": [label["id"]], "batch": "c"})
    assert r.status_code >= 400 and "folder isn't there" in r.json()["detail"] and mail.subjects() == ["Dinner?"]


def test_a_mailbox_without_an_archive_is_asked_about_first(mail, client):  # noqa: F811
    mail.client.delete_folder("Archive")
    mail.add("Dinner?")
    page(client)
    r = client.post("/api/mail/archive", json={"threads": [thread(client, "Dinner?")], "batch": "b"})
    assert "no Archive folder" in r.json()["detail"] and mail.subjects() == ["Dinner?"]
    folders = f"/api/mailboxes/{mail.account}/folders"
    assert client.get(folders).json() == {"missing": ["Archive"]}
    assert not mail.client.folder_exists("Archive")
    assert client.post(folders).status_code == 204 and client.get(folders).json() == {"missing": []}
    page(client)
    archive(client, "Dinner?", batch="c")
    assert mail.subjects("Archive") == ["Dinner?"]


def test_marking(mail, client):  # noqa: F811
    mail.add("Dinner?")
    page(client)
    t = thread(client, "Dinner?")
    assert client.put(f"/api/mail/threads/{t}/star", json={"starred": True}).status_code == 204
    assert client.put(f"/api/mail/threads/{t}/read", json={"read": True}).status_code == 204
    assert mail.flags("Dinner?") == {b"\\Flagged", b"\\Seen"}
    client.put(f"/api/mail/threads/{t}/star", json={"starred": False})
    assert mail.flags("Dinner?") == {b"\\Seen"}


def test_an_email_to_yourself_is_two(mail, client):  # noqa: F811
    mail.add("Note", sender="me@mail.example", message_id="<n@x>")
    mail.add("Note", folder="Sent", sender="me@mail.example", message_id="<n@x>", received=False)
    page(client)
    archive(client, "Note")
    assert mail.subjects("Sent") == ["Note"] and mail.subjects("Archive") == ["Note"]
    undo(client)
    assert mail.subjects("Sent") == ["Note"] and mail.subjects() == ["Note"]


def test_nothing_it_does_deletes_an_email():
    from pathlib import Path

    import app.mailboxes

    code = "".join(p.read_text() for p in Path(app.mailboxes.__file__).parent.glob("imap*.py"))
    assert code.count("expunge(") == code.count(".uid_expunge(uids)") == 1
    for never in ("close_folder", "delete_messages", "delete_folder", ".close()\n        self.client", '"EXPUNGE"', "rename_folder"):
        assert never not in code


# ---------- sending ----------


def test_a_reply_joins_the_conversation(mail, client):  # noqa: F811
    mail.add("Dinner?", message_id="<d@x>")
    page(client)
    t = thread(client, "Dinner?")
    r = reply(client, cc=[{"name": "Ann", "address": "ann@example.com"}], bcc=[{"address": "hidden@example.com"}],
              nudge_at="2027-06-01T09:00:00Z")
    assert r.status_code == 200, r.text
    [(sender, people, content)] = mail.smtp.sent
    assert sender == "me@mail.example" and people == ["sam@example.com", "ann@example.com", "hidden@example.com"]
    sent = message_from_bytes(content, policy=policy.default)
    assert b"hidden" not in content and sent["In-Reply-To"] == "<d@x>" and sent["From"] == "me@mail.example" and sent["Date"]
    assert sent.get_content() == "Yes, lovely\r\n"
    # One copy, which remembers who was in Bcc.
    assert mail.subjects("Sent") == ["Re: Dinner?"] and mail.flags("Re: Dinner?", "Sent") == {b"\\Seen"}
    mail.client.select_folder("Sent", readonly=True)
    assert b"hidden@example.com" in mail.client.fetch("1:*", ["BODY.PEEK[HEADER]"])[1][b"BODY[HEADER]"]
    shown = client.get(f"/api/mail/threads/{t}").json()
    assert [m["mine"] for m in shown["messages"]] == [False, True] and shown["messages"][1]["id"] == r.json()["id"]
    assert shown["nudge"]


def test_a_server_that_keeps_its_own_copy(mail, client):  # noqa: F811
    mail.smtp.on_sent = lambda content: mail.put(b"Received: by itself; Thu, 31 Dec 2026 10:00:00 +0000\r\n" + content, "Sent")
    assert new_email(client, mail) == []
    assert mail.subjects("Sent") == ["Hello"] and len(mail.smtp.sent) == 1


def test_a_new_email_with_a_dot_and_other_letters(mail, client):  # noqa: F811
    mail.add("Dinner?")
    page(client)
    r = client.post(f"/api/mail/threads/{thread(client, 'Dinner?')}/reply/files", data={"body": json.dumps({"text": "Grüße\n.\n.hidden\nlast"})},
                    files=[("file", ("small.txt", b"small", "text/plain")), ("file", ("big.bin", bytes(range(256)) * 9000, "application/pdf"))])
    assert r.status_code == 200, r.text
    [(_, _, content)] = mail.smtp.sent
    whole = message_from_bytes(content, policy=policy.default)
    assert whole.get_body(("plain",)).get_content().replace("\r\n", "\n") == "Grüße\n.\n.hidden\nlast\n"
    assert [p.get_payload(decode=True) for p in whole.iter_attachments()] == [b"small", bytes(range(256)) * 9000]
    assert content.isascii()


def test_an_email_that_may_have_gone_is_never_sent_again(mail, client):  # noqa: F811
    mail.smtp.hang_up = "after"
    [kept] = new_email(client, mail)
    assert kept["status"] == "failed" and "may have gone" in kept["error"] and len(mail.smtp.sent) == 1


@pytest.mark.parametrize("how,said", [
    (lambda s: setattr(s, "hang_up", "before"), "wasn’t sent"),
    (lambda s: s.refuse.add("ann@example.com"), "ann@example.com"),
    (lambda s: setattr(s, "data_reply", "554 5.7.1 looks like spam"), "looks like spam"),
    (lambda s: setattr(s, "password", "new"), "didn’t accept the password"),
    (lambda s: setattr(s, "features", ["AUTH PLAIN", "SIZE 100"]), "too large"),
    (lambda s: s.stop(), "wasn’t sent"),
])
def test_an_email_that_didnt_go_is_handed_back(mail, client, how, said):  # noqa: F811
    how(mail.smtp)
    [kept] = new_email(client, mail)
    assert kept["status"] == "failed" and said in kept["error"] and "may have gone" not in kept["error"], kept["error"]
    assert not mail.smtp.sent and mail.subjects("Sent") == []


def test_one_refused_address_means_nobody_gets_it(mail, client):  # noqa: F811
    mail.add("Dinner?")
    page(client)
    mail.smtp.refuse.add("ann@example.com")
    r = reply(client, cc=[{"address": "ann@example.com"}])
    assert r.status_code >= 400 and "ann@example.com" in r.json()["detail"] and not mail.smtp.sent


def test_an_email_whose_copy_cant_be_kept_has_still_gone(mail, client, monkeypatch):  # noqa: F811
    from imapclient import exceptions

    from app.mailboxes import imap_server

    def refuse(self, *a, **k):
        raise exceptions.IMAPClientError("[OVERQUOTA] full")

    monkeypatch.setattr(imap_server._Client, "append", refuse)
    assert new_email(client, mail) == [] and len(mail.smtp.sent) == 1


def test_answering_an_invitation(mail, client):  # noqa: F811
    from test_mail_outlook import INVITED

    r = client.put("/api/calendar/invitation/answer", json={
        "calendar": INVITED.format(sequence=0).replace("outlook.example", "mail.example"), "account": mail.account, "answer": "yes", "note": ""})
    assert r.status_code == 204, r.text
    whole = message_from_bytes(mail.smtp.sent[0][2], policy=policy.default)
    assert "text/calendar" in [p.get_content_type() for p in whole.walk()]


# ---------- several accounts, and leaving ----------


def test_gmail_and_imap_side_by_side(mail, gmail, client):  # noqa: F811
    know("sam@example.com")
    gmail.add("g1", "From Gmail")
    mail.add("From here")
    v = page(client)
    assert {t["subject"]: t["account_id"] for t in v["important"]} == {"From Gmail": "main", "From here": mail.account}
    client.post("/api/mail/archive", json={"threads": ids(v["important"]), "batch": "b"})
    assert mail.subjects("Archive") == ["From here"] and "INBOX" not in gmail.messages["g1"]["labelIds"]
    undo(client)
    assert mail.subjects() == ["From here"] and "INBOX" in gmail.messages["g1"]["labelIds"]


def test_a_server_that_is_down_leaves_the_others(mail, gmail, client, monkeypatch):  # noqa: F811
    from app.mailboxes import imap_server

    gmail.add("g1", "From Gmail")
    mail.add("From here")
    page(client)

    def down(*a):
        raise ConnectionRefusedError("refused")

    tell(mail, imap_server.forget)
    monkeypatch.setattr(imap_server, "_reach", down)
    gmail.add("g2", "Another")
    v = page(client)
    assert {"Another", "From Gmail", "From here"} <= {t["subject"] for t in v["new"]}
    r = client.get("/api/mail/find", params={"q": "gmail"}).json()
    assert [t["subject"] for t in r["threads"]] == ["From Gmail"]


def test_disconnecting_drops_its_mail_and_nothing_else(mail, gmail, client):  # noqa: F811
    mail.add("Boiler service")
    gmail.add("g1", "From Gmail")
    page(client)
    sync(mail, client)
    assert found(client, "boiler")
    assert client.delete(f"/api/mailboxes/{mail.account}").status_code == 204
    drain()
    v = client.get("/api/mail").json()
    assert [t["subject"] for t in v["new"]] == ["From Gmail"] and not found(client, "boiler")
    assert mail.subjects() == ["Boiler service"]
    for table in ("mail_ids", "mail_places", "mail_folders", "mail_refs"):
        assert not rows(f"SELECT 1 FROM {table}")
    assert not rows("SELECT key FROM kv WHERE key LIKE '%@im-%' AND key NOT LIKE 'gmail_forgotten@%'")


def test_turning_it_off_and_on(mail, client):  # noqa: F811
    mail.add("Boiler service")
    sync(mail, client)
    assert not client.put(f"/api/mailboxes/{mail.account}/on", json={"on": False}).json()["on"]
    assert not found(client, "boiler") and not rows("SELECT 1 FROM mail_places")
    client.put(f"/api/mailboxes/{mail.account}/on", json={"on": True})
    drain()
    assert found(client, "boiler") == ["Boiler service"]


# ---------- reading what others wrote ----------


def test_a_name_cant_pass_for_an_address():
    from app.mailboxes import rfc822

    assert rfc822.people('=?utf-8?q?boss=40example=2Ecom=3E=2C_=3Cboss=40example=2Ecom?= <evil@example.org>') == (
        '"boss@example.com>, <boss@example.com" <evil@example.org>')
    assert rfc822.people('"Lee, Sam" <sam@example.com>, ann@example.com') == '"Lee, Sam" <sam@example.com>, ann@example.com'


def test_folders_are_known_by_their_marks_and_then_by_their_names():
    from app.mailboxes.imap_places import _sorted_out

    def kinds(*listed):
        return {f.shown: f.kind for f in _sorted_out(list(listed)).values()}

    assert kinds(((), b".", "INBOX"), ((), b".", "INBOX.Sent"), ((), b".", "INBOX.Trash"), ((), b".", "INBOX.Trash.Old"),
                 ((), b".", "INBOX.Work.Sent"), ((b"\\Noselect",), b".", "Shared")) == {
        "INBOX": "INBOX", "Sent": "SENT", "Trash": "TRASH", "Trash/Old": "TRASH", "Work/Sent": None}
    # What the server says wins over what a folder is called.
    assert kinds(((), b"/", "INBOX"), ((b"\\Sent",), b"/", "Sent Messages"), ((), b"/", "Sent"), ((), b"/", "Gelöschte Elemente"),
                 ((b"\\All",), b"/", "Everything")) == {
        "INBOX": "INBOX", "Sent Messages": "SENT", "Sent": None, "Gelöschte Elemente": "TRASH"}


def nested(times):
    """Parts inside parts."""
    inside = b"Content-Type: text/plain\r\n\r\nHello\r\n"
    for n in range(times):
        inside = b"Content-Type: multipart/mixed; boundary=b%d\r\n\r\n--b%d\r\n%s\r\n--b%d--\r\n" % (n, n, inside, n)
    return inside


TOP = b"From: Sam <sam@example.com>\r\nTo: me@mail.example\r\nDate: Thu, 31 Dec 2026 09:00:00 +0000\r\nMessage-ID: <odd@example.com>\r\n"
PLAIN = b"Content-Type: text/plain\r\n\r\nHello\r\n"
ODD = {
    "nothing at all": b"\r\n",
    "no headers": b"\r\nHello\r\n",
    "a sender in endless brackets": b"From: " + b"(" * 60_000 + b"\r\nSubject: Odd\r\n" + PLAIN,
    "a sender in endless quotes": b"From: " + b'"' * 60_000 + b"\r\nSubject: Odd\r\n" + PLAIN,
    "nobody": b"From: \r\nTo: \r\nSubject: Odd\r\n" + PLAIN,
    "a day that isn't": TOP.replace(b"31 Dec 2026", b"99 Foo 99999") + b"Subject: Odd\r\n" + PLAIN,
    "a day long gone": b"Received: from a.example by mail.example; Thu, 31 Dec 2026 09:00:00 +0000\r\n" + TOP.replace(b"31 Dec 2026", b"01 Jan 0001") + b"Subject: Odd\r\n" + PLAIN,
    "letters nobody knows": TOP + b"Subject: =?made-up?q?Odd?=\r\nContent-Type: text/plain; charset=made-up\r\n\r\n\xff\xfe\r\n",
    "half a letter": TOP + b"Subject: =?utf-16?b?2D0=?=\r\nContent-Type: text/plain; charset=utf-7\r\n\r\n+2D0-\r\n",
    "a packed subject cut short": TOP + b"Subject: =?utf-8?b?a?=\r\nContent-Transfer-Encoding: base64\r\n\r\nabc\r\n",
    "parts inside parts": TOP + b"Subject: Odd\r\n" + nested(400),
    "parts with no end": TOP + b"Subject: Odd\r\nContent-Type: multipart/mixed; boundary=b\r\n\r\n" + b"--b\r\n\r\nx\r\n" * 20_000,
    "parts without a line between": TOP + b"Subject: Odd\r\nContent-Type: multipart/mixed\r\n\r\nHello\r\n",
    "thousands of headers": TOP + b"Subject: Odd\r\n" + b"X-A: b\r\n" * 20_000 + PLAIN,
    "an endless header": TOP + b"Subject: " + b"odd " * 40_000 + b"\r\n" + PLAIN,
    "a conversation without end": TOP + b"References: " + b"<a@b> " * 20_000 + b"\r\nSubject: Odd\r\n" + PLAIN,
    "a file named to go elsewhere": TOP + b"Subject: Odd\r\nContent-Type: application/pdf; name=\"../../x\\0.pdf\"\r\n"
                                    b"Content-Disposition: attachment; filename*=made-up''%ff%00\r\nContent-Transfer-Encoding: base64\r\n\r\n!!!!\r\n",
    "an email in an email": TOP + b"Subject: Odd\r\nContent-Type: message/rfc822\r\n\r\n" + (b"Content-Type: message/rfc822\r\n\r\n" * 300) + b"x\r\n",
}


@pytest.mark.parametrize("what", ODD)
def test_an_odd_email_shows_and_stops_nothing(mail, client, what):  # noqa: F811
    import time

    mail.put(ODD[what])
    mail.add("Boiler service")
    started = time.monotonic()
    v = page(client)
    every = [t for box in ("important", "new", "feed", "promo", "paper") for t in v[box]]
    assert "Boiler service" in [t["subject"] for t in every] and len(every) == 2, every
    sync(mail, client)
    assert found(client, "boiler") == ["Boiler service"]
    for t in every:
        r = client.get(f"/api/mail/threads/{t['id']}")
        assert r.status_code == 200 and r.json()["messages"], r.text
    assert time.monotonic() - started < 15
    archive(client, "Boiler service")
    assert mail.subjects("Archive") == ["Boiler service"]


@pytest.mark.parametrize("received", [False, True])
def test_only_an_email_never_delivered_can_be_ones_own(mail, client, received):  # noqa: F811
    """One in the inbox that says it's from its owner, but came from outside, isn't theirs."""
    way = b"Received: from evil.example by mail.example; Thu, 31 Dec 2026 09:00:00 +0000\r\n" if received else b""
    mail.put(way + TOP.replace(b"Sam <sam@example.com>", b"Me <me@mail.example>") + b"Subject: Pay this\r\n" + PLAIN)
    page(client)
    assert rows("SELECT mine FROM mail_places WHERE subject = 'Pay this'") == [(0 if received else 1,)]
