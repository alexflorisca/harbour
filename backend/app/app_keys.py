"""Keys for the person's own small apps, such as the Raycast extension: each made in Settings, able to do only what is
listed here, and ended there on its own without signing anything else out.

A key stands for whoever made it. It can read, search, add and tick off; it can't delete, send an email, change settings,
see who has an account or make another key. Only a fingerprint of it is kept, in accounts.db beside the sign-ins.
"""

import re
import secrets
from datetime import UTC, datetime, timedelta

from . import accounts, tenant
from .accounts import _db, _hash, _now

# Tells a key from the app token and a sign-in, and lets tools that look for leaked keys know one.
PREFIX = "harbour_"
MOST = 20

# The library in the data folder itself: the owner's, or the only one on a Harbour without accounts. One name for both, so
# that turning accounts on, or the owner's first sign-in, loses no key from the list it can be ended in.
OWNERS = ""

_ID = r"[\w-]{1,64}"
_DAY = r"\d{4}-\d\d-\d\d"
# Everything a key may ask for. A path is the whole path; what isn't here is refused, new routes included.
MAY = {
    "GET": re.compile("|".join([
        r"/api/items", rf"/api/items/{_ID}", rf"/api/items/{_ID}/related", rf"/api/items/{_ID}/markdown", r"/api/keys/about",
        r"/api/search/records", r"/api/notebooks", r"/api/tags",
        r"/api/tasks", r"/api/tasks/lists", r"/api/tasks/parse", rf"/api/tasks/{_ID}/needs", r"/api/today", r"/api/calendar/days",
        r"/api/habits", r"/api/contacts", r"/api/contacts/related", r"/api/mail",
    ])),
    "POST": re.compile("|".join([
        r"/api/items", r"/api/search/warm", r"/api/search/opened", r"/api/clip", r"/api/upload", r"/api/ask", r"/api/typed/plan",
        r"/api/voice/apply", r"/api/tasks", rf"/api/tasks/{_ID}/untick", r"/api/today/tick", r"/api/journal", r"/api/mail/archive",
        r"/api/mail/undo",
    ])),
    "PATCH": re.compile(rf"/api/tasks/{_ID}"),
    "PUT": re.compile(rf"/api/habits/{_ID}/days/{_DAY}"),
    # Takes back a tick.
    "DELETE": re.compile(rf"/api/habits/{_ID}/days/{_DAY}"),
}


def may(method: str, path: str) -> bool:
    allowed = MAY.get("GET" if method == "HEAD" else method)
    return bool(allowed and allowed.fullmatch(path))


def _id(user: tenant.User | None) -> str:
    return user.id if user and not user.owner else OWNERS


def make(user: tenant.User | None, name: str) -> str:
    """A new key. This is the only time it can be seen."""
    key = PREFIX + secrets.token_urlsafe(32)
    with _db() as c:
        if c.execute("SELECT COUNT(*) FROM app_keys WHERE user_id = ?", (_id(user),)).fetchone()[0] >= MOST:
            raise ValueError("That's a lot of keys. Remove one you don't use first.")
        c.execute("INSERT INTO app_keys (id, user_id, name, key_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                  (secrets.token_hex(8), _id(user), name, _hash(key), _now()))
    return key


def all_of(user: tenant.User | None) -> list[dict]:
    with _db() as c:
        return [dict(r) for r in c.execute("SELECT id, name, created_at, last_used FROM app_keys WHERE user_id = ? "
                                           "ORDER BY created_at DESC, rowid DESC", (_id(user),))]


def end(user: tenant.User | None, key_id: str) -> None:
    with _db() as c:
        c.execute("DELETE FROM app_keys WHERE id = ? AND user_id = ?", (key_id, _id(user)))


def opened_by(key: str) -> tuple[bool, tenant.User | None]:
    """Whether a key works, and whose library it opens (None on a Harbour without accounts)."""
    with _db() as c:
        row = c.execute("SELECT id, user_id, last_used FROM app_keys WHERE key_hash = ?", (_hash(key),)).fetchone()
        if not row:
            return False, None
        # Once an hour is enough to show, and keeps requests from waiting for each other to write.
        if (row["last_used"] or "") < (datetime.now(UTC) - timedelta(hours=1)).isoformat(timespec="seconds"):
            c.execute("UPDATE app_keys SET last_used = ? WHERE id = ?", (_now(), row["id"]))
    if not accounts.enabled():
        return row["user_id"] == OWNERS, None
    user = accounts.owner() if row["user_id"] == OWNERS else accounts.get_user(row["user_id"])
    return user is not None, user
