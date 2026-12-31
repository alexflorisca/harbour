"""Outlook mail on the Email page, in search and in the settings, against a pretend Microsoft."""

import json
from email import message_from_bytes, policy

import pytest
import requests
from pretend_graph import PretendMicrosoft, answer, error
from test_mail_inbox import client, connect_google, drain, gmail, ids, install, know  # noqa: F401

ARCHIVE, INBOX, TRASH, SENT = "F-archive=", "F-inbox=", "F-deleteditems=", "F-sentitems="


@pytest.fixture
def microsoft(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("HARBOUR_MICROSOFT_CLIENT_ID", "00001111-aaaa-2222-bbbb-3333cccc4444")
    from app.config import get_settings

    get_settings.cache_clear()
    return PretendMicrosoft().install(monkeypatch)


def connect(client):  # noqa: F811
    started = client.post("/api/mailboxes/outlook/connect", json={}).json()
    return client.post(f"/api/mailboxes/outlook/connect/{started['id']}").json()


@pytest.fixture
def outlook(microsoft, client):  # noqa: F811
    """A connected Outlook account and nothing else."""
    microsoft.code_typed = True
    microsoft.account = connect(client)["account"]["id"]
    drain()
    microsoft.log.clear()
    return microsoft


def tell(outlook, fn, *args):
    """Run something as the Outlook account."""
    from app.importers import gdrive

    with gdrive.using(outlook.account):
        return fn(*args)


def page(client):  # noqa: F811
    """The Email page once its inboxes have been read again."""
    client.post("/api/mail/refresh")
    drain()
    return client.get("/api/mail").json()


def sync(outlook, client):  # noqa: F811
    from app import gmail_index

    tell(outlook, gmail_index.sync)
    drain()


def found(client, q):  # noqa: F811
    return [i["title"] for i in client.get("/api/items", params={"q": q, "source": "gmail"}).json()["items"]]


def thread(client, subject):  # noqa: F811
    v = client.get("/api/mail").json()
    return next(t for b in ("important", "new", "feed", "promo", "paper") for t in v[b] if t["subject"] == subject)["id"]


# ---------- connecting ----------


def test_connecting_with_a_code(microsoft, client):  # noqa: F811
    started = client.post("/api/mailboxes/outlook/connect", json={}).json()
    assert started["code"] == "ABCD-1234" and started["url"].startswith("https://microsoft.com/")
    ask = f"/api/mailboxes/outlook/connect/{started['id']}"
    assert client.post(ask).json() == {"done": False, "account": None}
    microsoft.code_typed = True
    from app.mailboxes import microsoft as signing_in

    signing_in._pending()[started["id"]].asked_at = 0
    done = client.post(ask).json()
    assert done["done"] and done["account"]["email"] == "me@outlook.example" and done["account"]["can_act"]
    # Once only.
    assert client.post(ask).status_code == 400
    assert client.get("/api/mailboxes").json()["accounts"] == [done["account"]]


def test_what_it_signs_in_with_is_sealed(outlook, install):  # noqa: F811
    from app.config import get_settings
    from app.db import connect as db

    with db() as c:
        kept = json.dumps([dict(r) for r in c.execute("SELECT key, value FROM kv")])
    assert "mail_secret@" in kept and "refresh-" not in kept and "access-" not in kept
    key = get_settings().data_dir / "secret.key"
    assert key.stat().st_mode & 0o077 == 0


def test_the_copy_in_drive_has_no_sign_in(outlook):
    import sqlite3

    from app.config import get_settings
    from app.drive_backup import forget_secrets

    copy = sqlite3.connect(":memory:")
    copy.row_factory = sqlite3.Row
    live = sqlite3.connect(get_settings().db_path)
    live.backup(copy)
    live.close()
    forget_secrets(copy)
    assert not copy.execute("SELECT 1 FROM kv WHERE key LIKE 'mail_secret%'").fetchone()


def test_an_organisation_that_wants_an_administrator_is_said_plainly(microsoft, client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(microsoft, "login", lambda url, data: answer(400, {
        "error": "invalid_grant", "error_description": "AADSTS65001: The user or administrator has not consented"}))
    r = client.post("/api/mailboxes/outlook/connect", json={})
    assert r.status_code == 400 and "IT team" in r.json()["detail"]
    monkeypatch.setattr(microsoft, "login", lambda url, data: answer(400, {
        "error": "invalid_client", "error_description": "AADSTS70002: The client application must be marked as 'mobile.'"}))
    r = client.post("/api/mailboxes/outlook/connect", json={})
    assert r.status_code == 400 and "public client flows" in r.json()["detail"]


def test_coming_back_from_microsofts_page(microsoft, client, monkeypatch):  # noqa: F811
    from app.config import get_settings

    monkeypatch.setenv("HARBOUR_MICROSOFT_CLIENT_SECRET", "shh")
    get_settings.cache_clear()
    url = client.post("/api/mailboxes/outlook/connect", json={"back": "https://evil.example/"}).json()["url"]
    state = dict(p.split("=") for p in url.split("?")[1].split("&"))["state"]
    # One made up, or started by someone else.
    assert client.get("/api/mailboxes/outlook/callback", params={"state": "other", "code": "good"}).status_code == 400
    r = client.get("/api/mailboxes/outlook/callback", params={"state": state, "code": "good"}, follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"].startswith("/")
    assert len(client.get("/api/mailboxes").json()["accounts"]) == 1
    again = client.get("/api/mailboxes/outlook/callback", params={"state": state, "code": "good"}, follow_redirects=False)
    assert again.status_code == 400


def test_each_renewed_sign_in_replaces_the_last(outlook, client):  # noqa: F811
    from app.mailboxes import microsoft as signing_in

    for _ in range(3):
        tell(outlook, lambda: signing_in._tokens().clear())
        client.post("/api/mail/refresh")
        drain()
    assert outlook.renewals == 3 and not client.get("/api/mailboxes").json()["accounts"][0]["error"]


def test_a_token_taken_back_early_is_renewed_once(outlook, client):  # noqa: F811
    outlook.add("a", "Dinner?")
    outlook.access = "changed"
    assert len(page(client)["new"]) == 1
    assert outlook.renewals == 1


def test_being_signed_out_is_said_and_the_rest_carries_on(outlook, gmail, client):  # noqa: F811
    know("sam@example.com")
    gmail.add("g1", "From Gmail")
    outlook.refresh = "something else"
    from app.mailboxes import microsoft as signing_in

    tell(outlook, lambda: signing_in._tokens().clear())
    v = page(client)
    assert ids(v["important"]) == ["ag1"]
    account = client.get("/api/mailboxes").json()["accounts"][0]
    assert "signed Harbour out of me@outlook.example" in account["error"] and "secret words" not in json.dumps(v)
    assert "me@outlook.example" in v["error"]["text"] and v["error"]["reconnect"]


def test_a_sign_in_only_goes_to_graph(outlook):
    from app.importers import gdrive
    from app.mailboxes import microsoft as signing_in

    for address in ("https://graph.microsoft.com.evil.example/v1.0/me", "https://evil.example/", "http://graph.microsoft.com/v1.0/me"):
        with pytest.raises(gdrive.DriveError):
            tell(outlook, signing_in.call, "GET", address)
    assert not outlook.log


# ---------- reading ----------


def test_the_inbox(outlook, client):  # noqa: F811
    know("sam@example.com")
    outlook.add("a", "Dinner?", flagged=True)
    outlook.add("b", "Lunch?", read=True, days_ago=1)
    outlook.add("c", "Re: Lunch?", folder="sentitems", thread="b", sender="me@outlook.example", read=True)
    outlook.add("d", "Junk", folder="junkemail")
    outlook.add("e", "Up to 50% off everything", sender="Shop <news@shop.example>", headers={"List-Unsubscribe": "<https://shop.example/u>"})
    v = page(client)
    assert v["granted"] and v["can_act"] and v["address"] == "me@outlook.example"
    lunch, dinner = sorted(v["important"], key=lambda t: t["subject"], reverse=True)
    assert (lunch["subject"], lunch["answered"], lunch["unread"]) == ("Lunch?", True, False)
    assert (dinner["starred"], dinner["unread"]) == (True, True)
    assert [t["subject"] for t in v["promo"]] == ["Up to 50% off everything"]
    assert dinner["link"] == f"/email?mail={dinner['id']}"


def test_reading_one(outlook, client):  # noqa: F811
    outlook.add("a", "Plans", body='<p>Hi <b>there</b></p><img src="cid:pic1">', files=[
        {"name": "plan.pdf", "data": b"%PDF"},
        {"name": "pic.png", "contentType": "image/png", "contentId": "pic1", "isInline": True, "data": b"png!"},
        {"name": "In OneDrive", "@odata.type": "#microsoft.graph.referenceAttachment"}])
    page(client)
    t = client.get(f"/api/mail/threads/{thread(client, 'Plans')}").json()
    m = t["messages"][0]
    assert m["address"] == "sam@example.com" and m["answer"]["to"][0]["name"] == "Sam Lee"
    assert [f["name"] for f in m["files"]] == ["plan.pdf"]
    assert client.get(m["files"][0]["url"]).content == b"%PDF"
    assert t["in_inbox"] and not t["starred"]
    # Reading it here changes nothing there.
    assert all(method == "GET" for method, _ in outlook.log)


def test_an_invitation_comes_with_its_calendar_file(outlook, client):  # noqa: F811
    mid = outlook.add("a", "Meeting", kind="#microsoft.graph.eventMessageRequest")
    outlook.whole[mid] = (b"MIME-Version: 1.0\r\nContent-Type: multipart/alternative; boundary=x\r\n\r\n--x\r\nContent-Type: text/calendar; "
                          b"method=REQUEST\r\n\r\nBEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n--x--\r\n")
    page(client)
    m = client.get(f"/api/mail/threads/{thread(client, 'Meeting')}").json()["messages"][0]
    assert m["calendar"].startswith("BEGIN:VCALENDAR")


def test_new_mail_is_noticed_with_one_request(outlook, client):  # noqa: F811
    from app.modules.mail.backend import inbox

    a = outlook.add("a", "Dinner?")
    page(client)
    outlook.log.clear()
    assert not inbox.watch() and len(outlook.log) == 1
    outlook.messages[a]["isRead"] = True
    assert inbox.watch()
    drain()
    assert not inbox.watch()
    outlook.add("b", "Lunch?")
    assert inbox.watch()
    # And it shows before the inbox is listed again.
    v = client.get("/api/mail").json()
    assert {t["subject"] for t in v["important"] + v["new"]} == {"Dinner?", "Lunch?"}


# ---------- searching ----------


def test_mail_is_found_in_a_search(outlook, client):  # noqa: F811
    outlook.add("a", "Boiler service")
    outlook.add("b", "Old boiler", folder=outlook.folder("House"), days_ago=900)
    for folder in ("junkemail", "deleteditems", "drafts"):
        outlook.add(folder, f"Boiler in {folder}", folder=folder)
    outlook.add("p", "Boiler sale, up to 50% off", headers={"List-Id": "x"})
    sync(outlook, client)
    assert sorted(found(client, "boiler")) == ["Boiler service", "Old boiler"]
    outlook.log.clear()
    sync(outlook, client)
    # Nothing has happened, so nothing is read again.
    assert not [p for _, p in outlook.log if p.startswith("/me/messages/")]


def test_search_follows_what_happens_in_the_mailbox(outlook, client):  # noqa: F811
    house = outlook.folder("House")
    moved, binned, gone, thrown = (outlook.add(x, f"Boiler {x}") for x in ("moved", "binned", "gone", "thrown"))
    sync(outlook, client)
    before = {i["title"]: i["id"] for i in client.get("/api/items", params={"q": "boiler"}).json()["items"]}
    assert len(before) == 4
    outlook.put(moved, house)
    outlook.put(binned, "deleteditems")
    outlook.delete(gone)
    outlook.put(thrown, "junkemail")
    outlook.add("new", "Boiler new")
    sync(outlook, client)
    after = {i["title"]: i["id"] for i in client.get("/api/items", params={"q": "boiler"}).json()["items"]}
    assert sorted(after) == ["Boiler moved", "Boiler new"]
    # The same item as before, so what was linked to it still is.
    assert after["Boiler moved"] == before["Boiler moved"]


def test_a_folder_thrown_away_takes_its_mail_with_it(outlook, client):  # noqa: F811
    house = outlook.folder("House")
    outlook.add("a", "Boiler one", folder=house)
    outlook.add("b", "Boiler two")
    sync(outlook, client)
    outlook.folders[house]["parentFolderId"] = TRASH
    sync(outlook, client)
    assert found(client, "boiler") == ["Boiler two"]


def test_a_list_of_changes_that_has_run_out_is_started_again(outlook, client):  # noqa: F811
    a = outlook.add("a", "Boiler one")
    outlook.add("b", "Boiler two")
    sync(outlook, client)
    outlook.delete(a)
    outlook.fail.append(("GET", "inbox=/messages/delta", error(410, "syncStateNotFound")))
    sync(outlook, client)
    assert found(client, "boiler") == ["Boiler two"]


def test_a_first_read_that_stops_drops_nothing(outlook, client):  # noqa: F811
    from app import gmail_index
    from app.importers import gdrive

    outlook.add("a", "Boiler one")
    sync(outlook, client)
    outlook.fail += [("GET", "archive=/messages/delta", error(500, "Oops"))]
    with pytest.raises(gdrive.DriveError):
        tell(outlook, gmail_index.sync, True)
    assert found(client, "boiler") == ["Boiler one"]


@pytest.mark.parametrize("q, place, expected", [
    ("boiler", "all", ["Boiler, please", "Old boiler"]), ("from:sam boiler", "all", ["Boiler, please"]),
    ('"boiler, please"', "all", ["Boiler, please"]), ("subject:boiler is:unread", "all", ["Boiler, please"]),
    ("has:attachment", "all", ["Old boiler"]), ("before:2000/01/01", "all", []), ("", "starred", ["Old boiler"]),
    ("", "spam", ["Boiler spam"]), ("boiler", "trash", ["Boiler bin"]), ("", "sent", ["My boiler"]),
    ('say "OR" \\" ', "all", []), ("(", "all", []),
])
def test_finding(outlook, client, q, place, expected):  # noqa: F811
    outlook.add("a", "Boiler, please")
    outlook.add("b", "Old boiler", sender="ann@example.com", folder="archive", days_ago=99, read=True, flagged=True,
                files=[{"name": "a.pdf"}])
    outlook.add("c", "Boiler spam", folder="junkemail")
    outlook.add("d", "Boiler bin", folder="deleteditems")
    outlook.add("e", "My boiler", folder="sentitems", sender="me@outlook.example", days_ago=100)
    r = client.get("/api/mail/find", params={"q": q, "place": place})
    assert r.status_code == 200, r.text
    subjects = [t["subject"] for t in r.json()["threads"]]
    assert subjects == expected or (place == "all" and [s for s in subjects if s != "My boiler"] == expected)


def test_finding_a_page_at_a_time_shows_each_conversation_once(outlook, client):  # noqa: F811
    for i in range(60):
        outlook.add(f"m{i:02}", f"Note {i}", thread=f"t{i % 30}", days_ago=i)
    seen, after = [], None
    while True:
        v = client.get("/api/mail/find", params={"q": "note", **({"after": after} if after else {})}).json()
        seen += ids(v["threads"])
        if not (after := v["next"]):
            break
    assert len(seen) == len(set(seen)) == 30


def test_a_made_up_place_to_carry_on_from_is_refused(outlook, client):  # noqa: F811
    import base64

    for inner in ('{"next": "https://evil.example/", "seen": []}', "nonsense", "[]"):
        after = base64.urlsafe_b64encode(json.dumps({outlook.account: inner}).encode()).decode()
        r = client.get("/api/mail/find", params={"q": "x", "after": after})
        assert r.status_code in (422, 502)
    assert not outlook.log


def test_what_it_cant_look_for_is_said(outlook, gmail, client):  # noqa: F811
    r = client.get("/api/mail/find", params={"q": "larger:5M", "account": outlook.account})
    assert r.status_code == 422 and "Outlook can’t search with “larger:5M”" in r.json()["detail"]
    # The other account is still searched.
    v = client.get("/api/mail/find", params={"q": "larger:5M"}).json()
    assert v["threads"] == [] and "Outlook" in v["unsearched"][0]


# ---------- moving ----------


def test_archiving_and_undoing(outlook, client):  # noqa: F811
    a = outlook.add("a", "Dinner?")
    page(client)
    t = thread(client, "Dinner?")
    assert client.post("/api/mail/archive", json={"threads": [t], "batch": "b"}).json() == {"archived": 1}
    assert outlook.messages[a]["parentFolderId"] == ARCHIVE
    assert client.post("/api/mail/undo", json={"batch": "b"}).json() == {"restored": 1}
    assert outlook.messages[a]["parentFolderId"] == INBOX


def test_undoing_a_trashed_conversation_puts_each_email_back_where_it_was(outlook, client):  # noqa: F811
    house = outlook.folder("House")
    was = {outlook.add("a", "Dinner?", thread="t"): INBOX, outlook.add("b", "Re: Dinner?", thread="t", folder=house): house,
           outlook.add("c", "Re: Dinner?", thread="t", folder="sentitems", sender="me@outlook.example"): SENT}
    already = outlook.add("d", "Re: Dinner?", thread="t", folder="deleteditems")
    page(client)
    t = thread(client, "Dinner?")
    assert client.post(f"/api/mail/threads/{t}/move", json={"to": "trash", "batch": "b"}).status_code == 204
    assert {outlook.messages[m]["parentFolderId"] for m in was} == {TRASH}
    client.post("/api/mail/undo", json={"batch": "b"})
    assert {m: outlook.messages[m]["parentFolderId"] for m in was} == was
    assert outlook.messages[already]["parentFolderId"] == TRASH


def test_undo_leaves_alone_what_has_been_moved_since(outlook, client):  # noqa: F811
    house = outlook.folder("House")
    a = outlook.add("a", "Dinner?")
    page(client)
    client.post("/api/mail/archive", json={"threads": [thread(client, "Dinner?")], "batch": "b"})
    outlook.put(a, house)
    client.post("/api/mail/undo", json={"batch": "b"})
    assert outlook.messages[a]["parentFolderId"] == house


def test_archiving_leaves_alone_what_was_filed_meanwhile(outlook, client):  # noqa: F811
    house = outlook.folder("House")
    a = outlook.add("a", "Dinner?")
    page(client)
    t = thread(client, "Dinner?")
    outlook.put(a, house)
    client.post("/api/mail/archive", json={"threads": [t], "batch": "b"})
    client.post("/api/mail/undo", json={"batch": "b"})
    assert outlook.messages[a]["parentFolderId"] == house


def test_a_move_that_fails_part_way_can_be_undone(outlook, client):  # noqa: F811
    mids = [outlook.add(f"m{i}", "Dinner?", thread="t") for i in range(3)]
    page(client)
    t = thread(client, "Dinner?")
    outlook.fail.append(("POST", "m1.*/move", error(403, "ErrorAccessDenied")))
    assert client.post("/api/mail/archive", json={"threads": [t], "batch": "b"}).status_code == 502
    moved = [m for m in mids if outlook.messages[m]["parentFolderId"] == ARCHIVE]
    assert mids[1] not in moved
    client.post("/api/mail/undo", json={"batch": "b"})
    assert {outlook.messages[m]["parentFolderId"] for m in mids} == {INBOX}


def test_a_move_whose_answer_was_lost_is_looked_up_and_can_be_undone(outlook, client):  # noqa: F811
    a = outlook.add("a", "Dinner?")
    page(client)
    outlook.fail.append(("POST", "/move", ("after", requests.ConnectionError("lost"))))
    assert client.post("/api/mail/archive", json={"threads": [thread(client, "Dinner?")], "batch": "b"}).json() == {"archived": 1}
    assert outlook.messages[a]["parentFolderId"] == ARCHIVE
    client.post("/api/mail/undo", json={"batch": "b"})
    assert outlook.messages[a]["parentFolderId"] == INBOX


def test_clearing_old_mail_keeps_what_is_flagged_or_unread(outlook, client):  # noqa: F811
    old = outlook.add("a", "Old", days_ago=50, read=True)
    kept = [outlook.add("b", "Flagged", days_ago=50, read=True, flagged=True), outlook.add("c", "Unread", days_ago=50),
            outlook.add("d", "Recent", days_ago=5, read=True)]
    assert page(client)["dealt_with"]["older"] == 1
    client.post("/api/mail/archive", json={"threads": [], "older": True})
    assert outlook.messages[old]["parentFolderId"] == ARCHIVE
    assert {outlook.messages[m]["parentFolderId"] for m in kept} == {INBOX}


def test_folders(outlook, client):  # noqa: F811
    house = outlook.folder("House")
    outlook.folder("Bills", parent=house)
    a = outlook.add("a", "Dinner?")
    mine = outlook.add("b", "Re: Dinner?", thread="a", folder="sentitems", sender="me@outlook.example")
    labels = {x["name"]: x["id"] for x in client.get("/api/mail/labels").json()["labels"]}
    assert sorted(labels) == ["House", "House/Bills"]
    page(client)
    t = thread(client, "Dinner?")
    put = f"/api/mail/threads/{t}/labels"
    assert client.put(put, json={"add": [labels["House"]]}).status_code == 204
    # What you sent stays in Sent.
    assert outlook.messages[a]["parentFolderId"] == house and outlook.messages[mine]["parentFolderId"] == SENT
    shown = client.get(f"/api/mail/threads/{t}").json()
    assert shown["labels"] == [labels["House"]] and not shown["in_inbox"]
    assert [x["subject"] for x in client.get("/api/mail/find", params={"label": labels["House"]}).json()["threads"]] == ["Dinner?"]
    assert shown["folders"] and shown["provider"] == "Outlook"
    assert client.get("/api/mail").json()["important"] == []
    client.put(put, json={"remove": [labels["House"]]})
    assert outlook.messages[a]["parentFolderId"] == ARCHIVE
    client.post(f"/api/mail/threads/{t}/move", json={"to": "inbox"})
    assert outlook.messages[a]["parentFolderId"] == INBOX and outlook.messages[mine]["parentFolderId"] == SENT


def renamed(outlook, old, new):
    """A folder deleted and made again, which gives it another id."""
    outlook.folders[new] = {**outlook.folders.pop(old), "id": new}
    return new


def test_a_folder_that_has_gone_is_not_mistaken_for_the_email(outlook, client):  # noqa: F811
    a = outlook.add("a", "Dinner?")
    v = page(client)
    client.post("/api/mail/archive", json={"threads": ids(v["new"]), "batch": "one"})
    client.post("/api/mail/undo", json={"batch": "one"})
    assert outlook.messages[a]["parentFolderId"] == INBOX
    # Its archive is another folder now, found by its name.
    other = renamed(outlook, ARCHIVE, "F-archive2=")
    outlook.names = {"archive": other}
    assert client.post("/api/mail/archive", json={"threads": ids(v["new"]), "batch": "two"}).json() == {"archived": 1}
    assert outlook.messages[a]["parentFolderId"] == other
    client.post("/api/mail/undo", json={"batch": "two"})
    assert outlook.messages[a]["parentFolderId"] == INBOX


def test_moving_to_a_folder_deleted_meanwhile_says_so(outlook, client):  # noqa: F811
    house = outlook.folder("House")
    a = outlook.add("a", "Dinner?")
    page(client)
    t = thread(client, "Dinner?")
    [label] = [x["id"] for x in client.get("/api/mail/labels").json()["labels"]]
    del outlook.folders[house]
    r = client.put(f"/api/mail/threads/{t}/labels", json={"add": [label], "batch": "b"})
    assert r.status_code >= 400 and "folder" in r.json()["detail"]
    assert outlook.messages[a]["parentFolderId"] == INBOX and thread(client, "Dinner?") == t


def test_undoing_a_move_to_a_folder(outlook, client):  # noqa: F811
    house = outlook.folder("House")
    first = outlook.add("a", "Dinner?", folder="archive", days_ago=1)
    second = outlook.add("b", "Re: Dinner?", thread="a")
    third = outlook.add("c", "Re: Dinner?", thread="a")
    page(client)
    t = thread(client, "Re: Dinner?")
    [label] = [x["id"] for x in client.get("/api/mail/labels").json()["labels"]]
    assert client.put(f"/api/mail/threads/{t}/labels", json={"add": [label], "batch": "b"}).status_code == 204
    assert {outlook.messages[m]["parentFolderId"] for m in (first, second, third)} == {house}
    # Filed elsewhere since, and a new one that wasn't part of it.
    outlook.put(third, "deleteditems")
    later = outlook.add("d", "Re: Dinner?", thread="a", folder=house)
    assert client.post("/api/mail/undo", json={"batch": "b"}).json()["restored"]
    assert [outlook.messages[m]["parentFolderId"] for m in (first, second, third, later)] == [ARCHIVE, INBOX, TRASH, house]


def test_mail_kept_out_of_a_list_comes_back_when_it_is_let_in(outlook, client):  # noqa: F811
    from app.mailboxes import outlook as box

    a = outlook.add("a", "Offers")
    [ours] = page(client)["new"][0:1]
    ours = client.get(f"/api/mail/threads/{ours['id']}").json()["messages"][0]["id"]
    tell(outlook, box.mailbox.move, [ours], "archive")
    tell(outlook, box.mailbox.put_back, [], None, [ours], {ours: ""})
    assert outlook.messages[a]["parentFolderId"] == INBOX


def test_a_file_in_mail_that_is_not_kept_opens(outlook, client):  # noqa: F811
    outlook.add("a", "Junk", folder="junkemail", files=[{"name": "a.pdf", "data": b"%PDF-1.4 x"}])
    [t] = client.get("/api/mail/find", params={"place": "spam"}).json()["threads"]
    [m] = client.get(f"/api/mail/threads/{t['id']}").json()["messages"]
    assert client.get(m["files"][0]["url"]).content == b"%PDF-1.4 x"


def test_turned_off_and_on_while_it_is_read(outlook, client, monkeypatch):  # noqa: F811
    from app.mailboxes import outlook as box

    for i in range(3):
        outlook.add(f"m{i}", f"Boiler {i}")
    sync(outlook, client)
    outlook.add("new", "Boiler new")
    real = box.Outlook.changes

    def changes(self, *args):
        found = real(self, *args)
        monkeypatch.setattr(box.Outlook, "changes", real)
        for on in (False, True):
            client.put(f"/api/mailboxes/{outlook.account}/on", json={"on": on})
        return found

    monkeypatch.setattr(box.Outlook, "changes", changes)
    sync(outlook, client)
    assert sorted(found(client, "boiler")) == ["Boiler 0", "Boiler 1", "Boiler 2", "Boiler new"]


@pytest.mark.parametrize("what", [error(503, "Busy"), requests.ConnectionError("lost")])
def test_one_account_that_is_down_leaves_the_others_to_be_searched(outlook, gmail, client, what):  # noqa: F811
    gmail.add("g1", "From Gmail")
    page(client)
    outlook.fail += [("GET", ".", what)] * 20
    v = client.get("/api/mail/find", params={"q": "gmail"}).json()
    assert [t["subject"] for t in v["threads"]] == ["From Gmail"] and "Outlook" in v["unsearched"][0]
    outlook.fail += [("GET", ".", what)] * 20
    assert client.get("/api/mail/labels").status_code == 200


def test_a_sign_in_that_fails_as_it_sends_did_not_send(outlook, client, monkeypatch):  # noqa: F811
    from app.mailboxes import microsoft as ms

    outlook.fail.append(("POST", "/send", error(401, "InvalidAuthenticationToken")))
    monkeypatch.setattr(ms.requests, "post", lambda *a, **k: answer(503, {}))
    outlook.add("a", "Dinner?")
    page(client)
    r = reply(client)
    assert r.status_code == 502 and "may have gone" not in r.json()["detail"] and not outlook.sent
    assert not outlook.in_folder("drafts")


@pytest.mark.parametrize("typed", ["older_than:9000y", "from:(amy OR bob)", "{amy bob}", "from:{amy bob}"])
def test_a_search_it_cannot_do_is_refused(typed):
    from app import mailboxes
    from app.mailboxes import query

    with pytest.raises(mailboxes.NotUnderstood):
        query.read(typed, "Outlook")
    assert query.read("to:me from:ann", "Outlook", "me@x.example").to == ["me@x.example"]


def test_marking(outlook, client):  # noqa: F811
    a = outlook.add("a", "Dinner?")
    page(client)
    t = thread(client, "Dinner?")
    client.put(f"/api/mail/threads/{t}/star", json={"starred": True})
    client.put(f"/api/mail/threads/{t}/read", json={"read": True})
    assert outlook.messages[a]["flag"]["flagStatus"] == "flagged" and outlook.messages[a]["isRead"]


def test_nothing_it_does_deletes_an_email():
    from pathlib import Path

    import app.mailboxes

    code = "".join(p.read_text() for p in Path(app.mailboxes.__file__).parent.glob("*.py"))
    assert code.count('"DELETE"') == 1 and "permanentDelete" not in code


# ---------- sending ----------


def reply(client, subject="Dinner?", **words):  # noqa: F811
    return client.post(f"/api/mail/threads/{thread(client, subject)}/reply", json={"text": "Yes, lovely", **words})


def test_a_reply_joins_the_conversation(outlook, client):  # noqa: F811
    outlook.add("a", "Dinner?", body='<img src="cid:logo">', files=[{"name": "logo.png", "isInline": True, "contentId": "logo"}])
    page(client)
    t = thread(client, "Dinner?")
    r = reply(client, cc=[{"name": "Ann", "address": "ann@example.com"}], bcc=[{"address": "hidden@example.com"}],
              nudge_at="2027-06-01T09:00:00Z")
    assert r.status_code == 200, r.text
    (sent,) = outlook.sent
    assert sent["body"] == {"contentType": "text", "content": "Yes, lovely\n"} and sent["subject"] == "Re: Dinner?"
    assert [p["emailAddress"]["address"] for k in ("toRecipients", "ccRecipients", "bccRecipients") for p in sent[k]] == [
        "sam@example.com", "ann@example.com", "hidden@example.com"]
    # The pictures of the email answered don't go back with it.
    assert sent["files"] == []
    shown = client.get(f"/api/mail/threads/{t}").json()
    assert [m["mine"] for m in shown["messages"]] == [False, True] and shown["messages"][1]["id"] == r.json()["id"]
    assert shown["nudge"]


def test_a_reply_with_files_small_and_large(outlook, client):  # noqa: F811
    outlook.add("a", "Dinner?")
    page(client)
    big = b"x" * 9_000_000
    r = client.post(f"/api/mail/threads/{thread(client, 'Dinner?')}/reply/files", data={"body": json.dumps({"text": "Here"})},
                    files=[("file", ("small.txt", b"small", "text/plain")), ("file", ("big.bin", big, "application/pdf"))])
    assert r.status_code == 200, r.text
    files = {f["name"]: f["data"] for f in outlook.sent[0]["files"]}
    assert files == {"small.txt": b"small", "big.bin": big}


def new_email(client, outlook):  # noqa: F811
    d = client.post("/api/mail/drafts", json={"account": outlook.account, "subject": "Hello", "html": "<p>Hi <b>Ann</b></p>",
                                              "to": [{"address": "ann@example.com", "name": "Ann"}]}).json()
    assert client.post(f"/api/mail/drafts/{d['id']}/send").status_code == 200
    from app.db import transaction

    with transaction() as c:
        c.execute("UPDATE jobs SET run_after = NULL")
    drain()
    return client.get("/api/mail/drafts").json()["drafts"]


def test_a_new_email(outlook, client):  # noqa: F811
    assert new_email(client, outlook) == []
    (sent,) = outlook.sent
    assert sent["body"]["contentType"] == "html" and "<b>Ann</b>" in sent["body"]["content"]
    assert sent["toRecipients"] == [{"emailAddress": {"address": "ann@example.com", "name": "Ann"}}]


@pytest.mark.parametrize("what", [requests.ConnectionError("lost"), error(503, "Busy"), error(504, "Timeout"),
                                  ("after", requests.ReadTimeout("lost"))])
def test_an_email_that_may_have_gone_is_never_sent_again(outlook, client, what):  # noqa: F811
    outlook.fail.append(("POST", "/send$", what))
    (kept,) = new_email(client, outlook)
    assert kept["status"] == "failed" and "may have gone" in kept["error"]
    assert len([1 for m, p in outlook.log if p.endswith("/send")]) == 1 and len(outlook.sent) <= 1


def test_being_told_to_wait_before_sending_is_not_a_failure(outlook, client):  # noqa: F811
    outlook.fail.append(("POST", "/send$", error(429, "TooManyRequests")))
    assert new_email(client, outlook) == [] and len(outlook.sent) == 1


def test_an_email_refused_is_handed_back_and_its_draft_put_away(outlook, client):  # noqa: F811
    outlook.fail.append(("POST", "/send$", error(400, "ErrorInvalidRecipients", "At least one recipient isn't valid.")))
    (kept,) = new_email(client, outlook)
    assert kept["status"] == "failed" and "recipient" in kept["error"] and "may have gone" not in kept["error"]
    assert not outlook.sent and [m["parentFolderId"] for m in outlook.messages.values()] == [TRASH]


def test_losing_the_connection_before_sending_says_it_didnt_go(outlook, client):  # noqa: F811
    outlook.add("a", "Dinner?")
    page(client)
    outlook.fail.append(("PATCH", "draft", requests.ConnectionError("lost")))
    r = reply(client)
    assert r.status_code == 502 and "may have gone" not in r.json()["detail"] and not outlook.sent
    assert not outlook.in_folder("drafts")


def test_answering_an_invitation_sends_the_whole_email(outlook):
    from email.message import EmailMessage

    from app.mailboxes import outlook as box

    m = EmailMessage()
    m["To"], m["Subject"] = "ann@example.com", "Accepted: Lunch"
    m.set_content("Accepted")
    m.add_alternative("BEGIN:VCALENDAR\r\nEND:VCALENDAR", subtype="calendar", params={"method": "REPLY"})
    tell(outlook, lambda: box.mailbox.send(m, small=True))
    whole = message_from_bytes(outlook.whole[outlook.sent[0]["id"]], policy=policy.default)
    assert [p.get_content_type() for p in whole.walk()][-1] == "text/calendar"


INVITED = """BEGIN:VCALENDAR
VERSION:2.0
METHOD:REQUEST
BEGIN:VEVENT
UID:lunch@mail.example
DTSTART:20270123T123000Z
DTEND:20270123T133000Z
SEQUENCE:{sequence}
ORGANIZER;CN=Ann:mailto:ann@example.com
ATTENDEE;PARTSTAT=NEEDS-ACTION:mailto:me@outlook.example
SUMMARY:Lunch
END:VEVENT
END:VCALENDAR
"""


def test_an_invitation_is_answered_without_a_calendar(outlook, client):  # noqa: F811
    def look(sequence=0):
        return client.post("/api/calendar/invitation", json={"calendar": INVITED.format(sequence=sequence), "account": outlook.account}).json()

    d = look()
    assert d["state"] == "open" and d["event"]["title"] == "Lunch" and d["my_answer"] == "none" and d["email_only"]
    r = client.put("/api/calendar/invitation/answer",
                   json={"calendar": INVITED.format(sequence=0), "account": outlook.account, "answer": "yes", "note": "See you"})
    assert r.status_code == 204, r.text
    whole = message_from_bytes(outlook.whole[outlook.sent[0]["id"]], policy=policy.default)
    said = whole.get_body(("plain",)).get_content()
    reply = [p for p in whole.walk() if p.get_content_type() == "text/calendar"][0].get_content()
    assert "See you" in said and "PARTSTAT=ACCEPTED:mailto:me@outlook.example" in reply and "mailto:ann@example.com" in whole.as_string() + reply
    assert (look()["my_answer"], look()["my_note"]) == ("yes", "See you")
    # Moved to another time, it asks again.
    assert look(sequence=1)["my_answer"] == "none"
    outlook.fail.append(("POST", "/send", requests.ConnectionError("lost")))
    r = client.put("/api/calendar/invitation/answer",
                   json={"calendar": INVITED.format(sequence=1), "account": outlook.account, "answer": "no"})
    assert r.status_code == 502 and "may not have been sent" in r.json()["detail"] and look(sequence=1)["my_answer"] == "none"


def test_the_settings_page_reads_its_folders_and_leaves_one_out(outlook, client):  # noqa: F811
    house = outlook.folder("House")
    outlook.add("a", "Roof quote", folder=house)
    sync(outlook, client)
    assert [a["address"] for a in client.get("/api/gmail/status").json()["accounts"]] == ["me@outlook.example"]
    of = {"account": outlook.account}
    [label] = client.get("/api/gmail/labels", params=of).json()["labels"]
    assert label["name"] == "House" and found(client, "roof") == ["Roof quote"]
    assert client.put(f"/api/gmail/labels/{label['id']}", params=of, json={"left_out": True}).json() == {"dropped": 1}
    assert found(client, "roof") == []


# ---------- several accounts, and leaving ----------


def test_gmail_and_outlook_side_by_side(outlook, gmail, client):  # noqa: F811
    know("sam@example.com")
    gmail.add("g1", "From Gmail")
    a = outlook.add("a", "From Outlook")
    v = page(client)
    assert {t["subject"]: t["account_id"] for t in v["important"]} == {"From Gmail": "main", "From Outlook": outlook.account}
    client.post("/api/mail/archive", json={"threads": ids(v["important"]), "batch": "b"})
    assert outlook.messages[a]["parentFolderId"] == ARCHIVE and "INBOX" not in gmail.messages["g1"]["labelIds"]
    client.post("/api/mail/undo", json={"batch": "b"})
    assert outlook.messages[a]["parentFolderId"] == INBOX and "INBOX" in gmail.messages["g1"]["labelIds"]


def test_disconnecting_drops_its_mail_and_nothing_else(outlook, gmail, client):  # noqa: F811
    outlook.add("a", "Boiler service")
    gmail.add("g1", "From Gmail")
    page(client)
    sync(outlook, client)
    before = {m: dict(x) for m, x in outlook.messages.items()}
    assert found(client, "boiler")
    assert client.delete(f"/api/mailboxes/{outlook.account}").status_code == 204
    drain()
    v = client.get("/api/mail").json()
    assert [t["subject"] for t in v["new"]] == ["From Gmail"] and not found(client, "boiler")
    assert outlook.messages == before
    from app.db import connect as db

    with db() as c:
        assert not c.execute("SELECT 1 FROM mail_ids").fetchone()
        assert not c.execute("SELECT 1 FROM kv WHERE key LIKE '%@ms-%' AND key NOT LIKE 'gmail_forgotten@%'").fetchall()
    assert client.get("/api/mailboxes").json()["accounts"] == []


def test_turning_it_off_and_on(outlook, client):  # noqa: F811
    outlook.add("a", "Boiler service")
    sync(outlook, client)
    assert not client.put(f"/api/mailboxes/{outlook.account}/on", json={"on": False}).json()["on"]
    assert not found(client, "boiler") and not client.get("/api/mail").json()["granted"]
    client.put(f"/api/mailboxes/{outlook.account}/on", json={"on": True})
    drain()
    assert found(client, "boiler") == ["Boiler service"]


def test_being_asked_to_slow_down(outlook, client):  # noqa: F811
    outlook.add("a", "Dinner?")
    outlook.fail += [("GET", "inbox/messages", error(429, "ApplicationThrottled")), ("GET", "sentitems/messages", error(503, "Busy"))]
    assert [t["subject"] for t in page(client)["new"]] == ["Dinner?"]


def test_harbours_own_registration_is_used_until_someone_gives_theirs(client):  # noqa: F811
    from app.mailboxes import microsoft as signing_in

    theirs = "00001111-aaaa-2222-bbbb-3333cccc4444"
    outlook = client.get("/api/mailboxes").json()["outlook"]
    assert outlook["configured"] and not outlook["own"]
    assert signing_in.client() == (signing_in.SHIPPED_CLIENT_ID, "")
    assert client.put("/api/mailboxes/outlook/client", json={"client_id": theirs}).status_code == 204
    assert signing_in.client() == (theirs, "") and client.get("/api/mailboxes").json()["outlook"]["own"]
    assert client.delete("/api/mailboxes/outlook/client").status_code == 204
    assert signing_in.client() == (signing_in.SHIPPED_CLIENT_ID, "")
    assert client.delete("/api/mailboxes/outlook/client").status_code == 204
