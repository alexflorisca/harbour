"""The server: the app itself, who may reach it, and what it does when it starts and stops. The API routes are in
`core` and in the modules folder."""

import gzip
import importlib
import importlib.util
import logging
import mimetypes
import os
import sqlite3
import threading
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

import requests
from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from google.auth.exceptions import TransportError
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import accounts, core, drive_edit, in_use, items, logs, modules, tenant
from .core import common
from .core.library import start_library
from .db import init_db
from .door import Door
from .embeddings import semantic_available, warm as embeddings_warm
from .importers import gdrive
from .mcp_server import add_module_tools, mcp
from .middleware import BodyLimit, GzipJSON, TokenAuth, WholeCharacters
from .once import Once
from .scheduler import Scheduler
from .worker import worker

logs.setup()
FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
log = logging.getLogger(__name__)


def _mcp_app():
    from mcp.server.transport_security import TransportSecuritySettings

    host = urlparse(common.settings.public_url).hostname or "127.0.0.1"
    if host in ("127.0.0.1", "localhost", "::1"):
        return mcp.streamable_http_app(streamable_http_path="/", host=host)
    # Off localhost the bearer token is what protects the endpoint.
    return mcp.streamable_http_app(
        streamable_http_path="/", host=host,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


add_module_tools()
mcp_http = _mcp_app()
scheduler = Scheduler(worker.wake)


def _warm_search() -> None:
    from . import rerank

    embeddings_warm()
    if rerank.available():
        rerank.warm()


tenant.on_first_use(init_db)


def _import_model_libraries() -> None:
    """Import the model libraries before the threads that load models start: transformers loads its parts lazily,
    and two threads doing that at once can leave one with "cannot import name"."""
    for name in ("transformers", "mlx_lm"):
        if importlib.util.find_spec(name):
            importlib.import_module(name)
    if importlib.util.find_spec("transformers"):
        from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: F401
    if importlib.util.find_spec("mlx"):
        import mlx.core as mx

        # MLX keeps freed GPU buffers for reuse, with no limit unless set: after a recording is transcribed, 800 MB
        # held for nothing. Keeping none made search, embedding, transcription and commands no slower in testing.
        mx.set_cache_limit(0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with in_use.serving():
        _import_model_libraries()
        for user in tenant.everyone():
            # One library that can't be opened mustn't keep the server, and everyone else's, from starting.
            try:
                with tenant.use(user):
                    start_library()
            except Exception:
                log.exception("couldn't start library %s", user)
        # Warming loads the owner's search index; everyone else's loads on their first search.
        with tenant.use(accounts.owner() if accounts.enabled() else None):
            if semantic_available():
                threading.Thread(target=tenant.bound(_warm_search), name="recall-warm", daemon=True).start()
        worker.start()
        scheduler.start()
        async with mcp.session_manager.run():
            yield
        scheduler.stop()
        worker.stop()


# No API pages (/docs, /redoc, /openapi.json): they would describe every route to anyone, signed in or not.
app = FastAPI(title="Harbour", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def _allowed_hosts() -> list[str]:
    hosts = {"localhost", "127.0.0.1", "::1", "[::1]", "testserver", urlparse(common.settings.public_url).hostname or "localhost"}
    return sorted(hosts | set(common.settings.allowed_hosts))


app.add_middleware(WholeCharacters)
app.add_middleware(Once)
app.add_middleware(BodyLimit)
app.add_middleware(TokenAuth)
if not common.settings.app_token:
    # Without a token, a page on another site could reach the API through DNS rebinding; checking Host stops that.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts())
app.add_middleware(
    CORSMiddleware, allow_origins=common.settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)
app.add_middleware(GzipJSON)
# Added last, so it is the first thing a request meets.
app.add_middleware(Door, mcp=WholeCharacters(mcp_http))
app.mount("/mcp", mcp_http)


@app.exception_handler(OverflowError)
def out_of_range(request: Request, exc: OverflowError):
    return JSONResponse({"detail": "That date or number is out of range."}, status_code=422)


@app.exception_handler(StarletteHTTPException)
async def refused(request: Request, exc: StarletteHTTPException):
    if exc.status_code >= 500:
        # The request's own line in the log says only the status, and the person is told less than went wrong.
        log.warning("%s %s: %s (%s)", request.method, request.url.path, exc.detail, exc.__cause__ or exc.__context__ or "no more is known")
    return await http_exception_handler(request, exc)


@app.exception_handler(items.NotFound)
def not_found(request: Request, exc: items.NotFound):
    return JSONResponse({"detail": "That item no longer exists. It may have been deleted on another device."},
                        status_code=404)


@app.exception_handler(items.Conflict)
def conflict(request: Request, exc: items.Conflict):
    return JSONResponse({"detail": "this note was changed elsewhere"}, status_code=409)


@app.exception_handler(sqlite3.IntegrityError)
def integrity_error(request: Request, exc: sqlite3.IntegrityError):
    # Most often a stale page pointing at a notebook or item deleted elsewhere.
    log.warning("%s %s: %s", request.method, request.url.path, exc)
    return JSONResponse({"detail": "That no longer matches what's saved. Reload and try again."}, status_code=409)


@app.exception_handler(sqlite3.OperationalError)
def database_error(request: Request, exc: sqlite3.OperationalError):
    if any(w in str(exc) for w in ("locked", "busy")):
        return JSONResponse({"detail": "Harbour is busy. Try again in a moment."}, status_code=503,
                            headers={"Retry-After": "5"})
    log.error("%s %s failed", request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": "Something went wrong saving or reading that."}, status_code=500)


@app.exception_handler(gdrive.DriveError)
def google_error(request: Request, exc: gdrive.DriveError):
    log.warning("%s %s: %s", request.method, request.url.path, exc)
    return JSONResponse({"detail": gdrive.explain(str(exc))["text"]}, status_code=502)


@app.exception_handler(drive_edit.NotAllowed)
def not_allowed(request: Request, exc: drive_edit.NotAllowed):
    return JSONResponse({"detail": str(exc)}, status_code=403)


@app.exception_handler(requests.RequestException)
@app.exception_handler(TransportError)
def unreachable(request: Request, exc: Exception):
    log.warning("%s %s: %s", request.method, request.url.path, exc)
    return JSONResponse({"detail": "Couldn't reach the internet, or the service this needs. Try again once the connection is back."}, status_code=502)


for _module in (*core.MODULES, *modules.load()):
    if _module.routes:
        _module.routes.add_to(app)


class Assets(StaticFiles):
    """Built JS and CSS: their names change with each build, so browsers may keep them for good, and they go out
    gzipped (compressed once, then held in memory)."""

    async def get_response(self, path: str, scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code != 200 or not isinstance(response, FileResponse):
            return response
        cache = {"Cache-Control": "public, max-age=31536000, immutable"}
        if Path(response.path).suffix in {".js", ".css", ".svg", ".json"} and "gzip" in Headers(scope=scope).get(
                "accept-encoding", ""):
            return Response(_gzipped(str(response.path), os.stat(response.path).st_mtime), media_type=response.media_type,
                            headers={**cache, "Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
        response.headers.update(cache)
        return response


@lru_cache(maxsize=64)
def _gzipped(path: str, _mtime: float) -> bytes:
    return gzip.compress(Path(path).read_bytes(), compresslevel=9)


# Windows takes these from its registry, where another program may have changed them, and a browser won't run a script
# that says it's plain text.
for _ending, _kind in {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                       ".webmanifest": "application/manifest+json"}.items():
    mimetypes.add_type(_kind, _ending)

if FRONTEND_DIST.exists():
    app.mount("/assets", Assets(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        # An address under /api that no route answers is a mistake, not a page: a 404 the app can read, rather
        # than the app's own HTML, which a caller would fail to read as JSON.
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        candidate = (FRONTEND_DIST / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST):
            # The service worker keeps the app on the device: an old one served from a cache would hold it back.
            return FileResponse(candidate, headers={"Cache-Control": "no-cache"} if path == "sw.js" else None)
        # Always checked, so a new build's asset names are picked up straight away.
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})
