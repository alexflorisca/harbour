"""Jobs that exchange data with other places: Google, the email-in mailbox, imports and backups."""

import logging
import time
from datetime import UTC, datetime
from pathlib import Path

from .. import backup, contacts, drive_edit, drive_index, entities, gcal, gmail_index, mailin, record_index, task_watch
from .. import drive_backup as drive_backups
from ..db import connect, kv_set
from ..importers import evernote, gdrive
from ..importers import run as runs
from ..importers.archive import Refused
from ..importers.bulk import import_jex, import_zip
from ..importers.enex import import_enex
from .queue import Later, transient
from .registry import handler

log = logging.getLogger(__name__)


@handler("import_file")
def import_uploaded_file(item_id: str | None, payload: dict) -> None:
    path = Path(payload["path"])
    # Kept until the import succeeds so a retry has something to read; ones whose job gave up go after a day.
    with connect() as c:
        wanted = {r[0] for r in c.execute("SELECT json_extract(payload, '$.path') FROM jobs WHERE type = 'import_file' "
                                          "AND status IN ('pending', 'running')")}
    for old in path.parent.glob("*"):
        if old != path and str(old) not in wanted and time.time() - old.stat().st_mtime > 86400:
            old.unlink(missing_ok=True)
    run = runs.Run(payload.get("import"))
    read = {"enex": import_enex, "jex": import_jex}.get(payload["format"], import_zip)
    try:
        with open(path, "rb") as f:
            result = read(f, payload.get("notebook"), run=run)
    except Refused as e:
        # Trying again would say the same.
        run.failed(str(e), for_good=True)
        path.unlink(missing_ok=True)
        return
    except Exception as e:
        run.failed(str(e)[:300])
        raise
    run.finish()
    path.unlink(missing_ok=True)
    log.info("imported %s: %s", payload.get("filename"), result)


@handler("import_evernote")
def import_evernote(item_id: str | None, payload: dict) -> None:
    """Bring in everything from the Evernote account just connected, then forget the account."""
    run = runs.Run(payload["import"])
    try:
        evernote.bring_in(run)
    except Refused as e:
        run.failed(str(e), for_good=True)
    except Exception as e:
        if transient(e) and time.time() - payload["started"] < evernote.KEEP_TRYING:
            # Evernote is slowing us down or can't be reached. Carries on from the note it had got to.
            log.warning("the Evernote import will carry on in a while: %s", e)
            raise Later(evernote.PAUSE) from e
        run.failed("Evernote stopped answering. Connect again to bring in the rest." if transient(e) else str(e)[:300],
                   for_good=True)
        evernote.forget()
        raise
    else:
        run.finish()
    evernote.forget()


@handler("local_backup")
def local_backup(item_id: str | None, payload: dict) -> None:
    backup.snapshot()


@handler("drive_backup")
def drive_backup(item_id: str | None, payload: dict) -> None:
    drive_backups.run(force_snapshot=bool(payload.get("snapshot")))


@handler("mail_poll")
def mail_poll(item_id: str | None, payload: dict) -> None:
    kv_set("mail_checked_at", datetime.now(UTC).isoformat(timespec="seconds"))
    kv_set("mailin_error", None)
    try:
        added = mailin.poll()
    except Exception as e:
        kv_set("mailin_error", str(e)[:300])
        raise
    if added:
        log.info("imported %d emails", added)


@handler("drive_sync")
def drive_sync(item_id: str | None, payload: dict) -> None:
    drive_index.sync(full=bool(payload.get("full")))


@handler("drive_text")
def drive_text(item_id: str, payload: dict) -> None:
    drive_index.extract_text(item_id, force=bool(payload.get("force")))


@handler("drive_push")
def drive_push(item_id: str | None, payload: dict) -> None:
    drive_edit.push(payload["drive_id"], name=bool(payload.get("name")), trash=bool(payload.get("trash")))


@handler("gmail_sync")
def gmail_sync(item_id: str | None, payload: dict) -> None:
    gmail_index.sync(full=bool(payload.get("full")))
    contacts.rebuild_from_mail()
    # Once it's known who the new emails are from.
    if task_watch.new_mail():
        from ..scheduler import queue_once

        # One for every account: it looks at the new emails of all of them.
        queue_once("task_mail", {"account": gdrive.MAIN})


@handler("task_mail")
def task_mail(item_id: str | None, payload: dict) -> None:
    """See whether new emails say a task is done, or that it's waiting on someone."""
    task_watch.look()


@handler("calendar_sync")
def calendar_sync(item_id: str | None, payload: dict) -> None:
    """Keep calendar events here, then index them with the other records."""
    gcal.sync()
    record_index.refresh()


@handler("contacts_sync")
def contacts_sync(item_id: str | None, payload: dict) -> None:
    """Refresh who the user writes to and their Google contacts, then regroup people sharing a first name."""
    contacts.sync()
    entities.regroup_all()


@handler("contacts_push")
def contacts_push(item_id: str | None, payload: dict) -> None:
    """Send Google Contacts what was just changed about people added in Harbour."""
    contacts.push_google()
