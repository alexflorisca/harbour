"""Whether backups are working, for Home to say so when they aren't: they run out of sight, so nobody would notice."""

import re
from datetime import UTC, datetime, timedelta

from . import drive_backup, tenant
from .config import get_settings
from .db import kv_get
from .importers import gdrive
from .jobs.queue import last_failure

# A dropped connection or a busy Google is worth a word only once it has kept backups from finishing this long.
PASSING_FOR = timedelta(days=1)
DISK_FULL = re.compile(r"No space left|disk is full", re.IGNORECASE)


def problems() -> list[dict]:
    """What is wrong with each kind of backup that is on, the most useful to know first: `where` it is kept ("drive"
    or "computer"), when one `last` finished, and why in `text`."""
    return [p for p in (_drive(), _computer()) if p]


def _drive() -> dict | None:
    # Someone who disconnected Google knows, and has no backup to put right.
    with gdrive.using(gdrive.MAIN):
        if not drive_backup.enabled() or not gdrive.linked():
            return None
    last = kv_get("drive_backup_at")
    # These two stop backups from being tried at all, so no job has failed.
    if signed_out := gdrive.last_error(gdrive.MAIN):
        return {"where": "drive", "last": last, "text": signed_out}
    if not gdrive.can_backup():
        return {"where": "drive", "last": last, "text": "Harbour needs one more permission to create its backup folder."}
    failure = last_failure("drive_backup")
    if not failure:
        return None
    since = datetime.fromisoformat(last or failure["first"])
    if gdrive.passing(failure["error"]) and since > datetime.now(UTC) - PASSING_FOR:
        return None
    return {"where": "drive", "last": last, "text": gdrive.explain(failure["error"])["text"]}


def _computer() -> dict | None:
    # Only the owner can do anything about the computer Harbour runs on.
    if get_settings().local_backups <= 0 or not tenant.is_owner():
        return None
    failure = last_failure("local_backup")
    if not failure:
        return None
    text = ("The disk of the computer Harbour runs on is full." if DISK_FULL.search(failure["error"])
            else gdrive.plain(failure["error"]))
    return {"where": "computer", "last": kv_get("local_backup_at"), "text": text}
