"""Keeping calls to a mail service within what it allows, and putting someone who is waiting ahead of the rest."""

import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar


class Pace:
    """Spaces out calls across threads so they stay within a budget of units per second. Some accounts get a smaller
    allowance than is documented, so the budget halves each time the service complains and creeps back up after."""

    def __init__(self, per_second: float, slowest: float = 3) -> None:
        self.fastest = self.per_second = per_second
        self.slowest = slowest
        self.next_free = 0.0
        self.paused_until = 0.0
        self.lock = threading.Lock()

    def slow_down(self, pause: float) -> None:
        """Halve the budget and hold every thread back for `pause` seconds, not just the one that was refused."""
        with self.lock:
            now_ = time.monotonic()
            # Threads refused at the same moment are one refusal, not several: halve once per pause.
            if now_ >= self.paused_until:
                self.per_second = max(self.slowest, self.per_second / 2)
            self.paused_until = max(self.paused_until, now_ + pause)
            self.next_free = max(self.next_free, self.paused_until)

    def went_well(self) -> None:
        with self.lock:
            self.per_second = min(self.fastest, self.per_second * 1.005)

    def wait(self, units: int, first: bool = False) -> None:
        """Wait for a turn. `first` goes ahead of the calls already waiting, whose budget it still counts against."""
        with self.lock:
            now_ = time.monotonic()
            start = now_ if first else max(now_, self.next_free)
            self.next_free = max(self.next_free, start) + units / self.per_second
        if start > now_:
            time.sleep(start - now_)


_first: ContextVar[bool] = ContextVar("mail_first", default=False)


@contextmanager
def first():
    """For what someone is waiting for, a page to fill or a reply to go: its calls don't queue behind the background's."""
    token = _first.set(True)
    try:
        yield
    finally:
        _first.reset(token)


def someone_waits() -> bool:
    return _first.get()
