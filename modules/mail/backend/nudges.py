"""Being reminded of an email nobody has answered.

When sending, you can pick a day to hear about it if nobody replies. On that day the conversation is looked up in Gmail:
with an answer the reminder goes without a word, and without one the email comes back at the top of the page. A reply that
comes sooner takes the reminder away as soon as it's in the inbox. Nothing is changed in Gmail.
"""

import logging
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr

import requests

from app import contacts, gmail_index, mailboxes
from app.db import connect, kv_get, now, transaction
from app.importers import gdrive

log = logging.getLogger(__name__)

# One put away can be brought back from its notification; after this it is forgotten.
DONE_KEPT = timedelta(days=1)
HEADERS = ["From", "To", "Subject", "Auto-Submitted", "X-Autoreply", "X-Autorespond"]


def me() -> set[str]:
    """The person's own addresses, in the account in effect."""
    return (contacts.my_addresses() | {(kv_get(gdrive.key("gmail_address")) or "").lower()}) - {""}


def _headers(message: dict) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in (message.get("payload") or {}).get("headers") or []}


def _save(thread_id: str, sent_id: str, at: str, to_line: str, subject: str, sent_at: str) -> None:
    with transaction() as c:
        c.execute(
            """INSERT OR REPLACE INTO mail_nudges (thread_id, account, sent_id, at, state, to_line, subject, sent_at, seen_to)
               VALUES (?, ?, ?, ?, 'waiting', ?, ?, ?, ?)""",
            (thread_id, gdrive.current(), sent_id, at, to_line[:300], subject[:300], sent_at, sent_at))


def sent(reply: dict, message: EmailMessage, at: str | None, thread_id: str | None = None) -> None:
    """An email has gone, and Gmail said `reply`. With `at`, remember to look then for an answer. Without, writing again
    is what an earlier reminder in the conversation asked for, so one that has come back goes."""
    thread_id = reply.get("threadId") or thread_id
    if not thread_id:
        return
    if at and reply.get("id"):
        people = (message["To"] or message["Cc"] or message["Bcc"]).addresses
        _save(thread_id, reply["id"], at, ", ".join(p.display_name or p.addr_spec for p in people),
              str(message["Subject"] or ""), now())
        return
    with transaction() as c:
        c.execute("DELETE FROM mail_nudges WHERE thread_id = ? AND state != 'waiting'", (thread_id,))


def put(thread_id: str, at: str | None) -> None:
    """Choose another day, or with None put the reminder away. A conversation without one gets one for your latest email
    in it; LookupError when there is none."""
    with transaction() as c:
        if at is None:
            c.execute("UPDATE mail_nudges SET state = 'done', done_at = ? WHERE thread_id = ?", (now(), thread_id))
            return
        if c.execute("UPDATE mail_nudges SET state = 'waiting', at = ? WHERE thread_id = ? AND state != 'done'",
                     (at, thread_id)).rowcount:
            return
    thread = mailboxes.current().conversation(thread_id, HEADERS)
    mine = [m for m in thread if _is_mine(m, me()) and not {"DRAFT", "TRASH"} & set(m.get("labelIds") or [])]
    if not mine:
        raise LookupError(thread_id)
    h = _headers(mine[-1])
    to_line = ", ".join(name or address for name, address in getaddresses([h.get("to", "")]))
    _save(thread_id, mine[-1]["id"], at, to_line, h.get("subject", ""),
          gmail_index.sent_at(mine[-1]).isoformat(timespec="seconds"))


def restore(thread_id: str) -> None:
    """Undo putting one away."""
    with transaction() as c:
        c.execute("UPDATE mail_nudges SET state = CASE WHEN at <= ? THEN 'due' ELSE 'waiting' END "
                  "WHERE thread_id = ? AND state = 'done'", (now(), thread_id))


def of(thread_id: str) -> dict | None:
    """A conversation's reminder: when, and whether it has come back."""
    with connect() as c:
        r = c.execute("SELECT at, state FROM mail_nudges WHERE thread_id = ? AND state != 'done'", (thread_id,)).fetchone()
    return {"at": r["at"], "due": r["state"] == "due"} if r else None


def listing(accounts: list[str]) -> list[dict]:
    """Every reminder in these accounts, the soonest first."""
    with connect() as c:
        rows = c.execute("SELECT * FROM mail_nudges WHERE state != 'done' ORDER BY at").fetchall()
    return [{"id": r["thread_id"], "to": r["to_line"], "subject": r["subject"] or "(no subject)", "sent_at": r["sent_at"],
             "at": r["at"], "due": r["state"] == "due", "due_at": r["due_at"] or r["at"], "account_id": r["account"] or "main"}
            for r in rows if r["account"] in accounts]


# ---------- looking for an answer ----------


def _is_mine(message: dict, mine: set[str]) -> bool:
    return "SENT" in (message.get("labelIds") or []) or parseaddr(_headers(message).get("from", ""))[1].lower() in mine


def _automatic(message: dict) -> bool:
    """Sent by a machine, such as an out of office reply, which is not the answer someone is waiting for."""
    h = _headers(message)
    return h.get("auto-submitted", "no").strip().lower() not in ("", "no") or bool(h.get("x-autoreply") or h.get("x-autorespond"))


def _still_wanted(row, mine: set[str]) -> bool:
    """Whether nobody has answered since the email was sent. Not wanted either once the email has been deleted."""
    try:
        messages = mailboxes.current().conversation(row["thread_id"], HEADERS)
    except mailboxes.Gone:
        return False
    at = next((i for i, m in enumerate(messages) if m["id"] == row["sent_id"]), None)
    if at is None or "TRASH" in (messages[at].get("labelIds") or []):
        return False
    return all(_is_mine(m, mine) or _automatic(m) or {"DRAFT", "SPAM"} & set(m.get("labelIds") or [])
               for m in messages[at + 1:])


def due() -> bool:
    """Whether a reminder's day has come, in the account in effect."""
    with connect() as c:
        return c.execute("SELECT 1 FROM mail_nudges WHERE account = ? AND state = 'waiting' AND at <= ?",
                         (gdrive.current(), now())).fetchone() is not None


def look(_item_id: str | None = None, _payload: dict | None = None) -> None:
    """Look for answers where a reminder's day has come, or something new has come in the conversation. When Gmail can't
    be asked, the reminders stay as they are and it is tried again within minutes."""
    with connect() as c:
        rows = c.execute(
            """SELECT n.*, max(n.seen_to, coalesce((SELECT max(m.sent_at) FROM mail_messages m
                          WHERE m.thread_id = n.thread_id AND m.mine = 0), '')) AS newest
               FROM mail_nudges n WHERE n.account = ? AND n.state != 'done'""", (gdrive.current(),)).fetchall()
    rows = [r for r in rows if r["newest"] > r["seen_to"] or (r["state"] == "waiting" and r["at"] <= now())]
    mine = me() if rows else set()
    for r in rows:
        try:
            wanted = _still_wanted(r, mine)
        except (gdrive.DriveError, requests.RequestException) as e:
            log.info("mail: couldn't look for an answer: %s", e)
            return
        # Only as it was when looked up: another day may have been picked meanwhile.
        same = (r["thread_id"], r["sent_id"], r["at"], r["state"])
        with transaction() as c:
            if wanted:
                c.execute("""UPDATE mail_nudges SET seen_to = ? WHERE thread_id = ? AND sent_id = ? AND at = ? AND state = ?""",
                          (r["newest"], *same))
                c.execute("""UPDATE mail_nudges SET state = 'due', due_at = ?
                             WHERE thread_id = ? AND sent_id = ? AND at = ? AND state = ? AND state = 'waiting' AND at <= ?""",
                          (now(), *same, now()))
            else:
                c.execute("DELETE FROM mail_nudges WHERE thread_id = ? AND sent_id = ? AND at = ? AND state = ?", same)


def forget_done() -> None:
    before = (datetime.now(UTC) - DONE_KEPT).isoformat(timespec="seconds")
    with transaction() as c:
        c.execute("DELETE FROM mail_nudges WHERE state = 'done' AND done_at < ?", (before,))
