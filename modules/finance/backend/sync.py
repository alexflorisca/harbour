"""Bringing bank accounts up to date, a few times a day.

Each bank is read through its provider (`banks/`), so connecting, syncing and disconnecting work the same whichever
bank it is. Banks read through open banking allow four unattended reads a day, so those sync every six hours; banks
read through their own API (Starling, Monzo) every hour. The first sync reaches back as far as the bank allows.
"""

import json
import logging
import secrets
import threading
from datetime import UTC, date, datetime, timedelta

from app.db import connect, kv_get, kv_set, new_id, now, placeholders, transaction

from . import banks, ledger
from .banks import BankError
from .banks import enablebanking as eb

log = logging.getLogger(__name__)

# The most often any bank is read; each provider says how often it may be.
EVERY = timedelta(hours=1)
FIRST_DAYS = 730
OVERLAP_DAYS = 10
STATE_MINUTES = 30
STATE_KEY = "finance_bank_states"
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def links() -> list[dict]:
    denied = kv_get(IDS_DENIED_KEY)
    with connect() as c:
        return [{**dict(r), "no_identifiers": r["id"] == denied} for r in c.execute(
            "SELECT id, provider, aspsp, country, valid_until, status, last_synced_at, last_error, created_at FROM fin_links "
            "WHERE status != 'removed' ORDER BY created_at")]


# ---- Connecting ----------------------------------------------------------------------------------------------------

def _states() -> dict:
    try:
        states = json.loads(kv_get(STATE_KEY) or "{}")
    except ValueError:
        states = {}
    cutoff = (datetime.now(UTC) - timedelta(minutes=STATE_MINUTES)).isoformat()
    return {k: v for k, v in states.items() if v["at"] > cutoff}


def begin(bank: str, country: str, max_seconds: int | None = None, link_id: str | None = None) -> str:
    """Starts connecting a bank (or renewing a connection) and returns the bank's page to send the browser to."""
    state = secrets.token_urlsafe(24)
    started = eb.start(bank, country, state, max_seconds)
    states = _states()
    states[state] = {"bank": bank, "country": country.upper(), "link_id": link_id, "at": datetime.now(UTC).isoformat()}
    kv_set(STATE_KEY, json.dumps(states))
    return started["url"]


def complete(state: str, code: str) -> str:
    """Finishes connecting once the bank sends the browser back, makes the accounts, and returns the link's id."""
    states = _states()
    pending = states.pop(state, None)
    kv_set(STATE_KEY, json.dumps(states) if states else None)
    if not pending or "bank" not in pending:
        raise BankError("This connection has expired. Start again from Money.")
    got = eb.finish(code)
    link_id = pending.get("link_id") or new_id()
    with transaction() as c:
        old = c.execute("SELECT session_id FROM fin_links WHERE id = ?", (link_id,)).fetchone()
        if old:
            c.execute("UPDATE fin_links SET session_id = ?, valid_until = ?, status = 'active', last_error = NULL "
                      "WHERE id = ?", (got["session_id"], got["valid_until"], link_id))
        else:
            c.execute("INSERT INTO fin_links (id, aspsp, country, session_id, valid_until, status, created_at) "
                      "VALUES (?, ?, ?, ?, ?, 'active', ?)",
                      (link_id, got["bank"] or pending["bank"], pending["country"], got["session_id"], got["valid_until"],
                       now()))
    if old and old["session_id"] != got["session_id"]:
        eb.end(old["session_id"])
    for a in got["accounts"]:
        ledger.add_account(a["name"], a["kind"], a["currency"], link_id=link_id,
                           external_uid=f"{pending['bank']}:{a['identity']}", iban_tail=a["tail"])
        with transaction() as c:
            c.execute("UPDATE fin_accounts SET bank_uid = ? WHERE external_uid = ?",
                      (a["uid"], f"{pending['bank']}:{a['identity']}"))
    return link_id


def begin_oauth(provider: str, client: dict, redirect: str, link_id: str | None = None) -> str:
    """Starts connecting a bank that signs in on its own page (Monzo), with the client details made at the bank.
    Returns the page to send the browser to."""
    p = banks.get(provider)
    if p.connect != "oauth" or not p.authorize:
        raise BankError(f"{p.name} doesn't connect that way.", 400)
    state = secrets.token_urlsafe(24)
    states = _states()
    states[state] = {"provider": provider, "client": client, "redirect": redirect, "link_id": link_id,
                     "at": datetime.now(UTC).isoformat()}
    kv_set(STATE_KEY, json.dumps(states))
    return p.authorize(client, redirect, state)


def finish_oauth(provider: str, state: str, code: str) -> str:
    """Finishes signing in once the bank sends the browser back: keeps the credentials on a connection, which may
    still be waiting for approval in the bank's app, and returns its id."""
    states = _states()
    pending = states.pop(state, None)
    kv_set(STATE_KEY, json.dumps(states) if states else None)
    if not pending or pending.get("provider") != provider:
        raise BankError("This connection has expired. Start again from Money.", 400)
    p = banks.get(provider)
    credentials = p.exchange(pending["client"], pending["redirect"], code)
    return _keep_link(p, credentials, "waiting")


def connect_token(provider: str, token: str) -> str:
    """Connects a bank with a token made at the bank (Starling): checks it reads, makes the accounts, and returns
    the connection's id."""
    p = banks.get(provider)
    if p.connect != "token":
        raise BankError(f"{p.name} doesn't connect with a token.", 400)
    found = p.open(token, lambda _: None).accounts()
    if not found:
        raise BankError("That token can't see any accounts. Give it the account-list:read scope too.")
    link_id = _keep_link(p, token, "active")
    _add_accounts(link_id, p.key, found)
    kv_set(IDS_DENIED_KEY, "")
    return link_id


def _keep_link(p: banks.Provider, credentials: str, status: str) -> str:
    """One connection per bank: connecting again replaces its credentials and keeps its accounts."""
    with connect() as c:
        old = c.execute("SELECT id, session_id FROM fin_links WHERE provider = ? AND status != 'removed'",
                        (p.key,)).fetchone()
    link_id = old["id"] if old else new_id()
    with transaction() as c:
        if old:
            c.execute("UPDATE fin_links SET session_id = ?, status = ?, last_error = NULL WHERE id = ?",
                      (credentials, status, link_id))
        else:
            c.execute("INSERT INTO fin_links (id, provider, aspsp, country, session_id, status, created_at) "
                      "VALUES (?, ?, ?, 'GB', ?, ?, ?)", (link_id, p.key, p.name, credentials, status, now()))
    if old and old["session_id"] and old["session_id"] != credentials and p.revoke and p.connect == "oauth":
        p.revoke(old["session_id"])
    return link_id


def _add_accounts(link_id: str, provider: str, found: list[dict]) -> None:
    """Accounts the bank lists that Harbour doesn't have yet (a new pot, say), and bank details where missing.
    One hidden by hand stays hidden."""
    for a in found:
        uid = f"{provider}:{a['identity']}"
        with connect() as c:
            row = c.execute("SELECT id, link_id, account_number FROM fin_accounts WHERE external_uid = ?",
                            (uid,)).fetchone()
        account_id = row["id"] if row and row["link_id"] == link_id else ledger.add_account(
            a["name"], a["kind"], a["currency"], link_id=link_id, external_uid=uid, iban_tail=a["tail"])
        with transaction() as c:
            c.execute("UPDATE fin_accounts SET bank_uid = ? WHERE id = ?", (a["uid"], account_id))
        if a.get("account_number") and not (row and row["account_number"]):
            ledger.update_account(account_id, {k: a.get(k) or "" for k in ("sort_code", "account_number", "iban")})


IDS_DENIED_KEY = "finance_starling_ids_denied"


def _fill_identifiers(link_id: str, session: banks.Session) -> None:
    """Sort codes and account numbers for accounts that don't have them yet, from banks that list them apart
    (Starling). Pots share their account's. A connection without the scope for them is asked once, not on every
    sync."""
    if kv_get(IDS_DENIED_KEY) == link_id or not hasattr(session, "identifiers"):
        return
    with connect() as c:
        rows = c.execute("SELECT id, bank_uid FROM fin_accounts WHERE link_id = ? AND bank_uid NOT LIKE 'space:%' "
                         "AND account_number = ''", (link_id,)).fetchall()
    for r in rows:
        try:
            got = session.identifiers(r["bank_uid"])
        except BankError:
            return
        if got is None:
            kv_set(IDS_DENIED_KEY, link_id)
            return
        ledger.update_account(r["id"], got)


def disconnect(link_id: str) -> bool:
    """Ends the bank's access. The accounts and their transactions stay, as accounts kept by hand."""
    with transaction() as c:
        row = c.execute("SELECT session_id, provider FROM fin_links WHERE id = ?", (link_id,)).fetchone()
        if not row:
            return False
        c.execute("UPDATE fin_links SET status = 'removed', session_id = '' WHERE id = ?", (link_id,))
        c.execute("UPDATE fin_accounts SET link_id = NULL, bank_uid = NULL WHERE link_id = ?", (link_id,))
    p = banks.PROVIDERS.get(row["provider"])
    if row["session_id"] and p and p.revoke:
        p.revoke(row["session_id"])
    return True


def forget_credentials(conn) -> None:
    """Takes the banks' tokens out of a copy of the database. The connections stay, to be connected again."""
    conn.execute("DELETE FROM kv WHERE key = ?", (STATE_KEY,))
    conn.execute("UPDATE fin_links SET session_id = '', status = 'expired', "
                 "last_error = 'Connect this bank again to keep it up to date.' WHERE status != 'removed'")


# ---- Syncing -------------------------------------------------------------------------------------------------------

def sync_link(link_id: str) -> int:
    """Fetches new transactions and balances for one bank connection. Returns how many transactions were new.
    One at a time per connection: a bank's refresh token may only work once."""
    with _locks_guard:
        lock = _locks.setdefault(link_id, threading.Lock())
    with lock:
        return _sync_link(link_id)


def waiting(link_id: str) -> bool:
    with connect() as c:
        row = c.execute("SELECT status FROM fin_links WHERE id = ?", (link_id,)).fetchone()
    return bool(row and row["status"] == "waiting")


def _sync_link(link_id: str) -> int:
    with connect() as c:
        link = c.execute("SELECT * FROM fin_links WHERE id = ?", (link_id,)).fetchone()
    if not link or link["status"] == "removed":
        return 0
    if link["valid_until"] and link["valid_until"] < datetime.now(UTC).isoformat():
        _mark(link_id, "expired", "Access has ended. Reconnect to keep it up to date.")
        return 0
    p = banks.get(link["provider"])

    def save(credentials: str) -> None:
        with transaction() as c:
            c.execute("UPDATE fin_links SET session_id = ? WHERE id = ?", (credentials, link_id))

    session = p.open(link["session_id"], save)
    added = 0
    try:
        if (found := session.accounts()) is not None:
            _add_accounts(link_id, p.key, found)
        with connect() as c:
            accts = c.execute("SELECT id, bank_uid, (SELECT max(day) FROM fin_transactions t WHERE t.account_id = a.id "
                              "AND t.pending = 0) AS last FROM fin_accounts a WHERE link_id = ? AND bank_uid IS NOT NULL",
                              (link_id,)).fetchall()
        for a in accts:
            since = (date.fromisoformat(a["last"]) - timedelta(days=OVERLAP_DAYS) if a["last"]
                     else date.today() - timedelta(days=FIRST_DAYS))
            if a["last"] and p.recent_days:
                since = max(since, date.today() - timedelta(days=p.recent_days))
            rows = session.transactions(a["bank_uid"], since)
            # A pending one the bank no longer lists was declined, or came back booked under an id of its own.
            fetched = [r["external_id"] for r in rows if r.get("pending")]
            with transaction() as c:
                gone = c.execute(f"DELETE FROM fin_transactions WHERE account_id = ? AND pending = 1 "
                                 f"AND external_id NOT IN ({placeholders(fetched)}) "
                                 f"RETURNING day, amount, category, category_by, note, receipt_id", (a["id"], *fetched)).fetchall()
            added += ledger.add_transactions(a["id"], rows)
            ledger.carry_over(a["id"], gone)
            if (bal := session.balance(a["bank_uid"])) is not None:
                ledger.set_balance(a["id"], bal)
    except BankError as e:
        if e.waiting:
            _mark(link_id, "waiting", str(e))
            return added
        expired = e.status in (401, 403) and not e.rate_limited
        _mark(link_id, "expired" if expired else "active",
              (str(e) if p.says_why else "Access has ended. Reconnect to keep it up to date.") if expired else str(e))
        if not e.rate_limited and not expired:
            raise
        return added
    with transaction() as c:
        c.execute("UPDATE fin_links SET last_synced_at = ?, last_error = NULL, status = 'active' WHERE id = ?",
                  (now(), link_id))
    _fill_identifiers(link_id, session)
    return added


def _mark(link_id: str, status: str, error: str) -> None:
    with transaction() as c:
        c.execute("UPDATE fin_links SET status = ?, last_error = ?, last_synced_at = ? WHERE id = ?",
                  (status, error, now(), link_id))


def _due(link: dict) -> bool:
    p = banks.PROVIDERS.get(link["provider"])
    last = link["last_synced_at"]
    # One still waiting for approval in the bank's app is tried again too, in case the page was closed meanwhile.
    return bool(p) and link["status"] in ("active", "waiting") and (
        not last or datetime.fromisoformat(last) <= datetime.now(UTC) - p.every + timedelta(minutes=2))


def sync_all(_item_id: str | None = None, _payload: dict | None = None) -> None:
    from app.scheduler import queue_once

    kv_set("finance_synced_at", datetime.now(UTC).isoformat())
    for link in links():
        if _due(link):
            try:
                sync_link(link["id"])
            except Exception:
                log.exception("couldn't sync bank connection %s", link["id"])
    # Each time, not only with new payments, since a receipt can be emailed after the payment is in.
    queue_once("finance_receipts", priority=-1)


def tick() -> bool:
    from app.scheduler import queue_once

    if not any(_due(l) for l in links() if l["provider"] != "enablebanking" or eb.configured()):
        return False
    last = kv_get("finance_synced_at")
    if last and datetime.fromisoformat(last) > datetime.now(UTC) - EVERY:
        return False
    return queue_once("finance_sync")
