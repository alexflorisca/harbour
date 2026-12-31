"""In-process job runner: threads that take jobs from the queue (jobs/queue.py) and run their handlers."""

import logging
import threading
import time

from . import ai, items, modules, tenant
from .db import transaction
from .importers import gdrive
from .jobs import indexing, queue, reading, refresh, registry, syncs  # noqa: F401 - importing registers the handlers
from .titles import needs_title, titles_available
from .videos import wants_video_title

log = logging.getLogger(__name__)


def run_once(min_priority: int | None = None, long: bool | None = None) -> bool:
    job = queue.claim(min_priority, long)
    if not job:
        return False
    try:
        _run(*job)
    finally:
        queue.done(job[0])
    return True


def _run(job_id: int, job_type: str, item_id: str | None, payload: dict) -> None:
    fn = registry.HANDLERS.get(job_type) or modules.job_handler(job_type)
    try:
        if fn is None:
            raise RuntimeError(f"unknown job type {job_type}")
        with gdrive.using(payload.get("account")):
            fn(item_id, payload)
    except items.NotFound:
        queue.finish(job_id, None, item_id, job_type)
    except queue.Later as later:
        queue.put_back(job_id, later.seconds)
    except Exception as e:
        passing = queue.transient(e)
        if passing:
            log.warning("job %s (%s) will be retried: %s", job_id, job_type, e)
        else:
            log.exception("job %s (%s) failed", job_id, job_type)
        queue.finish(job_id, f"{type(e).__name__}: {e}"[:1000], item_id, job_type, passing)
    else:
        queue.finish(job_id, None, item_id, job_type)


class Worker:
    # Thread 0 takes any per-item job; thread 1 skips background work (Drive text extraction, embedding email);
    # thread 2 only extracts text from new items, so a file the user just added starts at once. Two more threads
    # run the long syncs and backups.
    MIN_PRIORITY = (None, 0, items.PRIORITY_EXTRACT)
    LONG_THREADS = 2

    def __init__(self, threads: int = 3) -> None:
        self._count = threads
        self._stop = threading.Event()
        self._wake = threading.Event()
        # Per library: (when its run of holds began, until when it holds, when it last asked).
        self._holds: dict[str, tuple[float, float, float]] = {}
        self._holds_lock = threading.Lock()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        self._stop.clear()
        self._threads = [
            threading.Thread(target=self._loop, args=(self.MIN_PRIORITY[min(i, 2)], False), name=f"recall-worker-{i}",
                             daemon=True)
            for i in range(self._count)
        ]
        self._threads += [threading.Thread(target=self._loop, args=(None, True), name=f"recall-worker-long-{i}", daemon=True)
                          for i in range(self.LONG_THREADS)]
        for t in self._threads:
            t.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        for t in self._threads:
            t.join(timeout=5)
        for user in tenant.everyone():
            with tenant.use(user):
                queue.put_back_running()

    def wake(self) -> None:
        self._wake.set()

    MAX_HOLD_SECONDS = 120
    HOLD_REST_SECONDS = 60

    def hold(self, seconds: float, who: str) -> None:
        """Start no per-item jobs for this long, so someone speaking a command isn't kept waiting behind them for
        the speech and text models. 0 lets them go again. Syncs carry on: they mostly wait on the network.

        The models are shared, so a hold pauses every library's jobs. One library can hold them for
        MAX_HOLD_SECONDS at a stretch, then not again until it has stopped asking for HOLD_REST_SECONDS."""
        with self._holds_lock:
            now = time.monotonic()
            start, until, last = self._holds.get(who, (now, 0.0, 0.0))
            if now - last > self.HOLD_REST_SECONDS:
                start = now
            if seconds and now - start > self.MAX_HOLD_SECONDS:
                until = min(until, now)
            else:
                until = now + seconds
            self._holds[who] = (start, until, now)
        if not seconds:
            self._wake.set()

    def _held_until(self) -> float:
        with self._holds_lock:
            return max((until for _, until, _ in self._holds.values()), default=0.0)

    def _loop(self, min_priority: int | None, long: bool) -> None:
        while not self._stop.is_set():
            try:
                if not long and (wait := self._held_until() - time.monotonic()) > 0:
                    self._stop.wait(min(wait, 1))
                    continue
                # One job from each library per pass, so a big import of one person's doesn't hold up another's.
                ran = False
                for user in tenant.everyone():
                    # One library's failure mustn't stop the others' jobs.
                    try:
                        with tenant.use(user):
                            ran |= run_once(min_priority, long)
                    except Exception:
                        log.exception("worker loop error")
                        time.sleep(1)
                if ran:
                    continue
            except Exception:
                log.exception("worker loop error")
                time.sleep(1)
            self._wake.wait(timeout=2)
            self._wake.clear()


worker = Worker()
MIN_ORGANISE_TEXT = 200
MIN_TITLE_TEXT = 60


def note_saved(item: dict) -> None:
    """Queue organising and a title for a note once it has enough text to say what it is about."""
    if item["kind"] != "note":
        return
    queued = False
    with transaction() as c:
        if ai.available() and not item["organised"] and len(item["body_text"]) >= MIN_ORGANISE_TEXT:
            c.execute("UPDATE items SET organised = 1 WHERE id = ?", (item["id"],))
            items.enqueue(c, "organise", item["id"])
            queued = True
        if titles_available() and (wants_video_title(item) or (
                len(item["body_text"]) >= MIN_TITLE_TEXT and needs_title(item["title"], item["title_is_auto"]))):
            pending = c.execute(
                "SELECT 1 FROM jobs WHERE type = 'title' AND item_id = ? AND status IN ('pending', 'running')",
                (item["id"],),
            ).fetchone()
            if not pending:
                items.enqueue(c, "title", item["id"])
                queued = True
    if queued:
        worker.wake()
