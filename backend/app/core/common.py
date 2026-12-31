"""What the core routes share: the server's settings, and checks on tokens, sessions and uploads.

Other files read `common.settings` rather than importing the name, so that swapping it here (as tests do) reaches
every route."""

import os
import secrets

from fastapi import HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from .. import accounts
from ..config import get_settings
from ..ratelimit import address_key, token_failures
from ..web import SESSION_COOKIE

# Read once, when the server is first imported, and shared by every core route.
settings = get_settings()


class LeaveOut(BaseModel):
    """Whether something in Google (a label, a folder) is left out of Harbour."""

    left_out: bool


def check_token(request: Request, supplied: str) -> JSONResponse | None:
    """None when the token is right; otherwise a 401, or a 429 while the address waits after too many wrong tries."""
    # A request without a token (the login screen loading) isn't a guess, so it doesn't count towards the limit.
    if not supplied:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    key = address_key(request.client.host if request.client else "unknown")
    wait, stamp = token_failures.attempt(key)
    if wait:
        return JSONResponse({"detail": "too many wrong tries; wait and try again"}, status_code=429,
                            headers={"Retry-After": str(wait)})
    if secrets.compare_digest(supplied.encode(), (settings.app_token or "").encode()):
        token_failures.succeeded(key, stamp)
        return None
    return JSONResponse({"detail": "unauthorized"}, status_code=401)


def set_session(resp: Response, token: str) -> Response:
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", max_age=60 * 60 * 24 * accounts.SESSION_DAYS,
                    secure=settings.public_url.startswith("https://"))
    return resp


def check_sizes(files: list[UploadFile]) -> None:
    """Refuse the whole upload before saving any of it, so a retry doesn't duplicate the files that fit."""
    limit = settings.max_file_mb * 1024 * 1024
    for f in files:
        if f.size is not None and f.size > limit:
            raise HTTPException(413, f"{f.filename} is larger than {settings.max_file_mb} MB")


def upload_file(f: UploadFile):
    """The upload's spooled file, from the start, after checking its size: stored from there without reading it
    all into memory."""
    limit = settings.max_file_mb * 1024 * 1024
    f.file.seek(0, os.SEEK_END)
    size = f.file.tell()
    f.file.seek(0)
    if size > limit:
        raise HTTPException(413, f"{f.filename} is larger than {settings.max_file_mb} MB")
    return f.file


def read_upload(f: UploadFile) -> bytes:
    limit = settings.max_file_mb * 1024 * 1024
    data = f.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"{f.filename} is larger than {settings.max_file_mb} MB")
    return data
