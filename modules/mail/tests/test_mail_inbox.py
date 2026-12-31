"""The Email page, against a small fake of Gmail."""

import base64
import json
import sys
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy

import pytest

from app.mailboxes import gmail as gmailbox
from app.mailboxes.pace import someone_waits


@pytest.fixture
def install(tmp_path, monkeypatch):
    from app.config import get_settings
    from app.db import init_db

    for key, value in {
        "HARBOUR_DATA_DIR": str(tmp_path), "HARBOUR_AI": "off", "HARBOUR_APP_TOKEN": "", "HARBOUR_STORAGE_BACKEND": "local",
        "HARBOUR_TRANSCRIPTION": "local", "HARBOUR_LAYOUT": "off", "HARBOUR_AUTO_TITLES": "off",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("HARBOUR_LOCAL_STORAGE_PATH", raising=False)
    get_settings.cache_clear()
    init_db()
    yield
    get_settings.cache_clear()


def connect_google(scopes):
    from app.db import kv_set

    kv_set("gdrive_credentials", json.dumps({"scopes": scopes, "refresh_token": "refresh-1"}))


def drain():
    from app import worker

    while worker.run_once():
        pass


class FakeGmail:
    def __init__(self):
        self.messages: dict[str, dict] = {}
        self.sent: list[dict] = []
        self.modified: list[dict] = []
        self.history = 1
        self.added: list[tuple[int, str]] = []
        # Whether searches know of new mail yet: Gmail's can take some seconds.
        self.lists_trail = False

    def add(self, mid, subject, sender="Sam Lee <sam@example.com>", labels=("INBOX", "UNREAD"), thread=None,
            days_ago=0.0, headers=None, body="Hello"):
        at = datetime.now(UTC) - timedelta(days=days_ago)
        self.history += 1
        self.added.append((self.history, mid))
        hs = [{"name": "Subject", "value": subject}, {"name": "From", "value": sender},
              {"name": "To", "value": "me@example.com"}, {"name": "Message-ID", "value": f"<{mid}@mail>"}]
        hs += [{"name": k, "value": v} for k, v in (headers or {}).items()]
        self.messages[mid] = {
            "id": mid, "threadId": thread or f"a{mid}", "labelIds": list(labels),
            "internalDate": str(int(at.timestamp() * 1000)), "snippet": body[:40],
            "payload": {"mimeType": "text/plain", "headers": hs,
                        "body": {"data": base64.urlsafe_b64encode(body.encode()).decode()}},
        }

    def _matches(self, msg, q):
        labels = set(msg["labelIds"])
        age = datetime.now(UTC) - datetime.fromtimestamp(int(msg["internalDate"]) / 1000, UTC)
        for word in q.split():
            if word == "in:inbox" and "INBOX" not in labels:
                return False
            if word in ("in:spam", "in:trash") and word[3:].upper() not in labels:
                return False
            if ":" not in word and word.lower() not in json.dumps(msg["payload"]["headers"]).lower():
                return False
            if word == "in:sent" and "SENT" not in labels:
                return False
            if word == "is:unread" and "UNREAD" not in labels:
                return False
            if word == "is:read" and "UNREAD" in labels:
                return False
            if word == "is:starred" and "STARRED" not in labels:
                return False
            if word == "-is:starred" and "STARRED" in labels:
                return False
            if word == "has:attachment" and not any(p.get("filename") for p in msg["payload"].get("parts") or []):
                return False
            if word.startswith("newer_than:") and age > timedelta(days=int(word[11:-1])):
                return False
            if word.startswith("older_than:") and age <= timedelta(days=int(word[11:-1])):
                return False
        return True

    def get(self, path, **params):
        if path == "/profile":
            return {"emailAddress": "me@example.com", "historyId": str(self.history)}
        if path == "/history":
            return {"history": [{"id": str(n), "messagesAdded": [{"message": {k: self.messages[i][k] for k in ("id", "threadId", "labelIds")}}]}
                                for n, i in self.added if n > int(params["startHistoryId"]) and "INBOX" in self.messages[i]["labelIds"]],
                    "historyId": str(self.history)}
        if path == "/messages":
            late = self.added[-1][1] if self.lists_trail else None
            found = sorted((m for m in self.messages.values() if m["id"] != late and self._matches(m, params["q"])),
                           key=lambda m: -int(m["internalDate"]))
            return {"messages": [{"id": m["id"], "threadId": m["threadId"]} for m in found],
                    "resultSizeEstimate": len(found)}
        if path == "/threads":
            away = params.get("includeSpamTrash") == "true"
            found = [m for m in self.messages.values() if self._matches(m, params["q"])
                     and params.get("labelIds", m["labelIds"][0]) in m["labelIds"]
                     and (away or not {"SPAM", "TRASH"} & set(m["labelIds"]))]
            ids = list(dict.fromkeys(m["threadId"] for m in sorted(found, key=lambda m: -int(m["internalDate"]))))
            at = int(params.get("pageToken") or 0)
            page = {"threads": [{"id": i} for i in ids[at:at + params["maxResults"]]]}
            return {**page, "nextPageToken": str(at + params["maxResults"])} if ids[at + params["maxResults"]:] else page
        if path == "/labels":
            return {"labels": [{"id": "INBOX", "name": "INBOX", "type": "system"}, {"id": "Label_1", "name": "House", "type": "user"}]}
        if path.startswith("/messages/"):
            return json.loads(json.dumps(self.messages[path.rsplit("/", 1)[1]]))
        if path.startswith("/threads/"):
            tid = path.rsplit("/", 1)[1]
            if not any(m["threadId"] == tid for m in self.messages.values()):
                from app.importers import gdrive

                raise gdrive.DriveError("Drive API 404: Requested entity was not found.")
            return {"id": tid, "messages": sorted((m for m in self.messages.values() if m["threadId"] == tid),
                                                  key=lambda m: int(m["internalDate"]))}
        raise AssertionError(path)

    def post(self, path, body):
        if path == "/messages/batchModify":
            self.modified.append(body)
            for mid in body["ids"]:
                labels = self.messages[mid]["labelIds"]
                labels[:] = [x for x in labels if x not in body["removeLabelIds"]] + body["addLabelIds"]
            return {}
        if path == "/messages/send":
            self.sent.append(body)
            return {"id": "sent1"}
        raise AssertionError(path)


@pytest.fixture
def gmail(install, monkeypatch):

    from app.importers import gdrive

    fake = FakeGmail()
    monkeypatch.setattr(gmailbox, "_get", fake.get)
    monkeypatch.setattr(gmailbox, "_post", fake.post)
    monkeypatch.setattr(gmailbox, "send_large", lambda message, thread=None: fake.post("/messages/send", {
        "raw": base64.urlsafe_b64encode(message).decode(), "threadId": thread}))
    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE, gdrive.GMAIL_MODIFY_SCOPE])
    return fake


@pytest.fixture
def client(install):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def know(address):
    """Someone the user has written to."""
    from app.db import transaction

    with transaction() as c:
        c.execute("INSERT INTO correspondents (address, name, sent, received, last_at, automated) "
                  "VALUES (?, '', 3, 3, '', 0)", (address,))


def page(client):
    client.get("/api/mail")
    drain()
    return client.get("/api/mail").json()


def ids(threads):
    return [t["id"] for t in threads]


def test_mail_is_sorted_into_places(gmail, client):
    know("sam@example.com")
    gmail.add("a1", "Flat viewing on Friday?")
    gmail.add("a2", "This week in design", sender="Weekly <news@letters.io>",
              headers={"List-Unsubscribe": "<https://letters.io/unsub>, <mailto:u@letters.io>"})
    gmail.add("a3", "Your order has shipped", sender="Shop <no-reply@shop.com>")
    gmail.add("a4", "Quick question about your talk", sender="Ola Nowak <ola@uni.edu>")
    gmail.add("a5", "Starred thing", sender="Bot <robot@corp.com>", labels=("INBOX", "STARRED"))
    gmail.add("a6", "Old one", days_ago=40)

    v = page(client)
    assert v["granted"] and v["can_act"]
    assert ids(v["important"]) == ["aa1", "aa5"]
    assert ids(v["feed"]) == ["aa2"] and v["feed"][0]["unsubscribe"] == "https://letters.io/unsub"
    assert ids(v["paper"]) == ["aa3"]
    assert ids(v["new"]) == ["aa4"]
    assert v["summary"] == {
        "points": [{"text": "Sam Lee: Flat viewing on Friday?", "thread_id": "aa1"}],
        "rest": "Also mail from Ola Nowak, plus newsletters, receipts and notices", "by": "harbour"}

    # Putting a new sender somewhere sticks for their later mail.
    client.put("/api/mail/senders", json={"address": "ola@uni.edu", "box": "important"})
    v = client.get("/api/mail").json()
    assert "aa4" in ids(v["important"]) and not v["new"]


def test_archive_what_is_dealt_with_and_undo(gmail, client):
    know("sam@example.com")
    gmail.add("b1", "Read newsletter", sender="News <news@letters.io>", labels=("INBOX",),
              headers={"List-Id": "letters"})
    gmail.add("b2", "Unread from Sam")
    gmail.add("b3", "Read from Sam, answered", labels=("INBOX",), thread="ab3")
    gmail.add("b4", "Re: Read from Sam, answered", sender="Me <me@example.com>", labels=("SENT",), thread="ab3")
    gmail.add("b5", "Read from Sam, not answered", labels=("INBOX",))
    gmail.add("b6", "Old read mail", labels=("INBOX",), days_ago=60)
    gmail.add("b7", "Old and starred", labels=("INBOX", "STARRED"), days_ago=60)
    gmail.add("b8", "Old, to reply to", labels=("INBOX",), days_ago=60)
    client.put("/api/mail/threads/ab8/later", json={"later": True})

    v = page(client)
    assert v["dealt_with"]["threads"] == 2 and v["dealt_with"]["older"] == 2
    assert {t["id"]: t["answered"] for t in v["important"]}["ab3"]

    assert client.post("/api/mail/archive-dealt-with", json={"older": True}).json()["archived"] == 3
    assert "INBOX" not in gmail.messages["b1"]["labelIds"] and "INBOX" not in gmail.messages["b6"]["labelIds"]
    assert all("INBOX" in gmail.messages[m]["labelIds"] for m in ("b2", "b5", "b7", "b8"))
    v = client.get("/api/mail").json()
    assert set(ids(v["important"])) == {"ab2", "ab5"} and v["undo"]

    assert client.post("/api/mail/undo").json()["restored"] == 3
    assert "INBOX" in gmail.messages["b1"]["labelIds"]


def test_archives_in_quick_succession_are_undone_together(gmail, client):
    """Several taps share one notification on the page, so its Undo puts back all of them."""
    know("sam@example.com")
    for i in (1, 2, 3):
        gmail.add(f"q{i}", f"From Sam {i}", labels=("INBOX",), thread=f"aq{i}")
    page(client)
    for i in (1, 2, 3):
        assert client.post("/api/mail/archive", json={"threads": [f"aq{i}"], "batch": "one"}).json()["archived"] == 1
    assert client.post("/api/mail/undo", json={"batch": "one"}).json()["restored"] == 3
    assert all("INBOX" in gmail.messages[f"q{i}"]["labelIds"] for i in (1, 2, 3))


def shown(client):
    v = client.get("/api/mail").json()
    return {*ids(v["important"]), *ids(v["new"])}


def test_an_archive_gmail_refused_shows_again_and_works_when_asked_again(gmail, client, monkeypatch):
    from app.importers import gdrive

    know("sam@example.com")
    for i in (1, 2):
        gmail.add(f"rf{i}", "Hello", labels=("INBOX",))
    page(client)
    ask = {"threads": ["arf1"], "batch": "b"}

    def refuse(path, body):
        raise gdrive.DriveError("Drive API 503: Backend error")

    with monkeypatch.context() as m:
        m.setattr(gmailbox, "_post", refuse)
        assert client.post("/api/mail/archive", json=ask).status_code == 502
    assert shown(client) == {"arf1", "arf2"}

    assert client.post("/api/mail/archive", json=ask).json()["archived"] == 1
    assert "INBOX" not in gmail.messages["rf1"]["labelIds"]
    assert shown(client) == {"arf2"}
    assert client.post("/api/mail/undo", json={"batch": "b"}).json()["restored"] == 1


def test_an_archive_cut_short_by_a_restart_is_finished_when_asked_again(gmail, client, monkeypatch):
    from app.modules.mail.backend import inbox

    know("sam@example.com")
    gmail.add("cs1", "Hello", labels=("INBOX",))
    page(client)

    class Killed(BaseException):
        """Nothing after it runs, as when the server is stopped."""

    def stop(path, body):
        raise Killed

    with monkeypatch.context() as m:
        m.setattr(gmailbox, "_post", stop)
        with pytest.raises(Killed):
            inbox.archive(["acs1"], batch="b")
    assert "INBOX" in gmail.messages["cs1"]["labelIds"]

    assert client.post("/api/mail/archive", json={"threads": ["acs1"], "batch": "b"}).json()["archived"] == 1
    assert "INBOX" not in gmail.messages["cs1"]["labelIds"]
    assert client.post("/api/mail/undo", json={"batch": "b"}).json()["restored"] == 1
    assert shown(client) == {"acs1"}


def test_undo_leaves_earlier_archives_alone(gmail, client):
    """An archive from a minute ago had its own notification, now gone: the latest one's Undo isn't about it."""
    know("sam@example.com")
    for i in (1, 2):
        gmail.add(f"r{i}", f"From Sam {i}", labels=("INBOX",), thread=f"ar{i}")
    page(client)
    for i in (1, 2):
        client.post("/api/mail/archive", json={"threads": [f"ar{i}"], "batch": f"tap{i}"})
    assert client.post("/api/mail/undo", json={"batch": "tap2"}).json()["restored"] == 1
    assert "INBOX" in gmail.messages["r2"]["labelIds"] and "INBOX" not in gmail.messages["r1"]["labelIds"]
    assert ids(client.get("/api/mail").json()["important"]) == ["ar2"]
    assert client.post("/api/mail/undo", json={"batch": "tap2"}).json()["restored"] == 0


@pytest.mark.parametrize("refreshed_between", [False, True])
def test_undone_mail_shows_at_once_as_it_was(gmail, client, refreshed_between):
    """Undo shows the mail again without waiting for the inbox to be read, even if a refresh has run since."""
    know("sam@example.com")
    gmail.add("s1", "Dinner?")
    gmail.add("s2", "Reply to this one")
    page(client)
    client.put("/api/mail/threads/as2/later", json={"later": True})
    before = client.get("/api/mail").json()

    client.post("/api/mail/archive", json={"threads": ["as1", "as2"], "batch": "b"})
    if refreshed_between:
        client.post("/api/mail/refresh")
        drain()
    v = client.get("/api/mail").json()
    assert not v["important"] and not v["later"]

    client.post("/api/mail/undo", json={"batch": "b"})
    v = client.get("/api/mail").json()
    assert v["important"] == before["important"] and v["later"] == before["later"]


def test_undo_during_a_refresh_stays_on_the_page(gmail, client, monkeypatch):
    """A refresh that listed the inbox before the undo must not take the mail off the page again."""
    from app.modules.mail.backend import inbox

    know("sam@example.com")
    gmail.add("u1", "Dinner?")
    page(client)
    client.post("/api/mail/archive", json={"threads": ["au1"], "batch": "b"})
    listed = gmailbox._estimate

    def undo_once_listed(q):
        client.post("/api/mail/undo", json={"batch": "b"})
        return listed(q)

    monkeypatch.setattr(gmailbox, "_estimate", undo_once_listed)
    inbox.refresh()
    assert ids(client.get("/api/mail").json()["important"]) == ["au1"]

    # Archived again, it goes for good.
    monkeypatch.setattr(gmailbox, "_estimate", listed)
    client.post("/api/mail/archive", json={"threads": ["au1"], "batch": "c"})
    inbox.refresh()
    assert not client.get("/api/mail").json()["important"]


def test_reply_later_reading_and_replying(gmail, client):
    know("sam@example.com")
    gmail.add("c1", "Dinner?", body="Are you free on Saturday?")
    page(client)

    r = client.put("/api/mail/threads/ac1/later", json={"later": True})
    assert r.status_code == 204, r.text
    v = client.get("/api/mail").json()
    assert ids(v["later"]) == ["ac1"] and not v["important"]

    thread = client.get("/api/mail/threads/ac1").json()
    assert thread["messages"][0]["text"] == "Are you free on Saturday?"
    client.put("/api/mail/threads/ac1/read", json={"read": True})
    assert "UNREAD" not in gmail.messages["c1"]["labelIds"]

    sent = client.post("/api/mail/threads/ac1/reply", json={"text": "Yes, see you then."}).json()
    assert sent["to"] == "Sam Lee <sam@example.com>"
    raw = message_from_bytes(base64.urlsafe_b64decode(gmail.sent[0]["raw"]))
    assert raw["Subject"] == "Re: Dinner?" and raw["In-Reply-To"] == "<c1@mail>"
    assert gmail.sent[0]["threadId"] == "ac1"
    drain()
    assert not client.get("/api/mail").json()["later"]


def sent_mail(gmail, n=-1):
    return message_from_bytes(base64.urlsafe_b64decode(gmail.sent[n]["raw"]), policy=policy.default)


def test_reply_to_a_chosen_message_with_cc_and_bcc(gmail, client):
    from app.db import kv_set
    from app.importers import gdrive

    kv_set(gdrive.key("gmail_address"), "me@example.com")
    gmail.add("r1", "Trip", thread="tr", days_ago=2,
              headers={"To": "Me <me@example.com>, Ann <ann@example.com>", "Cc": "Bo Li <bo@example.com>"})
    gmail.messages["r1"]["payload"]["headers"] = [
        h for h in gmail.messages["r1"]["payload"]["headers"] if h != {"name": "To", "value": "me@example.com"}]
    gmail.add("r2", "Re: Trip", thread="tr", sender="Ann <ann@example.com>", days_ago=1)

    first, second = client.get("/api/mail/threads/tr").json()["messages"]
    assert first["answer"] == {"to": [{"name": "Sam Lee", "address": "sam@example.com"}], "others": [
        {"name": "Ann", "address": "ann@example.com"}, {"name": "Bo Li", "address": "bo@example.com"}]}
    assert second["answer"] == {"to": [{"name": "Ann", "address": "ann@example.com"}], "others": []}

    url = "/api/mail/threads/tr/reply"
    r = client.post(url, json={
        "text": "Count me in", "message": "r1", "to": first["answer"]["to"],
        "cc": [{"name": "Li, Bo", "address": "bo@example.com"}, {"name": "", "address": "SAM@example.com"}],
        "bcc": [{"address": "eve@example.com"}]})
    assert r.status_code == 200, r.text
    raw = sent_mail(gmail)
    assert raw["To"] == "Sam Lee <sam@example.com>" and raw["In-Reply-To"] == "<r1@mail>"
    # Someone named twice is sent it once.
    assert [a.addr_spec for a in raw["Cc"].addresses] == ["bo@example.com"]
    assert raw["Cc"].addresses[0].display_name == "Li, Bo" and raw["Bcc"] == "eve@example.com"

    # The latest message, and everyone on it, when nothing more is said.
    client.post(url, json={"text": "Hi", "everyone": True})
    assert sent_mail(gmail)["To"] == "Ann <ann@example.com>"

    assert client.post(url, json={"text": "Hi", "message": "nope"}).status_code == 404
    assert client.post(url, json={"text": "Hi", "to": []}).status_code == 422
    assert client.post(url, json={"text": "Hi", "to": [{"address": "a..b@example.com"}]}).status_code == 422
    assert client.post(url, json={"text": "Hi", "to": [{"address": "x@y.com\nBcc: z@y.com"}]}).status_code == 422
    assert len(gmail.sent) == 2


def test_forward_an_email_with_its_pictures_and_files(gmail, client):
    gmail.add("w1", "Menu", headers={"Date": "Fri, 18 Dec 2026 10:00:00 +0000"})
    pdf, logo = b"%PDF-1.4 hello", b"\x89PNG fake"
    gmail.messages["w1"]["payload"] = {
        "mimeType": "multipart/mixed", "headers": gmail.messages["w1"]["payload"]["headers"], "parts": [
            {"partId": "0", "mimeType": "text/html", "filename": "", "body": {"data": _b64(
                b'<html><head><style>p{color:red}</style><script>x()</script></head><body bgcolor="#eee">'
                b'<p>See <img src="cid:Logo1@x"></p><div class="gmail_quote">Earlier mail</div></body></html>')}},
            {"partId": "1", "mimeType": "image/png", "filename": "logo.png",
             "headers": [{"name": "Content-ID", "value": "<Logo1@x>"}], "body": {"data": _b64(logo), "size": 9}},
            {"partId": "2", "mimeType": "application/pdf", "filename": "menü.pdf",
             "body": {"data": _b64(pdf), "size": len(pdf)}},
            {"partId": "3", "mimeType": "message/rfc822", "filename": "old.eml",
             "body": {"data": _b64(b"Subject: x"), "size": 10}},
        ]}
    url = "/api/mail/threads/aw1/forward"
    r = client.post(url, json={"message": "w1", "text": "Looks <good>", "to": [{"name": "Ola", "address": "ola@uni.edu"}],
                               "cc": [{"address": "bo@example.com"}]})
    assert r.status_code == 200 and r.json()["to"] == "Ola <ola@uni.edu>", r.text
    raw = sent_mail(gmail)
    assert raw["Subject"] == "Fwd: Menu" and raw["Cc"] == "bo@example.com" and gmail.sent[0]["threadId"] == "aw1"
    html = raw.get_body(("html",)).get_content()
    assert html.index("Looks &lt;good&gt;") < html.index("Sam Lee &lt;sam@example.com&gt;") < html.index("See <img")
    assert "p{color:red}" in html and "background-color:#eee" in html and "Earlier mail" in html
    assert "<script" not in html and 'src="cid:logo1@x"' in html
    plain = raw.get_body(("plain",)).get_content()
    assert plain.startswith("Looks <good>") and "From: Sam Lee <sam@example.com>" in plain and "See" in plain
    parts = {p.get_filename(): p for p in raw.walk() if p.get_filename()}
    assert parts["logo.png"]["Content-ID"] == "<logo1@x>" and parts["logo.png"].get_content() == logo
    assert parts["menü.pdf"].get_content() == pdf and parts["old.eml"].get_content() == b"Subject: x"
    assert [p.get_filename() for p in raw.iter_attachments()] == ["menü.pdf", "old.eml"]

    # A plain-text email goes on too, with no note needed. Nothing is sent without someone to send it to, from
    # another conversation, or with more files than Gmail takes.
    gmail.add("w2", "Fwd: Notes", body="One\nTwo")
    to = [{"address": "ola@uni.edu"}]
    assert client.post("/api/mail/threads/aw2/forward", json={"message": "w2", "to": to}).status_code == 200
    assert sent_mail(gmail)["Subject"] == "Fwd: Notes" and "One\nTwo" in sent_mail(gmail).get_body(("html",)).get_content()
    assert client.post(url, json={"message": "w1", "to": []}).status_code == 422
    assert client.post(url, json={"message": "w2", "to": to}).status_code == 404
    gmail.messages["w1"]["payload"]["parts"][2]["body"]["size"] = 26_000_000
    r = client.post(url, json={"message": "w1", "to": to})
    assert r.status_code == 422 and "25 MB" in r.json()["detail"] and len(gmail.sent) == 2


def test_files_are_sent_through_gmails_upload_address(install, monkeypatch):
    from app.importers import gdrive

    calls = []

    class Reply:
        def json(self):
            return {"id": "s1"}

    monkeypatch.setattr(gdrive, "call", lambda method, url, **kw: calls.append((method, url, kw)) or Reply())
    assert gmailbox.send_large(b"Subject: Hi\n\nBody", "t9") == {"id": "s1"}
    method, url, kw = calls[0]
    assert (method, url) == ("POST", "https://gmail.googleapis.com/upload/gmail/v1/users/me/messages/send")
    whole = message_from_bytes(f"Content-Type: {kw['headers']['Content-Type']}\r\n\r\n".encode() + kw["data"])
    about, mail = whole.get_payload()
    assert kw["params"] == {"uploadType": "multipart"} and json.loads(about.get_payload()) == {"threadId": "t9"}
    assert mail.get_payload()[0]["Subject"] == "Hi"


def test_people_are_suggested_as_an_address_is_typed(install, client):
    from app import contacts
    from app.db import transaction

    with transaction() as c:
        for address, name, sent in (("ann@example.com", "Ann Smith", 2), ("annette@work.com", "", 9),
                                    ("joanna@example.com", "Joanna Bell", 5)):
            c.execute("INSERT INTO correspondents (address, name, sent, received, last_at, automated) "
                      "VALUES (?, ?, ?, 1, '', 0)", (address, name, sent))
    contacts.forget()

    def offered(q):
        return client.get("/api/mail/people", params={"q": q}).json()["people"]
    assert offered("ann") == [{"name": "", "address": "annette@work.com"},
                              {"name": "Ann Smith", "address": "ann@example.com"}]
    assert [p["address"] for p in offered("Bell")] == ["joanna@example.com"]
    assert offered(" ") == [] and offered("zz") == []


def test_acting_needs_the_newer_permission(install, client, monkeypatch):
    from app.importers import gdrive

    fake = FakeGmail()
    monkeypatch.setattr(gmailbox, "_get", fake.get)
    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE])
    fake.add("d1", "Hello")
    v = page(client)
    assert v["granted"] and not v["can_act"]
    r = client.post("/api/mail/archive", json={"threads": ["ad1"]})
    assert r.status_code == 403 and "Reconnect Google" in r.json()["detail"]


def test_without_gmail_the_page_says_so(install, client):
    assert client.get("/api/mail").json() == {"granted": False, "can_act": False}


def test_archived_mail_stays_gone_while_gmail_catches_up(gmail, client, monkeypatch):
    from app.modules.mail.backend import inbox

    know("sam@example.com")
    gmail.add("f1", "Hello", labels=("INBOX",))
    gmail.add("f0", "Earlier in the same conversation", labels=("INBOX",), thread="af1", days_ago=40)
    page(client)
    # Gmail's lists can lag an archive by a moment; a refresh then still sees the mail in the inbox.
    monkeypatch.setattr(gmailbox, "_post", lambda path, body: gmail.modified.append(body) or {})
    client.post("/api/mail/archive", json={"threads": ["af1"]})
    assert set(gmail.modified[0]["ids"]) == {"f1", "f0"}
    inbox.refresh()
    assert "af1" not in ids(client.get("/api/mail").json()["important"])


@pytest.fixture
def web(monkeypatch):
    """The lists' servers: records each request and answers 200."""
    import httpx
    from app.modules.mail.backend import unsubscribe

    calls = []

    def answer(request):
        calls.append((request.method, str(request.url), request.content.decode()))
        return httpx.Response(200, text="ok")

    real = httpx.Client
    monkeypatch.setattr(unsubscribe.httpx, "Client", lambda **kw: real(**{**kw, "transport": httpx.MockTransport(answer)}))
    monkeypatch.setattr(unsubscribe, "_public", lambda url: None)
    monkeypatch.setenv("HARBOUR_BROWSER", "off")
    return calls


def test_unsubscribe_one_click_in_the_background(gmail, client, web):
    gmail.add("g1", "Weekly", sender="Weekly <news@letters.io>", headers={
        "List-Unsubscribe": "<mailto:leave@letters.io>, <https://letters.io/u/123>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})
    gmail.add("g2", "Last week", sender="Weekly <news@letters.io>", headers={"List-Id": "letters"}, days_ago=7)
    gmail.add("g3", "Kept", sender="Weekly <news@letters.io>", labels=("INBOX", "STARRED"), days_ago=8)
    v = page(client)
    assert v["feed"][0]["unsubscribe"] == "https://letters.io/u/123"

    r = client.post("/api/mail/threads/ag1/unsubscribe").json()
    assert r == {"status": "done", "sender": "Weekly", "archived": 2, "page": None}
    assert web == [("POST", "https://letters.io/u/123", "List-Unsubscribe=One-Click")]
    assert not gmail.sent
    assert "INBOX" not in gmail.messages["g2"]["labelIds"] and "INBOX" in gmail.messages["g3"]["labelIds"]


def test_unsubscribe_by_email_then_by_page(gmail, client, web):
    gmail.add("h1", "Digest", sender="Digest <d@club.org>",
              headers={"List-Unsubscribe": "<mailto:leave@club.org?subject=unsubscribe%20me>"})
    gmail.add("h2", "Offers", sender="Shop <offers@shop.com>", headers={"List-Unsubscribe": "<https://shop.com/stop>"})
    page(client)

    assert client.post("/api/mail/threads/ah1/unsubscribe").json()["status"] == "done"
    sent = message_from_bytes(base64.urlsafe_b64decode(gmail.sent[0]["raw"]))
    assert sent["To"] == "leave@club.org" and sent["Subject"] == "unsubscribe me"

    r = client.post("/api/mail/threads/ah2/unsubscribe").json()
    assert r["status"] == "check" and r["page"] == "https://shop.com/stop"
    assert web == [("GET", "https://shop.com/stop", "")]
    v = client.get("/api/mail").json()
    assert not v["feed"]


def test_unsubscribe_never_reaches_inside_the_network():
    from app.modules.mail.backend import unsubscribe

    for url in ("https://127.0.0.1/u", "https://localhost/u", "http://letters.io/u"):
        with pytest.raises(unsubscribe.Refused):
            unsubscribe._public(url)


def test_new_mail_shows_within_seconds(gmail, client):
    from app.modules.mail.backend import inbox

    from app import modules

    assert inbox.watch() is False  # nothing to compare with before the first refresh
    gmail.add("b1", "First")
    page(client)
    assert modules.watch() is False  # nothing has happened since

    gmail.add("b2", "Just arrived")
    assert modules.watch() is True
    assert inbox.watch() is False  # already on its way
    drain()
    assert "ab2" in ids(client.get("/api/mail").json()["important"] + client.get("/api/mail").json()["new"])


def on_page(client):
    v = client.get("/api/mail").json()
    return {t["id"]: t for box in ("important", "new", "feed", "promo", "paper") for t in v[box]}


def test_new_mail_is_on_the_page_before_the_inbox_is_listed_again(gmail, client):
    gmail.add("b1", "First")
    before = page(client)["version"]
    gmail.add("b2", "Your code is 123456", sender="Shop <no-reply@shop.example>")
    gmail.add("b3", "Mine", labels=("SENT",))
    # Nothing has run in the background yet: the answer comes from asking Gmail there and then.
    after = client.get("/api/mail/changed", params={"since": before}).json()["version"]
    assert after != before
    v = on_page(client)
    assert set(v) == {"ab1", "ab2"} and v["ab2"]["unread"]


def test_new_mail_stays_when_gmails_lists_dont_have_it_yet(gmail, client):
    from app.modules.mail.backend import inbox

    gmail.add("b1", "First")
    page(client)
    gmail.lists_trail = True
    gmail.add("b2", "Just arrived")
    inbox.watch()
    drain()
    assert set(on_page(client)) == {"ab1", "ab2"}
    # Archived in Gmail since, it goes, whatever the lists say.
    gmail.messages["b2"]["labelIds"].remove("INBOX")
    inbox.queue_refresh()
    drain()
    assert set(on_page(client)) == {"ab1"}


def test_new_mail_that_comes_while_the_inbox_is_being_listed_stays(gmail, client, monkeypatch):
    from app.modules.mail.backend import inbox

    gmail.add("b1", "First")
    page(client)
    listing = gmailbox.mailbox.listing

    def slowly(*args):
        found = listing(*args)
        gmail.add("b2", "Just arrived")
        inbox.watch()
        return found

    with monkeypatch.context() as m:
        m.setattr(gmailbox.mailbox, "listing", slowly)
        inbox.refresh()
    assert set(on_page(client)) == {"ab1", "ab2"}


def test_new_mail_archived_here_at_once_doesnt_come_back(gmail, client):
    from app.modules.mail.backend import inbox

    gmail.add("b1", "First")
    page(client)
    gmail.lists_trail = True
    gmail.add("b2", "Just arrived")
    inbox.watch()
    client.post("/api/mail/archive", json={"threads": ["ab2"]})
    inbox.watch()
    drain()
    assert set(on_page(client)) == {"ab1"}


def test_mail_from_a_list_youve_left_isnt_shown_before_its_kept_out(gmail, client):
    from app.modules.mail.backend import inbox, left

    gmail.add("b1", "First")
    page(client)
    left.remember("news@letters.example", "News", {"how": "post", "status": "done", "page": None})
    gmail.add("b2", "This week", sender="News <news@letters.example>", headers={"List-Unsubscribe": "<https://letters.example/u>"})
    inbox.watch()
    assert set(on_page(client)) == {"ab1"}


def test_an_open_page_is_told_only_when_something_has_changed(gmail, client, monkeypatch):
    from app.modules.mail.backend import inbox

    monkeypatch.setattr(sys.modules["app.modules.mail.backend.routes"], "HOLD_SECONDS", 0.6)
    gmail.add("b1", "First")
    v = page(client)["version"]
    asked = []
    monkeypatch.setattr(inbox._news(), "next_look", 0)
    monkeypatch.setattr(inbox, "watch", lambda *_: asked.append(1) and False)
    assert client.get("/api/mail/changed", params={"since": v}).json()["version"] == v
    # Asked once however many times the held question came round, or however many pages hold one.
    client.get("/api/mail/changed", params={"since": v})
    assert len(asked) == 1
    # A page that kept an inbox from before a restart is answered at once.
    assert client.get("/api/mail/changed", params={"since": "old-3"}).json()["version"] == v


def test_a_mailbox_that_lets_harbour_know_is_asked_less_often_and_heard_at_once(gmail, client, monkeypatch):
    from app import modules
    from app.mailboxes import gmail_push
    from app.modules.mail.backend import inbox

    gmail.add("b1", "First")
    page(client)
    monkeypatch.setattr(gmail_push, "working", lambda: True)
    inbox.watch()
    gmail.add("b2", "Just arrived")
    assert not inbox.watch(inbox.TOLD_LOOK_SECONDS) and set(on_page(client)) == {"ab1"}
    assert modules.new_mail() and set(on_page(client)) == {"ab1", "ab2"}
    drain()
    # Once its notices stop it is asked as before.
    gmail.add("b3", "And another")
    monkeypatch.setattr(gmail_push, "working", lambda: False)
    assert inbox.watch() and "ab3" in on_page(client)


def _kind(subject, sender="", address="news@example.com", labels=(), bulk=0, snippet=""):
    from app.modules.mail.backend.sorting import kind_of

    return kind_of({"subject": subject, "sender": sender, "address": address, "labels": json.dumps(list(labels)),
                    "bulk": bulk, "snippet": snippet})


def test_a_school_newsletter_is_a_newsletter_not_a_receipt():
    # No list headers, and Gmail files it under Updates: the subject still says what it is.
    assert _kind("School Newsletter", "Oakfield Primary School", "office@oakfieldprimary.sch.uk",
                 ["CATEGORY_UPDATES"], snippet="Dear Families, Please see links below to this weeks newsletter.") == "feed"


@pytest.mark.parametrize("subject,sender,address,labels,bulk,want", [
    # Order mail sent through a mailing system is still a record.
    ("Order update for Folding Desk Lamp", "Team Vinted", "no-reply@vinted.co.uk", ["CATEGORY_UPDATES"], 1, "paper"),
    ("Your order's in the kitchen", "Deliveroo", "noreply@tx.deliveroo.com", ["CATEGORY_UPDATES"], 0, "paper"),
    ("Riverside Bowls Club has accepted your appointment", "Riverside Bowls", "noreply@messaging.squareup.com",
     ["IMPORTANT", "CATEGORY_UPDATES"], 0, "paper"),
    ("Your session is coming up", "Willow Yoga", "hello@willow.example", [], 1, "paper"),
    ("Your sign-in code is 123456", "Acme", "security@acme.com", [], 0, "paper"),
    # Marketing and news, with or without list headers.
    ("Take Lampworks with you on iOS", "Lampworks Team", "team@lampworks.example", ["CATEGORY_UPDATES"], 0, "feed"),
    ("Our year: a note from our founder", "Ana from Lampworks", "hello@lampworks.example", [], 1, "feed"),
    ("December news and lessons in January!", "Riverside Tennis", "info@tennis.org", [], 1, "feed"),
    ("Where will you wake up on Christmas morning?", "TrustedHousesitters", "ths@hello.email.ths.com",
     ["CATEGORY_PROMOTIONS"], 1, "promo"),
    # A person writing is never sorted as a mailing, whatever the subject.
    ("Free for lunch? Try the new place", "Ola Nowak", "ola@uni.edu", ["IMPORTANT"], 0, None),
    ("Newsletter draft for you to look at", "Ola Nowak", "ola@uni.edu", [], 0, None),
])
def test_mail_is_told_apart_by_what_it_says(subject, sender, address, labels, bulk, want):
    assert _kind(subject, sender, address, labels, bulk) == want


def test_reader_shows_clean_html():
    from app.modules.mail.backend.render import clean_html, looks_designed, tidy_text

    html = clean_html(
        '<html><head><style>p{color:red}</style><script>alert(1)</script></head><body onload="x()">'
        '<p onclick="steal()">Hi <a href="javascript:evil()">there</a> <a href="https://ok.example/x">link</a></p>'
        '<img src="https://t.example/open.gif" width="1" height="1"><img src="cid:logo">'
        '<img src="https://img.example/pic.png"><form action="https://x"><input></form><iframe src="https://x"></iframe>'
        '<div class="gmail_quote">On Monday Sam wrote: old stuff</div></body></html>')
    assert "<script" not in html and "onclick" not in html and "onload" not in html and "javascript" not in html
    assert "<form" not in html and "<iframe" not in html and "old stuff" not in html
    assert "open.gif" not in html and "cid:" not in html and "pic.png" in html
    assert 'href="https://ok.example/x"' in html and 'target="_blank"' in html and "p{color:red}" in html
    assert looks_designed("<table><tr><td>x</td></tr></table>") and not looks_designed("<p>Hi Sam</p>")

    wrapped = ("We're looking forward to seeing you on Friday, 18 December 2026 at\n"
               "13:30 GMT, and we hope you enjoy your game with us this time.\n\n"
               "View details\n( https://app.example.com/b/1 )\n\n * one\n * two")
    assert tidy_text(wrapped) == (
        "We're looking forward to seeing you on Friday, 18 December 2026 at 13:30 GMT, and we hope you enjoy your "
        "game with us this time.\n\nView details\nhttps://app.example.com/b/1\n\n* one\n* two")

    # Links as mail programs write them when they turn HTML into text, and an address as long as a wrapped line.
    long = "https://track.example.com/3ts/" + "x" * 80
    assert tidy_text(f"The team\n\nOnline booking -\n{long}\n\n \t\t Manage your preferences\n[https://book.example.com/p/1]\n"
                     "Powered by Northwind [https://northwind.example] or <https://a.example/b>") == (
        f"The team\n\nOnline booking -\n{long}\n\nManage your preferences\nhttps://book.example.com/p/1\n"
        "Powered by Northwind https://northwind.example or https://a.example/b")
    assert tidy_text(f"{long}\nSee you soon") == f"{long}\nSee you soon"


def test_web_addresses_written_in_an_email_become_links():
    from app.modules.mail.backend.render import clean_html

    html = clean_html(
        '<p>Book at https://shop.example.com/b?id=1&amp;x=2. Or see www.example.org, '
        '(details: https://en.example.org/wiki/Thing_(word))</p>'
        '<p><a href="https://already.example/">https://already.example/</a></p>'
        '<style>a{background:url(https://css.example/x.png)}</style><code>https://code.example</code>'
        '<p>Write to <b>me</b> &lt;script&gt; https://a.example/&lt;b&gt;</p>')
    assert '<a href="https://shop.example.com/b?id=1&amp;x=2" rel="noopener noreferrer" target="_blank">' \
        'https://shop.example.com/b?id=1&amp;x=2</a>. Or' in html
    assert '<a href="https://www.example.org" rel="noopener noreferrer" target="_blank">www.example.org</a>,' in html
    assert 'href="https://en.example.org/wiki/Thing_(word)"' in html and "Thing_(word)</a>)</p>" in html
    assert html.count("already.example") == 2 and 'href="https://css.example' not in html
    assert 'href="https://code.example' not in html
    assert "&lt;script&gt;" in html and 'href="https://a.example/"' in html and "<b>" not in html.split("me</b>")[1]


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode()


def test_attachments_open_and_pictures_show(gmail, client):
    gmail.add("f1", "Photos from Saturday")
    gmail.add("f2", "No files here")
    pdf, logo = b"%PDF-1.4 hello", b"\x89PNG fake"
    gmail.messages["f1"]["payload"] = {
        "mimeType": "multipart/mixed", "headers": gmail.messages["f1"]["payload"]["headers"], "parts": [
            {"partId": "0", "mimeType": "text/html", "filename": "",
             "body": {"data": _b64(b'<p>See <img src="cid:logo123@x"> and the menu</p>')}},
            {"partId": "1", "mimeType": "image/png", "filename": "",
             "headers": [{"name": "Content-ID", "value": "<logo123@x>"}], "body": {"data": _b64(logo), "size": 9}},
            {"partId": "2", "mimeType": "application/pdf", "filename": "menu.pdf",
             "headers": [{"name": "Content-Disposition", "value": "attachment"}],
             "body": {"data": _b64(pdf), "size": len(pdf)}},
        ]}

    # The inbox marks the conversation that has files.
    v = page(client)
    rows = {t["id"]: t for b in ("important", "new", "feed", "paper") for t in v[b]}
    assert rows["af1"]["attachments"] and not rows["af2"]["attachments"]

    # The reader shows the embedded picture in place and lists the other file, which opens and downloads.
    m = client.get("/api/mail/threads/af1").json()["messages"][0]
    assert 'src="/api/mail/messages/f1/attachments/1"' in m["html"]
    assert [f["name"] for f in m["files"]] == ["menu.pdf"]
    opened = client.get(m["files"][0]["url"])
    assert opened.status_code == 200 and opened.content == pdf and opened.headers["content-type"] == "application/pdf"
    saved = client.get(m["files"][0]["url"] + "?download=true")
    assert saved.headers["content-disposition"].startswith("attachment")
    picture = client.get("/api/mail/messages/f1/attachments/1")
    assert picture.content == logo and picture.headers["content-type"] == "image/png"
    assert client.get("/api/mail/messages/f1/attachments/9").status_code == 404


def test_all_mail_can_be_searched_and_its_places_opened(gmail, client):
    gmail.add("s1", "Boiler service", labels=("Label_1",), days_ago=400)
    gmail.add("s2", "Boiler quote", "Me <me@example.com>", labels=("SENT",), days_ago=300)
    gmail.add("s3", "Boiler prize draw", labels=("SPAM",), days_ago=2)
    gmail.add("s4", "Old boiler advert", labels=("TRASH",), days_ago=3)
    gmail.add("s5", "Lunch", labels=("INBOX", "STARRED"), days_ago=1)
    gmail.get("/profile")
    client.post("/api/mail/refresh")
    drain()

    def find(**params):
        return ids(client.get("/api/mail/find", params=params).json()["threads"])

    assert find(q="boiler") == ["as2", "as1"]
    assert find(place="sent") == ["as2"] and find(place="starred") == ["as5"]
    assert find(place="spam") == ["as3"] and find(place="trash") == ["as4"]
    assert client.get("/api/mail/labels").json()["labels"][0]["name"] == "House"
    assert find(label="Label_1") == ["as1"]
    # A conversation that is all in the trash can still be read.
    old = client.get("/api/mail/threads/as4").json()
    assert old["trashed"] and not old["in_inbox"] and len(old["messages"]) == 1


def test_search_results_come_a_page_at_a_time(gmail, client):
    for i in range(30):
        gmail.add(f"p{i:02}", "Statement", labels=("Label_1",), days_ago=100 + i)
    first = client.get("/api/mail/find", params={"q": "statement"}).json()
    second = client.get("/api/mail/find", params={"q": "statement", "after": first["next"]}).json()
    assert len(first["threads"]) == 25 and not second["next"]
    assert ids(first["threads"] + second["threads"]) == [f"ap{i:02}" for i in range(30)]
    assert client.get("/api/mail/find", params={"after": "nonsense"}).status_code == 422


@pytest.mark.parametrize("place", ["trash", "spam"])
def test_a_conversation_moves_to_the_trash_or_spam_and_back(gmail, client, place):
    gmail.add("t1", "Dinner", thread="tt")
    gmail.add("t2", "Re: Dinner", "Me <me@example.com>", labels=("SENT",), thread="tt")
    client.post("/api/mail/refresh")
    drain()
    assert client.post("/api/mail/threads/tt/move", json={"to": place, "batch": "b"}).status_code == 204
    label = place.upper()
    assert gmail.messages["t1"]["labelIds"] == ["UNREAD", label]
    # Your own reply goes to the trash with the rest, but isn't spam.
    assert (label in gmail.messages["t2"]["labelIds"]) == (place == "trash")
    assert not client.get("/api/mail").json()["new"]

    assert client.post("/api/mail/undo", json={"batch": "b"}).json()["restored"] == 1
    assert set(gmail.messages["t1"]["labelIds"]) == {"INBOX", "UNREAD"} and gmail.messages["t2"]["labelIds"] == ["SENT"]
    assert len([t for b in ("new", "important") for t in client.get("/api/mail").json()[b]]) == 1


def test_undoing_a_move_puts_back_only_what_it_moved(gmail, client):
    gmail.add("t1", "Dinner", labels=("INBOX",), thread="tt")
    gmail.add("t2", "Re: Dinner", labels=("TRASH",), thread="tt")
    # In the inbox, though Harbour hasn't read it yet.
    client.post("/api/mail/threads/tt/move", json={"to": "trash", "batch": "b"})
    assert gmail.messages["t1"]["labelIds"] == ["TRASH"]
    client.post("/api/mail/undo", json={"batch": "b"})
    assert gmail.messages["t1"]["labelIds"] == ["INBOX"] and gmail.messages["t2"]["labelIds"] == ["TRASH"]


def test_moving_to_the_inbox_leaves_a_message_trashed_on_its_own(gmail, client):
    gmail.add("t1", "Dinner", labels=("Label_1",), thread="tt")
    gmail.add("t2", "Re: Dinner", labels=("TRASH",), thread="tt")
    client.post("/api/mail/threads/tt/move", json={"to": "inbox"})
    assert gmail.messages["t1"]["labelIds"] == ["Label_1", "INBOX"] and gmail.messages["t2"]["labelIds"] == ["TRASH"]


def test_mail_outside_the_inbox_can_be_acted_on(gmail, client):
    gmail.add("o1", "Lease", labels=("SPAM",), thread="oo", days_ago=90)
    client.put("/api/mail/threads/oo/star", json={"starred": True})
    client.put("/api/mail/threads/oo/labels", json={"add": ["Label_1"]})
    client.put("/api/mail/threads/oo/read", json={"read": False})
    assert set(gmail.messages["o1"]["labelIds"]) == {"SPAM", "STARRED", "Label_1", "UNREAD"}
    client.post("/api/mail/threads/oo/move", json={"to": "inbox"})
    client.put("/api/mail/threads/oo/star", json={"starred": False})
    assert set(gmail.messages["o1"]["labelIds"]) == {"Label_1", "UNREAD", "INBOX"}
    state = client.get("/api/mail/threads/oo").json()
    assert state["in_inbox"] and state["labels"] == ["Label_1"] and not state["spam"]


def test_a_reply_carries_files(gmail, client):
    gmail.add("r1", "Form", thread="rr")
    body = json.dumps({"text": "Signed, attached.", "message": "r1"})
    files = [("file", ("form.pdf", b"%PDF-1", "application/pdf")), ("file", ("photo.jpg", b"jpg", "image/jpeg"))]
    assert client.post("/api/mail/threads/rr/reply/files", data={"body": body}, files=files).status_code == 200
    sent = message_from_bytes(base64.urlsafe_b64decode(gmail.sent[0]["raw"]), policy=policy.default)
    assert gmail.sent[0]["threadId"] == "rr" and sent["In-Reply-To"] == "<r1@mail>"
    assert "Signed" in sent.get_body().get_content()
    assert [p.get_filename() for p in sent.iter_attachments()] == ["form.pdf", "photo.jpg"]
    assert client.post("/api/mail/threads/rr/reply/files", data={"body": "{}"}, files=files).status_code == 422


def test_two_accounts_share_one_inbox_and_each_acts_in_its_own(install, client, monkeypatch):
    """Mail from every Google account with Gmail ticked shows together; archiving and undo go to each one's own
    Gmail, and unticking an account takes its mail off the page."""

    from app.importers import gdrive

    class Work(FakeGmail):
        def get(self, path, **params):
            return {"emailAddress": "me@work.example", "historyId": str(self.history)} if path == "/profile" \
                else super().get(path, **params)

    main, work = FakeGmail(), Work()
    boxes = {gdrive.MAIN: main, "g-work": work}
    monkeypatch.setattr(gmailbox, "_get", lambda path, **params: boxes[gdrive.current()].get(path, **params))
    monkeypatch.setattr(gmailbox, "_post", lambda path, body: boxes[gdrive.current()].post(path, body))
    scopes = [*gdrive.SCOPES, gdrive.GMAIL_SCOPE, gdrive.GMAIL_MODIFY_SCOPE]
    connect_google(scopes=scopes)
    gdrive.add_account(gdrive.SignIn(credentials={"scopes": scopes, "refresh_token": "r"}, google_id="g-work",
                                     email="me@work.example", email_verified=True, name="", picture=None))
    know("sam@example.com")
    main.add("h1", "Dinner?", labels=("INBOX",))
    work.add("w1", "Budget review", labels=("INBOX",), thread="wt1")

    v = page(client)
    found = {t["id"]: t["account"] for t in v["important"] + v["new"]}
    assert found == {"ah1": "me@example.com", "wt1": "me@work.example"}
    assert v["addresses"] == ["me@example.com", "me@work.example"]

    assert client.post("/api/mail/archive", json={"threads": ["ah1", "wt1"]}).json()["archived"] == 2
    assert [m["ids"] for m in main.modified] == [["h1"]] and [m["ids"] for m in work.modified] == [["w1"]]
    assert client.post("/api/mail/undo").json()["restored"] == 2
    assert "INBOX" in main.messages["h1"]["labelIds"] and "INBOX" in work.messages["w1"]["labelIds"]

    # When one account fails, only its mail comes back, and asking again finishes the job.
    ask = {"threads": ["ah1", "wt1"], "batch": "both"}
    with monkeypatch.context() as m:
        def work_is_down(path, body):
            if gdrive.current() == "g-work":
                raise gdrive.DriveError("Drive API 503: Backend error")
            return main.post(path, body)

        m.setattr(gmailbox, "_post", work_is_down)
        assert client.post("/api/mail/archive", json=ask).status_code == 502
    assert shown(client) == {"wt1"}
    assert client.post("/api/mail/archive", json=ask).json()["archived"] == 1
    assert client.post("/api/mail/undo", json={"batch": "both"}).json()["restored"] == 2

    # Reading a conversation goes to the account it's in.
    assert client.get("/api/mail/threads/wt1").json()["messages"][0]["id"] == "w1"

    client.put("/api/google/accounts/g-work/services/gmail", json={"on": False})
    v = page(client)
    assert {t["id"] for t in v["important"] + v["new"]} == {"ah1"}


def test_accounts_carry_your_own_labels_and_show_one_at_a_time(install, client, monkeypatch):
    """Each account can be named, like Work or Personal: mail shows that name, and the page gets each account's
    own summary so it can show one account's mail alone. Clearing what's dealt with keeps to the account shown."""

    from app.importers import gdrive

    main, work = FakeGmail(), FakeGmail()
    boxes = {gdrive.MAIN: main, "g-work": work}
    monkeypatch.setattr(gmailbox, "_get", lambda path, **params: boxes[gdrive.current()].get(path, **params))
    monkeypatch.setattr(gmailbox, "_post", lambda path, body: boxes[gdrive.current()].post(path, body))
    scopes = [*gdrive.SCOPES, gdrive.GMAIL_SCOPE, gdrive.GMAIL_MODIFY_SCOPE]
    connect_google(scopes=scopes)
    gdrive.add_account(gdrive.SignIn(credentials={"scopes": scopes, "refresh_token": "r"}, google_id="g-work",
                                     email="me@work.example", email_verified=True, name="", picture=None))
    main.add("h1", "Your receipt from Cafe", sender="Cafe <receipts@cafe.example>", labels=("INBOX",))
    work.add("w1", "Your order has shipped", sender="Shop <orders@shop.example>", labels=("INBOX",), thread="wt1")

    r = client.put("/api/google/accounts/g-work/label", json={"label": "  Work  "})
    assert r.status_code == 200 and r.json()["label"] == "Work"
    assert client.put("/api/google/accounts/main/label", json={"label": "Personal"}).json()["label"] == "Personal"
    assert client.put("/api/google/accounts/nope/label", json={"label": "x"}).status_code == 404
    listed = client.get("/api/google/accounts").json()["accounts"]
    assert [(a["id"], a["label"]) for a in listed] == [("main", "Personal"), ("g-work", "Work")]

    v = page(client)
    every = [t for box in ("important", "new", "feed", "paper") for t in v[box]]
    assert {t["id"]: (t["account"], t["account_id"]) for t in every} == {
        "ah1": ("Personal", "main"), "wt1": ("Work", "g-work")}
    assert [(a["id"], a["label"]) for a in v["accounts"]] == [("main", "Personal"), ("g-work", "Work")]
    assert all(t["dealt_with"] for t in every)

    # Clearing while only Work is shown leaves Personal's mail alone.
    assert client.post("/api/mail/archive-dealt-with", json={"older": False, "account": "g-work"}).json()["archived"] == 1
    assert main.modified == [] and [m["ids"] for m in work.modified] == [["w1"]]

    # A label can be taken off again: the address shows instead.
    assert client.put("/api/google/accounts/g-work/label", json={"label": ""}).json()["label"] == ""
    assert [a["label"] for a in page(client)["accounts"]] == ["Personal", ""]


def test_a_persons_mail_lists_every_conversation_with_them(gmail, client, monkeypatch):
    from app import gmail_index
    from app.db import kv_set
    from app.importers import gdrive

    kv_set(gdrive.key("gmail_address"), "me@example.com")
    gmail.add("p1", "Dinner on Saturday?", sender="Sam Lee <sam@example.com>", labels=("INBOX",), thread="t1",
              days_ago=2, body="Shall we try the new place?")
    gmail.add("p2", "Re: Dinner on Saturday?", sender="Me <me@example.com>", labels=("SENT",), thread="t1",
              days_ago=1, body="Yes, 8pm works")
    gmail.add("p3", "Holiday photos", sender="Me <me@example.com>", labels=("SENT",), thread="t2", days_ago=90,
              headers={"To": "Sam Lee <SAM@example.com>"}, body="Here they are")
    gmail.add("p4", "Someone else", sender="Ola <ola@uni.edu>", thread="t3")
    gmail_index.fetch_and_store(["p1", "p2", "p3", "p4"])

    threads = client.get("/api/mail/with", params={"address": ["Sam@Example.com", "sam.lee@work.com"]}).json()["threads"]
    assert ids(threads) == ["t1", "t2"]
    first = threads[0]
    assert first["subject"] == "Dinner on Saturday?" and first["sender"] == "Sam Lee"
    assert first["count"] == 2 and first["answered"] and first["snippet"].startswith("Yes, 8pm works")
    assert threads[1]["subject"] == "Holiday photos"
    assert client.get("/api/mail/with").json() == {"threads": [], "next": None}

    # With several people, only conversations between enough of them, and only as many as asked for.
    both = {"address": ["sam@example.com", "ola@uni.edu"]}
    assert ids(client.get("/api/mail/with", params=both | {"limit": 2}).json()["threads"]) == ids(
        client.get("/api/mail/with", params=both).json()["threads"])[:2]
    assert client.get("/api/mail/with", params=both | {"between": 2}).json()["threads"] == []

    # Beside an event, less what was said not to go with it.
    client.post("/api/unrelated", json={"a": "event:lunch", "b": "mail:t1"})
    sam = {"address": "sam@example.com"}
    assert ids(client.get("/api/mail/with", params=sam | {"beside": "event:lunch"}).json()["threads"]) == ["t2"]
    assert ids(client.get("/api/mail/with", params=sam).json()["threads"]) == ["t1", "t2"]

    # A long history comes a page at a time, missing nothing.
    from app.modules.mail.backend import person

    monkeypatch.setattr(person, "PAGE", 1)
    seen, skip = [], 0
    while skip is not None:
        page = client.get("/api/mail/with", params={"address": "sam@example.com", "skip": skip}).json()
        seen += ids(page["threads"])
        skip = page["next"]
    assert seen == ["t1", "t2"]


NEWS = {"sender": "Weekly <news@letters.io>", "headers": {"List-Unsubscribe": "<https://letters.io/unsub>"}}
SHOP = {"sender": "Shop <no-reply@shop.com>"}


@pytest.mark.parametrize("mail, rest", [
    ([], ""),
    ([NEWS], "Just a newsletter from Weekly"),
    ([SHOP], "Just a notice from Shop"),
    ([NEWS, NEWS, SHOP], "Just newsletters, receipts and notices"),
    ([{"sender": f"{name} <{name}@uni.edu>"} for name in ("Ola", "Kim", "Raj", "Bea")] + [NEWS],
     "Mail from Bea, Raj and 2 more, plus a newsletter from Weekly"),
])
def test_summary_says_what_else_came_in_one_line(gmail, client, mail, rest):
    # Neither read mail nor yesterday's is in it.
    gmail.add("read", "Read already", labels=("INBOX",))
    gmail.add("old", "Unread since the weekend", days_ago=3)
    for i, m in enumerate(mail):
        gmail.add(f"m{i}", ["Your order has shipped", "Hello"][m is not SHOP], days_ago=0.1 - i / 100, **m)
    assert page(client)["summary"] == {"points": [], "rest": rest, "by": "harbour"}


def test_ai_summary_stands_until_its_mail_is_read(gmail, client, monkeypatch):
    from app.modules.mail.backend import waiting

    from app import ai

    asked = []
    answer = [{"text": "Sam asks about Friday.", "thread_id": "ax1"}, {"text": "Your trial ends today", "thread_id": "ax2"},
              {"text": "Sam again", "thread_id": "ax1"}, {"text": "Made up", "thread_id": "nope"}]
    monkeypatch.setattr(ai, "available", lambda: True)
    # Who is waiting for a reply is asked separately, in test_mail_waiting.py.
    monkeypatch.setattr(waiting, "prepare", lambda: None)
    monkeypatch.setattr(ai, "ask_json", lambda **kw: asked.append(kw["content"]) or {"points": answer})
    know("sam@example.com")
    gmail.add("x1", "Flat viewing on Friday?")
    gmail.add("x2", "Your trial is ending", **SHOP)
    gmail.add("x3", "This week in design", **NEWS)

    def summary():
        client.post("/api/mail/refresh")
        return page(client)["summary"]

    # One point for each email, none for mail that isn't there, and no full stops: the page adds them.
    friday, trial = {"text": "Sam asks about Friday", "thread_id": "ax1"}, {"text": "Your trial ends today", "thread_id": "ax2"}
    assert summary() == {"points": [friday, trial], "rest": "Also a newsletter from Weekly", "by": "claude"}

    # Reading an email takes its line away without asking the AI again.
    gmail.messages["x1"]["labelIds"].remove("UNREAD")
    assert summary() == {"points": [trial], "rest": "Also a newsletter from Weekly", "by": "claude"}
    assert len(asked) == 1

    # New mail does ask again, about what's unread only.
    gmail.add("x4", "Dinner?", days_ago=0.01)
    answer[:] = [{"text": "Sam asks you to dinner", "thread_id": "ax4"}]
    assert summary()["points"] == [{"text": "Sam asks you to dinner", "thread_id": "ax4"}]
    assert len(asked) == 2 and "Flat viewing" not in asked[1]

    # A newer message in a conversation makes what was said about it out of date, even before the AI has answered.
    answer[:] = []
    monkeypatch.setattr(ai, "ask_json", lambda **kw: None)
    gmail.add("x5", "Re: Dinner?", thread="ax4")
    assert summary()["points"] == [{"text": "Sam Lee: Re: Dinner?", "thread_id": "ax4"}]


def test_mail_with_a_code_in_it_is_not_shown_to_the_ai(gmail, client, monkeypatch):
    from app import ai

    asked = []
    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "ask_json", lambda **kw: asked.append(kw["content"]) or {"points": []})
    know("sam@example.com")
    gmail.add("x1", "Dinner?")
    gmail.add("x2", "Your verification code is 482193", **SHOP)
    client.post("/api/mail/refresh")
    page(client)
    assert "Dinner?" in asked[0] and "482193" not in asked[0]


@pytest.mark.parametrize("fetched", [False, True])
def test_an_email_hands_over_the_invitation_it_came_with(install, monkeypatch, fetched):
    from app.modules.mail.backend import conversation

    text = "BEGIN:VCALENDAR\r\nMETHOD:REQUEST\r\nSUMMARY:Café\r\nEND:VCALENDAR\r\n"
    data = base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")
    gmail = FakeGmail()
    gmail.add("1", "Invitation: Party")
    gmail.add("2", "Hello")
    gmail.messages["1"]["payload"] |= {"mimeType": "multipart/mixed", "body": {}, "parts": [
        {"partId": "0", "mimeType": "text/plain", "body": {"data": base64.urlsafe_b64encode(b"Come along").decode()}},
        {"partId": "1", "mimeType": "text/calendar", "filename": "invite.ics" if fetched else "",
         "body": {"size": 80, **({"attachmentId": "big"} if fetched else {"data": data})}}]}

    def get(path, **params):
        if path.endswith("/attachments/big"):
            return {"data": data}
        thread = path.split("/")[2]
        return {"id": thread, "messages": [m for m in gmail.messages.values() if m["threadId"] == thread]}

    monkeypatch.setattr(gmailbox, "_get", get)
    assert conversation.read("a1")["messages"][0]["calendar"] == text
    assert conversation.read("a2")["messages"][0]["calendar"] is None


def test_a_button_made_of_a_table_keeps_its_link():
    from bs4 import BeautifulSoup

    from app.modules.mail.backend import render

    def button(words, more=""):
        return (f'<td><a href="https://calendar.google.com/calendar/event?rst={words}" onclick="x()" {more}><table role="presentation"><tr><td>'
                # The link Google adds for Outlook, as it sends it.
                f'<!--[if mso]><a href="https://example.com/outlook" class="x"><![endif]--><span>{words}</span>'
                f'<!--[if mso]></a><![endif]--></td></tr></table></a></td>')

    page = f'<style><!-- p {{color: red}} --></style><table><tr>{button("Yes")}{button("No")}</tr></table><p>See <a href="https://example.com/">the plan</a>.</p>'
    for html in (render.clean_html(page), render.to_forward(
            {"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(page.encode()).decode()}}, [], "")[1]):
        links = {a.get_text(strip=True): a["href"] for a in BeautifulSoup(html, "html.parser").find_all("a")}
        assert links == {"Yes": "https://calendar.google.com/calendar/event?rst=Yes", "No": "https://calendar.google.com/calendar/event?rst=No",
                         "the plan": "https://example.com/"}
    assert "color: red" in render.clean_html(page)
    assert "onclick" not in render.clean_html(page) and "javascript" not in render.clean_html(button("Bad").replace("https:", "javascript:"))


def test_a_long_email_of_unfinished_links_is_still_quick():
    import time

    from app.modules.mail.backend import render

    began = time.monotonic()
    for piece in ("<a ", "<a href=x>", "<a href=x><table>", "<table>", "<!--", "<!---->"):
        render._name_buttons(render._set_aside(piece * (400_000 // len(piece)))[0])
    assert time.monotonic() - began < 3


@pytest.mark.parametrize("subject,sender,want", [
    ("20% off your next order", "Argyle Shoes", "promo"),
    ("New coats have landed", "Argyle Shoes", "promo"),
    ("Weekly deals, up to 40% off", "Argyle Shoes", "promo"),
    # The tab holds other things too, which stay where they belong.
    ("Your order #48213 is confirmed", "Argyle Shoes", "paper"),
    ("Your receipt from Argyle Shoes", "Argyle Shoes", "paper"),
    ("This week in design", "Letters", "feed"),
])
def test_gmails_promotions_tab_is_sorted_by_what_each_email_is(subject, sender, want):
    assert _kind(subject, sender, labels=["CATEGORY_PROMOTIONS"], bulk=1) == want


def test_an_older_library_can_send_a_sender_to_promotions(install):
    from app.db import connect, init_db
    from app.modules.mail.backend import inbox

    with connect() as c:
        c.execute("DROP TABLE mail_senders")
        c.execute("""CREATE TABLE mail_senders (address TEXT PRIMARY KEY, box TEXT NOT NULL CHECK (box IN ('important', 'new', 'feed',
                     'paper')), updated_at TEXT NOT NULL) WITHOUT ROWID""")
        c.execute("INSERT INTO mail_senders VALUES ('sam@example.com', 'important', '2026-01-01')")
    init_db()
    init_db()
    inbox.set_box("shop@example.com", "promo")
    with connect() as c:
        assert {r["address"]: r["box"] for r in c.execute("SELECT * FROM mail_senders")} == {
            "sam@example.com": "important", "shop@example.com": "promo"}


def test_only_an_email_someone_opened_goes_ahead_of_the_queue(gmail, client, monkeypatch):

    gmail.add("a1", "Flat viewing on Friday?")
    page(client)
    first = []
    monkeypatch.setattr(gmailbox, "_get", lambda *a, **kw: (first.append(someone_waits()), gmail.get(*a, **kw))[1])
    ahead = client.get("/api/mail/threads/aa1", params={"ahead": True})
    opened = client.get("/api/mail/threads/aa1")
    assert ahead.json() == opened.json() and opened.json()["subject"] == "Flat viewing on Friday?"
    assert first == [False, True]


def test_the_page_still_opens_when_making_notes_from_email_fails(client, monkeypatch, gmail):
    """The mailbox that notes are sent to is another feature, whose errors once went where the page keeps its own."""
    from app import mailin
    from app.jobs import syncs

    def refused():
        raise RuntimeError("the mail folder 'Notes' doesn't exist")

    monkeypatch.setattr(mailin, "poll", refused)
    with pytest.raises(RuntimeError):
        syncs.mail_poll(None, {})
    page = client.get("/api/mail")
    assert page.status_code == 200
    assert page.json()["error"] is None


def test_the_page_opens_with_an_error_left_by_an_older_version(client, gmail):
    from app.db import kv_set

    kv_set("mail_error", "the mail folder 'Notes' doesn't exist")
    page = client.get("/api/mail")
    assert page.status_code == 200
    assert page.json()["error"] is None
