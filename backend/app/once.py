"""Changes sent with an Idempotency-Key are done once.

A phone that loses its connection can't tell whether a change arrived, so it sends it again. The first time, the
answer is kept; after that the same key gets the same answer and nothing is changed. Only answers that worked are
kept: a change that failed may be tried again."""

import hashlib
from datetime import UTC, datetime, timedelta

from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers

from .db import connect, now

KEEP = timedelta(days=30)
# A change still under way after this was cut short, such as by a restart, and may be done again.
ABANDONED = timedelta(minutes=10)
LARGEST = 2_000_000


def _ago(age: timedelta) -> str:
    return (datetime.now(UTC) - age).isoformat(timespec="seconds")


def _begin(key: str) -> tuple[int | None, bytes] | None:
    """None to go ahead, or the answer already given: its status is None while the first is still under way."""
    with connect() as c:
        c.execute("DELETE FROM answered WHERE at < ? OR (status IS NULL AND at < ?)", (_ago(KEEP), _ago(ABANDONED)))
        if c.execute("INSERT OR IGNORE INTO answered (key, at) VALUES (?, ?)", (key, now())).rowcount:
            return None
        row = c.execute("SELECT status, body FROM answered WHERE key = ?", (key,)).fetchone()
        return row["status"], row["body"] or b""


def _finish(key: str, status: int, body: bytes) -> None:
    with connect() as c:
        if 200 <= status < 300:
            c.execute("UPDATE answered SET status = ?, body = ? WHERE key = ?", (status, body, key))
        else:
            c.execute("DELETE FROM answered WHERE key = ?", (key,))


class Once:
    """Sits inside the sign-in check, so each person's keys are in their own library."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        given = Headers(scope=scope).get("idempotency-key", "") if scope["type"] == "http" else ""
        if not given or scope["method"] in ("GET", "HEAD", "OPTIONS") or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        key = hashlib.sha256(f"{scope['method']} {scope['path']} {given}".encode()).hexdigest()
        if (before := await run_in_threadpool(_begin, key)) is not None:
            status, body = before
            if status is None:
                busy = JSONResponse({"detail": "This is still being saved. Try again in a moment."}, 503, {"Retry-After": "5"})
                return await busy(scope, receive, send)
            headers = [(b"content-length", str(len(body)).encode())] if status != 204 else []
            if body:
                headers.append((b"content-type", b"application/json"))
            await send({"type": "http.response.start", "status": status, "headers": headers})
            return await send({"type": "http.response.body", "body": body})

        start, body, done = None, b"", False

        async def wrapped(message):
            nonlocal start, body, done
            if message["type"] == "http.response.start":
                start = message
            elif message["type"] == "http.response.body":
                body += message.get("body", b"")
                if not message.get("more_body"):
                    # Kept before it is sent: the connection may go while it is on its way.
                    await run_in_threadpool(_finish, key, start["status"], body if len(body) <= LARGEST else b"")
                    done = True
                    await send(start)
                    await send({"type": "http.response.body", "body": body})

        try:
            await self.app(scope, receive, wrapped)
        finally:
            if not done:
                await run_in_threadpool(_finish, key, 500, b"")
