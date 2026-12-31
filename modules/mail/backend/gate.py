"""The only way out to the network for the browser that opens unsubscribe pages.

A page's scripts can try more than the requests Harbour sees over DevTools: WebSockets, or a name that means a public
address when it is checked and one inside the network a moment later. So the browser is given this proxy, which looks
each name up itself, connects only to public addresses, and carries nothing but encrypted (CONNECT) traffic.
"""

import select
import socket
import socketserver
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import httpx

from app.public import resolve

TIMEOUT = 20
MAX_HEAD = 16_384


class _Handler(socketserver.BaseRequestHandler):
    server: "_Server"

    def handle(self) -> None:
        self.request.settimeout(TIMEOUT)
        try:
            head = b""
            while b"\r\n\r\n" not in head:
                more = self.request.recv(4096)
                if not more or len(head) > MAX_HEAD:
                    return
                head += more
            method, target, *_ = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ")
            host, _, port = target.rpartition(":")
            if method != "CONNECT" or not port.isdigit():
                return self._refuse()
            try:
                address = self.server.reach(host.strip("[]"), int(port))
                there = socket.create_connection((address, int(port)), timeout=TIMEOUT)
            except (OSError, OverflowError, httpx.TransportError):
                return self._refuse()
            with there:
                self.request.sendall(b"HTTP/1.1 200 Connected\r\n\r\n")
                self._carry(there)
        except (OSError, ValueError):
            pass  # the browser or the site hung up

    def _refuse(self) -> None:
        self.request.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")

    def _carry(self, there: socket.socket) -> None:
        other = {self.request: there, there: self.request}
        while not self.server.closing.is_set():
            ready, _, _ = select.select(list(other), [], [], 0.5)
            for s in ready:
                data = s.recv(65536)
                if not data:
                    return
                other[s].sendall(data)


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, reach: Callable[[str, int], str]) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.reach = reach
        self.closing = threading.Event()


@contextmanager
def opened(reach: Callable[[str, int], str] = resolve) -> Iterator[str]:
    """The proxy's address, while it is needed. `reach` gives the IP address to connect to for a host and port, or
    raises."""
    server = _Server(reach)
    threading.Thread(target=server.serve_forever, name="unsubscribe-gate", daemon=True).start()
    try:
        yield f"127.0.0.1:{server.server_address[1]}"
    finally:
        server.closing.set()
        server.shutdown()
        server.server_close()
