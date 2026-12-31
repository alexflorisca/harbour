"""Writing new emails: drafts, their files, and sending with a few seconds to take it back."""

import pytest
from test_mail_inbox import (  # noqa: F401
    client,
    connect_google,
    gmail,
    install,
    sent_mail,
)

from app.mailboxes import gmail as gmailbox

TO = [{"name": "Ola", "address": "ola@uni.edu"}]


def new(client, **content):  # noqa: F811
    r = client.post("/api/mail/drafts", json={"to": TO, "subject": "Hello", "html": "<p>Hi</p>", **content})
    assert r.status_code == 201, r.text
    return r.json()


def drafts(client):  # noqa: F811
    return client.get("/api/mail/drafts").json()["drafts"]


def later():
    """The few seconds in which it can be taken back go by, and what is due is sent."""
    from app import worker
    from app.db import transaction

    with transaction() as c:
        c.execute("UPDATE jobs SET run_after = NULL WHERE type = 'mail_send'")
    while worker.run_once():
        pass


def test_write_attach_and_send(gmail, client):  # noqa: F811
    from app.modules.mail.backend import drafts as module

    from app.db import kv_set

    kv_set("gmail_address", "me@example.com")
    d = new(client, to=[])
    url = f"/api/mail/drafts/{d['id']}"
    f = client.post(url + "/files", files={"file": ("menu.pdf", b"%PDF", "application/pdf")}).json()
    extra = client.post(url + "/files", files={"file": ("no.txt", b"no", "text/plain")}).json()
    stored = module._folder(d["id"]) / extra["id"]
    assert stored.read_bytes() == b"no"
    assert client.delete(f"{url}/files/{extra['id']}").status_code == 204
    assert not stored.exists()
    # Nobody to send it to yet.
    assert client.post(url + "/send").status_code == 422

    saved = client.put(url, json={
        "to": TO, "cc": [{"address": "bo@example.com"}], "bcc": [{"address": "eve@example.com"}], "subject": "Lunch",
        "html": "<p>Hi <strong>Ola</strong></p><p></p><ul><li><p>one</p></li><li><p>two</p></li></ul>"
                '<p><a href="https://menu.example/x">the menu</a><script>x()</script></p>'}).json()
    assert saved["files"] == [f] and saved["account"] == "main" and saved["snippet"].startswith("Hi Ola - one - two")
    assert [x["id"] for x in drafts(client)] == [d["id"]]

    assert client.post(url + "/send").json() == {"to": "Ola <ola@uni.edu>"}
    from app import worker
    while worker.run_once():
        pass
    assert not gmail.sent and drafts(client) == []
    assert client.put(url, json={"to": TO}).status_code == 409 and client.post(url + "/send").status_code == 409

    later()
    raw = sent_mail(gmail)
    assert len(gmail.sent) == 1 and gmail.sent[0]["threadId"] is None
    assert raw["From"] == "me@example.com" and raw["To"] == "Ola <ola@uni.edu>" and raw["Subject"] == "Lunch"
    assert raw["Cc"] == "bo@example.com" and raw["Bcc"] == "eve@example.com"
    html = raw.get_body(("html",)).get_content()
    assert "<div>Hi <strong>Ola</strong></div><div><br/></div>" in html and "<script" not in html and "<p>" not in html
    assert raw.get_body(("plain",)).get_content().strip() == "Hi Ola\n\n- one\n- two\nthe menu (https://menu.example/x)"
    assert [(a.get_filename(), a.get_content()) for a in raw.iter_attachments()] == [("menu.pdf", b"%PDF")]
    # Nothing of it is left behind.
    assert client.get(url).status_code == 404 and not module._folder(d["id"]).exists()


def test_undo_send_and_undo_discard(gmail, client):  # noqa: F811
    d = new(client)
    url = f"/api/mail/drafts/{d['id']}"
    client.post(url + "/send")
    assert client.post(url + "/restore").json()["status"] == "draft"
    later()
    assert not gmail.sent and drafts(client)[0]["subject"] == "Hello"
    # Sent again, it goes once.
    client.post(url + "/send")
    later()
    assert len(gmail.sent) == 1 and client.post(url + "/restore").status_code == 404

    d = new(client)
    url = f"/api/mail/drafts/{d['id']}"
    assert client.delete(url).status_code == 204 and drafts(client) == []
    client.post(url + "/restore")
    assert len(drafts(client)) == 1


def test_a_send_that_fails_comes_back_as_a_draft_and_never_goes_twice(gmail, client, monkeypatch):  # noqa: F811
    import requests

    from app.db import connect, transaction
    from app.importers import gdrive

    tries = []

    def refuse(error):
        def send(message, thread=None):
            tries.append(message)
            raise error
        monkeypatch.setattr(gmailbox, "send_large", send)

    d = new(client)
    url = f"/api/mail/drafts/{d['id']}"
    refuse(gdrive.DriveError("Drive API 400: Invalid To header"))
    client.post(url + "/send")
    later()
    failed = drafts(client)[0]
    assert failed["status"] == "failed" and "Invalid To header" in failed["error"] and len(tries) == 1

    refuse(requests.ConnectionError("reset"))
    client.post(url + "/send")
    later()
    assert "may have gone" in drafts(client)[0]["error"] and len(tries) == 2

    # Harbour stopped halfway: the job runs again, but the email isn't sent a second time.
    client.post(url + "/send")
    with transaction() as c:
        c.execute("UPDATE mail_drafts SET status = 'sending'")
    assert client.post(url + "/restore").status_code == 409  # Too late to take it back.
    later()
    assert "may have gone" in drafts(client)[0]["error"] and len(tries) == 2
    with connect() as c:
        assert not c.execute("SELECT 1 FROM jobs WHERE type = 'mail_send' AND status != 'done'").fetchone()


def test_file_limit_and_old_discarded_drafts(gmail, client, monkeypatch):  # noqa: F811
    from app.modules.mail.backend import drafts as module

    from app.db import connect, transaction

    monkeypatch.setattr(module, "MAX_FILES", 10)
    d = new(client)
    url = f"/api/mail/drafts/{d['id']}"
    assert client.post(url + "/files", files={"file": ("a", b"123456")}).status_code == 201
    r = client.post(url + "/files", files={"file": ("b", b"123456")})
    assert r.status_code == 413 and "25 MB" in r.json()["detail"]
    assert len(list(module._folder(d["id"]).iterdir())) == 1

    client.delete(url)
    module.forget_discarded()
    assert client.get(url).status_code == 200
    with transaction() as c:
        c.execute("UPDATE mail_drafts SET updated_at = '2020-01-01T00:00:00+00:00'")
    module.forget_discarded()
    with connect() as c:
        assert not c.execute("SELECT 1 FROM mail_draft_files").fetchone()
    assert not module._folder(d["id"]).exists()


def test_sending_from_another_account(install, client, monkeypatch):  # noqa: F811
    from app.modules.mail.backend import inbox

    from app.db import kv_set
    from app.importers import gdrive

    scopes = [*gdrive.SCOPES, gdrive.GMAIL_SCOPE, gdrive.GMAIL_MODIFY_SCOPE]
    connect_google(scopes=scopes)
    kv_set("gmail_address", "me@example.com")
    gdrive.add_account(gdrive.SignIn(credentials={"scopes": scopes, "refresh_token": "r"}, google_id="g-work",
                                     email="me@work.example", email_verified=True, name="", picture=None))
    kv_set(gdrive.key("gmail_address", "g-work"), "me@work.example")
    sent = []
    monkeypatch.setattr(gmailbox, "send_large", lambda message, thread=None: sent.append((gdrive.current(), message)))
    monkeypatch.setattr(inbox, "refresh_job", lambda *a: None)

    assert [s["id"] for s in client.get("/api/mail/drafts").json()["senders"]] == ["main", "g-work"]
    d = new(client, account="g-work")
    client.post(f"/api/mail/drafts/{d['id']}/send")
    from app import worker
    from app.db import transaction
    with transaction() as c:
        c.execute("DELETE FROM jobs WHERE type != 'mail_send'")
        c.execute("UPDATE jobs SET run_after = NULL")
    worker.run_once()
    assert sent[0][0] == "g-work" and b"From: me@work.example" in sent[0][1]
    assert client.post("/api/mail/drafts", json={"account": "nope"}).status_code == 404


@pytest.mark.parametrize("html,text", [
    ("<p>One</p><p>Two</p>", "One\nTwo"),
    ("<p>One</p><p></p><p>Two<br>Three</p>", "One\n\nTwo\nThree"),
    ("<ol><li><p>a</p></li><li><p>b</p></li></ol><blockquote><p>q</p></blockquote>", "1. a\n2. b\nq"),
    ("", ""),
])
def test_plain_text_of_a_written_email(html, text):
    from app.modules.mail.backend.render import html_to_text, written_html

    assert html_to_text(html) == text and html_to_text(written_html(html)) == text
