"""What every request passes through: who may reach the API, what pages may load, compression and the largest upload."""

import gzip
import re
import shutil
import tempfile
from urllib.parse import urlparse

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.middleware.base import BaseHTTPMiddleware

from . import accounts, app_keys, tenant
from .core import common
from .core.common import check_token
from .web import SESSION_COOKIE

# What the app's pages may load and run. Notes, clips and emails hold HTML from elsewhere; it is cleaned before it is
# shown, and this is what stops a script that gets past the cleaning. Pictures, sound and video may come from anywhere,
# as they do in web pages and email.
PAGE_POLICY = "; ".join([
    "default-src 'self'", "script-src 'self'", "style-src 'self' 'unsafe-inline'", "img-src * data: blob:",
    "media-src * data: blob:", "font-src * data:", "connect-src 'self' blob: data:", "worker-src 'self' blob:",
    "frame-src 'self' blob: https://www.youtube.com https://www.youtube-nocookie.com", "object-src 'none'",
    "base-uri 'none'", "form-action 'self'", "frame-ancestors 'self'",
])


# Answered without signing in. The calendar feed checks its own key, since calendar apps can't send the app token.
OPEN_PATHS = frozenset({
    "/api/health", "/api/auth/check", "/api/integrations/gdrive/callback", "/api/calendar.ics", "/api/auth/google",
    "/api/auth/google/poll", "/api/auth/google/code", "/api/auth/google/reveal", "/api/auth/signout",
})


class TokenAuth(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        token = common.settings.app_token
        path = request.url.path
        protected = path.startswith("/api") or path.startswith("/mcp")
        if protected and request.method not in ("GET", "HEAD", "OPTIONS") and _cross_site(request):
            return JSONResponse({"detail": "cross-site request refused"}, status_code=403)
        user = None
        if protected and (key := _app_key(request)):
            # Held to what a key may do even where nothing has to be signed in to.
            works, user = app_keys.opened_by(key)
            if not works:
                return JSONResponse({"detail": "This key doesn't work. It may have been removed in Harbour's Settings."}, status_code=401)
            if not app_keys.may(request.method, path):
                return JSONResponse({"detail": "This key can't do that."}, status_code=403)
        elif accounts.enabled() and protected:
            user, refused = _signed_in_user(request)
            if user is None and path not in OPEN_PATHS:
                return refused or JSONResponse({"detail": "sign in", "sign_in": "google"}, status_code=401)
        elif token and protected and path not in OPEN_PATHS:
            if refused := check_token(request, _supplied_token(request)):
                return refused
        with tenant.use(user):
            response = await call_next(request)
        # Only the app itself frames its pages (file previews).
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers.setdefault("Content-Security-Policy", PAGE_POLICY)
        return response


def _app_key(request: Request) -> str:
    supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    return supplied if supplied.startswith(app_keys.PREFIX) else ""


def _supplied_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    return header.removeprefix("Bearer ").strip() if header.startswith("Bearer ") else request.cookies.get("recall_token", "")


def _signed_in_user(request: Request) -> tuple[tenant.User | None, JSONResponse | None]:
    """Who a request is from: a Google sign-in's session, or the app token, which stands for the owner (AI agents
    and phones signed in before accounts). With neither, a refusal when a wrong token was tried."""
    if user := accounts.user_for_session(request.cookies.get(SESSION_COOKIE, "")):
        return user, None
    supplied = _supplied_token(request)
    if not supplied:
        return None, None
    if user := accounts.user_for_session(supplied):
        return user, None
    if not common.settings.app_token:
        return None, None
    if refused := check_token(request, supplied):
        return None, refused
    return accounts.owner(), None


def _cross_site(request: Request) -> bool:
    """Whether a browser sent this request from another site. Pages elsewhere can POST forms and uploads here
    without a preflight, and with no app token nothing else would stop them changing or deleting things."""
    if request.headers.get("sec-fetch-site") == "cross-site":
        return True
    origin = request.headers.get("origin")
    if not origin:
        return False
    if origin in common.settings.cors_origins:
        return False
    netloc = urlparse(origin).netloc
    return not netloc or netloc not in (request.headers.get("host"), urlparse(common.settings.public_url).netloc)


class GzipJSON:
    """Compresses JSON API responses. Only JSON, so file downloads keep byte ranges and the event stream isn't held."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or "gzip" not in Headers(scope=scope).get("accept-encoding", ""):
            return await self.app(scope, receive, send)
        start: dict | None = None
        body: list[bytes] = []

        async def wrapped(message):
            nonlocal start
            if message["type"] == "http.response.start":
                headers = Headers(raw=message["headers"])
                if headers.get("content-type", "").startswith("application/json") and "content-encoding" not in headers:
                    start = message
                    return
            elif message["type"] == "http.response.body" and start is not None:
                body.append(message.get("body", b""))
                if message.get("more_body"):
                    return
                data = b"".join(body)
                headers = [(k, v) for k, v in start["headers"] if k.lower() != b"content-length"]
                if len(data) > 1024:
                    data = gzip.compress(data, compresslevel=5)
                    headers += [(b"content-encoding", b"gzip"), (b"vary", b"Accept-Encoding")]
                headers.append((b"content-length", str(len(data)).encode()))
                await send({**start, "headers": headers})
                await send({"type": "http.response.body", "body": data})
                return
            await send(message)

        await self.app(scope, receive, wrapped)


# In JSON, a character outside the first 65,536, such as an emoji, can be written as two halves.
_ESCAPED = re.compile(rb"\\(?:u[dD][89abAB]..\\u[dD][c-fC-F]..|(u[dD][89a-fA-F]..)|.)", re.DOTALL)


class WholeCharacters:
    """Puts a � where half a character was sent. Text cut in the middle of an emoji, by a browser or another app, holds
    one, and nothing with it can be saved or even refused in words."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or "json" not in Headers(scope=scope).get("content-type", ""):
            return await self.app(scope, receive, send)
        held = b""

        async def whole():
            nonlocal held
            event = await receive()
            if event["type"] != "http.request":
                return event
            held += event.get("body", b"")
            if event.get("more_body"):
                return {**event, "body": b""}
            return {**event, "body": _ESCAPED.sub(lambda m: b"\\ufffd" if m[1] else m[0], held)}

        await self.app(scope, whole, send)


class BodyLimit:
    """Refuses a request body too big to take, before any of it is read: an upload is written to a temporary file
    before the per-file size check can run. Spoken commands are held to the file size limit, and anything else to
    what fits on disk with room to spare."""

    RESERVE = 2 * 1024**3

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        limit = self._limit(scope["path"])
        message = ("The recording is too large." if scope["path"].startswith("/api/voice/")
                   else "There isn't enough free disk space for this upload.")
        length = Headers(scope=scope).get("content-length", "")
        if length.isdigit() and int(length) > limit:
            return await JSONResponse({"detail": message}, status_code=413)(scope, receive, send)
        # A body sent in chunks has no length up front, so it is counted as it arrives.
        seen = 0

        async def counted():
            nonlocal seen
            event = await receive()
            if event["type"] == "http.request":
                seen += len(event.get("body", b""))
                if seen > limit:
                    raise HTTPException(413, message)
            return event

        await self.app(scope, counted, send)

    def _limit(self, path: str) -> int:
        if path.startswith("/api/voice/"):
            return (common.settings.max_file_mb + 1) * 1024 * 1024
        free = min(shutil.disk_usage(tempfile.gettempdir()).free, shutil.disk_usage(common.settings.data_dir).free)
        return max(free - self.RESERVE, 0)
