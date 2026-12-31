"""Emails made to do harm: to be slow to read, to stop all the mail after them, or to pass for someone else's."""

import time

import pytest
from pretend_graph import answer, error
from test_mail_inbox import client, connect_google, drain, gmail, ids, install, know  # noqa: F401
from test_mail_outlook import INBOX, TRASH, found, microsoft, outlook, page, sync, tell, thread  # noqa: F401

HALF = "\ud83d"  # half of an emoji, as a preview cut short can end in
INVITATION = {"kind": "#microsoft.graph.eventMessageRequest"}
BOXES = ("important", "new", "feed", "promo", "paper")


def shown(v):
    return {t["subject"] for b in BOXES for t in v[b]}


def opened(outlook, client, mid):  # noqa: F811
    from app.mailboxes import connected

    r = client.get(f"/api/mail/threads/{tell(outlook, connected.short, 'thread', outlook.messages[mid]['conversationId'])}")
    assert r.status_code == 200, r.text
    return r.json()["messages"]


def someone(name="", address="sam@example.com"):
    return {"emailAddress": {"name": name, "address": address}}


# ---------- slow to read ----------

SLOW = {
    "a way to leave that never ends": {"headers": {"List-Unsubscribe": "<http://a" * 12_000}},
    "the same by email": {"headers": {"List-Unsubscribe": "<mailto:a" * 12_000}},
    "a button that never ends": {"body": "<a ><p>" + "<table>" * 14_000},
    "links with the button's table": {"body": "<a href='https://a.example'><table>" * 5000},
    "brackets after an address": {"body": "<p>https://a" + ")" * 100_000},
    "addresses written out": {"body": "<p>" + "www.a.b " * 12_000},
    "links to leave by": {"body": "<p>unsubscribe " + "<a href=http://a.example/u>here</a>" * 6000, "sender": "News <news@shop.example>"},
    "totals on one line": {"subject": "news " + "." * 1000 + " sale", "headers": {"List-Id": "x"},
                           "body": "<p>order number " + "total 1.00 " * 1800},
    "nothing but dates": {"subject": "Booking confirmed: flight", "body": "<p>" + "1 jan " * 3300},
}


@pytest.mark.parametrize("what", SLOW)
def test_an_email_made_to_be_slow_is_read_quickly(outlook, client, what):  # noqa: F811
    given = {"subject": "Hello", **SLOW[what]}
    mid = outlook.add("slow", given.pop("subject"), **given)
    outlook.add("good", "Boiler service")
    started = time.monotonic()
    assert "Boiler service" in shown(page(client))
    sync(outlook, client)
    opened(outlook, client, mid)
    # Tens of seconds each before, and generous for a busy machine: a few seconds at most now, most of them reading HTML.
    assert time.monotonic() - started < 15
    assert found(client, "boiler") == ["Boiler service"]


def test_no_more_of_a_very_long_email_is_read_than_is_any_use():
    import base64

    from app import gmail_index
    from app.modules.mail.backend import render

    def long(times):
        data = base64.urlsafe_b64encode(("<p>x" * times).encode()).decode()
        return {"mimeType": "text/html", "partId": "0", "body": {"size": 1, "data": data}}

    assert len(gmail_index.body_text(long(400_000))) == gmail_index.MAX_TEXT
    _, page, _ = render.to_forward(long(400_000), [], "")
    assert page.count("<p>x") <= 200_000 and "too long to forward" in page
    assert "too long to forward" not in render.to_forward(long(10), [], "")[1]


@pytest.mark.parametrize("text", ["<a ><p>" + "<table>" * 30_000, "<a " * 70_000, "<a >" * 50_000 + "<table>" * 30_000 + "</a",
                                  "</a" + " " * 200_000, "<a x><table></a " * 13_000])
def test_buttons_are_found_in_one_go(text):
    from app.modules.mail.backend import render

    started = time.monotonic()
    render._name_buttons(text)
    assert time.monotonic() - started < 1


@pytest.mark.parametrize("html, named", [
    ('<a href="x"><table><tr></table></a>', True), ('<A href="x">hi <TABLE></TABLE></A >', True), ('<a href="x">hi</a><table></a>', False),
    ('<a href="x"><a href="y"><table></table></a>', True), ("<a><table></table></a>", False), ('<abbr title="x"><table></abbr>', False),
    ('<a href="x"><table></a foo></a>', False)])
def test_only_a_link_around_a_table_is_a_button(html, named):
    from app.modules.mail.backend import render

    assert (render.BUTTON_LINK in render._name_buttons(html)) == named
    assert named or render._name_buttons(html) == html


@pytest.mark.parametrize("whole", [
    b"".join(b'Content-Type: multipart/mixed; boundary="b%d"\r\n\r\n--b%d\r\n' % (i, i) for i in range(20_000)),
    b"Content-Type: multipart/mixed; a=" + b";" * 500_000, b"\r\n" * 5_000_000, b"Content-Type:" + b" " * 5_000_000,
    b"Content-Type:\r\n" * 300_000, b"--b\r\nContent-Type: text/calendar\r\n" * 60_000,
    b"--b\r\nContent-Type: text/calendar\r\nContent-Transfer-Encoding: base64\r\n\r\n" + b"!" * 5_000_000])
def test_an_invitation_is_looked_for_quickly(whole):
    from app.mailboxes import outlook as box

    started = time.monotonic()
    box._calendar_in(whole)
    assert time.monotonic() - started < 1


@pytest.mark.parametrize("encoding", ["7bit", "base64", "quoted-printable", "8bit"])
def test_an_invitation_is_found_however_it_is_written(encoding):
    from email.message import EmailMessage

    from app.mailboxes import outlook as box

    text = "BEGIN:VCALENDAR\nSUMMARY:Café and a line that goes on for much longer than seventy-six characters do\nEND:VCALENDAR\n"
    message = EmailMessage()
    message["Subject"] = "Lunch"
    message.set_content("Come to lunch")
    message.add_alternative("<p>Come to lunch", subtype="html")
    if encoding == "7bit":
        text = text.replace("é", "e")
    message.add_alternative(text, subtype="calendar", params={"method": "REQUEST"}, cte=encoding)
    message.add_attachment(b"%PDF", maintype="application", subtype="pdf", filename="menu.pdf")
    for ends in ("\n", "\r\n"):
        got = box._calendar_in(message.as_bytes(policy=message.policy.clone(linesep=ends)))
        assert got.decode().replace("\r\n", "\n").strip() == text.strip()
    # Nothing else in the email.
    assert box._calendar_in(b"Subject: x\r\nContent-Type: text/calendar\r\n\r\nBEGIN:VCALENDAR") == b"BEGIN:VCALENDAR"
    words = b"--b\r\nContent-Type: text/plain\r\n\r\nContent-Type: text/calendar\r\n\r\nhm\r\n"
    big = b"--b\r\nContent-Type: application/pdf\r\n\r\n" + b"a" * 3_000_000 + b"\r\n"
    real = b"--b\r\nContent-Type: text/calendar\r\n\r\nBEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n--b--"
    assert box._calendar_in(b"Subject: x\r\n\r\n" + words + big + real).startswith(b"BEGIN:VCALENDAR")
    assert box._calendar_in(b"Content-Type: text/plain\r\n\r\nHello") is None


# ---------- odd ----------

ODD = {
    "brackets in an address": {"toRecipients": [someone("Sam", "(" * 1100 + ")" * 1100 + "sam@example.com")]},
    "brackets in the sender": {"from": someone("Sam", "(" * 1100 + ")" * 1100 + "sam@example.com")},
    "half a character in the subject": {"subject": "Bad one" + HALF},
    "half a character in the preview": {"bodyPreview": "hi " + HALF},
    "half a character in a name": {"from": someone("Sam" + HALF)},
    "half a character in the body": {"body": {"contentType": "html", "content": "<p>hi " + HALF}},
    "half a character in a header": {"internetMessageHeaders": [{"name": "List-Unsubscribe", "value": f"<https://a.example/{HALF}>"}]},
    "a year that can't be": {"receivedDateTime": "9999-12-31T23:59:59Z", "internetMessageHeaders": [
        {"name": "Received", "value": "x; Mon, 01 Jan 99999999999999999999 00:00:00 +0000"}]},
    "a day before the first": {"receivedDateTime": "9999-12-31T23:59:59Z", "internetMessageHeaders": [
        {"name": "Received", "value": "x; Mon, 01 Jan 0001 00:00:00 +1400"}]},
    "nothing said": {"from": None, "bodyPreview": None, "body": None, "toRecipients": None, "ccRecipients": None,
                     "internetMessageHeaders": None, "sentDateTime": None},
}


@pytest.mark.parametrize("what", ODD)
def test_an_odd_email_shows_and_stops_nothing(outlook, client, what):  # noqa: F811
    outlook.add("good", "Boiler service")
    bad = outlook.add("bad", "Bad one")
    outlook.messages[bad].update(ODD[what])
    v = page(client)
    assert v["error"] is None and len(shown(v)) == 2
    sync(outlook, client)
    assert found(client, "boiler") == ["Boiler service"]
    assert opened(outlook, client, bad)


def refusing(outlook, monkeypatch, wanted, reply):  # noqa: F811
    from urllib.parse import unquote

    real = outlook.request
    monkeypatch.setattr(outlook, "request", lambda method, url, **k: (
        reply if method == "GET" and wanted(unquote(url).split("?")[0], k.get("params") or {}) else real(method, url, **k)))


@pytest.mark.parametrize("status", [400, 403, 500])
def test_an_email_outlook_wont_give_stops_nothing(outlook, client, monkeypatch, status):  # noqa: F811
    outlook.add("good", "Boiler service")
    bad = outlook.add("bad", "Bad one")
    outlook.add("older", "Lunch note", days_ago=2)
    refusing(outlook, monkeypatch, lambda path, _: path.endswith("/" + bad), error(status, "ErrorMimeContentConversionFailed"))
    v = page(client)
    assert v["error"] is None and v["pending"] == 0
    # Said to be there, and shown once it can be read.
    assert shown(v) == {"Boiler service", "Lunch note", "This email couldn’t be read"}
    sync(outlook, client)
    # It is asked for again, which stops nothing either.
    outlook.add("later", "Dentist")
    sync(outlook, client)
    assert found(client, "dentist") == ["Dentist"]
    assert found(client, "boiler") == ["Boiler service"] and found(client, "lunch") == ["Lunch note"]


def test_an_email_whose_body_cant_be_had_is_asked_for_again_then_found_by_its_subject(outlook, client, monkeypatch):  # noqa: F811
    from app.mailboxes import connected

    bad = outlook.add("bad", "Boiler service", body="<p>They come on Tuesday")
    refusing(outlook, monkeypatch, lambda path, params: path.endswith("/" + bad) and "body" in params["$select"].split(","),
             error(500, "ErrorInternalServerError"))
    sync(outlook, client)
    assert not found(client, "boiler")
    monkeypatch.setattr(connected, "WAIT_FOR", -1)
    sync(outlook, client)
    assert found(client, "boiler") == ["Boiler service"]


@pytest.mark.parametrize("then", ["down", "refused"])
def test_a_passing_failure_loses_nothing(outlook, client, monkeypatch, then):  # noqa: F811
    import requests
    from app import gmail_index
    from app.importers import gdrive

    sync(outlook, client)
    bad = outlook.add("bad", "Boiler service", body="<p>They come on Tuesday")
    real = outlook.request
    failures = [error(500, "ErrorInternalServerError"), requests.ConnectionError("down") if then == "down" else error(500, "E")]

    def request(method, url, **k):
        from urllib.parse import unquote

        if failures and unquote(url).split("?")[0].endswith("/" + bad):
            if isinstance(what := failures.pop(0), Exception):
                raise what
            return what
        return real(method, url, **k)

    monkeypatch.setattr(outlook, "request", request)
    try:
        tell(outlook, gmail_index.sync)
    except (gdrive.DriveError, requests.RequestException):
        pass
    assert not failures
    sync(outlook, client)
    assert found(client, "tuesday") == ["Boiler service"]
    from app.mailboxes import connected

    sync(outlook, client)
    assert not tell(outlook, connected.waiting)


def test_a_mailbox_that_refuses_everything_passes_over_nothing(outlook, client, monkeypatch):  # noqa: F811
    from app import gmail_index
    from app.importers import gdrive

    outlook.add("good", "Boiler service")
    real = outlook.request
    refusing(outlook, monkeypatch, lambda path, params: "body" in (params.get("$select") or "").split(","), error(403, "ErrorAccessDenied"))
    with pytest.raises(gdrive.DriveError):
        tell(outlook, gmail_index.sync)
    monkeypatch.setattr(outlook, "request", real)
    sync(outlook, client)
    assert found(client, "boiler") == ["Boiler service"]


@pytest.mark.parametrize("part", ["/$value", "/attachments"])
def test_an_email_opens_without_the_part_that_cant_be_had(outlook, client, monkeypatch, part):  # noqa: F811
    bad = outlook.add("bad", "Lunch?", files=[{"name": "menu.pdf"}], **INVITATION)
    outlook.whole[bad] = b"Subject: Lunch?\r\n\r\nHello"
    refusing(outlook, monkeypatch, lambda path, _: path.endswith(part), error(500, "ErrorInternalServerError"))
    page(client)
    message = opened(outlook, client, bad)[0]
    assert "Hello" in message["html"]
    # Never left out without a word.
    assert ("Look for them in Outlook" in message["html"]) == (part == "/attachments")
    sync(outlook, client)
    assert found(client, "lunch") == ["Lunch?"]


# ---------- pretending ----------


def test_an_email_pretending_to_be_yours_isnt(outlook, client):  # noqa: F811
    from app import contacts
    from app.db import connect

    first = outlook.add("a", "Hello there", sender="Eve <eve@evil.example>", thread="t", days_ago=1)
    outlook.add("f", "Re: Hello there", sender="Me <me@outlook.example>", to="Eve <eve@evil.example>", thread="t", days_ago=.5,
                headers={"Authentication-Results": "spf=fail; dkim=none; dmarc=fail action=oreject", "Received": "from evil.example",
                         "authentication-results": "dmarc=pass"})
    page(client)
    assert [m["mine"] for m in opened(outlook, client, first)] == [False, False]
    sync(outlook, client)
    contacts.rebuild_from_mail()
    with connect() as c:
        assert not c.execute("SELECT 1 FROM correspondents WHERE address = 'eve@evil.example' AND sent > 0").fetchone()


def test_one_that_is_yours_from_another_account_is(outlook, client):  # noqa: F811
    mine = outlook.add("f", "Note to self", sender="Me <me@outlook.example>", headers={"Authentication-Results": "spf=pass; dmarc=pass"})
    page(client)
    assert opened(outlook, client, mine)[0]["mine"]


def test_junk_pretending_to_be_yours_doesnt_go_to_sent(outlook, client):  # noqa: F811
    from app.mailboxes import connected

    a = outlook.add("a", "Hello", sender="Eve <eve@evil.example>", thread="t", folder="junkemail", days_ago=1)
    b = outlook.add("b", "Re: Hello", sender="Me <me@outlook.example>", thread="t", folder="junkemail")
    client.get("/api/mail/find?place=spam")
    t = tell(outlook, connected.short, "thread", outlook.messages[a]["conversationId"])
    assert client.post(f"/api/mail/threads/{t}/move", json={"to": "inbox"}).status_code == 204
    assert outlook.messages[a]["parentFolderId"] == outlook.messages[b]["parentFolderId"] == INBOX


@pytest.mark.parametrize("checked, sent", [("spf=pass; dmarc=fail", 0), (None, 0), ("spf=pass; dkim=pass; dmarc=pass", 1),
    ("mx.google.com; dkim=pass header.i=@shop.example header.s=a; spf=pass", 1),
    ("mx.google.com; spf=pass smtp.mailfrom=dmarc=pass@evil.example; dmarc=fail header.from=shop.example", 0)])
def test_only_the_list_itself_is_written_to_again(outlook, client, checked, sent):  # noqa: F811
    from app.db import transaction
    from app.modules.mail.backend import left

    tell(outlook, left.remember, "news@shop.example", "Shop", {"how": "email", "status": "done", "page": ""})
    with transaction() as c:
        c.execute("UPDATE mail_unsubscribed SET at = '2026-01-01T00:00:00+00:00', tried_at = '2026-01-01T00:00:00+00:00'")
    outlook.add("b", "Weekly news", sender="Shop <news@shop.example>", headers={
        "List-Unsubscribe": "<mailto:leave@shop.example?subject=out>", **({"Authentication-Results": checked} if checked else {})})
    v = page(client)
    drain()
    assert len(outlook.sent) == sent and not shown(v)


def test_styles_cant_hide_what_they_load():
    from app.modules.mail.backend import render

    assert "evil" not in render.clean_html(r"<style>@\69mport url(https://evil.example/x.css)</style><p style='background:e\78pression(1)evil'>hi")


def test_an_invitation_on_no_real_day_is_unreadable():
    from app.modules.calendar.backend import invitation

    event = "BEGIN:VCALENDAR\r\nMETHOD:REQUEST\r\nBEGIN:VEVENT\r\nUID:x\r\n{}\r\nEND:VEVENT\r\nEND:VCALENDAR"
    for lines in ("DTSTART;VALUE=DATE:99991231", "DTSTART:20270101T100000Z\r\nSEQUENCE:" + "9" * 5000,
                  "DTSTART;TZID=Asia/Tokyo:20270101T100000\r\nEXDATE;TZID=Asia/Tokyo:00010101T000000"):
        with pytest.raises(invitation.Unreadable):
            invitation.read(event.format(lines))


@pytest.mark.parametrize("header, said", [
    ("mx.google.com; dkim=pass header.i=@x.example header.s=s header.b=abc; spf=pass (google.com: ok) smtp.mailfrom=me@x.example; "
     "dmarc=pass (p=REJECT sp=REJECT dis=NONE) header.from=x.example", "theirs"),
    ("spf=pass (sender IP is 192.0.2.1) smtp.mailfrom=x.example; dkim=pass (signature was verified) header.d=x.example;"
     "dmarc=bestguesspass action=none header.from=x.example;compauth=pass reason=109", "theirs"),
    # A domain that publishes nothing to check.
    ("mx.google.com; dkim=pass header.i=@x.example; spf=pass smtp.mailfrom=me@x.example", "theirs"),
    ("mx.google.com; spf=pass smtp.mailfrom=bounce@mail.x.example", "theirs"),
    # Within one organisation.
    ("dkim=none (message not signed) header.d=none;dmarc=none action=none header.from=x.example;", "unknown"), (None, "unknown"), ("", "unknown"),
    ("mx.google.com; dkim=pass header.i=@evil.example; spf=pass smtp.mailfrom=a@evil.example", "forged"),
    ("mx.google.com; spf=softfail smtp.mailfrom=me@x.example", "forged"),
    ("mx.google.com; spf=pass smtp.mailfrom=dmarc=pass@evil.example; dmarc=fail header.from=x.example", "forged"),
    ('mx.google.com; spf=pass smtp.mailfrom="a; dmarc=pass "@evil.example', "forged"),
    ("mx.google.com; spf=pass (a; dmarc=pass) smtp.mailfrom=evil.example; dmarc=none", "forged"),
    ("mx.google.com; dkim=pass header.i=@notx.example", "forged"),
    ("mx.google.com; " + "dkim=neutral header.i=@evil.example; " * 1000 + "dmarc=fail", "forged"),
    ("mx.google.com; dkim=none; " + "x" * 20_000 + "; dmarc=fail", "forged"),
])
def test_what_the_mailbox_found_about_who_sent_it(header, said):
    from app import addresses

    assert addresses.checked(header, "me@x.example") == said


@pytest.mark.parametrize("text", ['"' * 9000, "(" * 9000, "dkim=pass " + "header.i=" * 990, "dkim=pass header.i=" + "a.@" * 2990, "spf=" + " " * 8990])
def test_what_it_found_is_read_quickly(text):
    from app import addresses

    started = time.monotonic()
    addresses.checked(text, "me@x.example")
    assert time.monotonic() - started < .5


# ---------- folders and undo ----------


def test_undo_doesnt_put_mail_in_a_folder_thrown_away_since(outlook, client):  # noqa: F811
    work = outlook.folder("Work")
    outlook.add("a", "Dinner?", thread="t")
    b = outlook.add("b", "Re: Dinner?", thread="t", folder=work)
    page(client)
    client.post(f"/api/mail/threads/{thread(client, 'Dinner?')}/move", json={"to": "trash", "batch": "b"})
    outlook.folders[work]["parentFolderId"] = TRASH
    assert client.post("/api/mail/undo", json={"batch": "b"}).status_code == 200
    assert outlook.messages[b]["parentFolderId"] == INBOX


def test_mail_isnt_moved_to_a_folder_just_thrown_away(outlook, client):  # noqa: F811
    work = outlook.folder("Work")
    a = outlook.add("a", "Dinner?")
    page(client)
    labels = {x["name"]: x["id"] for x in client.get("/api/mail/labels").json()["labels"]}
    outlook.folders[work]["parentFolderId"] = TRASH
    r = client.put(f"/api/mail/threads/{thread(client, 'Dinner?')}/labels", json={"add": [labels["Work"]]})
    assert r.status_code >= 400 and outlook.messages[a]["parentFolderId"] == INBOX


def test_undo_finds_mail_in_a_folder_thrown_away_since(outlook, client):  # noqa: F811
    work = outlook.folder("Work")
    a = outlook.add("a", "Dinner?")
    page(client)
    labels = {x["name"]: x["id"] for x in client.get("/api/mail/labels").json()["labels"]}
    from app import mailboxes
    from app.mailboxes import connected

    ours = tell(outlook, connected.short, "message", a)
    was = tell(outlook, lambda: mailboxes.current().label([ours], [labels["Work"]], []))
    assert outlook.messages[a]["parentFolderId"] == work
    outlook.folders[work]["parentFolderId"] = TRASH
    assert tell(outlook, lambda: mailboxes.current().put_back([ours], labels["Work"], [ours], was)) == {ours}
    assert outlook.messages[a]["parentFolderId"] == INBOX


def test_one_bad_message_among_those_that_left_doesnt_stop_the_sync(outlook, client, monkeypatch):  # noqa: F811
    sync(outlook, client)
    bad = outlook.add("bad", "Bad one")
    outlook.put(bad, TRASH)
    outlook.add("good", "Boiler service")
    refusing(outlook, monkeypatch, lambda path, _: path.endswith("/" + bad), error(400, "ErrorInvalidIdMalformed"))
    sync(outlook, client)
    assert found(client, "boiler") == ["Boiler service"]


def test_undo_says_what_really_came_back(outlook, client):  # noqa: F811
    house = outlook.folder("House")
    a = outlook.add("a", "Dinner?")
    outlook.add("b", "Lunch?")
    page(client)
    client.post("/api/mail/archive", json={"threads": [thread(client, "Dinner?"), thread(client, "Lunch?")], "batch": "b"})
    outlook.put(a, house)
    assert client.post("/api/mail/undo", json={"batch": "b"}).json()["restored"] == 1
    assert shown(client.get("/api/mail").json()) == {"Lunch?"} == shown(page(client))
    assert outlook.messages[a]["parentFolderId"] == house


def test_spam_leaves_a_reply_being_written(outlook, client):  # noqa: F811
    a = outlook.add("a", "Win", thread="t")
    d = outlook.add("d", "Re: Win", thread="t", folder="drafts", sender="me@outlook.example")
    outlook.messages[d]["isDraft"] = True
    page(client)
    client.post(f"/api/mail/threads/{thread(client, 'Win')}/move", json={"to": "spam", "batch": "b"})
    assert outlook.messages[a]["parentFolderId"] == "F-junkemail=" and outlook.messages[d]["parentFolderId"] == "F-drafts="


@pytest.mark.parametrize("status", [400, 403])
def test_a_folder_the_mailbox_has_no_use_for_can_be_refused(outlook, client, monkeypatch, status):  # noqa: F811
    from app.mailboxes import outlook as box

    tell(outlook, box.forget)
    outlook.add("a", "Dinner?")
    refusing(outlook, monkeypatch, lambda path, _: path.endswith("/mailFolders/syncissues"), error(status, "ErrorInvalidIdMalformed"))
    v = page(client)
    assert v["error"] is None and shown(v) == {"Dinner?"}
    # But never one that decides where mail may go.
    tell(outlook, box.forget)
    refusing(outlook, monkeypatch, lambda path, _: path.endswith("/mailFolders/deleteditems"), error(status, "ErrorInvalidIdMalformed"))
    assert page(client)["error"]


def test_a_saved_search_isnt_a_folder(outlook, client):  # noqa: F811
    outlook.add("a", "Boiler service")
    s = outlook.folder("Unread")
    outlook.folders[s]["@odata.type"] = "#microsoft.graph.mailSearchFolder"
    outlook.fail += [("GET", "F-unread=/messages/delta", error(400, "ErrorInvalidRequest"))] * 3
    sync(outlook, client)
    assert found(client, "boiler") == ["Boiler service"]
    assert "Unread" not in {x["name"] for x in client.get("/api/mail/labels").json()["labels"]}


def test_mail_said_only_to_have_gone_is_looked_for(outlook, client, monkeypatch):  # noqa: F811
    sync(outlook, client)
    a = outlook.add("a", "Boiler service")
    real = outlook._changes

    def only_gone(fid, params):
        reply = real(fid, params)
        if "$deltatoken" in params and fid == INBOX:
            return answer(200, {**reply.json(), "value": [{"id": a, "@removed": {"reason": "deleted"}}]})
        return reply

    monkeypatch.setattr(outlook, "_changes", only_gone)
    sync(outlook, client)
    assert found(client, "boiler") == ["Boiler service"]


def test_a_file_marked_as_shown_in_the_text_is_listed_and_sent_on(outlook, client):  # noqa: F811
    a = outlook.add("a", "Contract", files=[{"name": "contract.pdf", "isInline": True, "data": b"%PDF"}])
    link = outlook.add("b", "Photos", files=[{"name": "Photos & more", "@odata.type": "#microsoft.graph.referenceAttachment"}])
    page(client)
    message = opened(outlook, client, a)[0]
    assert [f["name"] for f in message["files"]] == ["contract.pdf"]
    r = client.post(f"/api/mail/threads/{thread(client, 'Contract')}/forward",
                    json={"message": message["id"], "text": "", "to": [{"address": "z@example.com", "name": ""}]})
    assert r.status_code == 200 and [f["name"] for f in outlook.sent[-1]["files"]] == ["contract.pdf"]
    assert "Photos &amp; more" in opened(outlook, client, link)[0]["html"]


# ---------- one account in trouble ----------


def test_an_account_that_is_down_doesnt_hold_up_the_others(outlook, gmail, client, monkeypatch):  # noqa: F811
    import requests

    outlook.add("a", "Dinner?")
    gmail.add("g1", "From Gmail")
    v = page(client)
    t = thread(client, "Dinner?")
    other = next(x["id"] for b in BOXES for x in v[b] if x["id"] != t)
    client.post("/api/mail/archive", json={"threads": [t, other], "batch": "b"})
    real = outlook.request

    def down(*_, **__):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(outlook, "request", down)
    assert client.post("/api/mail/undo", json={"batch": "b"}).status_code >= 400
    back = {x["id"] for b in BOXES for x in client.get("/api/mail").json()[b]}
    assert other in back and t not in back
    # What didn't come back can still be asked for.
    monkeypatch.setattr(outlook, "request", real)
    assert client.post("/api/mail/undo", json={"batch": "b"}).json()["restored"] == 1
    assert "Dinner?" in shown(client.get("/api/mail").json())


def test_a_list_left_and_no_archive_folder_dont_stop_the_page(outlook, client):  # noqa: F811
    from app.db import connect, transaction
    from app.mailboxes import outlook as box
    from app.modules.mail.backend import left

    del outlook.folders["F-archive="]
    tell(outlook, box.forget)
    tell(outlook, left.remember, "news@shop.example", "Shop", {"how": "page", "status": "done", "page": ""})
    with transaction() as c:
        c.execute("UPDATE mail_unsubscribed SET at = '2026-01-01T00:00:00+00:00'")
    outlook.add("n", "Weekly letter", sender="Shop <news@shop.example>", headers={"List-Unsubscribe": "<https://shop.example/u>"})
    page(client)
    with connect() as c:
        assert c.execute("SELECT status FROM jobs WHERE type = 'mail_refresh' ORDER BY id DESC LIMIT 1").fetchone()[0] == "done"


def test_nothing_is_kept_of_an_account_disconnected_during_a_refresh(outlook, client, monkeypatch):  # noqa: F811
    from app.db import connect
    from app.mailboxes import outlook as box
    from app.modules import job_handler

    outlook.add("a", "Private subject")

    def cut(days):
        assert client.delete(f"/api/mailboxes/{outlook.account}").status_code == 204
        drain()
        return 0

    monkeypatch.setattr(box.mailbox, "older_read_count", cut, raising=False)
    tell(outlook, job_handler("mail_refresh"))
    with connect() as c:
        assert not c.execute("SELECT 1 FROM mail_messages").fetchone() and not c.execute("SELECT 1 FROM mail_inbox").fetchone()
