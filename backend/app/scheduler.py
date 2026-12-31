"""Queues recurring work: daily database copies and upkeep, checking email, Drive sync every few minutes and Drive backups."""

import json
import logging
import threading
from datetime import UTC, datetime, timedelta

from . import (
    auto_tags,
    contacts,
    drive_backup,
    gcal,
    gmail_index,
    items,
    mailboxes,
    mailin,
    modules,
    notebook_covers,
    renames,
    tenant,
)
from .config import get_settings
from .db import connect, kv_get, kv_set, optimize, transaction
from .importers import gdrive
from .jobs.queue import release_orphans
from .mailboxes import gmail_push

log = logging.getLogger(__name__)

SYNC_EVERY = timedelta(minutes=5)
# Regrouping everyone after a contacts refresh is too heavy to run as often as mail.
CONTACTS_EVERY = timedelta(hours=1)
CALENDAR_EVERY = timedelta(hours=1)
# An account Google refused, until the person signs in to it again.
ASK_AGAIN_EVERY = timedelta(hours=1)
RECORDS_EVERY = timedelta(minutes=30)
MAIL_EVERY = timedelta(minutes=5)
BACKUP_EVERY = timedelta(minutes=15)
LOCAL_BACKUP_EVERY = timedelta(days=1)
OPTIMIZE_EVERY = timedelta(days=1)
NOTEBOOK_COVERS_EVERY = timedelta(hours=1)
AUTO_TAGS_EVERY = timedelta(hours=1)
JOBS_KEPT = timedelta(days=7)
# Long enough that nobody still has one open to write in.
EMPTY_KEPT = timedelta(days=7)
TICK_SECONDS = 60
# Modules look for changes elsewhere (new mail) this often, between the minute's ticks.
WATCH_SECONDS = 15
# Upkeep each library needs once, by the key set when it is done.
ONE_OFF_JOBS = (("chunks_packed", "pack_chunks"), ("texts_packed", "pack_texts"), ("embed_contexts_filled", "embed_contexts"))


def _due(key: str, every: timedelta) -> bool:
    last = kv_get(key)
    return not last or datetime.fromisoformat(last) < datetime.now(UTC) - every


def queue_once(job_type: str, payload: dict | None = None, priority: int = 0) -> bool:
    """Queue a job unless one of the same type is already waiting or running.

    A full rescan asked for while an ordinary run is waiting or running still happens: the waiting job is made
    full, or one is queued to follow the running job.
    """
    # One of each kind of job for each Google account: syncing one mailbox doesn't hold up another.
    account = (payload or {}).get("account", gdrive.current())
    with transaction() as c:
        rows = [r for r in c.execute("SELECT id, status, payload FROM jobs WHERE type = ? AND status IN ('pending', 'running')",
                                     (job_type,)).fetchall()
                if json.loads(r["payload"] or "{}").get("account", "") == account]
        if not rows:
            items.enqueue(c, job_type, None, payload, priority=priority)
            return True
        if not (payload or {}).get("full"):
            return False
        waiting = next((r for r in rows if r["status"] == "pending"), None)
        if waiting is None:
            items.enqueue(c, job_type, None, payload, priority=priority)
        elif not (old := json.loads(waiting["payload"] or "{}")).get("full"):
            c.execute("UPDATE jobs SET payload = ? WHERE id = ?", (json.dumps({**old, **payload}), waiting["id"]))
        return True


def tick() -> bool:
    """Queue what has come round for this library. True when anything was queued."""
    queued = release_orphans() > 0
    # Most renames are followed as they're made. This catches the rest: in Drive, in Google Contacts, titles written
    # by the background work.
    try:
        renames.follow()
    except Exception:
        # A name out of date is no reason to hold up backups and syncs.
        log.exception("could not follow a new name")
    if _due("optimized_at", OPTIMIZE_EVERY):
        _tidy()
    if _due("notebook_covers_at", NOTEBOOK_COVERS_EVERY):
        kv_set("notebook_covers_at", datetime.now(UTC).isoformat())
        queued |= notebook_covers.queue_missing()
    if _due("auto_tags_at", AUTO_TAGS_EVERY):
        kv_set("auto_tags_at", datetime.now(UTC).isoformat())
        queued |= auto_tags.queue_missing()
    for done_key, job in ONE_OFF_JOBS:
        if not kv_get(done_key):
            queued |= queue_once(job, priority=-2)
    if get_settings().local_backups > 0 and _due("local_backup_at", LOCAL_BACKUP_EVERY) and not _failed_recently("local_backup"):
        queued |= queue_once("local_backup")
    # The email-in mailbox is set in the server's own settings, so it belongs to the owner.
    if tenant.is_owner() and mailin.configured() and _due("mail_checked_at", MAIL_EVERY):
        queued |= queue_once("mail_poll")
    queued |= bool(modules.tick())
    # Records (tasks, transactions...) are indexed by meaning every half hour; words find new ones meanwhile.
    if _due("records_indexed_at", RECORDS_EVERY):
        queued |= queue_once("index_records", priority=-3)
    if gcal.connected() and _due("calendar_synced_at", CALENDAR_EVERY) and not _failed_recently("calendar_sync"):
        queued |= queue_once("calendar_sync", priority=-3)
    return queued | _tick_google()


def _tidy() -> None:
    """The day's upkeep of the database."""
    kv_set("optimized_at", datetime.now(UTC).isoformat())
    with transaction() as c:
        # Failed housekeeping (a backup, a sync) goes too, or a broken one adds a row every hour for good. A
        # failure on an item stays: it is listed in Settings to retry, and its item says why.
        c.execute("DELETE FROM jobs WHERE (status = 'done' OR (status = 'failed' AND item_id IS NULL)) "
                  "AND updated_at < ?", ((datetime.now(UTC) - JOBS_KEPT).isoformat(timespec="seconds"),))
    try:
        items.discard_left_empty(datetime.now(UTC) - EMPTY_KEPT)
    except Exception:
        log.exception("couldn't clear away empty notes")
    try:
        optimize()
    except Exception:
        log.exception("couldn't refresh query statistics")


def _tick_google() -> bool:
    queued = False
    # Each account syncs on its own, and one that was signed out doesn't stop the others.
    for account in [*gdrive.account_ids(), *mailboxes.others()]:
        with gdrive.using(account):
            if gdrive.last_error():
                # Asked again now and then, so a refusal that has passed doesn't stop the account for good.
                if not _due(gdrive.key("gdrive_asked_again"), ASK_AGAIN_EVERY):
                    continue
                kv_set(gdrive.key("gdrive_asked_again"), datetime.now(UTC).isoformat())
                if not mailboxes.works_again():
                    continue
            if gmail_index.enabled() and account in gdrive.account_ids():
                gmail_push.keep_asking()
            if gmail_index.enabled() and _due(gdrive.key("gmail_sync_started"), SYNC_EVERY):
                queued |= queue_once("gmail_sync", priority=gmail_index.SYNC_PRIORITY)
            if gdrive.connected() and _due(gdrive.key("drive_sync_started"), SYNC_EVERY):
                queued |= queue_once("drive_sync")
    if gdrive.last_error(gdrive.MAIN) or not gdrive.linked():
        return queued
    # Contacts and the Drive backup belong to the main account.
    # After a failure (an API not yet enabled, say) try again soon rather than in an hour.
    contacts_every = SYNC_EVERY if kv_get("contacts_error") else CONTACTS_EVERY
    if (contacts.connected() or gmail_index.enabled()) and _due("contacts_synced_at", contacts_every):
        queued |= queue_once("contacts_sync", priority=-1)
    if drive_backup.enabled() and gdrive.can_backup() and _due("drive_backup_at", BACKUP_EVERY) and not _failed_recently("drive_backup"):
        queued |= queue_once("drive_backup")
    return queued


def notice(address: str) -> bool:
    """Gmail says something has happened in the mailbox with this address, which may be in several libraries. True when
    anything was queued."""
    queued = False
    for user in tenant.everyone():
        with tenant.use(user):
            for account in gdrive.with_service("gmail"):
                with gdrive.using(account):
                    if (kv_get(gdrive.key("gmail_address")) or gdrive.email_of()).lower() == address:
                        queued = modules.new_mail() or queued
    return queued


def _failed_recently(job_type: str) -> bool:
    """A job that just used up its retries waits an hour, so a broken backup doesn't fail every minute."""
    with connect() as c:
        return c.execute(
            "SELECT 1 FROM jobs WHERE type = ? AND status = 'failed' AND updated_at > ?",
            (job_type, (datetime.now(UTC) - timedelta(hours=1)).isoformat(timespec="seconds")),
        ).fetchone() is not None


class Scheduler:
    def __init__(self, on_queued) -> None:
        self._stop = threading.Event()
        self._on_queued = on_queued
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="recall-scheduler", daemon=True)
        self._thread.start()
        gmail_push.listener.on_notice = self._notice
        gmail_push.listener.start()

    def _notice(self, address: str) -> None:
        if notice(address):
            self._on_queued()

    def stop(self) -> None:
        self._stop.set()
        gmail_push.listener.stop()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        delay = 5
        last_tick = None
        while not self._stop.wait(delay):
            delay = WATCH_SECONDS
            full = last_tick is None or datetime.now(UTC) - last_tick >= timedelta(seconds=TICK_SECONDS - 1)
            if full:
                last_tick = datetime.now(UTC)
            try:
                users = tenant.everyone()
            except Exception:
                log.exception("couldn't list the libraries to schedule")
                continue
            for user in users:
                try:
                    with tenant.use(user):
                        if tick() if full else modules.watch():
                            self._on_queued()
                except Exception:
                    log.exception("scheduler tick failed")
