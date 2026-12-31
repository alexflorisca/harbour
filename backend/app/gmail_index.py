"""Index mail locally so search covers email.

Each message gets a linked item (source 'gmail', whichever mailbox it is in) holding its subject, sender and text.
Harbour keeps no copy beyond what search needs, and reads the message again to show it. What is particular to Gmail, or
to any other mailbox, is in `mailboxes`.
"""

import base64
import json
import logging
import re
import sqlite3
from collections.abc import Iterator
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import escape

from bs4 import BeautifulSoup

from . import addresses, email_dates, items, mailboxes
from .addresses import parseaddr
from .db import connect, day_of, kv_get, kv_set, now, transaction
from .importers import gdrive
from .mailboxes import PROMOTIONS
from .receipt_text import EMAIL_SUBJECT, MONEY, RECEIPT_PHRASE, SELLING, find_total, looks_like_receipt, tidy

log = logging.getLogger(__name__)

# "We've saved your items": a basket with a total, and nothing bought.
NOT_BOUGHT = re.compile(r"\b(?:saved your|your (?:basket|bag|cart)|left (?:something|it|them|these)? ?behind|still (?:interested|thinking))\b", re.IGNORECASE)
MAX_TEXT = 20_000
MAX_HEADER = 1000
# As much of an email's HTML as is read. Real ones are far shorter, and a longer one could take a minute.
MAX_HTML = 1_000_000
SAVE_EVERY = 100
# How the labels of mail that isn't indexed at all are marked, in any mailbox.
SKIP_LABELS = {"SPAM", "TRASH", "DRAFT", "CATEGORY_SOCIAL"}


def left_out() -> set[str]:
    """The labels someone chose to leave out of Harbour, by id."""
    return set(json.loads(kv_get(gdrive.key("gmail_skip_labels")) or "[]"))


def _skipped(label_ids, extra: set[str] | None = None) -> bool:
    return bool(set(label_ids or []) & (SKIP_LABELS | (left_out() if extra is None else extra)))


def labels() -> list[dict]:
    """The person's own labels, or folders, with whether each is left out."""
    out = left_out()
    return sorted(({**lb, "left_out": lb["id"] in out} for lb in mailboxes.current().labels()),
                  key=lambda lb: lb["name"].lower())


def leave_out(label_id: str, skip: bool) -> int:
    """Leave a label's mail out of Harbour, or bring it back. Leaving out drops what was stored now; bringing back
    needs a full sync, which reads only the mail not yet stored. Returns the emails dropped."""
    out = left_out()
    out.add(label_id) if skip else out.discard(label_id)
    kv_set(gdrive.key("gmail_skip_labels"), json.dumps(sorted(out)) if out else None)
    if not skip:
        return 0
    ids = mailboxes.current().ids_in(label_id)
    with transaction() as c:
        known = [r["id"] for r in c.execute("SELECT id FROM gmail_messages WHERE account = ?", (gdrive.current(),))]
        dropped = [m for m in known if m in ids]
        for message_id in dropped:
            remove(c, message_id)
    return len(dropped)


def enabled() -> bool:
    """Whether Harbour reads the mail of the account in effect."""
    return mailboxes.enabled()


def accounts() -> list[str]:
    """The accounts whose mail Harbour reads."""
    return mailboxes.accounts()


def account_of(message_id: str) -> str:
    """Which account an email came from."""
    with connect() as c:
        row = c.execute("SELECT account FROM gmail_messages WHERE id = ?", (message_id,)).fetchone()
    return row["account"] if row else gdrive.current()


# ---------- reading a message ----------


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def _parts(part: dict):
    yield part
    for child in part.get("parts") or []:
        yield from _parts(child)


def _html_text(html: str) -> str:
    soup = BeautifulSoup(html[:MAX_HTML], "html.parser")
    for tag in soup(["style", "script", "head", "blockquote"]):
        tag.decompose()
    return soup.get_text("\n")


def words_of(payload: dict) -> tuple[str, str]:
    """What an email says, as plain text and as HTML: "" for one it hasn't got. Usually it says it once in each. One written
    around its attachments, as Apple Mail does, says a part of it before each and the rest after."""
    plain, html = _said_in(payload)
    if plain or html:
        return plain, html
    # Perhaps it's only an email with another one in it.
    parts = [(p.get("mimeType"), _decode(p["body"]["data"])) for p in _parts(payload)
             if (p.get("body") or {}).get("data") and not p.get("filename")]
    return next((t for m, t in parts if m == "text/plain" and t), ""), next((t for m, t in parts if m == "text/html" and t), "")


# What a page is wrapped in. Two pages one after the other are otherwise read as the first.
_COVER = re.compile(r"<title\b[^<>]{0,500}>[^<]{0,2000}</title\s{0,10}>|<(?:!doctype|/?(?:html|head|body))\b[^<>]{0,5000}>", re.IGNORECASE)


def _once(said: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Some put the plain text and the same as a page side by side, as if they were two things."""
    found: list[tuple[str, str]] = []
    for plain, html in said:
        if found and bool(plain) != bool(html):
            before, page = found[-1]
            if bool(before) != bool(page) and bool(page) != bool(html) and _alike(plain or before, _html_text(html or page)):
                found[-1] = (plain or before, html or page)
                continue
        found.append((plain, html))
    return found


def _alike(one: str, other: str) -> bool:
    ours, theirs = (set(re.findall(r"\w+", text[:MAX_TEXT].lower())) for text in (one, other))
    # A line at the end can be made of words in the rest, but isn't as long.
    return len(ours & theirs) * 10 >= max(len(ours), len(theirs)) * 7


def _said_in(part: dict, depth: int = 0) -> tuple[str, str]:
    kind, data = part.get("mimeType") or "", (part.get("body") or {}).get("data")
    children = part.get("parts") or []
    if not children:
        if not data or part.get("filename") or kind not in ("text/plain", "text/html"):
            return "", ""
        return (_decode(data), "") if kind == "text/plain" else ("", _decode(data))
    if depth > 50 or kind == "message/rfc822":
        return "", ""
    said = [s for s in (_said_in(p, depth + 1) for p in children) if any(s)]
    if kind == "multipart/mixed":
        said = _once(said)
    if kind != "multipart/mixed" or len(said) < 2:
        # The same again in another way, or with its pictures.
        return next((p for p, _ in said if p), ""), next((h for _, h in said if h), "")
    pages = [_COVER.sub("", h) if h else f'<div style="white-space: pre-wrap">{escape(p)}</div>' for p, h in said if h or p.strip()]
    texts = [p or _html_text(h) for p, h in said]
    return ("\n\n".join(texts) if any(p for p, _ in said) else ""), ("\n".join(pages) if any(h for _, h in said) else "")


def body_text(payload: dict) -> str:
    """The message's own text: its plain-text part, else its HTML part as text. Quoted earlier mail is dropped,
    since that message is indexed in its own right."""
    plain, html = words_of(payload)
    text = plain or _html_text(html)
    # Some shops send a receipt whose plain-text part leaves the amounts out.
    if plain and html and EMAIL_SUBJECT.search(_headers(payload).get("subject", "")) and not MONEY.search(plain):
        full = _html_text(html)
        text = full if MONEY.search(full) else plain
    lines = []
    for line in text.splitlines():
        if line.lstrip().startswith(">"):
            continue
        if re.match(r"^\s*On .{5,200} wrote:\s*$", line):
            break
        lines.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:MAX_TEXT]


def _headers(payload: dict) -> dict[str, str]:
    found = {h["name"].lower(): h["value"] for h in payload.get("headers") or []}
    # A sender can make these as long as they like, and they are searched for dates, shops and names.
    if "subject" in found:
        found["subject"] = found["subject"][:MAX_HEADER]
    if "from" in found:
        found["from"] = addresses.sender_within(found["from"], MAX_HEADER)
    return found


def sender_name(value: str) -> str:
    name, address = parseaddr(value)
    return name or address or value


# iCloud says what it found in several, one for each check.
_ICLOUD = re.compile(r"\s*([a-z0-9-]{1,40}\.icloud\.com)\s*;", re.IGNORECASE)


def _own_checks(headers: list[tuple[str, str]]) -> str:
    if not _ICLOUD.match(headers[0][1]):
        return headers[0][1]
    found: dict[str, str] = {}
    for name, value in headers:
        if name == "received":
            break
        if name == "authentication-results" and (m := _ICLOUD.match(value)):
            # The sender's own are further down, whatever they call themselves.
            found.setdefault(m[1].lower(), value)
    return "; ".join(found.values())


def checked(msg: dict) -> str:
    """Whether an email is from whom it says: "theirs", "forged" or "unknown". The first of these headers is the mailbox's
    own, and any further down may be the sender's."""
    headers = [(h["name"].lower(), h["value"]) for h in (msg.get("payload") or {}).get("headers") or []]
    if sum(name == "from" for name, _ in headers) > 1:
        # Two senders: one to pass the checks, and one to show.
        return "forged"
    said = next((n for n, (name, _) in enumerate(headers) if name == "authentication-results"), None)
    if said is not None:
        said = _own_checks(headers[said:])
    return addresses.checked(said, parseaddr(_headers(msg.get("payload") or {}).get("from", ""))[1])


def is_mine(msg: dict, me: set[str]) -> bool:
    """Whether the person sent this. Anyone can write the person's address as who an email is from."""
    if "SENT" in (msg.get("labelIds") or []):
        return True
    if parseaddr(_headers(msg.get("payload") or {}).get("from", ""))[1].lower() not in me:
        return False
    # Some mail servers check nobody. What came in through one is somebody else's unless it was found to be theirs.
    return checked(msg) == "theirs" if msg.get("strict") else checked(msg) != "forged"


# ---------- applying messages ----------


def sent_at(msg: dict) -> datetime:
    """When a message was sent. Gmail takes the sender's word for some it was given by another account, and a date still
    to come would keep the message on top of every list: then it's when a server on its way took it in, or at worst now."""
    latest = datetime.now(UTC)
    # No further than a date can go, or an absurd one would stop the message being saved.
    said = datetime.fromtimestamp(min(int(msg.get("internalDate") or 0) / 1000, 250_000_000_000), UTC)
    if said <= latest + A_CLOCK_OFF:
        return said
    for h in (msg.get("payload") or {}).get("headers") or []:
        if h["name"].lower() == "received":
            try:
                at = parsedate_to_datetime(h["value"].rsplit(";", 1)[-1].strip()[:100])
                at = at.astimezone(UTC) if at.tzinfo else at.replace(tzinfo=UTC)
            except (ValueError, OverflowError):
                continue
            if at <= latest:
                return at
    return latest


# How far ahead a clock that is a little wrong may be.
A_CLOCK_OFF = timedelta(days=1)


def _put_dates_right() -> None:
    """Emails read before `sent_at` looked out for ones dated in the future."""
    ahead = (datetime.now(UTC) + A_CLOCK_OFF).isoformat(timespec="seconds")
    with connect() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM gmail_messages WHERE sent_at > ? AND account = ?", (ahead, gdrive.current()))]
    for message_id in ids:
        if not (msg := mailboxes.current().message(message_id)):
            continue
        at = sent_at(msg).isoformat(timespec="seconds")
        with transaction() as c:
            c.execute("UPDATE items SET created_at = ?, updated_at = ? WHERE id = (SELECT item_id FROM gmail_messages WHERE id = ?)",
                      (at, at, message_id))
            c.execute("UPDATE gmail_messages SET sent_at = ? WHERE id = ?", (at, message_id))
            c.execute("""UPDATE correspondents SET last_at = (SELECT max(g.sent_at) FROM gmail_addresses a
                             JOIN gmail_messages g ON g.id = a.message_id WHERE a.address = correspondents.address)
                         WHERE last_at > ?""", (ahead,))


def _subject(headers: dict[str, str]) -> str:
    return re.sub(r"\s+", " ", headers.get("subject", "")).strip()


def _text_of(msg: dict) -> str:
    return (msg["recall_text"] if "recall_text" in msg else body_text(msg.get("payload") or {})) or msg.get("snippet", "")


def _only_selling(msg: dict) -> bool:
    """Whether the message is a promotion and it isn't a record of something bought, with what it came to.
    One whose subject doesn't say so is kept as an email, for a payment of the same amount to find."""
    if PROMOTIONS not in (msg.get("labelIds") or []):
        return False
    subject = _subject(_headers(msg.get("payload") or {}))
    if SELLING.search(subject) or NOT_BOUGHT.search(subject):
        return True
    text = _text_of(msg)
    return not (looks_like_receipt(text, subject or "-") or RECEIPT_PHRASE.search(text)) or not find_total(tidy(text))


def upsert(c: sqlite3.Connection, msg: dict) -> None:
    if _skipped(msg.get("labelIds")) or _only_selling(msg):
        remove(c, msg["id"])
        return
    old = c.execute("SELECT item_id FROM gmail_messages WHERE id = ?", (msg["id"],)).fetchone()
    if old and old["item_id"] and c.execute("SELECT 1 FROM items WHERE id = ?", (old["item_id"],)).fetchone():
        return
    payload = msg.get("payload") or {}
    h = _headers(payload)
    sent = sent_at(msg).isoformat(timespec="seconds")
    subject = _subject(h) or "(no subject)"
    text = _text_of(msg)
    header_lines = [f"From: {h['from']}" if h.get("from") else "", f"To: {h['to']}" if h.get("to") else ""]
    from . import portable

    # Brought back from an export: the reminders it had come back with it, as the person left them.
    known = portable.expected(c, "gmail", msg["id"]) is not None
    item_id = items.create_item(c, kind="document", title=subject[:300], source="gmail", source_ref=msg["id"],
                                created_at=sent, updated_at=sent)
    c.execute("UPDATE items SET extracted_text = packtext(?) WHERE id = ?",
              ("\n".join([*filter(None, header_lines), "", text]).strip(), item_id))
    items.reindex(c, item_id)
    from . import gmail_attachments

    receipt_like = looks_like_receipt(text, subject)
    if receipt_like:
        # Turning a receipt email into a receipt is quick, so it goes ahead of the embedding backlog.
        items.enqueue(c, "receipt_email", item_id, priority=0)
    if gmail_attachments.worth_queueing(payload):
        gmail_attachments.queue(c, item_id, msg["id"], receipt_like)
    email_dates.remember(c, item_id, subject, text, date.fromisoformat(day_of(sent)), h.get("from", ""), add=not known)
    c.execute(
        """INSERT INTO gmail_messages (id, thread_id, item_id, sender, sent_at, account) VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET item_id = excluded.item_id, account = excluded.account""",
        (msg["id"], msg["threadId"], item_id, sender_name(h.get("from", "")), sent, gdrive.current()),
    )
    from . import contacts, task_watch

    me = contacts.my_addresses()
    if parseaddr(h.get("from", ""))[1].lower() in me and not is_mine(msg, me):
        # Written to look like the person's own, it says nothing about who they write to.
        h = {k: v for k, v in h.items() if k not in ("from", "to", "cc")}
    contacts.record_message(c, msg["id"], h)
    task_watch.remember(c, msg["id"], sent, h)


def remove(c: sqlite3.Connection, message_id: str) -> None:
    row = c.execute("SELECT item_id FROM gmail_messages WHERE id = ?", (message_id,)).fetchone()
    if not row:
        return
    if row["item_id"]:
        items.unindex(c, row["item_id"])
        c.execute("DELETE FROM items WHERE id = ? AND source = 'gmail'", (row["item_id"],))
    c.execute("DELETE FROM gmail_messages WHERE id = ?", (message_id,))


def _with_text(msg: dict) -> dict:
    """Read here rather than while `upsert` holds the write lock."""
    try:
        msg["recall_text"] = body_text(msg.get("payload") or {})
    except Exception:
        # The mailbox's own preview stands in for a body that can't be read.
        log.warning("couldn't read the body of message %s", msg.get("id"), exc_info=True)
        msg["recall_text"] = ""
    return msg


class Stopped(Exception):
    """The mailbox was turned off while a sync was running, or off and on again."""


# How many times an account's mail has been forgotten, which is itself kept when the account goes. A sync that began before the last time would otherwise carry on as
# if what it had stored were still there.
_began: ContextVar[str | None] = ContextVar("began")


def _going_on() -> bool:
    """Whether the sync under way still counts. Asked holding the write lock, the answer holds until it's let go."""
    times = kv_get(gdrive.key("gmail_forgotten"))
    return enabled() and _began.get(times) == times


def _finish(marker: str) -> None:
    """Keep where the next sync carries on from, unless what this one stored has been forgotten."""
    with transaction() as c:
        if not _going_on():
            raise Stopped
        c.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                  (gdrive.key("gmail_history_id"), marker))


def fetch_and_store(ids: list[str]) -> int:
    stored = 0
    for start in range(0, len(ids), SAVE_EVERY):
        if not _going_on():
            raise Stopped
        messages = [_with_text(m) for m in mailboxes.current().messages(ids[start:start + SAVE_EVERY])]
        with transaction() as c:
            if not _going_on():
                raise Stopped
            for m in messages:
                # One message that can't be saved is skipped, or every sync would stop at it.
                c.execute("SAVEPOINT message")
                try:
                    upsert(c, m)
                except sqlite3.OperationalError:
                    raise
                except Exception:
                    log.exception("couldn't save message %s; skipping it", m.get("id"))
                    c.execute("ROLLBACK TO message")
                c.execute("RELEASE message")
        stored += len(messages)
    return stored


# ---------- sync ----------


def _kept() -> set[str]:
    """The ids of the emails stored from the account in effect."""
    with connect() as c:
        return {r["id"] for r in c.execute("SELECT id FROM gmail_messages WHERE account = ?", (gdrive.current(),))}


def _read(pages: Iterator[mailboxes.Page], known: set[str]) -> tuple[set[str], str | None]:
    """Read the messages in these pages that aren't stored yet. Returns every id that belongs in the index, and the
    marker the last page came with."""
    seen: set[str] = set()
    marker = None
    for page in pages:
        if not _going_on():
            raise Stopped
        seen.update(page.ids)
        marker = page.marker or marker
        if page.read:
            # A scan cut short (a restart, say) picks up where it got to: messages already read are skipped.
            fetch_and_store([i for i in page.ids if i not in known])
            kv_set(gdrive.key("gmail_scan_count"), str(len(seen)))
    return seen, marker


def full_scan() -> int:
    box = mailboxes.current()
    state = box.state()
    kv_set(gdrive.key("gmail_address"), state.address)
    # Every message in the account, spam and promotions included: an upper bound for showing how far the first read is.
    kv_set(gdrive.key("gmail_total"), str(state.total or "") or None)
    known = _kept()
    seen, marker = _read(box.scan(state, left_out()), known)
    if marker is None:
        # Whatever isn't in a scan is dropped below, so one that didn't get to the end mustn't count.
        raise gdrive.DriveError(f"{box.name} stopped before all the mail was listed")
    with transaction() as c:
        if not _going_on():
            raise Stopped
        for message_id in known - seen:
            remove(c, message_id)
    _finish(marker)
    return len(seen)


def apply_changes(since: str) -> int:
    """Apply what changed since the last sync: new mail, deleted mail, and mail moved to or from spam, trash or
    wherever else isn't indexed."""
    found = mailboxes.current().changes(since, left_out())
    with transaction() as c:
        for message_id, keep in found.wanted.items():
            if not keep:
                remove(c, message_id)
    fetch_and_store(sorted(m for m, keep in found.wanted.items() if keep))
    _finish(found.marker)
    return len(found.wanted)


def explain(message: str) -> dict:
    """A failed sync in words the settings page can show, with what to do about it."""
    return mailboxes.current().explain(message)


def sync(full: bool = False) -> None:
    kv_set(gdrive.key("gmail_error"), None)
    began = _began.set(kv_get(gdrive.key("gmail_forgotten")))
    try:
        _sync(full)
        if not _going_on():
            raise Stopped
    except Stopped:
        if enabled():
            # Off and on again: what was stored has gone, so another run begins at the beginning.
            from .scheduler import queue_once

            queue_once("gmail_sync", {"full": True}, priority=SYNC_PRIORITY)
            return
        # Turned off part way: whatever this run stored is dropped, and a later connection starts afresh.
        forget()
        return
    except gdrive.DriveError as e:
        kv_set(gdrive.key("gmail_error"), json.dumps(explain(str(e))))
        raise
    finally:
        _began.reset(began)
    kv_set(gdrive.key("gmail_error"), None)


def _sync(full: bool) -> None:
    kv_set(gdrive.key("gmail_sync_started"), now())
    since = None if full else kv_get(gdrive.key("gmail_history_id"))
    if since:
        try:
            log.info("mail: applied %d changes", apply_changes(since))
            _read(mailboxes.current().never_read(left_out()), _kept())
        except mailboxes.TooOld:
            since = None
    if since:
        _put_dates_right()
    else:
        log.info("mail: indexed %d messages", full_scan())
    kv_set(gdrive.key("gmail_last_sync"), now())


FORGET_BATCH = 500
# A first scan of a large mailbox takes hours. As background work it leaves one worker thread free for the rest.
SYNC_PRIORITY = -1


def forget() -> None:
    """Drop the Gmail index of the Google account in effect. A few hundred emails per transaction, so other saves
    aren't held up for long."""
    account = gdrive.current()
    with transaction() as c:
        c.execute("""INSERT INTO kv (key, value) VALUES (?, '1')
                     ON CONFLICT(key) DO UPDATE SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT)""",
                  (gdrive.key("gmail_forgotten"),))
        c.execute("""DELETE FROM jobs WHERE type IN ('gmail_sync', 'gmail_attachments') AND status = 'pending'
                     AND coalesce(json_extract(payload, '$.account'), '') = ?""", (account,))
    while True:
        with transaction() as c:
            rows = c.execute("SELECT id, item_id FROM gmail_messages WHERE account = ? LIMIT ?",
                             (account, FORGET_BATCH)).fetchall()
            for r in rows:
                if r["item_id"]:
                    items.unindex(c, r["item_id"])
                    c.execute("DELETE FROM items WHERE id = ? AND source = 'gmail'", (r["item_id"],))
            c.executemany("DELETE FROM gmail_messages WHERE id = ?", [(r["id"],) for r in rows])
        if len(rows) < FORGET_BATCH:
            break
    for key in ("gmail_history_id", "gmail_last_sync", "gmail_scan_count", "gmail_total", "gmail_promotions"):
        kv_set(gdrive.key(key), None)


# ---------- links and status ----------


def web_link(thread_id: str, account: str | None = None) -> str:
    """Where a conversation opens, in the account it came from."""
    return link_maker()(thread_id, account)


def thread_of(link: str | None) -> str | None:
    """The conversation a link made by web_link opens. None for any other address."""
    return mailboxes.links_to(link)


def link_maker():
    """web_link with each account's address read once, for building many links."""
    addresses: dict[str, str] = {}

    def link(thread_id: str, account: str | None = None) -> str:
        account = gdrive.current() if account is None else account
        if account not in addresses:
            addresses[account] = kv_get(gdrive.key("gmail_address", account)) or gdrive.email_of(account)
        return mailboxes.of(account).link(thread_id, addresses[account])

    return link


def status() -> dict:
    """How reading the Gmail of the account in effect is going."""
    account = gdrive.current()
    with connect() as c:
        messages = c.execute("SELECT COUNT(*) FROM gmail_messages WHERE account = ?", (account,)).fetchone()[0]
        syncing = c.execute(
            """SELECT 1 FROM jobs WHERE type = 'gmail_sync' AND status IN ('pending', 'running')
               AND coalesce(json_extract(payload, '$.account'), '') = ?""", (account,)
        ).fetchone() is not None
    return {
        "account": account, "provider": mailboxes.current().name, "granted": enabled(), "enabled": enabled(),
        "address": kv_get(gdrive.key("gmail_address")) or gdrive.email_of(),
        "messages": messages, "scanned": int(kv_get(gdrive.key("gmail_scan_count")) or 0),
        "total": int(kv_get(gdrive.key("gmail_total")) or 0) or None, "syncing": syncing,
        "last_sync": kv_get(gdrive.key("gmail_last_sync")), "indexed": kv_get(gdrive.key("gmail_history_id")) is not None,
        "error": json.loads(kv_get(gdrive.key("gmail_error")) or "null") or (
            {"text": gdrive.last_error(), "link": None, "reconnect": True} if gdrive.last_error() else None),
        "can_act": mailboxes.current().can_act(),
    }
