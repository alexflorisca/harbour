"""Frees large models that have gone unused for a while.

The text model and Whisper take about 2 GB between them and sit idle most of the day. Freeing them costs a few
seconds on the next request, which loads them back."""

import gc
import importlib.util
import logging
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)

IDLE_SECONDS = 10 * 60
CHECK_EVERY = 60

_used: dict[str, tuple[float, Callable[[], bool], threading.Lock]] = {}
_guard = threading.Lock()
_reaper: threading.Thread | None = None


def used(name: str, free: Callable[[], bool], lock: threading.Lock) -> None:
    """Note that model `name` was just used. After IDLE_SECONDS with no further use, `free` is called while
    holding `lock`, the lock its users take; it returns whether anything was loaded."""
    global _reaper
    with _guard:
        _used[name] = (time.monotonic(), free, lock)
        if _reaper is None:
            _reaper = threading.Thread(target=_reap_forever, name="recall-idle-models", daemon=True)
            _reaper.start()


def free_idle(idle_seconds: float = IDLE_SECONDS) -> list[str]:
    """Free every model unused for `idle_seconds`; returns their names."""
    now = time.monotonic()
    with _guard:
        due = [(name, free, lock) for name, (at, free, lock) in _used.items() if now - at >= idle_seconds]
    freed = []
    for name, free, lock in due:
        # A model in use is busy, not idle: try again next round.
        if not lock.acquire(blocking=False):
            continue
        try:
            with _guard:
                at = _used.get(name, (now,))[0]
                if now - at < idle_seconds:
                    continue
                del _used[name]
            if free():
                freed.append(name)
        except Exception:
            log.exception("couldn't free the idle model %s", name)
        finally:
            lock.release()
    if freed:
        gc.collect()
        if importlib.util.find_spec("mlx"):
            import mlx.core as mx

            mx.clear_cache()
        log.info("freed idle models: %s", ", ".join(freed))
    return freed


def _reap_forever() -> None:
    while True:
        time.sleep(CHECK_EVERY)
        free_idle()
