"""Gmail index, against an in-memory fake of the Gmail API."""

import base64
import re

import pytest

from test_drive_and_trash import connect_google, drain, install, use_data_dir  # noqa: F401

from app import mailboxes
from app.mailboxes import gmail as gmailbox


def b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


class FakeGmail:
    """Just enough of Gmail v1 for Harbour: the profile, message list and reads, and the history feed."""

    def __init__(self):
        self.messages: dict[str, dict] = {}
        self.history: list[dict] = []
        self.history_id = 100
        self.oldest_history = 100
        self.reads: list[str] = []

    def add(self, mid, subject, body, labels=("INBOX",), sender="Ann Lee <ann@example.com>", html=False,
            thread=None, record=True):
        part = {"mimeType": "text/html" if html else "text/plain", "body": {"data": b64(body)}}
        self.messages[mid] = {
            "id": mid, "threadId": thread or f"t-{mid}", "labelIds": list(labels), "internalDate": "1764000000000",
            "snippet": body[:50], "payload": {"mimeType": "multipart/alternative", "parts": [part], "headers": [
                {"name": "Subject", "value": subject}, {"name": "From", "value": sender},
                {"name": "To", "value": "me@example.com"}]},
        }
        if record:
            self.history_id += 1
            self.history.append({"id": str(self.history_id),
                                 "messagesAdded": [{"message": {"id": mid, "labelIds": list(labels)}}]})

    def delete(self, mid):
        del self.messages[mid]
        self.history_id += 1
        self.history.append({"id": str(self.history_id), "messagesDeleted": [{"message": {"id": mid}}]})

    def label(self, mid, label):
        self.messages[mid]["labelIds"].append(label)
        self.history_id += 1
        self.history.append({"id": str(self.history_id),
                             "labelsAdded": [{"message": {"id": mid}, "labelIds": [label]}]})

    def unlabel(self, mid, label):
        self.messages[mid]["labelIds"].remove(label)
        self.history_id += 1
        self.history.append({"id": str(self.history_id),
                             "labelsRemoved": [{"message": {"id": mid}, "labelIds": [label]}]})

    @staticmethod
    def matches(msg, q):
        """Whether it is in Promotions or not, as asked, and has one of the subject's words or the text's phrases."""
        if ("CATEGORY_PROMOTIONS" in msg["labelIds"]) != (" category:promotions" in q):
            return False
        words = re.search(r"subject:\((.*?)\)", q)
        subject = next(h["value"] for h in msg["payload"]["headers"] if h["name"] == "Subject")
        text = base64.urlsafe_b64decode(msg["payload"]["parts"][0]["body"]["data"] + "==").decode().lower()
        return not words or any(p in text for p in re.findall(r'"(.*?)"', q)) or bool(set(words[1].lower().split(" or ")) & set(re.findall(r"\w+", subject.lower())))

    def get(self, path, **params):
        from app.gmail_index import SKIP_LABELS

        if path.startswith("/messages/"):
            self.reads.append(path.rsplit("/", 1)[1])
        from app.importers import gdrive

        if path == "/profile":
            return {"emailAddress": "me@example.com", "historyId": str(self.history_id)}
        if path == "/labels":
            return {"labels": [{"id": "INBOX", "name": "INBOX", "type": "system"},
                               {"id": "Label_1", "name": "Newsletters", "type": "user"}]}
        if path == "/messages":
            ids = [m for m, msg in self.messages.items()
                   if (params["labelIds"] in msg["labelIds"] if "labelIds" in params
                       else not set(msg["labelIds"]) & SKIP_LABELS and self.matches(msg, params["q"]))]
            start = int(params.get("pageToken") or 0)
            page = ids[start:start + 2]
            out = {"messages": [{"id": m} for m in page]}
            if start + 2 < len(ids):
                out["nextPageToken"] = str(start + 2)
            return out
        if path.startswith("/messages/"):
            mid = path.rsplit("/", 1)[1]
            if mid not in self.messages:
                raise gdrive.DriveError("Drive API 404: Requested entity was not found.")
            return self.messages[mid]
        if path == "/history":
            start = int(params["startHistoryId"])
            if start < self.oldest_history:
                raise gdrive.DriveError("Drive API 404: Requested entity was not found.")
            return {"history": [h for h in self.history if int(h["id"]) > start], "historyId": str(self.history_id)}
        raise AssertionError(path)


@pytest.fixture
def gmail(install, monkeypatch):
    from app.config import get_settings

    # These look for exact words; search by meaning, where the model is installed, rightly finds other emails too.
    monkeypatch.setattr(get_settings(), "semantic", "off")
    from app.importers import gdrive

    fake = FakeGmail()
    monkeypatch.setattr(gmailbox, "_get", fake.get)
    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE])
    return fake


@pytest.fixture
def client(install):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def search(client, q):
    return client.get("/api/items", params={"q": q}).json()["items"]


def test_emails_are_searchable_and_open_in_gmail(gmail, client):
    gmail.add("m1", "Boiler service booked", "The engineer comes on Tuesday at 9am.")
    gmail.add("m2", "Flight to Lisbon", "<p>Your booking reference is <b>QX7PL</b>.</p>", html=True)
    gmail.add("m3", "50% off sofas", "Sofa sale this weekend", labels=("INBOX", "CATEGORY_PROMOTIONS"))
    gmail.add("m4", "You won a prize", "Claim your sofa now", labels=("SPAM",))
    assert client.get("/api/settings").json()["gmail_connected"]

    client.post("/api/gmail/sync")
    drain()

    hits = search(client, "engineer tuesday")
    assert [h["title"] for h in hits] == ["Boiler service booked"]
    assert hits[0]["email"] == {"link": "https://mail.google.com/mail/?authuser=me%40example.com#all/t-m1",
                                "from": "Ann Lee"}
    assert search(client, "QX7PL")[0]["title"] == "Flight to Lisbon"
    assert not search(client, "sofa")
    # Emails stay out of plain lists, as Drive files do.
    assert not client.get("/api/items").json()["items"]
    status = client.get("/api/gmail/status").json()
    assert status["messages"] == 2 and status["indexed"] and status["address"] == "me@example.com"
    assert client.get("/api/stats").json()["gmail"] == 2
    item = client.get(f"/api/items/{hits[0]['id']}").json()
    assert item["email"]["link"].endswith("#all/t-m1") and "From: Ann Lee <ann@example.com>" in item["extracted_text"]
    assert item["email"]["body"] in item["extracted_text"] and "Ann Lee" in item["email"]["body"]


def test_new_deleted_and_trashed_mail_is_kept_in_step(gmail, client):
    gmail.add("m1", "Keep me", "alpha words")
    gmail.add("m2", "Delete me", "bravo words")
    gmail.add("m3", "Trash me", "charlie words")
    client.post("/api/gmail/sync")
    drain()

    gmail.add("m4", "New mail", "delta words")
    gmail.delete("m2")
    gmail.label("m3", "TRASH")
    client.post("/api/gmail/sync")
    drain()
    assert sorted(h["title"] for h in search(client, "words")) == ["Keep me", "New mail"]


def test_mail_arriving_in_skipped_folders_is_not_read(gmail, client):
    gmail.add("m1", "Keep me", "alpha words")
    gmail.add("m2", "Trash me", "bravo words")
    client.post("/api/gmail/sync")
    drain()
    gmail.reads.clear()

    gmail.add("m3", "Big sale", "charlie words", labels=("INBOX", "CATEGORY_PROMOTIONS"))
    gmail.add("m4", "Junk", "delta words", labels=("SPAM",))
    gmail.label("m2", "TRASH")
    gmail.add("m5", "Rescued", "echo words", labels=("SPAM",))
    gmail.unlabel("m5", "SPAM")
    client.post("/api/gmail/sync")
    drain()
    # An offer is read, to tell it from a receipt, but not kept.
    assert sorted(gmail.reads) == ["m3", "m5"]
    assert sorted(h["title"] for h in search(client, "words")) == ["Keep me", "Rescued"]


PROMO = ("INBOX", "CATEGORY_PROMOTIONS")
SHOP = "Argyle Shoes <hello@argyle.example>"


def shop_mail(gmail):
    gmail.add("r1", "Your order #48213 is confirmed", "Brogues £60.00\nOrder total: £60.00", labels=PROMO, sender=SHOP)
    gmail.add("o1", "20% off your order", "Brogues now £48.00. Order total: over £30.00", labels=PROMO, sender=SHOP)
    gmail.add("o3", "We've saved your items", "Brogues\nOrder total: £60.00", labels=PROMO, sender=SHOP)
    gmail.add("t1", "THE GULLS LIVE", "Payment method: card\nTotal: £59.00", labels=PROMO, sender=SHOP)
    gmail.add("o2", "Boots have landed", "Total comfort from £90.00", labels=PROMO, sender=SHOP)


def test_only_receipts_are_kept_from_promotions(gmail, client):
    gmail.add("m1", "Boiler service", "Tuesday")
    shop_mail(gmail)
    client.post("/api/gmail/sync")
    drain()
    # The words of its subject rule most offers out without reading them.
    assert "o2" not in gmail.reads
    # A ticket whose subject doesn't say it is one is kept as an email.
    assert client.get("/api/gmail/status").json()["messages"] == 3
    made = client.get("/api/items", params={"tag": "receipt"}).json()["items"]
    assert [r["title"] for r in made] == ["Argyle Shoes · £60.00"]
    # Another full scan keeps it, and new ones are kept as they come.
    client.post("/api/gmail/sync", params={"full": True})
    gmail.add("r2", "Receipt for your purchase", "Laces £4.00\nTotal: £4.00", labels=PROMO, sender=SHOP)
    client.post("/api/gmail/sync")
    drain()
    assert client.get("/api/gmail/status").json()["messages"] == 4


def test_a_library_from_before_goes_through_its_promotions_once(gmail, client):
    from app.db import kv_get, kv_set

    gmail.add("m1", "Boiler service", "Tuesday")
    client.post("/api/gmail/sync")
    drain()
    kv_set("gmail_promotions", None)
    shop_mail(gmail)
    gmail.history.clear()
    client.post("/api/gmail/sync")
    drain()
    assert client.get("/api/gmail/status").json()["messages"] == 3 and kv_get("gmail_promotions")
    gmail.reads.clear()
    client.post("/api/gmail/sync")
    drain()
    assert gmail.reads == []


def test_every_receipt_subject_has_a_word_gmail_is_asked_for():
    """Gmail only lists the promotions whose subject has one of these words, so a rule without one finds nothing there."""
    from app.receipt_text import EMAIL_SUBJECT, SUBJECT_WORDS

    for subject in ("Your receipt", "Your order", "Order no 5", "Invoice", "Payment received", "Thanks for your booking",
                    "Purchase confirmation", "Booking reference", "You've paid", "You sent a payment", "Your purchase",
                    "Ordered: socks", "Subscription payment", "Order 5 confirmation", "Thank you for your donation",
                    "Parking session", "Your trip with Sam", "E-ticket", "Your etickets", "Travel itinerary",
                    "Confirmed booking", "We got your last payment", "Proof of payment", "Payment complete"):
        assert EMAIL_SUBJECT.search(subject), subject
        assert set(SUBJECT_WORDS) & set(re.findall(r"\w+", subject.lower())), subject


def test_a_long_gap_falls_back_to_a_full_scan(gmail, client):
    gmail.add("m1", "First", "echo words")
    client.post("/api/gmail/sync")
    drain()
    gmail.add("m2", "Second", "echo words", record=False)
    gmail.oldest_history = gmail.history_id + 1
    client.post("/api/gmail/sync")
    drain()
    assert len(search(client, "echo")) == 2


def test_disconnecting_gmail_removes_emails_from_search(gmail, client):
    gmail.add("m1", "Boiler service booked", "The engineer comes on Tuesday.")
    client.post("/api/gmail/sync")
    drain()
    assert client.delete("/api/integrations/gmail").status_code == 204
    assert not search(client, "engineer")
    assert not client.get("/api/settings").json()["gmail_connected"]
    assert client.post("/api/gmail/sync").status_code == 400


def test_a_connection_made_only_for_gmail_is_not_a_drive_connection(install):
    from app import gmail_index
    from app.importers import gdrive

    connect_google(scopes=[gdrive.GMAIL_SCOPE])
    assert gmail_index.enabled() and not gdrive.connected()
    connect_google()
    assert gdrive.connected() and not gmail_index.enabled()


def test_message_text_drops_quoted_mail():
    from app.gmail_index import body_text

    payload = {"parts": [{"mimeType": "text/plain", "body": {"data": b64(
        "Sounds good, see you then.\n\nOn Mon, 1 Dec 2025 at 09:00, Ann <ann@example.com> wrote:\n> Lunch on Friday?")}}]}
    assert body_text(payload) == "Sounds good, see you then."


def test_a_turned_off_gmail_api_is_explained(gmail, client, monkeypatch):
    from app.importers import gdrive

    def off(path, **params):
        raise gdrive.DriveError("Drive API 403: Gmail API has not been used in project 123 before or it is disabled. "
                                "Enable it by visiting https://console.developers.google.com/apis/api/gmail.googleapis.com/"
                                "overview?project=123 then retry.")

    monkeypatch.setattr(gmailbox, "_get", off)
    client.post("/api/gmail/sync")
    drain()
    error = client.get("/api/gmail/status").json()["error"]
    assert error["text"].startswith("The Gmail API is turned off") and not error["reconnect"]
    assert error["link"] == "https://console.developers.google.com/apis/api/gmail.googleapis.com/overview?project=123"

    monkeypatch.setattr(gmailbox, "_get", gmail.get)
    client.post("/api/gmail/sync")
    drain()
    assert client.get("/api/gmail/status").json()["error"] is None


def test_reads_wait_out_gmails_quota(monkeypatch):
    from types import SimpleNamespace

    from app import gmail_index
    from app.importers import gdrive

    monkeypatch.setattr(gmailbox.time, "sleep", lambda s: None)
    monkeypatch.setattr(gmailbox, "_pace", gmailbox.Pace(1e9))
    replies = [gdrive.DriveError("Drive API 403: Quota exceeded for quota metric 'Total Query Cost' and limit "
                                 "'Units per minute per user'")] * 2 + [SimpleNamespace(json=lambda: {"id": "m1"})]

    def call(*args, **kwargs):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(gdrive, "call", call)
    pace = gmailbox._pace
    assert gmailbox._get("/messages/m1") == {"id": "m1"}
    assert pace.per_second == 1e9 / 2 * 1.005
    assert gmail_index.explain("Drive API 403: Quota exceeded for quota metric")["text"].startswith("Gmail asked Harbour to slow down")


def test_someone_waiting_is_soon_told_when_gmail_is_out_of_order(monkeypatch):
    from app.importers import gdrive

    asked, slept = [], []

    def call(*args, **kwargs):
        asked.append(1)
        raise gdrive.DriveError("Drive API 503: Backend Error")

    monkeypatch.setattr(gdrive, "call", call)
    monkeypatch.setattr(gmailbox.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(gmailbox.time, "sleep", slept.append)
    monkeypatch.setattr(gmailbox, "_pace", gmailbox.Pace(1e9))
    with mailboxes.first(), pytest.raises(gdrive.DriveError):
        gmailbox._get("/messages/m1")
    assert len(asked) == 2 and sum(slept) < 5
    # What nobody is waiting for goes on trying for minutes.
    with pytest.raises(gdrive.DriveError):
        gmailbox._get("/messages/m1")
    assert len(asked) == 10


def test_calls_are_spaced_to_the_budget(monkeypatch):

    clock = [100.0]
    slept = []
    monkeypatch.setattr(gmailbox.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gmailbox.time, "sleep", slept.append)
    pace = gmailbox.Pace(10)
    for _ in range(3):
        pace.wait(5)
    assert slept == [0.5, 1.0]


def test_what_someone_opened_goes_ahead_of_the_calls_waiting(monkeypatch):

    slept = []
    monkeypatch.setattr(gmailbox.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(gmailbox.time, "sleep", slept.append)
    pace = gmailbox.Pace(10)
    pace.wait(5)
    pace.wait(5)
    pace.wait(5, first=True)
    assert slept == [0.5]
    # It still counts: the next one waits for it too.
    pace.wait(5)
    assert slept == [0.5, 1.5]


def test_a_change_goes_ahead_of_background_reads_and_is_made_again_only_when_it_was_refused(monkeypatch):
    from app.importers import gdrive

    slept = []
    monkeypatch.setattr(gmailbox.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(gmailbox.time, "sleep", slept.append)
    monkeypatch.setattr(gmailbox, "_pace", gmailbox.Pace(10))
    gmailbox._pace.wait(300)
    with mailboxes.first():
        assert gmailbox.write(5, lambda: "sent") == "sent"
    assert slept == []

    def replies(*said):
        said = list(said)

        def send():
            sends.append(1)
            if isinstance(said[0], Exception):
                raise said.pop(0)
            return said.pop(0)
        return send

    sends = []
    assert gmailbox.write(5, replies(gdrive.DriveError("Google API 429: Too many concurrent requests for user"), "sent")) == "sent"
    assert len(sends) == 2
    # Gmail may have sent it before it fell over, so it mustn't go twice.
    sends = []
    with pytest.raises(gdrive.DriveError):
        gmailbox.write(5, replies(gdrive.DriveError("Google API 503: backend error"), "sent"))
    assert len(sends) == 1


def test_the_pace_halves_when_refused_and_holds_everyone_back(monkeypatch):

    clock = [100.0]
    slept = []
    monkeypatch.setattr(gmailbox.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gmailbox.time, "sleep", slept.append)
    pace = gmailbox.Pace(100, slowest=5)
    pace.wait(5)  # pacing alone mustn't count as a pause
    pace.slow_down(30)
    pace.slow_down(30)  # another thread refused at the same moment
    assert pace.per_second == 50
    pace.wait(5)
    assert slept == [30]
    for _ in range(10):
        clock[0] += 60
        pace.slow_down(1)
    assert pace.per_second == 5


def test_turning_gmail_off_during_a_scan_stops_it_and_leaves_nothing(gmail, client, monkeypatch):
    from app import gmail_index
    from app.db import kv_get, kv_set

    for i in range(3):
        gmail.add(f"m{i}", f"Letter {i}", "Quarterly newsletter text.")
    real = gmailbox.mailbox.message

    def turned_off_midway(message_id, headers=None):
        kv_set("gmail_off", "1")
        return real(message_id, headers)

    monkeypatch.setattr(gmail_index, "SAVE_EVERY", 1)
    monkeypatch.setattr(gmailbox.mailbox, "message", turned_off_midway)
    gmail_index.sync()

    assert not search(client, "newsletter")
    assert kv_get("gmail_history_id") is None
    assert gmail_index.status()["messages"] == 0
    kv_set("gmail_off", None)


def test_one_message_that_cant_be_saved_doesnt_stop_the_sync(gmail, client):
    gmail.add("m1", "Readable letter", "delta words")
    gmail.add("m2", "Broken letter", "echo words")
    del gmail.messages["m2"]["threadId"]
    gmail.add("m3", "Another letter", "foxtrot words")
    client.post("/api/gmail/sync")
    drain()
    assert [h["title"] for h in search(client, "delta")] == ["Readable letter"]
    assert [h["title"] for h in search(client, "foxtrot")] == ["Another letter"]
    assert not search(client, "echo")


def test_a_label_left_out_drops_its_mail_and_keeps_it_out_until_brought_back(gmail, client):
    gmail.add("m1", "Weekly digest", "gardening tips", labels=("INBOX", "Label_1"))
    gmail.add("m2", "Dentist", "appointment on friday")
    client.post("/api/gmail/sync")
    drain()
    assert search(client, "gardening")

    assert client.get("/api/gmail/labels").json()["labels"] == [
        {"id": "Label_1", "name": "Newsletters", "left_out": False}]
    assert client.put("/api/gmail/labels/Label_1", json={"left_out": True}).json() == {"dropped": 1}
    assert not search(client, "gardening") and search(client, "dentist")

    gmail.add("m3", "Another digest", "pruning roses", labels=("INBOX", "Label_1"))
    client.post("/api/gmail/sync")
    drain()
    assert not search(client, "pruning") and "m3" not in gmail.reads
    client.post("/api/gmail/sync", params={"full": True})
    drain()
    assert not search(client, "pruning") and "m3" not in gmail.reads

    client.put("/api/gmail/labels/Label_1", json={"left_out": False})
    drain()
    assert search(client, "pruning") and search(client, "gardening")


def test_an_email_dated_in_the_future_is_from_when_it_was_taken_in(gmail, client):
    from app import gmail_index
    from app.db import connect, transaction

    gmail.add("m1", "From 2038", "Body one")
    gmail.add("m2", "No word of when", "Body two")
    for mid in ("m1", "m2"):
        gmail.messages[mid]["internalDate"] = "2147483647000"
    gmail.messages["m1"]["payload"]["headers"] += [
        {"name": "Received", "value": "by mx.example.com; Tue, 19 Jan 2038 03:14:07 +0000"},
        {"name": "Received", "value": "from a.example (a.example [192.0.2.1]) by b.example; Mon, 3 Feb 2020 10:00:00 +0100 (CET)"}]

    def dates():
        with connect() as c:
            return {r["id"]: (r["sent_at"], r["created_at"]) for r in c.execute(
                "SELECT g.id, g.sent_at, i.created_at FROM gmail_messages g JOIN items i ON i.id = g.item_id")}

    gmail_index.sync()
    right = dates()
    assert right["m1"] == ("2020-02-03T09:00:00+00:00",) * 2 and right["m2"][0] < "2038"

    # Ones read in before that was looked out for are put right.
    with transaction() as c:
        c.execute("UPDATE gmail_messages SET sent_at = '2038-01-19T03:14:07+00:00' WHERE id = 'm1'")
        c.execute("UPDATE items SET created_at = '2038-01-19T03:14:07+00:00' WHERE id = (SELECT item_id FROM gmail_messages WHERE id = 'm1')")
        c.execute("UPDATE correspondents SET last_at = '2038-01-19T03:14:07+00:00'")
    gmail_index.sync()
    assert dates()["m1"] == right["m1"]
    with connect() as c:
        assert all(r["last_at"] < "2038" for r in c.execute("SELECT last_at FROM correspondents WHERE last_at IS NOT NULL"))


def test_a_scan_that_ends_early_drops_nothing(gmail, client, monkeypatch):
    """Mail that a scan doesn't list is dropped, so one that never got to its end must not count as the whole mailbox."""
    from app import gmail_index
    from app.importers import gdrive

    gmail.add("m1", "Boiler service", "The engineer comes on Tuesday.")
    gmail_index.sync()
    monkeypatch.setattr(gmailbox.mailbox, "scan", lambda state, left_out: iter([mailboxes.Page([])]))
    with pytest.raises(gdrive.DriveError):
        gmail_index.sync(full=True)
    assert gmail_index.status()["messages"] == 1
