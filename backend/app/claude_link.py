"""Claude's own apps connected to someone's library: who has said yes, and the keys Claude holds for them.

Claude's phone, web and desktop apps reach Harbour from Anthropic's servers and sign in with OAuth. Claude asks, the
person says yes on a page in Harbour (core/claude_app.py), and Claude swaps the code it is sent back with for keys.
Only hashes are kept, in accounts.db beside the sign-ins. `door.py` is where Claude comes in.
"""

import base64
import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from . import accounts, tenant
from .accounts import _db, _hash, _now
from .core import common

# Where Claude is sent back to. Nothing else can be given a code, whatever it says it is.
CALLBACKS = ("https://claude.ai/api/mcp/auth_callback", "https://claude.com/api/mcp/auth_callback")
CODE_MINUTES = 5
KEY_SECONDS = 3600
# A connection nobody has used for this long ends.
UNUSED_DAYS = 90
# How long the last renewal key still works after it is replaced, for an answer that got lost on its way to Claude.
GRACE = timedelta(minutes=2)

# The library of a Harbour without accounts.
NOBODY = ""


class Refused(Exception):
    """An OAuth error: its code, and what went wrong in words."""

    def __init__(self, code: str, why: str) -> None:
        super().__init__(why)
        self.code = code


def on() -> bool:
    return common.settings.open_to_claude


def issuer() -> str:
    return common.settings.public_url.rstrip("/")


def address() -> str:
    """What is typed into Claude."""
    return issuer() + "/mcp"


def _ago(age: timedelta) -> str:
    return (datetime.now(UTC) - age).isoformat(timespec="seconds")


def _in(seconds: int) -> str:
    return _ago(-timedelta(seconds=seconds))


# ---------- saying yes ----------


def check_request(*, response_type: str, client_id: str, redirect_uri: str, code_challenge: str,
                  code_challenge_method: str, resource: str = "") -> None:
    """Refuse anything that isn't Claude asking for this Harbour."""
    if redirect_uri not in CALLBACKS:
        raise Refused("invalid_request", "This didn't come from Claude, so Harbour won't connect it.")
    if response_type != "code" or not client_id:
        raise Refused("invalid_request", "Claude's request was incomplete. Start again from Claude.")
    if code_challenge_method != "S256" or not re.fullmatch(r"[A-Za-z0-9_-]{43}", code_challenge):
        raise Refused("invalid_request", "Claude's request was incomplete. Start again from Claude.")
    if resource and resource.rstrip("/") != address():
        raise Refused("invalid_target", "Claude asked for a different Harbour. Check the address in Claude.")


def allow(user: tenant.User | None, *, client_id: str, redirect_uri: str, code_challenge: str, state: str) -> str:
    """The person said yes. Returns where to send their browser: back to Claude, with a code that works once."""
    code = secrets.token_urlsafe(32)
    with _db() as c:
        c.execute("DELETE FROM claude_codes WHERE created_at < ?", (_ago(timedelta(minutes=CODE_MINUTES)),))
        c.execute("INSERT INTO claude_codes (code_hash, user_id, client_id, redirect_uri, challenge, created_at) "
                  "VALUES (?, ?, ?, ?, ?, ?)",
                  (_hash(code), user.id if user else NOBODY, client_id, redirect_uri, code_challenge, _now()))
    return _back(redirect_uri, state, code=code)


def deny(redirect_uri: str, state: str) -> str:
    return _back(redirect_uri, state, error="access_denied")


def _back(redirect_uri: str, state: str, **said: str) -> str:
    return f"{redirect_uri}?{urlencode({**said, **({'state': state} if state else {})})}"


# ---------- keys ----------


def _keys(access: str, refresh: str) -> dict:
    return {"access_token": access, "token_type": "Bearer", "expires_in": KEY_SECONDS, "refresh_token": refresh}


def redeem(code: str, verifier: str, client_id: str, redirect_uri: str) -> dict:
    """Swap the code for keys. A code works once, right or wrong."""
    with _db() as c:
        row = c.execute("DELETE FROM claude_codes WHERE code_hash = ? AND created_at >= ? RETURNING *",
                        (_hash(code), _ago(timedelta(minutes=CODE_MINUTES)))).fetchone()
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        if not (row and row["client_id"] == client_id and row["redirect_uri"] == redirect_uri
                and secrets.compare_digest(row["challenge"], challenge)):
            raise Refused("invalid_grant", "that code is wrong, used or too old")
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        c.execute("DELETE FROM claude_links WHERE last_used < ?", (_ago(timedelta(days=UNUSED_DAYS)),))
        c.execute("INSERT INTO claude_links (id, user_id, client_id, access_hash, access_until, refresh_hash, renewed_at, "
                  "created_at, last_used) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (secrets.token_hex(8), row["user_id"], client_id, _hash(access), _in(KEY_SECONDS), _hash(refresh),
                   _now(), _now(), _now()))
    return _keys(access, refresh)


def renew(refresh: str, client_id: str) -> dict:
    """New keys for old. Each renewal key is replaced when used; one used again later was copied, so the connection ends."""
    key = _hash(refresh)
    with _db() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            row = c.execute("SELECT * FROM claude_links WHERE (refresh_hash = ? OR previous_hash = ?) AND client_id = ? "
                            "AND last_used >= ?", (key, key, client_id, _ago(timedelta(days=UNUSED_DAYS)))).fetchone()
            stolen = row and row["refresh_hash"] != key and row["renewed_at"] < _ago(GRACE)
            if stolen:
                c.execute("DELETE FROM claude_links WHERE id = ?", (row["id"],))
            elif row:
                access, fresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                c.execute("UPDATE claude_links SET access_hash = ?, access_until = ?, previous_hash = refresh_hash, "
                          "refresh_hash = ?, renewed_at = ?, last_used = ? WHERE id = ?",
                          (_hash(access), _in(KEY_SECONDS), _hash(fresh), _now(), _now(), row["id"]))
        finally:
            c.execute("COMMIT")
    if not row or stolen or not _whose(row["user_id"])[0]:
        raise Refused("invalid_grant", "that connection has ended")
    return _keys(access, fresh)


def _whose(user_id: str) -> tuple[bool, tenant.User | None]:
    """Whether a connection's library is still there to open, and whose it is (None without accounts)."""
    if not accounts.enabled():
        return user_id == NOBODY, None
    # The owner has no row of their own before they first sign in with Google.
    user = accounts.owner() if user_id == "owner" else accounts.get_user(user_id) if user_id else None
    return user is not None, user


def opened_by(access: str) -> tuple[bool, tenant.User | None]:
    """Whether a key is good, and whose library it opens."""
    if not access:
        return False, None
    with _db() as c:
        row = c.execute("SELECT * FROM claude_links WHERE access_hash = ? AND access_until > ?",
                        (_hash(access), _now())).fetchone()
        if not row:
            return False, None
        if row["last_used"] < _ago(timedelta(minutes=5)):
            c.execute("UPDATE claude_links SET last_used = ? WHERE id = ?", (_now(), row["id"]))
    return _whose(row["user_id"])


# ---------- in Settings ----------


def _id(user: tenant.User | None) -> str:
    return user.id if user else NOBODY


def links(user: tenant.User | None) -> list[dict]:
    with _db() as c:
        return [dict(r) for r in c.execute(
            "SELECT id, created_at, last_used FROM claude_links WHERE user_id = ? AND last_used >= ? ORDER BY created_at",
            (_id(user), _ago(timedelta(days=UNUSED_DAYS))))]


def end(user: tenant.User | None, link_id: str) -> None:
    with _db() as c:
        c.execute("DELETE FROM claude_links WHERE id = ? AND user_id = ?", (link_id, _id(user)))
