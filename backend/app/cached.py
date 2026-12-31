"""Results of slow whole-library work, kept until the library changes."""

import threading
import time
from collections.abc import Callable
from typing import Any

from . import tenant
from .db import connect


def library_stamp() -> int:
    with connect() as c:
        return c.execute("SELECT n FROM library_version").fetchone()[0]


def until_changed(name: str, compute: Callable[[], Any]) -> Any:
    """`compute()`, or its last result when the library hasn't changed since."""
    held: dict = tenant.state(f"cached:{name}", dict)
    stamp = library_stamp()
    with held.setdefault("lock", threading.Lock()):
        if held.get("stamp") != stamp:
            held["value"], held["stamp"] = compute(), stamp
        return held["value"]


class Expiring(dict):
    """Answers kept for `seconds`. Entries past their time are dropped as new ones are added, so a server that runs
    for weeks doesn't keep every day's answers it was ever asked for."""

    def __init__(self, seconds: float):
        super().__init__()
        self.seconds = seconds
        # How many times it has been emptied, for `put` to tell an answer asked for before then.
        self.cleared = 0

    def clear(self) -> None:
        super().clear()
        self.cleared += 1

    def fresh(self, key: str) -> Any:
        """The value kept for `key`, or None when there is none or it has run out."""
        hit = self.get(key)
        return hit[1] if hit and time.monotonic() - hit[0] < self.seconds else None

    def put(self, key: str, value: Any, asked: int | None = None) -> None:
        """Keep an answer. With `asked`, what `cleared` was when it was asked for, one that everything has been forgotten
        since is out of date already and isn't kept."""
        if asked is not None and asked != self.cleared:
            return
        now = time.monotonic()
        for old in [k for k, (at, _) in self.items() if now - at >= self.seconds]:
            self.pop(old, None)
        self[key] = (now, value)
