"""People who can sign in, their sessions, and sign-ins in progress. Kept in one small database beside the
libraries, since it is needed before anyone's library is known.

Accounts are on when HARBOUR_OWNER_EMAIL is set. The owner's library is the data folder itself, so turning
accounts on keeps everything already there; everyone else gets a folder under data/users.
"""

import hashlib
import secrets
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .config import get_settings
from .tenant import User

SESSION_DAYS = 365
SIGN_IN_MINUTES = 15

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL DEFAULT '',
    picture TEXT,
    created_at TEXT NOT NULL,
    last_seen TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    last_used TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invites (
    email TEXT PRIMARY KEY,
    invited_at TEXT NOT NULL
);
-- Task lists shared with other people (shared_lists.py), each in its owner's library. By address, so a list can be
-- shared with someone who has been invited and hasn't joined yet.
CREATE TABLE IF NOT EXISTS shared_lists (
    owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    email TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (owner_id, name, email)
);
CREATE INDEX IF NOT EXISTS shared_lists_email ON shared_lists(email);
-- Claude's own apps connected to someone's library (claude_link.py): codes on their way back to Claude, and the keys it
-- holds. `user_id` is empty on a Harbour without accounts.
CREATE TABLE IF NOT EXISTS claude_codes (
    code_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    redirect_uri TEXT NOT NULL,
    challenge TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claude_links (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    access_hash TEXT NOT NULL UNIQUE,
    access_until TEXT NOT NULL,
    refresh_hash TEXT NOT NULL UNIQUE,
    previous_hash TEXT,
    renewed_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_used TEXT NOT NULL
);
-- Keys for someone's own small apps (app_keys.py). `user_id` is empty for the owner's, and on a Harbour without accounts.
CREATE TABLE IF NOT EXISTS app_keys (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_used TEXT
);
-- A Google sign-in between leaving for Google and coming back. `nonce_hash` ties it to the browser that
-- started it. A sign-in the phone app waits for (`poll_hash`) finishes in the phone's browser instead: that
-- browser then shows a code, and the app gets in only once the person types it there.
DROP TABLE IF EXISTS sign_ins;
DROP TABLE IF EXISTS pending_sign_ins;
DROP TABLE IF EXISTS google_sign_ins;
CREATE TABLE IF NOT EXISTS google_sign_ins_v2 (
    state TEXT PRIMARY KEY,
    code_verifier TEXT,
    back TEXT NOT NULL,
    nonce_hash TEXT,
    poll_hash TEXT,
    user_id TEXT,
    reveal_hash TEXT,
    code_hash TEXT,
    tries INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL
);
"""

_ready: set[Path] = set()
_lock = threading.Lock()


def enabled() -> bool:
    return bool(get_settings().owner_email)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    path = get_settings().data_dir / "accounts.db"
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        if path not in _ready:
            with _lock:
                conn.executescript(SCHEMA)
                # Who reconnected Google from inside Harbour, for a sign-in the Mac app hands to the system browser.
                columns = {r["name"] for r in conn.execute("PRAGMA table_info(google_sign_ins_v2)")}
                if "started_by" not in columns:
                    conn.execute("ALTER TABLE google_sign_ins_v2 ADD COLUMN started_by TEXT")
                # Adding another Google account to someone's Harbour, rather than signing in.
                if "adding" not in columns:
                    conn.execute("ALTER TABLE google_sign_ins_v2 ADD COLUMN adding INTEGER NOT NULL DEFAULT 0")
                # The kind of app waiting, if a link from the browser can take the person back into it.
                if "app" not in columns:
                    conn.execute("ALTER TABLE google_sign_ins_v2 ADD COLUMN app TEXT")
                _ready.add(path)
        yield conn
    finally:
        conn.close()


def _owner_email() -> str:
    return (get_settings().owner_email or "").strip().lower()


def _user(row: sqlite3.Row) -> User:
    owner = row["email"] == _owner_email()
    base = get_settings().data_dir
    return User(id=row["id"], email=row["email"], name=row["name"], owner=owner,
                dir=base if owner else base / "users" / row["id"])


def all_users() -> list[User]:
    with _db() as c:
        users = [_user(r) for r in c.execute("SELECT * FROM users ORDER BY created_at")]
    # Before the owner first signs in, their library still has to be kept up to date.
    if not any(u.owner for u in users) and _owner_email():
        users.insert(0, owner())
    return users


def owner() -> User:
    """The owner, whether or not they have signed in yet: the app token and the server's own jobs act as them."""
    with _db() as c:
        row = c.execute("SELECT * FROM users WHERE email = ?", (_owner_email(),)).fetchone()
    if row:
        return _user(row)
    return User(id="owner", email=_owner_email(), name="", dir=get_settings().data_dir, owner=True)


def may_sign_in(email: str) -> bool:
    email = email.strip().lower()
    if email == _owner_email():
        return True
    with _db() as c:
        return bool(c.execute("SELECT 1 FROM users WHERE email = ? UNION SELECT 1 FROM invites WHERE email = ?",
                              (email, email)).fetchone())


def signed_in(google_id: str, email: str, name: str, picture: str | None) -> User:
    """Record a Google sign-in, adding the person on their first."""
    email = email.strip().lower()
    with _db() as c:
        before = c.execute("SELECT email FROM users WHERE id = ?", (google_id,)).fetchone()
        if before and before["email"] != email:
            c.execute("UPDATE OR REPLACE shared_lists SET email = ? WHERE email = ?", (email, before["email"]))
        c.execute(
            """INSERT INTO users (id, email, name, picture, created_at, last_seen) VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET email = excluded.email, name = excluded.name,
                   picture = excluded.picture, last_seen = excluded.last_seen""",
            (google_id, email, name, picture, _now(), _now()))
        c.execute("DELETE FROM invites WHERE email = ?", (email,))
        return _user(c.execute("SELECT * FROM users WHERE id = ?", (google_id,)).fetchone())


def get_user(user_id: str) -> User | None:
    with _db() as c:
        row = c.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return _user(row) if row else None


def new_session(user: User) -> str:
    token = secrets.token_urlsafe(32)
    with _db() as c:
        c.execute("INSERT INTO sessions (token_hash, user_id, created_at, last_used) VALUES (?, ?, ?, ?)",
                  (_hash(token), user.id, _now(), _now()))
    return token


def user_for_session(token: str) -> User | None:
    if not token:
        return None
    oldest = (datetime.now(UTC) - timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
    with _db() as c:
        row = c.execute(
            "SELECT u.*, s.last_used FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = ? AND s.last_used > ?", (_hash(token), oldest)).fetchone()
        if not row:
            return None
        # Writing on every request would serialise them all on this file; once an hour is enough to keep it alive.
        if row["last_used"] < (datetime.now(UTC) - timedelta(hours=1)).isoformat(timespec="seconds"):
            c.execute("UPDATE sessions SET last_used = ? WHERE token_hash = ?", (_now(), _hash(token)))
        return _user(row)


def end_session(token: str) -> None:
    with _db() as c:
        c.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))


def profile(user: User) -> dict:
    with _db() as c:
        row = c.execute("SELECT picture FROM users WHERE id = ?", (user.id,)).fetchone()
    return {"id": user.id, "email": user.email, "name": user.name, "owner": user.owner,
            "picture": row["picture"] if row else None}


# ---------- invitations ----------


def people() -> dict:
    with _db() as c:
        return {
            "users": [dict(r) for r in c.execute("SELECT id, email, name, picture, created_at, last_seen FROM users "
                                                 "ORDER BY created_at")],
            "invites": [dict(r) for r in c.execute("SELECT email, invited_at FROM invites ORDER BY invited_at")],
        }


def invite(email: str) -> None:
    email = email.strip().lower()
    if "@" not in email:
        raise ValueError("that isn't an email address")
    with _db() as c:
        if not c.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            c.execute("INSERT OR IGNORE INTO invites (email, invited_at) VALUES (?, ?)", (email, _now()))


def uninvite(email: str) -> None:
    email = email.strip().lower()
    with _db() as c:
        c.execute("DELETE FROM invites WHERE email = ?", (email,))
        if not c.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            c.execute("DELETE FROM shared_lists WHERE email = ?", (email,))


def remove(user_id: str) -> None:
    """Stop someone signing in. Their library stays on disk until deleted by hand. Lists are no longer shared with them,
    or by them."""
    with _db() as c:
        c.execute("DELETE FROM shared_lists WHERE email = (SELECT email FROM users WHERE id = ?)", (user_id,))
        c.execute("DELETE FROM claude_codes WHERE user_id = ?", (user_id,))
        c.execute("DELETE FROM claude_links WHERE user_id = ?", (user_id,))
        c.execute("DELETE FROM app_keys WHERE user_id = ?", (user_id,))
        c.execute("DELETE FROM users WHERE id = ?", (user_id,))


# ---------- shared task lists ----------


def lists_shared_by(user_id: str) -> dict[str, list[str]]:
    """The addresses each of someone's lists is shared with, by the list's name in lower case."""
    found: dict[str, list[str]] = {}
    with _db() as c:
        for r in c.execute("SELECT name, email FROM shared_lists WHERE owner_id = ? ORDER BY created_at, email", (user_id,)):
            found.setdefault(r["name"].lower(), []).append(r["email"])
    return found


def shared_list_names(user_id: str) -> list[str]:
    """The names of someone's shared lists as they wrote them, for one with nothing left on it."""
    with _db() as c:
        return [r["name"] for r in c.execute("SELECT name FROM shared_lists WHERE owner_id = ? GROUP BY name", (user_id,))]


def lists_shared_with(email: str) -> list[tuple[User, str]]:
    """The lists other people share with someone, oldest first: whose each is, and its name."""
    with _db() as c:
        rows = c.execute("SELECT u.*, s.name AS list FROM shared_lists s JOIN users u ON u.id = s.owner_id "
                         "WHERE s.email = ? AND u.email != s.email ORDER BY s.created_at, s.owner_id, s.name", (email,)).fetchall()
    return [(_user(r), r["list"]) for r in rows]


def share_list(owner_id: str, name: str, email: str) -> None:
    with _db() as c:
        c.execute("INSERT OR IGNORE INTO shared_lists (owner_id, name, email, created_at) VALUES (?, ?, ?, ?)",
                  (owner_id, name, email, _now()))


def unshare_list(owner_id: str, name: str, email: str) -> None:
    with _db() as c:
        c.execute("DELETE FROM shared_lists WHERE owner_id = ? AND name = ? AND email = ?", (owner_id, name, email))


# ---------- sign-ins in progress ----------

# No 0/O or 1/I, so the code reads back without mistakes.
CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


CODE_TRIES = 5


@dataclass
class Started:
    nonce: str
    poll: str | None = None


def _stale() -> str:
    return (datetime.now(UTC) - timedelta(minutes=SIGN_IN_MINUTES)).isoformat(timespec="seconds")


def _code_key(code: str) -> str:
    return _hash(code.upper().replace("-", "").replace(" ", ""))


def start_sign_in(state: str, code_verifier: str | None, back: str, poll: bool,
                  started_by: str | None = None, add: bool = False, app: str | None = None) -> Started:
    """Remember a sign-in until Google sends the browser back. The nonce goes in a cookie in the browser that
    started it; for the phone app, also a secret to wait with. `started_by` is the person who reconnected Google
    from inside Harbour: their sign-in may finish in another browser, as the Mac app's does, but only as them."""
    started = Started(nonce=secrets.token_urlsafe(24), poll=secrets.token_urlsafe(24) if poll else None)
    with _db() as c:
        c.execute("DELETE FROM google_sign_ins_v2 WHERE created_at < ?", (_stale(),))
        c.execute("INSERT INTO google_sign_ins_v2 (state, code_verifier, back, nonce_hash, poll_hash, started_by, "
                  "adding, app, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (state, code_verifier, back, _hash(started.nonce), _hash(started.poll) if poll else None,
                   started_by, int(add), app, _now()))
    return started


def pending_sign_in(state: str) -> dict | None:
    with _db() as c:
        row = c.execute("SELECT * FROM google_sign_ins_v2 WHERE state = ? AND created_at >= ?",
                        (state, _stale())).fetchone()
    return dict(row) if row else None


def started_here(pending: dict, nonce: str) -> bool:
    """Whether this browser is the one that started the sign-in, so nobody can sign someone in as themselves by
    sending them a link."""
    return bool(nonce and pending["nonce_hash"]) and secrets.compare_digest(_hash(nonce), pending["nonce_hash"])


def end_sign_in(state: str) -> None:
    with _db() as c:
        c.execute("DELETE FROM google_sign_ins_v2 WHERE state = ?", (state,))


def fail_sign_in(state: str, error: str) -> None:
    """Tell an app waiting for this sign-in that it failed; any other is simply done with."""
    with _db() as c:
        c.execute("UPDATE google_sign_ins_v2 SET code_verifier = NULL, error = ? WHERE state = ? AND poll_hash IS NOT NULL",
                  (error, state))
        c.execute("DELETE FROM google_sign_ins_v2 WHERE state = ? AND poll_hash IS NULL", (state,))


def await_reveal(state: str, user: User) -> str:
    """Google signed someone in for the phone app. Returns a nonce for this browser's cookie: the code is only
    shown here once the person says they started this on their own phone."""
    nonce = secrets.token_urlsafe(24)
    with _db() as c:
        c.execute("UPDATE google_sign_ins_v2 SET code_verifier = NULL, user_id = ?, reveal_hash = ? WHERE state = ?",
                  (user.id, _hash(nonce), state))
    return nonce


def reveal_code(state: str, nonce: str) -> str | None:
    """The code for the app, in the browser that signed in. Whoever started the sign-in never sees it, so sending
    someone the link gets them nowhere unless that person reads the code out to them."""
    with _db() as c:
        row = c.execute("SELECT reveal_hash FROM google_sign_ins_v2 WHERE state = ? AND created_at >= ? "
                        "AND user_id IS NOT NULL", (state, _stale())).fetchone()
    if not (row and nonce and row["reveal_hash"] and secrets.compare_digest(_hash(nonce), row["reveal_hash"])):
        return None
    letters = "".join(secrets.choice(CODE_LETTERS) for _ in range(8))
    code = f"{letters[:4]}-{letters[4:]}"
    with _db() as c:
        c.execute("UPDATE google_sign_ins_v2 SET reveal_hash = NULL, code_hash = ? WHERE state = ?",
                  (_code_key(code), state))
    return code


def poll_sign_in(secret: str) -> dict | None:
    """Where a sign-in finished in the phone's browser has got to: {"error"}, {"ready": True} once the browser
    shows the code, or {} before. None when there is no such sign-in."""
    with _db() as c:
        row = c.execute("SELECT state, code_hash, error FROM google_sign_ins_v2 WHERE poll_hash = ? AND created_at >= ?",
                        (_hash(secret), _stale())).fetchone()
        if not row:
            return None
        if row["error"]:
            c.execute("DELETE FROM google_sign_ins_v2 WHERE state = ?", (row["state"],))
            return {"error": row["error"]}
        return {"ready": True} if row["code_hash"] else {}


def enter_code(secret: str, code: str) -> str | None:
    """A new session when `code` is the one the browser showed. Each wrong try counts; after a few the sign-in
    ends, so the code can't be guessed."""
    with _db() as c:
        row = c.execute("SELECT * FROM google_sign_ins_v2 WHERE poll_hash = ? AND created_at >= ? AND code_hash IS NOT NULL",
                        (_hash(secret), _stale())).fetchone()
        if not row:
            return None
        if not secrets.compare_digest(_code_key(code), row["code_hash"] or ""):
            if row["tries"] + 1 >= CODE_TRIES:
                c.execute("DELETE FROM google_sign_ins_v2 WHERE state = ?", (row["state"],))
            else:
                c.execute("UPDATE google_sign_ins_v2 SET tries = tries + 1 WHERE state = ?", (row["state"],))
            return None
        c.execute("DELETE FROM google_sign_ins_v2 WHERE state = ?", (row["state"],))
        user = c.execute("SELECT * FROM users WHERE id = ?", (row["user_id"],)).fetchone()
    return new_session(_user(user)) if user else None
