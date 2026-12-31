"""Slows down guessing the app token: after too many wrong tries from one address, every token check from that
address is refused for a while, the right token included, so a lockout can't be used to keep testing guesses."""

import ipaddress
import threading
import time
from collections import deque

MAX_FAILURES = 10
WINDOW = 600.0
MAX_ADDRESSES = 10_000


def address_key(host: str) -> str:
    """IPv6 clients usually own a whole /64, so they are counted per /64 rather than per address."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    if ip.version == 6:
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


class FailureLimit:
    def __init__(self, max_failures: int = MAX_FAILURES, window: float = WINDOW) -> None:
        self.max_failures = max_failures
        self.window = window
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _trim(self, q: deque[float], now: float) -> None:
        while q and q[0] <= now - self.window:
            q.popleft()

    def attempt(self, key: str) -> tuple[int, float]:
        """Reserve a try before checking a token. Returns (seconds to wait, stamp): a wait above 0 means refuse
        without checking. The try counts as a failure until `succeeded` is called with its stamp, so concurrent
        guesses can't slip past the limit."""
        now = time.monotonic()
        with self._lock:
            q = self._failures.get(key)
            if q is None:
                if len(self._failures) >= MAX_ADDRESSES:
                    self._prune(now)
                q = self._failures[key] = deque()
            self._trim(q, now)
            if len(q) >= self.max_failures:
                return int(q[0] + self.window - now) + 1, now
            q.append(now)
            return 0, now

    def succeeded(self, key: str, stamp: float) -> None:
        """Take back the try reserved with this stamp. Only that one, so a right token from a shared address
        doesn't wipe the wrong ones counted against it."""
        with self._lock:
            q = self._failures.get(key)
            if q is not None:
                try:
                    q.remove(stamp)
                except ValueError:
                    pass
                if not q:
                    del self._failures[key]

    def _prune(self, now: float) -> None:
        for key in [k for k, q in self._failures.items() if not q or q[-1] <= now - self.window]:
            del self._failures[key]


token_failures = FailureLimit()
