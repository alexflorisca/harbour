"""The queue of background jobs, stored in SQLite so they survive restarts: taking the next one, and saying how it went."""

import errno
import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta

from .. import tenant
from ..db import connect, now, placeholders, transaction
from ..importers import gdrive

MAX_ATTEMPTS = 3
# An outage or rate limit isn't the job's fault: it waits 30 seconds, doubling up to an hour, for up to 8 tries.
MAX_TRANSIENT_ATTEMPTS = 8
FIRST_RETRY_SECONDS = 30
LONGEST_RETRY_SECONDS = 3600
# Syncs and backups can run for hours (a first Gmail scan, Gmail throttling reads), as can a whole Evernote account. They get threads of their own
# so per-item work, like embedding, never waits behind them, and there are two, so a Google account added or ticked
# while another account's first Gmail scan is running starts at once instead of hours later.
LONG_JOBS = ("gmail_sync", "drive_sync", "drive_backup", "local_backup", "import_evernote")
# Jobs that give an item its text: when one fails for good, so has the item.
READING_JOBS = ("process", "meeting", "recording")
# Jobs being worked on here, by person and job id: each library numbers its own jobs.
_active: set[tuple[str, int]] = set()
_active_lock = threading.Lock()


def transient(e: BaseException) -> bool:
    """Whether the failure is likely to pass by itself: Google slowing us down or unreachable, a busy or full
    database, a dropped connection, or the AI service overloaded."""
    if gdrive.is_transient(e) or isinstance(e, (ConnectionError, TimeoutError)):
        return True
    if isinstance(e, sqlite3.OperationalError):
        return any(w in str(e) for w in ("locked", "busy", "disk", "full"))
    if isinstance(e, OSError) and e.errno in (errno.ENOSPC, errno.EAGAIN, errno.ETIMEDOUT, errno.ENETUNREACH,
                                               errno.EHOSTUNREACH, errno.ECONNRESET):
        return True
    names = {c.__name__ for c in type(e).__mro__}
    # anthropic and httpx are optional; matched by name so neither has to be imported to check.
    return bool(names & {"APIConnectionError", "APITimeoutError", "RateLimitError", "InternalServerError",
                         "TransportError", "EndpointConnectionError", "StorageUnavailable"})


class Later(Exception):
    """Put the job back to run after `seconds`, without counting it as a failed attempt."""

    def __init__(self, seconds: int) -> None:
        super().__init__(f"waiting {seconds} s")
        self.seconds = seconds


def claim(min_priority: int | None = None, long: bool | None = None) -> tuple[int, str, str | None, dict] | None:
    """Take the next job, as (id, type, item id, payload). Its caller calls done() when it has finished with it."""
    with _active_lock:
        job = _next(min_priority, long)
        if job:
            _active.add((tenant.key(), job[0]))
    return job


def done(job_id: int) -> None:
    _active.discard((tenant.key(), job_id))


def _next(min_priority: int | None = None, long: bool | None = None) -> tuple[int, str, str | None, dict] | None:
    """The next job to run. `long` True takes only LONG_JOBS, False skips them, None takes either."""
    kinds = ",".join(f"'{t}'" for t in LONG_JOBS)
    with transaction() as c:
        row = c.execute(
            f"""SELECT id, type, item_id, payload FROM jobs WHERE status = 'pending'
                {"AND priority >= ?" if min_priority is not None else ""}
                {"" if long is None else f"AND type {'' if long else 'NOT '}IN ({kinds})"}
                AND (run_after IS NULL OR run_after <= ?)
                AND (item_id IS NULL OR NOT EXISTS (
                    SELECT 1 FROM jobs r WHERE r.status = 'running' AND r.item_id = jobs.item_id AND r.type = jobs.type))
                -- A sync queued to follow a running one of the same account waits for it, with two long threads.
                AND (item_id IS NOT NULL OR NOT EXISTS (
                    SELECT 1 FROM jobs r WHERE r.status = 'running' AND r.item_id IS NULL AND r.type = jobs.type
                    AND coalesce(json_extract(r.payload, '$.account'), '') = coalesce(json_extract(jobs.payload, '$.account'), '')))
                ORDER BY priority DESC, id LIMIT 1""",
            (*(() if min_priority is None else (min_priority,)), now()),
        ).fetchone()
        if not row:
            return None
        c.execute("UPDATE jobs SET status = 'running', attempts = attempts + 1, updated_at = ? WHERE id = ?", (now(), row["id"]))
        return row["id"], row["type"], row["item_id"], json.loads(row["payload"])


def claim_more(job_type: str, n: int) -> list[tuple[int, str]]:
    """Claim up to n more waiting background jobs of a type, as (job id, item id), for a handler to run alongside
    its own."""
    with _active_lock, transaction() as c:
        rows = c.execute(
            """SELECT id, item_id FROM jobs j WHERE type = ? AND status = 'pending' AND priority < 0 AND item_id IS NOT NULL
                AND (run_after IS NULL OR run_after <= ?)
                AND NOT EXISTS (SELECT 1 FROM jobs r WHERE r.status = 'running' AND r.item_id = j.item_id AND r.type = j.type)
                ORDER BY priority DESC, id LIMIT ?""", (job_type, now(), n)).fetchall()
        claimed, seen = [], set()
        for r in rows:
            if r["item_id"] in seen:
                continue
            seen.add(r["item_id"])
            c.execute("UPDATE jobs SET status = 'running', attempts = attempts + 1, updated_at = ? WHERE id = ?",
                      (now(), r["id"]))
            _active.add((tenant.key(), r["id"]))
            claimed.append((r["id"], r["item_id"]))
    return claimed


def finish(job_id: int, error: str | None, item_id: str | None, job_type: str, transient: bool = False) -> None:
    with transaction() as c:
        if error is None:
            c.execute("UPDATE jobs SET status = 'done', error = NULL, run_after = NULL, updated_at = ? WHERE id = ?",
                      (now(), job_id))
            return
        attempts = c.execute("SELECT attempts FROM jobs WHERE id = ?", (job_id,)).fetchone()["attempts"]
        status = "failed" if attempts >= (MAX_TRANSIENT_ATTEMPTS if transient else MAX_ATTEMPTS) else "pending"
        wait = min(FIRST_RETRY_SECONDS * 2 ** (attempts - 1), LONGEST_RETRY_SECONDS) if transient else 0
        run_after = (datetime.now(UTC) + timedelta(seconds=wait)).isoformat(timespec="seconds") if wait else None
        c.execute("UPDATE jobs SET status = ?, error = ?, run_after = ?, updated_at = ? WHERE id = ?",
                  (status, error, run_after, now(), job_id))
        if status == "failed" and item_id and job_type in READING_JOBS:
            c.execute("UPDATE items SET status = 'failed', error = ? WHERE id = ?", (error, item_id))


def last_failure(job_type: str) -> dict | None:
    """How a recurring job is failing: its latest `error`, and when the `first` failure still on record was. None when
    the last one to run to its end went well. One waiting or running now doesn't count until it ends."""
    with connect() as c:
        ended = c.execute("SELECT status, error FROM jobs WHERE item_id IS NULL AND type = ? AND status IN ('done', 'failed') "
                          "ORDER BY updated_at DESC, id DESC LIMIT 1", (job_type,)).fetchone()
        if not ended or ended["status"] == "done":
            return None
        first = c.execute("SELECT MIN(created_at) FROM jobs WHERE item_id IS NULL AND type = ? AND status = 'failed'",
                          (job_type,)).fetchone()[0]
    return {"error": ended["error"] or "It was cut off before it finished.", "first": first}


def put_back(job_id: int, seconds: int) -> None:
    """Have a job run again after this long, as if it hadn't been tried."""
    run_after = (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat(timespec="seconds")
    with transaction() as c:
        c.execute("UPDATE jobs SET status = 'pending', attempts = MAX(attempts - 1, 0), run_after = ?, updated_at = ? "
                  "WHERE id = ?", (run_after, now(), job_id))


def put_back_running() -> None:
    """A job cut off by a clean shutdown didn't fail, so it gets its attempt back."""
    with transaction() as c:
        c.execute("UPDATE jobs SET status = 'pending', attempts = MAX(attempts - 1, 0) WHERE status = 'running'")


def release_orphans() -> int:
    """Put back jobs marked running that no thread here is working on, which happens when a job's result couldn't
    be saved. Left alone, nothing of that type would be queued again until a restart."""
    with _active_lock, transaction() as c:
        orphans = [r["id"] for r in c.execute("SELECT id FROM jobs WHERE status = 'running'") if (tenant.key(), r["id"]) not in _active]
        for job_id in orphans:
            c.execute("UPDATE jobs SET status = CASE WHEN attempts >= ? THEN 'failed' ELSE 'pending' END, updated_at = ? "
                      "WHERE id = ?", (MAX_ATTEMPTS, now(), job_id))
            c.execute(f"""UPDATE items SET status = 'failed', error = COALESCE(error, 'Harbour couldn''t finish reading this.')
                          WHERE id = (SELECT item_id FROM jobs WHERE id = ? AND status = 'failed'
                                      AND type IN ({placeholders(READING_JOBS)}))""", (job_id, *READING_JOBS))
    return len(orphans)
