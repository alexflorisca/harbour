"""Hearing from Gmail when an email arrives, against a pretend Pub/Sub."""

import base64
import json
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
import requests
from fastapi.testclient import TestClient
from test_drive_and_trash import connect_google, install, use_data_dir  # noqa: F401

from app.config import get_settings
from app.db import kv_get, kv_set
from app.importers import gdrive
from app.mailboxes import gmail, gmail_push


@pytest.fixture(scope="module")
def key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return {"type": "service_account", "project_id": "harbour-1234", "private_key_id": "k1", "private_key": pem,
            "client_email": "harbour-mail@harbour-1234.iam.gserviceaccount.com", "token_uri": "https://elsewhere.example/token"}


def as_printed(key):
    return base64.b64encode(json.dumps(key, indent=2).encode()).decode()


def give(monkeypatch, key):
    monkeypatch.setattr(get_settings(), "gmail_push_key", key)


class Reply:
    def __init__(self, code, body=None):
        self.status_code, self.body, self.text = code, body or {}, ""

    def json(self):
        return self.body


class PubSub:
    """Gives each of `pulls` in turn, then holds the question as Google does."""

    def __init__(self, *pulls):
        self.pulls, self.acked, self.where = list(pulls), [], []
        self.let_go = threading.Event()

    def post(self, url, json, timeout):
        self.where.append(url)
        if url.endswith(":acknowledge"):
            self.acked += json["ackIds"]
            return Reply(200)
        if not self.pulls:
            self.let_go.wait(5)
            return Reply(200)
        said = self.pulls.pop(0)
        if isinstance(said, Exception):
            raise said
        return said


def notices(*addresses):
    return Reply(200, {"receivedMessages": [
        {"ackId": f"ack-{n}", "message": {"data": base64.b64encode(json.dumps({"emailAddress": a, "historyId": 9}).encode()).decode()}}
        for n, a in enumerate(addresses)]})


@pytest.fixture
def pubsub(install, monkeypatch):  # noqa: F811
    fake = PubSub()
    monkeypatch.setattr(gmail_push, "_session", lambda k: fake)
    monkeypatch.setattr(gmail_push, "WAITS", [0.01])
    monkeypatch.setattr(gmail_push, "listener", gmail_push.Listener())
    yield fake
    gmail_push.listener.stop()
    fake.let_go.set()


@pytest.fixture
def asked(monkeypatch):
    """What Gmail is asked to do, and when it says it will stop."""
    said = []

    def post(path, body):
        said.append((gdrive.current(), path, body.get("topicName")))
        return {"expiration": str(int((time.time() + 7 * 86400) * 1000))}

    monkeypatch.setattr(gmail, "_post", post)
    return said


@pytest.fixture
def client(install):  # noqa: F811
    from app.main import app

    return TestClient(app)


def until(true):
    end = time.monotonic() + 3
    while not true() and time.monotonic() < end:
        time.sleep(0.01)
    assert true()


def test_the_key_is_read_however_it_was_copied(key):
    for pasted in (as_printed(key), f"\n  {as_printed(key)}\n", json.dumps(key)):
        found = gmail_push.read_key(pasted)
        assert found["project_id"] == "harbour-1234" and found["private_key"] == key["private_key"]
        # It is only ever shown to Google.
        assert found["token_uri"] == "https://oauth2.googleapis.com/token"


@pytest.mark.parametrize("spoil", [
    lambda k: "hello", lambda k: as_printed(k)[:900], lambda k: "", lambda k: json.dumps([1]), lambda k: json.dumps({**k, "type": "authorized_user"}),
    lambda k: json.dumps({**k, "project_id": "x/../../topics"}), lambda k: json.dumps({**k, "private_key": "nonsense"})])
def test_anything_else_is_refused_in_words(key, spoil):
    with pytest.raises(gmail_push.BadKey, match="whole key"):
        gmail_push.read_key(spoil(key))


def test_one_key_in_the_env_file_sets_it_up(pubsub, asked, client, key, monkeypatch):
    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE])
    pubsub.pulls = [notices("me@example.com")]
    give(monkeypatch, as_printed(key))
    gmail_push.listener.start()
    gmail_push.keep_asking()
    assert asked == [("", "/watch", "projects/harbour-1234/topics/harbour-mail")]
    until(gmail_push.working)
    assert pubsub.acked == ["ack-0"]
    assert pubsub.where[0] == "https://pubsub.googleapis.com/v1/projects/harbour-1234/subscriptions/harbour-mail:pull"
    assert client.get("/api/google/push").json() == {"error": ""}


def test_a_key_kept_in_the_data_folder_works_too(pubsub, key):
    assert gmail_push.key() is None
    gmail_push._file().write_text(json.dumps(key))
    pubsub.pulls = [notices("me@example.com")]
    gmail_push.listener.start()
    until(gmail_push.listener.hearing)


def test_a_wrong_key_is_said_and_nothing_is_asked(pubsub, asked, client, monkeypatch, caplog):
    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE])
    give(monkeypatch, "hello")
    gmail_push.listener.start()
    gmail_push.keep_asking()
    assert not asked and not pubsub.where and "whole key" in caplog.text
    assert "whole key" in client.get("/api/google/push").json()["error"]


def test_listening_goes_on_after_trouble(pubsub, key, monkeypatch):
    heard = []
    gmail_push.listener.on_notice = heard.append
    pubsub.pulls = [requests.ConnectionError("no network"), Reply(403, {"error": {"message": "not yet"}}), requests.ReadTimeout(),
                    Reply(200, {"receivedMessages": [{"ackId": "odd", "message": {}}]}), notices("Me@Example.com", "me@example.com", "you@example.com")]
    give(monkeypatch, as_printed(key))
    gmail_push.listener.start()
    until(lambda: len(heard) == 2)
    assert heard == ["me@example.com", "you@example.com"] and gmail_push.listener.hearing()
    # A notice nobody understands is put away too, or it would come back for good.
    assert pubsub.acked == ["odd", "ack-0", "ack-1", "ack-2"]


def test_why_it_doesnt_work_is_said_once_the_key_has_had_time(pubsub, key, monkeypatch):
    pubsub.pulls = [Reply(403, {"error": {"message": "User not authorized"}})] * 500
    give(monkeypatch, as_printed(key))
    gmail_push.listener.start()
    until(lambda: gmail_push.listener._error)
    assert not gmail_push.error()
    monkeypatch.setattr(gmail_push, "SETTLING_SECONDS", 0)
    assert "User not authorized" in gmail_push.error()


def test_silence_means_it_isnt_working(pubsub, asked, key, monkeypatch):
    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE])
    pubsub.pulls = [notices("me@example.com")]
    give(monkeypatch, as_printed(key))
    gmail_push.listener.start()
    gmail_push.keep_asking()
    until(gmail_push.working)
    monkeypatch.setattr(gmail_push, "SILENCE_SECONDS", 0)
    assert not gmail_push.working()
    monkeypatch.undo()


def test_gmail_is_asked_again_each_day(pubsub, asked, key, monkeypatch):
    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE])
    gmail_push.keep_asking()
    assert not asked  # not set up
    give(monkeypatch, as_printed(key))
    gmail_push.listener.start()
    gmail_push.keep_asking()
    gmail_push.keep_asking()
    assert len(asked) == 1
    kv_set(gmail_push.ASKED, (datetime.now(UTC) - timedelta(days=1, minutes=1)).isoformat())
    gmail_push.keep_asking()
    assert len(asked) == 2


def test_when_gmail_wont_it_is_asked_again_in_minutes_and_an_earlier_promise_stands(pubsub, asked, key, monkeypatch):
    connect_google(scopes=[*gdrive.SCOPES, gdrive.GMAIL_SCOPE])
    give(monkeypatch, as_printed(key))
    gmail_push.listener.start()
    gmail_push.keep_asking()

    def refuse(path, body):
        raise gdrive.DriveError("Drive API 403: no")

    monkeypatch.setattr(gmail, "_post", refuse)
    kv_set(gmail_push.ASKED, (datetime.now(UTC) - timedelta(days=2)).isoformat())
    gmail_push.keep_asking()
    assert gmail_push._promised() and "403" in kv_get(gmail_push.REFUSED)
    assert not gmail_push._due()
    kv_set(gmail_push.ASKED, (datetime.now(UTC) - timedelta(minutes=6)).isoformat())
    assert gmail_push._due()


def test_a_notice_goes_to_the_account_it_is_about(install, monkeypatch):  # noqa: F811
    from app import modules, scheduler

    scopes = [*gdrive.SCOPES, gdrive.GMAIL_SCOPE]
    connect_google(scopes=scopes)
    kv_set("gmail_address", "me@example.com")
    gdrive.add_account(gdrive.SignIn(credentials={"scopes": scopes, "refresh_token": "r"}, google_id="g-work",
                                     email="Me@Work.example", email_verified=True, name="", picture=None))
    told = []
    monkeypatch.setattr(modules, "new_mail", lambda: told.append(gdrive.current()) or True)
    assert scheduler.notice("me@work.example") and told == ["g-work"]
    assert scheduler.notice("me@example.com") and told == ["g-work", ""]
    assert not scheduler.notice("someone@example.com") and len(told) == 2
