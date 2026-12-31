"""All mail beyond the inbox: searching it, its places (starred, sent, spam, trash) and labels, and moving
conversations between them.

Nothing here is kept: each page of results is read from the mailbox as it's asked for.
"""

import base64
import json
from concurrent.futures import ThreadPoolExecutor

import requests

from app import contacts, gmail_index, mailboxes, tenant
from app.db import connect, transaction
from app.importers import gdrive

from . import inbox

PAGE = 25
READ_AT_ONCE = 4
COLUMNS = ("id", "thread_id", "sender", "address", "reply_to", "to_line", "subject", "snippet", "sent_at", "labels",
           "bulk", "unsubscribe", "mine", "account")


def shown(messages: list[dict]) -> list[dict]:
    """A conversation's messages without drafts and, unless that is all there is, those in the trash or spam."""
    kept = [m for m in messages if "DRAFT" not in (m.get("labelIds") or [])]
    return [m for m in kept if not mailboxes.AWAY & set(m.get("labelIds") or [])] or kept


# ---------- finding ----------


def _cursor(value: str | None) -> dict[str, str]:
    """Where each account's results carry on from: {account: its mailbox's own marker}."""
    if not value:
        return {}
    try:
        found = json.loads(base64.urlsafe_b64decode(value))
        return {str(k): str(v) for k, v in found.items()}
    except (ValueError, AttributeError) as e:
        raise LookupError("cursor") from e


def find(q: str = "", place: str = "all", label: str | None = None, only: str | None = None,
         cursor: str | None = None) -> dict:
    """A page of conversations, newest first, from every account or the one shown, shaped like the inbox's rows.
    `q` is a search as typed; `label` is one of the person's own, by id, and belongs to one account."""
    keep = [a for a in inbox.accounts() if only is None or (a or "main") == only]
    after = _cursor(cursor)
    if after:
        keep = [a for a in keep if (a or "main") in after]
    found, following, refused, unsearched = [], {}, [], []
    several = len(inbox.accounts()) > 1
    for account in keep:
        with gdrive.using(account):
            try:
                threads, token = _page(q, place, label, after.get(account or "main"))
            except (gdrive.DriveError, requests.RequestException) as e:
                refused.append(e)
                unsearched.append(mailboxes.say(e) if isinstance(e, mailboxes.NotUnderstood)
                                  else mailboxes.current().explain(str(e))["text"] if isinstance(e, gdrive.DriveError)
                                  else f"Couldn’t reach {mailboxes.current().name}, so {inbox._address(account)} wasn’t searched.")
                continue
            name = gdrive.label_of() or inbox._address(account) if several else None
            found += [{**t, "account": name} for t in threads]
            if token:
                following[account or "main"] = token
    # With several accounts, the others' results still show, with why this one has none.
    if refused and len(refused) == len(keep):
        raise refused[0]
    found.sort(key=lambda t: t["at"], reverse=True)
    return {"threads": found, "unsearched": list(dict.fromkeys(unsearched)),
            "next": base64.urlsafe_b64encode(json.dumps(following).encode()).decode() if following else None}


def _page(q: str, place: str, label: str | None, token: str | None) -> tuple[list[dict], str | None]:
    ids, following = mailboxes.current().find(q, place, label, token, PAGE)
    with ThreadPoolExecutor(READ_AT_ONCE) as pool:
        return [t for t in pool.map(tenant.bound(_read), ids) if t], following


def row(msg: dict, me: set[str]) -> dict:
    """What the inbox keeps about a message, for one that may not be there."""
    return dict(zip(COLUMNS, inbox._row(msg, me, gdrive.current())))


def _read(thread_id: str) -> dict | None:
    try:
        found = mailboxes.current().conversation(thread_id, inbox.HEADERS)
    except mailboxes.Gone:
        # Deleted between being listed and being read.
        return None
    account = gdrive.current()
    me = contacts.my_addresses()
    msgs = []
    for m in shown(found):
        labels = m.get("labelIds") or []
        msgs.append({**row(m, me), "unread": "UNREAD" in labels,
                     "starred": "STARRED" in labels})
    if not msgs:
        return None
    last_in = inbox._last_in(msgs)
    t = {"id": thread_id, **inbox._conversation(msgs, last_in, {}, set())}
    if last_in["mine"]:
        t["sender"] = f"To {last_in['to_line']}" if last_in["to_line"] else "You"
    return {**t, "attachments": False, "later": False, "unsubscribe": None, "unsubscribed": False,
            "link": gmail_index.web_link(thread_id), "account_id": account or "main", "dealt_with": False}


def labels(only: str | None = None) -> list[dict]:
    """The person's own labels in each account."""
    found, refused = [], []
    several = len(inbox.accounts()) > 1
    keep = [a for a in inbox.accounts() if only is None or (a or "main") == only]
    for account in keep:
        with gdrive.using(account):
            try:
                own = gmail_index.labels()
            except (gdrive.DriveError, requests.RequestException) as e:
                refused.append(e)
                continue
            name = gdrive.label_of() or inbox._address(account)
            found += [{"id": x["id"], "name": x["name"], "account_id": account or "main",
                       "account": name if several else None} for x in own]
    if refused and len(refused) == len(keep):
        raise refused[0]
    return found


# ---------- one conversation ----------


def state(messages: list[dict]) -> dict:
    """Where a conversation is and how it's marked, from its messages' labels."""
    seen = shown(messages)
    every = {x for m in seen for x in m.get("labelIds") or []}
    return {"in_inbox": "INBOX" in every, "starred": "STARRED" in every, "trashed": "TRASH" in every,
            "spam": "SPAM" in every, "labels": sorted(x for x in every if x.startswith("Label_"))}


def _messages(thread_id: str) -> list[dict]:
    return mailboxes.current().conversation(thread_id, marks=True)


def star(thread_id: str, on: bool) -> None:
    """Star the latest message, as Gmail does, or take the stars off all of them."""
    inbox._check()
    msgs = shown(_messages(thread_id))
    ids = [m["id"] for m in msgs][-1:] if on else [m["id"] for m in msgs if "STARRED" in (m.get("labelIds") or [])]
    if not ids:
        return
    mailboxes.current().mark(ids, starred=on)
    with transaction() as c:
        c.executemany("UPDATE mail_inbox SET starred = ? WHERE id = ?", [(int(on), i) for i in ids])


def set_labels(thread_id: str, add: list[str], remove: list[str], batch: str | None = None) -> None:
    """Change a conversation's labels or, where mail is in folders, move it to one, which Undo of the `batch` takes back."""
    inbox._check()
    ids = [m["id"] for m in shown(_messages(thread_id))]
    if not ids or not (add or remove):
        return
    if not mailboxes.current().folders:
        mailboxes.current().label(ids, add, remove)
        return
    account, failed = gdrive.current(), None
    try:
        was = mailboxes.current().label(ids, add, remove)
    except mailboxes.PartlyMoved as e:
        was, failed = e.was, e.why
    moved = list(was)
    if moved:
        # They have left the inbox, or wherever they were.
        with transaction() as c:
            rows = inbox._snapshot(c, {account: moved}, set())
            inbox._remember_archived(c, moved)
            for table in ("mail_inbox", "mail_older"):
                c.executemany(f"DELETE FROM {table} WHERE id = ?", [(i,) for i in moved])
        if add:
            inbox._remember_undo({account: moved}, rows, batch, {account: moved}, add[-1], {account: was})
        inbox.queue_refresh()
    if failed:
        raise failed


def to_inbox(thread_id: str) -> None:
    """Put a conversation in the inbox, from the archive, spam or trash. Messages trashed on their own, out of a
    conversation that wasn't, stay there."""
    inbox._check()
    back = mailboxes.current().to_inbox(shown(_messages(thread_id)))
    inbox.forget_archived(set(back))
    inbox.queue_refresh()


def account_holding(thread_id: str) -> str:
    """Which account has a conversation Harbour holds nothing of, by asking each. Remembered while Harbour runs."""
    keep = inbox.accounts()
    if len(keep) < 2:
        return keep[0] if keep else gdrive.current()
    known: dict[str, str] = tenant.state("mail_thread_accounts", dict)
    if thread_id not in known:
        for account in keep:
            with gdrive.using(account):
                if mailboxes.current().holds(thread_id):
                    known[thread_id] = account
                    break
    return known.get(thread_id, keep[0])


def indexed_account(thread_id: str) -> str | None:
    with connect() as c:
        row = c.execute("SELECT account FROM gmail_messages WHERE thread_id = ? LIMIT 1", (thread_id,)).fetchone()
    return row["account"] if row else None
