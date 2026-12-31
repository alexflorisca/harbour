"""Home says when a backup has stopped, and only then."""

from datetime import UTC, datetime, timedelta

import pytest
from test_drive_and_trash import client, connect_google, drain, drive, install, make_item_with_file  # noqa: F401

FULL = "DriveError: Drive API 403: The user's Drive storage quota has been exceeded. (storageQuotaExceeded)"
OFFLINE = "ConnectionError: HTTPSConnectionPool(host='www.googleapis.com', port=443): Max retries exceeded"


def ago(**kw):
    return (datetime.now(UTC) - timedelta(**kw)).isoformat(timespec="seconds")


def ended(job_type, error=None, when=None):
    from app.db import transaction

    when = when or ago()
    with transaction() as c:
        c.execute("INSERT INTO jobs (type, status, error, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                  (job_type, "failed" if error else "done", error, when, when))


@pytest.fixture
def problems(client):
    return lambda: client.get("/api/settings").json()["backup_problems"]


@pytest.fixture
def backing_up(drive):
    from app import drive_backup

    connect_google()
    drive_backup.set_enabled(True)


def test_a_failing_drive_backup_is_told_until_one_works(backing_up, drive, client, problems, monkeypatch):
    from app.importers import gdrive
    from app.scheduler import queue_once

    make_item_with_file(client)
    queue_once("drive_backup")
    drain()
    assert problems() == []

    upload = gdrive.upload

    def full(*a, **kw):
        raise gdrive.DriveError(FULL.removeprefix("DriveError: "))

    monkeypatch.setattr(gdrive, "upload", full)
    queue_once("drive_backup", {"snapshot": True})
    drain()
    [p] = problems()
    assert p["where"] == "drive" and p["last"] and "Drive is full" in p["text"]

    # The next try is waiting: nothing has been put right yet, on Home or in Settings.
    queue_once("drive_backup", {"snapshot": True})
    assert problems() == [p]
    assert "Drive is full" in client.get("/api/drive/status").json()["backup"]["error"]

    monkeypatch.setattr(gdrive, "upload", upload)
    drain()
    assert problems() == []
    assert client.get("/api/drive/status").json()["backup"]["error"] is None


def test_a_dropped_connection_is_told_only_after_a_day(backing_up, problems):
    from app.db import kv_set

    kv_set("drive_backup_at", ago(hours=3))
    ended("drive_backup", OFFLINE)
    assert problems() == []
    kv_set("drive_backup_at", ago(hours=30))
    assert "Couldn't reach Google" in problems()[0]["text"]


def test_a_first_backup_that_never_gets_through_is_told_after_a_day(backing_up, problems):
    ended("drive_backup", OFFLINE)
    assert problems() == []
    ended("drive_backup", OFFLINE, ago(hours=30))
    ended("drive_backup", OFFLINE)
    [p] = problems()
    assert p["last"] is None


def test_being_signed_out_is_told_though_no_backup_is_tried(backing_up, problems):
    from app.db import kv_set
    from app.importers import gdrive

    kv_set("gdrive_error", "Google refused the saved connection. Reconnect it in Settings.")
    assert "Reconnect" in problems()[0]["text"]

    kv_set("gdrive_error", None)
    connect_google(scopes=[gdrive.READ_SCOPE])
    assert "permission" in problems()[0]["text"]


def test_nothing_is_said_about_a_backup_that_is_off(backing_up, problems):
    from app import drive_backup
    from app.importers import gdrive

    ended("drive_backup", FULL)
    assert problems()
    drive_backup.set_enabled(False)
    assert problems() == []
    drive_backup.set_enabled(True)
    gdrive.disconnect()
    assert problems() == []


def test_a_failing_daily_copy_on_the_computer_is_told(problems, monkeypatch):
    from app.config import get_settings

    ended("local_backup", "OSError: [Errno 28] No space left on device")
    [p] = problems()
    assert p == {"where": "computer", "last": None, "text": "The disk of the computer Harbour runs on is full."}

    monkeypatch.setattr(get_settings(), "local_backups", 0)
    assert problems() == []
    monkeypatch.setattr(get_settings(), "local_backups", 7)
    ended("local_backup")
    assert problems() == []
