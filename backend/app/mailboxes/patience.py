"""Not waiting for ever. A time limit on a connection counts from the last thing heard, so a server that says a letter now
and then is never late. What is watched here is cut off once its time is up, however busy it looks."""

import contextlib
import socket
import threading
import time
from collections.abc import Callable, Iterator

_lock = threading.Condition()
_due: dict[int, tuple[float, Callable[[], None]]] = {}
_watcher: threading.Thread | None = None


def start(key: int, seconds: float, cut: Callable[[], None]) -> None:
    """Call `cut` in this many seconds, unless `stop` comes first. Starting again begins the time afresh."""
    global _watcher
    with _lock:
        _due[key] = (time.monotonic() + seconds, cut)
        if not _watcher or not _watcher.is_alive():
            _watcher = threading.Thread(target=_watch, name="mail-patience", daemon=True)
            _watcher.start()
        _lock.notify()


def stop(key: int) -> None:
    with _lock:
        _due.pop(key, None)


def _watch() -> None:
    while True:
        with _lock:
            if not _due and not _lock.wait_for(lambda: _due, timeout=60):
                global _watcher
                _watcher = None
                return
            now = time.monotonic()
            late = [_due.pop(k)[1] for k, (at, _) in list(_due.items()) if at <= now]
            if not late:
                _lock.wait(min(at for at, _ in _due.values()) - now)
        for cut in late:
            with contextlib.suppress(Exception):
                cut()


def hang_up(sock) -> None:
    """End a connection from outside the thread that is waiting on it, which then gets an error."""
    with contextlib.suppress(OSError, AttributeError, TypeError):
        socket.socket.shutdown(sock, socket.SHUT_RDWR)


@contextlib.contextmanager
def within(seconds: float, sock) -> Iterator[None]:
    start(id(sock), seconds, lambda: hang_up(sock))
    try:
        yield
    finally:
        stop(id(sock))
