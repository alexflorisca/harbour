"""The inbox, sorted the way a person reads it.

Harbour keeps a light copy of the last few weeks of each inbox (who, what, when and the labels, never the
bodies) and sorts each conversation into one of five places, borrowing from HEY:

- important: people you know and write to, starred mail, and anyone you've put there
- new: a person who has never written before, waiting to be sorted once (HEY's Screener)
- feed: newsletters and mailing lists, read when there's time
- promo: offers and sales, from Gmail's Promotions tab, each with what's on offer (see offers.py)
- paper: receipts, bookings, codes and notifications, kept for the record

A choice made for a sender sticks, and later mail from them goes to the same place. Archiving takes mail out of the
Gmail inbox and nothing more: it is never deleted, and an archive can be undone.
"""

import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import requests

from app import contacts, gmail_index, mailboxes, tenant
from app.addresses import getaddresses, parseaddr, sender_within
from app.db import connect, kv_get, kv_set, now, placeholders, transaction
from app.importers import gdrive

from .sorting import BOXES, FOLDED, box_for

log = logging.getLogger(__name__)

WINDOW_DAYS = 30
MAX_MESSAGES = 500
# Reads are what Gmail limits, so one refresh reads at most this many new messages and the next carries on.
READS_PER_REFRESH = 200
REFRESH_EVERY = timedelta(minutes=5)
MAX_OLDER = 5000
# How long archived mail is kept out of a refresh's lists, which Gmail may have made just before the archive.
ARCHIVED_FOR = timedelta(minutes=3)
ARCHIVED_KEY = "mail_archived_recently"
# Archives taken off the page that Gmail hasn't answered yet, with their rows, for finishing one a restart cut short.
UNDER_WAY_KEY = "mail_archiving"
UNDER_WAY_FOR = timedelta(hours=1)
# The latest archives that can be undone, one entry for each notification on the page.
UNDO_KEY = "mail_undo_batches"
UNDO_KEPT = 10
# Where a conversation can be moved to, by how it is marked there.
PLACES = {"TRASH": "trash", "SPAM": "spam"}
# Mail just put back by Undo, which a refresh that listed the inbox before then would drop. Gmail's lists can also
# trail its changes by a few seconds.
PUT_BACK_KEY = "mail_put_back"
LISTS_TRAIL = timedelta(seconds=30)
# The mailbox's marker as of the last refresh, which moves on whenever mail arrives, is read or is archived.
HISTORY_KEY = "mail_history_seen"
# The marker up to which new mail has been put on the page, ahead of the refresh that lists the whole inbox.
ARRIVED_TO_KEY = "mail_arrived_to"
# That mail, which the mailbox's own lists may leave out for a while yet.
ARRIVED_KEY = "mail_arrived"
ARRIVED_FOR = timedelta(minutes=2)
# As much as is put there at once. After a longer absence the refresh brings the rest.
MOST_ARRIVED = 10
# How often mailboxes are asked while someone has the page open. The scheduler asks less often the rest of the time.
LOOK_SECONDS = 3
# And after one didn't answer.
LOOK_AGAIN_SECONDS = 15
# How often a mailbox that lets Harbour know by itself is asked all the same, as its notices can be late or lost: with the
# page open, and without.
TOLD_LOOK_SECONDS = 15
TOLD_SECONDS = 60
# Read mail older than this, with nothing left to do, counts as dealt with even if it wasn't answered.
STALE_DAYS = 3
HEADERS = ["From", "To", "Cc", "Subject", "Reply-To", "List-Unsubscribe", "List-Unsubscribe-Post", "List-Id", "Precedence",
           "Auto-Submitted", "Authentication-Results"]
UNSUBSCRIBE_URL = re.compile(r"<(https?://[^<>\s]+)>")
UNSUBSCRIBE_MAIL = re.compile(r"<(mailto:[^<>\s]+)>", re.IGNORECASE)


def accounts() -> list[str]:
    """The Google accounts whose inbox shows here: Gmail allowed by Google, and ticked."""
    return gmail_index.accounts()


def granted() -> bool:
    return bool(accounts())


def can_act() -> bool:
    """Whether Harbour may archive, mark read and reply in the account in effect, and not just read."""
    return mailboxes.current().can_act()


def _can_act(account: str) -> bool:
    with gdrive.using(account):
        return can_act()


def account_of_thread(thread_id: str) -> str:
    """Which Google account a conversation is in."""
    with connect() as c:
        row = c.execute("""SELECT account FROM mail_inbox WHERE thread_id = ?
                           UNION ALL SELECT account FROM mail_messages WHERE thread_id = ?
                           UNION ALL SELECT account FROM mail_nudges WHERE thread_id = ? LIMIT 1""",
                        (thread_id, thread_id, thread_id)).fetchone()
    if row:
        return row["account"]
    if known := mailboxes.account_of(thread_id):
        return known
    from . import browse

    indexed = browse.indexed_account(thread_id)
    return browse.account_holding(thread_id) if indexed is None else indexed


def account_of_message(message_id: str) -> str:
    with connect() as c:
        row = c.execute("SELECT account FROM mail_messages WHERE id = ?", (message_id,)).fetchone()
    return row["account"] if row else mailboxes.account_of(message_id) or gmail_index.account_of(message_id)


def _k(name: str) -> str:
    """A setting of the Google account in effect."""
    return gdrive.key(name)


def _row(msg: dict, me: set[str], account: str) -> tuple:
    h = {x["name"].lower(): x["value"] for x in (msg.get("payload") or {}).get("headers") or []}
    name, address = parseaddr(sender_within(h.get("from", ""), 1000))  # as long as the sender likes, and searched below
    address = address.lower()
    sent = gmail_index.sent_at(msg).isoformat(timespec="seconds")
    labels = msg.get("labelIds") or []
    bulk = bool(h.get("list-unsubscribe") or h.get("list-id")
                or h.get("precedence", "").lower() in ("bulk", "list", "junk")
                or h.get("auto-submitted", "no").lower() not in ("", "no"))
    unsub = h.get("list-unsubscribe", "")
    link = UNSUBSCRIBE_URL.search(unsub) or UNSUBSCRIBE_MAIL.search(unsub)
    mine = gmail_index.is_mine(msg, me)
    to = ", ".join(n or a for n, a in getaddresses([h.get("to", ""), h.get("cc", "")]) if a)
    reply_to = parseaddr(h.get("reply-to", ""))[1].lower()
    return (msg["id"], msg["threadId"], name.strip().strip('"') or address, address, reply_to, to[:300],
            re.sub(r"\s+", " ", h.get("subject", "")).strip()[:300], (msg.get("snippet") or "")[:300], sent,
            json.dumps(labels), int(bulk), link[1] if link else "", int(mine), account)


# How a message that can't be read is marked. It's shown, so that nobody misses it, and tried again at each refresh.
UNREADABLE = '["UNREADABLE"]'


def _store_unreadable(refs: list[dict]) -> None:
    with transaction() as c:
        if mailboxes.enabled():
            c.executemany(
                """INSERT OR IGNORE INTO mail_messages (id, thread_id, sender, address, reply_to, to_line, subject,
                       snippet, sent_at, labels, bulk, unsubscribe, mine, account)
                   VALUES (?, ?, 'Unknown sender', '', '', '', 'This email couldn’t be read', ?, ?, ?, 0, '', 0, ?)""",
                [(r["id"], r["threadId"], f"Open it in {mailboxes.current().name} to see it.", now(), UNREADABLE, gdrive.current())
                 for r in refs])


def _store(messages: list[dict]) -> set[str]:
    """Keep what the page shows of these. Returns the ids of those that could be read."""
    me = contacts.my_addresses()
    rows = []
    for m in messages:
        try:
            rows.append(_row(m, me, gdrive.current()))
        except Exception:
            # One email nobody could have expected doesn't keep the rest from showing.
            log.exception("couldn't read message %s for the inbox; skipping it", m.get("id"))
    with transaction() as c:
        if not mailboxes.enabled():
            return set()
        c.executemany(
            """INSERT OR REPLACE INTO mail_messages (id, thread_id, sender, address, reply_to, to_line, subject,
                   snippet, sent_at, labels, bulk, unsubscribe, mine, account)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            rows)
    return {r[0] for r in rows}


def refresh() -> dict:
    """Bring the copy of the inbox of the account in effect up to date: which mail is in it, read or starred,
    and what came in since."""
    if not mailboxes.enabled():
        return {"read": 0, "more": False}
    account = gdrive.current()
    started = datetime.now(UTC)
    box = mailboxes.current()
    state = box.state()
    kv_set(_k("gmail_address"), state.address)
    # Anything that happens in the mailbox after this moves its marker on, which `watch` notices.
    kv_set(_k(HISTORY_KEY), state.marker)
    # What's kept for later stays on the page however old it gets.
    found = box.listing(WINDOW_DAYS, MAX_MESSAGES, MAX_OLDER, _kept_later())
    _add_unlisted(found, started)
    threads = {m["threadId"] for m in found.inbox}
    # Replies you sent live outside the inbox; they say a conversation has been answered.
    sent = [m for m in found.sent if m["threadId"] in threads]
    with connect() as c:
        known = {r["id"] for r in c.execute("SELECT id FROM mail_messages WHERE labels != ?", (UNREADABLE,))}
    wanted = [m["id"] for m in found.inbox + sent if m["id"] not in known]
    to_read = wanted[:READS_PER_REFRESH]
    if to_read:
        read = _store(list(box.messages(to_read, HEADERS)))
        _store_unreadable([m for m in found.inbox if m["id"] in set(to_read) - read])
    older = box.older_read_count(WINDOW_DAYS)
    _replace_lists(account, found, started)
    kv_set(_k("mail_older_read"), str(older))
    kv_set(_k("mail_refreshed_at"), now())
    kv_set(_k("mail_error"), None)
    return {"read": len(to_read), "more": len(wanted) > len(to_read)}


def _add_unlisted(found: mailboxes.Listing, started: datetime) -> None:
    """Add mail that arrived just before the listing and isn't in it yet, if the mailbox says it's still in the inbox."""
    since, listed = (started - ARRIVED_FOR).isoformat(), {m["id"] for m in found.inbox}
    with connect() as c:
        missing = [i for b in _kv_list(c, _k(ARRIVED_KEY)) if since < b["at"] <= started.isoformat() for i in b["ids"] if i not in listed]
    for m in mailboxes.current().messages(missing, HEADERS) if missing else ():
        labels = m.get("labelIds") or []
        if "INBOX" in labels:
            found.inbox.insert(0, {"id": m["id"], "threadId": m["threadId"]})
            found.unread |= {m["id"]} if "UNREAD" in labels else set()
            found.starred |= {m["id"]} if "STARRED" in labels else set()


def _kept_later() -> set[str]:
    with connect() as c:
        return {r[0] for r in c.execute("SELECT thread_id FROM mail_threads WHERE later = 1")}


def _replace_lists(account: str, found: mailboxes.Listing, started: datetime) -> None:
    """Make the page's copy of an account's inbox what was just listed, less what was archived meanwhile."""
    with transaction() as c:
        if not mailboxes.enabled():
            return  # disconnected meanwhile, and its mail forgotten
        # Mail archived while this refresh was listing would otherwise come back until the next one, and mail put
        # back meanwhile would go.
        gone = _recently_archived(c)
        put_back = [b["rows"] for b in _kv_list(c, PUT_BACK_KEY) if b["at"] > (started - LISTS_TRAIL).isoformat()]
        undoable = [r[1] for b in _kv_list(c, UNDO_KEY) for r in b["rows"]["inbox"]]
        # Mail that arrived while this refresh was listing.
        came = [i for b in _kv_list(c, _k(ARRIVED_KEY)) if b["at"] > started.isoformat() for i in b["ids"]]
        came = c.execute(f"SELECT id, thread_id, unread, starred, account FROM mail_inbox WHERE account = ? AND id IN ({placeholders(came)})",
                         (account, *came)).fetchall() if came else []
        c.execute("DELETE FROM mail_inbox WHERE account = ?", (account,))
        c.executemany("INSERT OR REPLACE INTO mail_inbox (id, thread_id, unread, starred, account) VALUES (?, ?, ?, ?, ?)",
                      [(m["id"], m["threadId"], int(m["id"] in found.unread), int(m["id"] in found.starred), account) for m in found.inbox
                       if m["id"] not in gone])
        c.executemany("INSERT OR IGNORE INTO mail_inbox (id, thread_id, unread, starred, account) VALUES (?, ?, ?, ?, ?)", map(tuple, came))
        c.execute("DELETE FROM mail_attached WHERE account = ?", (account,))
        c.executemany("INSERT OR IGNORE INTO mail_attached (id, account) VALUES (?, ?)", [(i, account) for i in found.attached])
        c.execute("DELETE FROM mail_older WHERE account = ?", (account,))
        c.executemany("INSERT OR IGNORE INTO mail_older (id, thread_id, account) VALUES (?, ?, ?)",
                      [(m["id"], m["threadId"], account) for m in found.past if m["id"] not in gone])
        for rows in put_back:
            _put_rows(c, rows, account, but=gone)
        # Mail that has left the window or the inbox is forgotten, unless a reply in a kept thread needs it or it was
        # archived just now and Undo would show it again.
        c.execute("""DELETE FROM mail_messages WHERE id NOT IN (SELECT id FROM mail_inbox)
                     AND thread_id NOT IN (SELECT thread_id FROM mail_inbox)
                     AND thread_id NOT IN (SELECT value FROM json_each(?))
                     AND thread_id NOT IN (SELECT thread_id FROM mail_messages WHERE id IN (SELECT value FROM json_each(?)))""",
                  (json.dumps(undoable), json.dumps(sorted(gone))))
        c.execute("DELETE FROM mail_threads WHERE thread_id NOT IN (SELECT thread_id FROM mail_inbox) AND later = 0")
    _changed()


def drop_unused() -> None:
    """Forget the inbox of any account that is no longer connected or whose Gmail is unticked."""
    keep = json.dumps(accounts())  # which may be none at all
    with transaction() as c:
        for table in ("mail_inbox", "mail_attached", "mail_older", "mail_messages"):
            c.execute(f"DELETE FROM {table} WHERE account NOT IN (SELECT value FROM json_each(?))", (keep,))
        c.execute("DELETE FROM mail_threads WHERE thread_id NOT IN (SELECT thread_id FROM mail_inbox) AND later = 0")


def refresh_job(_item_id: str | None = None, _payload: dict | None = None) -> None:
    from app.scheduler import queue_once

    kv_set(_k("mail_refresh_started"), now())
    drop_unused()
    try:
        done = refresh()
    except gdrive.DriveError as e:
        kv_set(_k("mail_error"), json.dumps(gmail_index.explain(str(e))))
        raise
    except requests.RequestException:
        kv_set(_k("mail_error"), json.dumps({"text": f"Couldn’t reach {mailboxes.current().name}. Harbour tries again by itself in a "
                                             "few minutes.", "link": None, "reconnect": False}))
        raise
    from . import left, nudges, offers, summary, waiting

    nudges.look()
    try:
        left.keep_out()
    except (gdrive.DriveError, mailboxes.PartlyMoved, requests.RequestException):
        # Tried again at the next refresh, and no reason to go without the rest.
        log.warning("mail: couldn't keep out the lists you've left", exc_info=True)
    summary.prepare()
    waiting.prepare()
    offers.prepare()
    _changed()
    if done["more"]:
        queue_once("mail_refresh")


def tick() -> bool:
    queued = False
    for account in accounts():
        with gdrive.using(account):
            queued = _tick() or queued
    return queued


def _tick() -> bool:
    from app.scheduler import queue_once

    from . import nudges

    if nudges.due() and not gdrive.last_error():
        queue_once("mail_nudges")
    last = kv_get(_k("mail_refresh_started"))
    if last and datetime.fromisoformat(last) > datetime.now(UTC) - REFRESH_EVERY:
        return False
    return queue_once("mail_refresh")


def queue_refresh() -> bool:
    """Refresh every account's inbox."""
    from app.scheduler import queue_once

    queued = False
    for account in accounts():
        with gdrive.using(account):
            queued = queue_once("mail_refresh") or queued
    return queued


def watch(told_every: float = TOLD_SECONDS) -> bool:
    """Refresh as soon as anything happens in a mailbox. Asking how it stands is one small request, so this can run every
    few seconds. One that lets Harbour know by itself is only asked every `told_every` seconds."""
    queued, asked = False, _news().asked
    for account in accounts():
        with gdrive.using(account):
            if time.monotonic() - asked.get(account, float("-inf")) < told_every and mailboxes.current().tells():
                continue
            asked[account] = time.monotonic()
            queued = _watch() or queued
    return queued


def new_mail() -> bool:
    """Something has happened in the mailbox of the account in effect, which has just said so."""
    return gdrive.current() in accounts() and _watch()


def _watch() -> bool:
    from app.scheduler import queue_once

    seen = kv_get(_k(HISTORY_KEY))
    if gdrive.last_error() or seen is None:
        return False
    try:
        with mailboxes.first():
            latest = mailboxes.current().state().marker
            since = kv_get(_k(ARRIVED_TO_KEY)) or seen
            if latest != since:
                _show_arrived(since)
                kv_set(_k(ARRIVED_TO_KEY), latest)
    except (gdrive.DriveError, requests.RequestException) as e:
        log.debug("mail: couldn't check for new mail: %s", e)
        _news().trouble = True
        return False
    if latest == seen or refreshing(gdrive.current()):
        return False
    kv_set(_k(HISTORY_KEY), latest)
    queued = queue_once("mail_refresh")
    # Search follows too, so new mail can be found as soon as it shows.
    if gmail_index.enabled():
        queued = queue_once("gmail_sync", priority=gmail_index.SYNC_PRIORITY) or queued
    return queued


def _show_arrived(since: str) -> None:
    """Put new mail on the page at once. The refresh that follows does the rest: what was read or archived elsewhere, the
    summary and so on, which takes many more requests."""
    from . import left

    account, box = gdrive.current(), mailboxes.current()
    came = [m["id"] for m in box.arrived(since)]
    with connect() as c:
        here = {r["id"] for r in c.execute("SELECT id FROM mail_inbox WHERE account = ?", (account,))}
    came = [i for i in dict.fromkeys(came) if i not in here][:MOST_ARRIVED]
    messages = {m["id"]: m for m in box.messages(came, HEADERS) if "INBOX" in (m.get("labelIds") or [])} if came else {}
    if not messages or not (stored := _store(list(messages.values()))):
        return
    with connect() as c:
        rows = c.execute(f"SELECT id, address, sender FROM mail_messages WHERE id IN ({placeholders(stored)})", [*stored]).fetchall()
    # From a list you've left it is probably about to be kept out, which the refresh decides.
    shown = [messages[r["id"]] for r in rows if not left.has_left(r["address"], r["sender"])]
    at = datetime.now(UTC)
    with transaction() as c:
        if not mailboxes.enabled():
            return
        gone = _recently_archived(c)
        c.executemany("INSERT OR IGNORE INTO mail_inbox (id, thread_id, unread, starred, account) VALUES (?, ?, ?, ?, ?)",
                      [(m["id"], m["threadId"], int("UNREAD" in m["labelIds"]), int("STARRED" in m["labelIds"]), account)
                       for m in shown if m["id"] not in gone])
        _kv_save(c, _k(ARRIVED_KEY), [b for b in _kv_list(c, _k(ARRIVED_KEY)) if b["at"] > (at - ARRIVED_FOR).isoformat()]
                 + [{"at": at.isoformat(), "ids": sorted(stored)}])
    _changed()


@dataclass
class _News:
    """What an open page waits on: how often the inbox has changed here, and when mailboxes may be asked again."""

    changes: int = 0
    next_look: float = 0
    trouble: bool = False
    # When each account's mailbox was last asked.
    asked: dict[str, float] = field(default_factory=dict)
    looking: threading.Lock = field(default_factory=threading.Lock)


# Another after a restart, so a page never takes the inbox it has for the latest.
_BOOT = uuid4().hex[:8]


def _news() -> _News:
    return tenant.state("mail_news", _News)


def _changed() -> None:
    _news().changes += 1


def version() -> str:
    """Names the inbox as it is here now. Read it before the inbox, so that an answer a change overtook counts as the old
    one it is."""
    return f"{_BOOT}-{_news().changes}"


def look() -> None:
    """Ask every mailbox for new mail, for a page that is open. However many are, each is asked once every LOOK_SECONDS."""
    from app.worker import worker

    news = _news()
    if time.monotonic() < news.next_look or not news.looking.acquire(blocking=False):
        return
    try:
        news.trouble = False
        if watch(TOLD_LOOK_SECONDS):
            worker.wake()
    finally:
        news.next_look = time.monotonic() + (LOOK_AGAIN_SECONDS if news.trouble else LOOK_SECONDS)
        news.looking.release()


def refreshing(account: str | None = None) -> bool:
    """Whether an inbox is being read: this account's, or any."""
    with connect() as c:
        rows = c.execute("SELECT payload FROM jobs WHERE type = 'mail_refresh' AND status IN ('pending', 'running')"
                         ).fetchall()
    return any(account is None or json.loads(r["payload"] or "{}").get("account", "") == account for r in rows)


def refreshed_at() -> str | None:
    """When the inbox was last read: the oldest of the accounts' last reads, so it never looks fresher than it is."""
    found = [kv_get(gdrive.key("mail_refreshed_at", a)) for a in accounts()]
    return None if not found or None in found else min(found)


# ---------- sorting ----------


def _known_people(c) -> set[str]:
    return {r[0] for r in c.execute("SELECT address FROM correspondents WHERE automated = 0 AND sent > 0")}


def threads() -> tuple[list[dict], int]:
    """Every conversation in the inboxes, newest first, with where it goes and what state it's in, and how many
    inbox messages are still to be read in."""
    from . import left as lists_left

    link = gmail_index.link_maker()
    keep = accounts()
    marks = placeholders(keep) or "NULL"
    several = len(keep) > 1
    photos = contacts.photos()
    with connect() as c:
        rows = [dict(r) for r in c.execute(
            f"""SELECT m.*, coalesce(i.unread, 0) AS unread, coalesce(i.starred, 0) AS starred,
                      i.id IS NOT NULL AS in_inbox
               FROM mail_messages m LEFT JOIN mail_inbox i ON i.id = m.id
               WHERE m.thread_id IN (SELECT thread_id FROM mail_inbox) AND m.account IN ({marks})
               ORDER BY m.sent_at""", keep)]
        rules = {r["address"]: r["box"] for r in c.execute("SELECT address, box FROM mail_senders")}
        later = {r["thread_id"]: r for r in c.execute(
            "SELECT thread_id, later_at, until FROM mail_threads WHERE later = 1")}
        nudged = {r[0] for r in c.execute("SELECT thread_id FROM mail_nudges WHERE state = 'due'")}
        people = _known_people(c)
        left = {r[0] for r in c.execute(f"SELECT address FROM mail_unsubscribed WHERE status != ? AND {lists_left.ASKED}",
                                           (lists_left.ALLOWED,))}
        files = {r[0] for r in c.execute("SELECT id FROM mail_attached")}
        pending = c.execute(f"""SELECT count(*) FROM mail_inbox WHERE id NOT IN (SELECT id FROM mail_messages)
                                 AND account IN ({marks})""", keep).fetchone()[0]
    by_thread: dict[str, list[dict]] = {}
    for r in rows:
        by_thread.setdefault(r["thread_id"], []).append(r)
    stale = (datetime.now(UTC) - timedelta(days=STALE_DAYS)).isoformat()
    # Looked up once per account, not once per conversation: the person's own name for it, else its address.
    name_of = {a: gdrive.label_of(a) or _address(a) for a in keep} if several else {}
    out = []
    for thread_id, msgs in by_thread.items():
        last_in = _last_in(msgs)
        t = {"id": thread_id, **_conversation(msgs, last_in, rules, people), "later": thread_id in later}
        t["until"] = _away_until(later.get(thread_id), last_in)
        # Back on the page as an email nobody answered, which is where it shows.
        t["nudged"] = thread_id in nudged and not t["unread"]
        key = lists_left.key(last_in["address"], last_in["sender"])
        out.append({
            **t, "attachments": any(m["id"] in files for m in msgs), "unsubscribed": key in left, "list": key,
            "link": link(thread_id, last_in["account"]), "photo": photos.get(last_in["address"]),
            # Which account it's in, when there are several to tell apart.
            "account": name_of[last_in["account"]] if several else None,
            "account_id": last_in["account"] or "main",
            "dealt_with": not t["unread"] and not t["later"] and not t["starred"] and not t["nudged"]
                          and (t["box"] in FOLDED or t["answered"] or t["at"] < stale),
        })
    out.sort(key=lambda t: t["at"], reverse=True)
    return out, pending


def _away_until(kept, last_in: dict) -> str | None:
    """When a conversation kept for later comes back, while it's away. It comes back sooner if someone writes in it."""
    if not kept or not kept["until"] or kept["until"] <= now() or last_in["sent_at"] > (kept["later_at"] or ""):
        return None
    return kept["until"]


def _last_in(msgs: list[dict]) -> dict:
    """A conversation's latest message from someone else, or its latest at all."""
    return next((m for m in reversed(msgs) if not m["mine"]), msgs[-1])


def _conversation(msgs: list[dict], last_in: dict, rules: dict[str, str], people: set[str]) -> dict:
    """What a conversation's messages, oldest first, say about it: who it's from, where it goes, and whether it has
    been read and answered."""
    last_mine = max((m["sent_at"] for m in msgs if m["mine"]), default="")
    starred = any(m["starred"] for m in msgs)
    return {
        "box": box_for({**last_in, "starred": starred}, rules, people, bool(last_mine)),
        "subject": last_in["subject"] or "(no subject)", "snippet": msgs[-1]["snippet"],
        "sender": last_in["sender"], "address": last_in["address"],
        "senders": list(dict.fromkeys(m["sender"] for m in msgs if not m["mine"]))[-3:],
        "at": msgs[-1]["sent_at"], "count": len(msgs), "unread": any(m["unread"] for m in msgs), "starred": starred,
        "answered": bool(last_mine) and last_mine >= last_in["sent_at"], "unsubscribe": last_in["unsubscribe"] or None,
    }


def _address(account: str) -> str:
    return kv_get(gdrive.key("gmail_address", account)) or gdrive.email_of(account)


def view() -> dict:
    """The Email page: each place's conversations, what's dealt with, and the summary at the top."""
    from . import left, nudges, offers, summary

    if not granted():
        return {"granted": False, "can_act": False}
    as_of = version()
    found, pending = threads()
    sections = {b: [t for t in found if t["box"] == b and not t["later"] and not t["nudged"]] for b in BOXES}
    sections["promo"] = offers.with_offers(sections["promo"])
    later = [t for t in found if t["later"] and not t["until"]]
    away = sorted((t for t in found if t["until"]), key=lambda t: t["until"])
    dealt = [t for t in found if t["dealt_with"]]
    keep = accounts()
    addresses = [_address(a) for a in keep]
    errors = [_error(a) for a in keep]
    errors = [{**e, "text": f"{address}: {e['text']}"} if len(keep) > 1 else e
              for e, address in zip(errors, addresses) if e]
    return {
        "granted": True, "version": as_of, "can_act": any(_can_act(a) for a in keep),
        "address": addresses[0] if addresses else None, "addresses": addresses,
        "refreshed_at": refreshed_at(), "refreshing": refreshing(), "pending": pending,
        "error": errors[0] if errors else None,
        "summary": summary.current(found),
        "later": later, "away": away, "nudges": nudges.listing(keep), **sections,
        "dealt_with": {"threads": len(dealt), **{b: sum(t["box"] == b for t in dealt) for b in BOXES},
                       "older": sum(int(kv_get(gdrive.key("mail_older_read", a)) or 0) for a in keep)},
        "undo": (kv_get(UNDO_KEY) or "[]") != "[]",
        "left": left.counts(),
        # With several accounts the page can show one at a time: each with its own summary and older read mail.
        "accounts": [{"id": a or "main", "address": address, "label": gdrive.label_of(a),
                      "summary": summary.current([t for t in found if t["account_id"] == (a or "main")]),
                      "older": int(kv_get(gdrive.key("mail_older_read", a)) or 0)}
                     for a, address in zip(keep, addresses)] if len(keep) > 1 else [],
    }


def _error(account: str) -> dict | None:
    """What went wrong the last time an account's inbox was read. Notes made from email once kept their errors in the
    same place, as plain text; one of those isn't this page's to show."""
    try:
        found = json.loads(kv_get(gdrive.key("mail_error", account)) or "null")
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


# ---------- acting on mail ----------


class NeedsPermission(Exception):
    """The account was connected without letting Harbour change mail."""


def _check() -> None:
    if not can_act():
        who = "Google" if gdrive.current() in gdrive.account_ids() else mailboxes.current().name
        raise NeedsPermission(f"Reconnect {who} to let Harbour archive and reply. Your mail stays as it is until then.")


def _inbox_ids(thread_ids: set[str]) -> dict[str, list[str]]:
    """Every message of these conversations still in the inbox, older ones outside the window included, by
    account."""
    if not thread_ids:
        return {}
    found: dict[str, list[str]] = {}
    with connect() as c:
        marks = placeholders(thread_ids)
        for r in c.execute(
                f"""SELECT id, account FROM mail_inbox WHERE thread_id IN ({marks})
                    UNION SELECT id, account FROM mail_older WHERE thread_id IN ({marks})""", [*thread_ids, *thread_ids]):
            found.setdefault(r["account"], []).append(r["id"])
    return found


def _kv_list(c, key: str) -> list[dict]:
    row = c.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else []


def _kv_save(c, key: str, value: list[dict]) -> None:
    c.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
              (key, json.dumps(value)))


def _recently_archived(c) -> set[str]:
    cutoff = (datetime.now(UTC) - ARCHIVED_FOR).isoformat()
    return {i for batch in _kv_list(c, ARCHIVED_KEY) if batch["at"] > cutoff for i in batch["ids"]}


def _remember_archived(c, ids: list[str]) -> None:
    cutoff = (datetime.now(UTC) - ARCHIVED_FOR).isoformat()
    _kv_save(c, ARCHIVED_KEY, [b for b in _kv_list(c, ARCHIVED_KEY) if b["at"] > cutoff]
             + [{"at": datetime.now(UTC).isoformat(), "ids": ids}])


def _forget_archived(c, back: set[str]) -> None:
    _kv_save(c, ARCHIVED_KEY, [{**b, "ids": [i for i in b["ids"] if i not in back]} for b in _kv_list(c, ARCHIVED_KEY)])


def forget_archived(back: set[str]) -> None:
    """Let messages put back in the inbox show again at once."""
    with transaction() as c:
        _forget_archived(c, back)


def _to_move(thread_ids: set[str], label: str) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Every message of these conversations that goes with them to the trash or spam, by account, and which of those
    Gmail has in the inbox. Your own replies, and any you are still
    writing, go to the trash with the rest, but aren't spam. Messages there already
    stay out of it, so that Undo doesn't bring them back too."""
    found: dict[str, list[str]] = {}
    in_inbox: dict[str, list[str]] = {}
    for thread_id in thread_ids:
        account = account_of_thread(thread_id)
        with gdrive.using(account):
            messages = mailboxes.current().conversation(thread_id, marks=True)
        for m in messages:
            labels = m.get("labelIds") or []
            if label not in labels and (label == "TRASH" or not {"SENT", "DRAFT"} & set(labels)):
                found.setdefault(account, []).append(m["id"])
                if "INBOX" in labels:
                    in_inbox.setdefault(account, []).append(m["id"])
    return found, in_inbox


def archive(thread_ids: list[str], older: bool = False, only: str | None = None, undoable: bool = True,
            batch: str | None = None, label: str | None = None) -> int:
    """Take conversations out of the inbox (and, with `older`, read mail past the window), in whichever account
    each is in. `only` keeps the older mail to one account ("main" or an account's id), the one the page shows.
    Returns how many messages left the inbox. Undo puts them back, unless Harbour did this on its own (`undoable`);
    archives sharing a `batch` are put back together. With `label` ("TRASH" or "SPAM") the whole conversations go
    there, in the inbox or not. When it fails, what wasn't archived shows again, and asking again archives it."""
    wanted = set(thread_ids)
    _pick_up_cut_short(wanted)
    by_account = _inbox_ids(wanted) if wanted else {}
    moving: dict[str, list[str]] = {}
    failed: Exception | None = None
    not_listed: Exception | None = None
    if label:
        moving, by_account = _to_move(wanted, label)
    if older:
        kept = _kept_later()
        for account in accounts():
            if only is not None and (account or "main") != only:
                continue
            try:
                with gdrive.using(account):
                    if can_act():
                        by_account.setdefault(account, []).extend(
                            m["id"] for m in mailboxes.current().older_read(WINDOW_DAYS) if m["threadId"] not in kept)
            except (gdrive.DriveError, requests.RequestException) as e:
                # The other accounts' mail goes all the same.
                not_listed = e
    by_account = {a: list(dict.fromkeys(ids)) for a, ids in by_account.items() if ids}
    for account in moving:
        by_account.setdefault(account, [])
    for account in by_account:
        with gdrive.using(account):
            _check()
    if not by_account:
        if not_listed:
            raise not_listed
        return 0
    every = [i for ids in by_account.values() for i in ids]
    # Taken off the page before Gmail is asked, so neither the page nor a refresh running meanwhile shows them again.
    attempt = uuid4().hex
    with transaction() as c:
        rows = _snapshot(c, by_account, wanted)
        _remember_archived(c, every)
        _kv_save(c, UNDER_WAY_KEY, _under_way(c) + [
            {"id": attempt, "at": datetime.now(UTC).isoformat(), "threads": list(wanted), "ids": every, "rows": rows}])
        c.executemany("DELETE FROM mail_inbox WHERE id = ?", [(i,) for i in every])
        c.executemany("DELETE FROM mail_older WHERE id = ?", [(i,) for i in every])
    done: dict[str, list[str]] = {}
    went: dict[str, list[str]] = {}
    was: dict[str, dict[str, str]] = {}
    for account, ids in by_account.items():
        going = moving.get(account, []) if label else ids
        try:
            with gdrive.using(account):
                was[account] = mailboxes.current().move(going, PLACES[label] if label else "archive")
            done[account], went[account] = ids, moving.get(account, [])
        except mailboxes.PartlyMoved as e:
            failed, was[account] = e.why, e.was
            if e.was:
                done[account], went[account] = [i for i in ids if i in e.was], [i for i in moving.get(account, []) if i in e.was]
        except Exception as e:
            failed = e
    with transaction() as c:
        under_way = _under_way(c)
        _kv_save(c, UNDER_WAY_KEY, [u for u in under_way if u["id"] != attempt])
        # Asked again meanwhile, that later attempt answers for these messages.
        ours = any(u["id"] == attempt for u in under_way)
        if failed and ours:
            for account, ids in by_account.items():
                gone = set(done.get(account, []))
                if back := set(ids) - gone:
                    _forget_archived(c, back)
                    _put_rows(c, rows, account, but=gone)
        elif not failed:
            c.executemany("UPDATE mail_threads SET later = 0 WHERE thread_id = ?", [(t,) for t in wanted])
    if undoable and done:
        _remember_undo(done, rows, batch, {a: ids for a, ids in went.items() if a in moving}, label, was)
    if failed:
        # Part of it may have reached Gmail before it failed.
        queue_refresh()
        raise failed
    if not_listed:
        raise not_listed
    if older:
        for account in done:
            kv_set(gdrive.key("mail_older_read", account), "0")
    return sum(len(ids) for ids in done.values())


def _under_way(c) -> list[dict]:
    cutoff = (datetime.now(UTC) - UNDER_WAY_FOR).isoformat()
    return [u for u in _kv_list(c, UNDER_WAY_KEY) if u["at"] > cutoff]


def _pick_up_cut_short(threads: set[str]) -> None:
    """Asked again for an archive that never finished, such as when Harbour restarted during it: its messages are
    off the page but perhaps still in Gmail's inbox, so put them back on it to be archived like any others."""
    with transaction() as c:
        kept = _under_way(c)
        cut_short = [u for u in kept if threads & set(u["threads"])]
        if not cut_short:
            return
        for u in cut_short:
            _forget_archived(c, set(u["ids"]))
            _put_rows(c, u["rows"])
        _kv_save(c, UNDER_WAY_KEY, [u for u in kept if u not in cut_short])


def _snapshot(c, by_account: dict[str, list[str]], threads: set[str]) -> dict:
    """What the page's copy of the inbox holds about messages about to be archived, so undo can show them at once."""
    ids = json.dumps([i for found in by_account.values() for i in found])

    def rows(sql: str, given: str = ids) -> list[list]:
        return [list(r) for r in c.execute(sql, (given,))]

    return {
        "inbox": rows("SELECT id, thread_id, unread, starred, account FROM mail_inbox WHERE id IN (SELECT value FROM json_each(?))"),
        "older": rows("SELECT id, thread_id, account FROM mail_older WHERE id IN (SELECT value FROM json_each(?))"),
        "attached": rows("SELECT id, account FROM mail_attached WHERE id IN (SELECT value FROM json_each(?))"),
        "later": rows("""SELECT thread_id, later_at, until FROM mail_threads
                         WHERE later = 1 AND thread_id IN (SELECT value FROM json_each(?))""", json.dumps(sorted(threads))),
    }


def _put_rows(c, rows: dict, account: str | None = None, but: set[str] = frozenset()) -> None:
    """Show messages from a snapshot again: all of them, or one account's, but not those archived since."""
    def keep(kind: str) -> list[list]:
        return [r for r in rows[kind] if r[0] not in but and account in (None, r[-1])]

    c.executemany("INSERT OR IGNORE INTO mail_inbox (id, thread_id, unread, starred, account) VALUES (?, ?, ?, ?, ?)",
                  keep("inbox"))
    c.executemany("INSERT OR IGNORE INTO mail_older (id, thread_id, account) VALUES (?, ?, ?)", keep("older"))
    c.executemany("INSERT OR IGNORE INTO mail_attached (id, account) VALUES (?, ?)", keep("attached"))


def _remember_undo(done: dict[str, list[str]], rows: dict, batch: str | None, moved: dict[str, list[str]],
                   label: str | None, was: dict[str, dict[str, str]]) -> None:
    """Keep what an archive took, for Undo, with what was `moved` under a `label`, and where each message `was`, for
    the mailboxes that need telling. Archives with the same `batch`
    share one notification on the page, so they are undone together; any other archive is left as it is."""
    with transaction() as c:
        kept = _kv_list(c, UNDO_KEY)
        same = next((b for b in kept if batch and b["batch"] == batch), None)
        if same:
            kept.remove(same)
            done = {a: list(dict.fromkeys(same["by_account"].get(a, []) + done.get(a, [])))
                    for a in {**same["by_account"], **done}}
            rows = {k: same["rows"][k] + rows[k] for k in rows}
            before = same.get("moved") or {}
            moved = {a: before.get(a, []) + moved.get(a, []) for a in {**before, **moved}}
            label = label or same.get("label")
            # Where a message was to begin with, if it moved twice.
            earlier = same.get("was") or {}
            was = {a: {**was.get(a, {}), **earlier.get(a, {})} for a in {**earlier, **was}}
        kept.append({"batch": batch or uuid4().hex, "by_account": done, "rows": rows, "moved": moved, "label": label,
                     "was": {a: places for a, places in was.items() if places}})
        _kv_save(c, UNDO_KEY, kept[-UNDO_KEPT:])


def archive_dealt_with(older: bool, only: str | None = None) -> int:
    found, _ = threads()
    return archive([t["id"] for t in found if t["dealt_with"] and only in (None, t["account_id"])],
                   older=older, only=only)


def undo(batch: str | None = None) -> int:
    """Put back the archives of one `batch`, or the last archive. Returns how many messages came back. They show
    again at once, without waiting for Gmail to be read."""
    kept = json.loads(kv_get(UNDO_KEY) or "[]")
    last = next((b for b in reversed(kept) if batch in (None, b["batch"])), None)
    if not last:
        return 0
    # What each account put back, in the inbox and in all.
    back: set[str] = set()
    count = 0
    failed: dict[str, Exception] = {}
    for account, ids in last["by_account"].items():
        moved = (last.get("moved") or {}).get(account, [])
        try:
            with gdrive.using(account):
                _check()
                restored = mailboxes.current().put_back(moved, PLACES.get(last.get("label"), last.get("label")), ids,
                                                        (last.get("was") or {}).get(account, {}))
        except mailboxes.PartlyMoved as e:
            # What did come back shows again.
            failed[account] = e.why
            restored = set(e.was)
        except Exception as e:
            # The other accounts' mail comes back all the same, and this one's can be asked for again.
            failed[account] = e
            continue
        # Mail that has been moved again since stays where it was put.
        here = ids if restored is None else [i for i in ids if i in restored]
        back.update(here)
        count += len(here) or len(moved if restored is None else [i for i in moved if i in restored])
    if failed and len(failed) == len(last["by_account"]) and not back:
        raise next(iter(failed.values()))
    # Only what was really archived: with several accounts, one may have failed.
    rows = {**last["rows"], **{k: [r for r in last["rows"][k] if r[0] in back] for k in ("inbox", "older", "attached")}}
    if failed or len(back) < sum(map(len, last["by_account"].values())):
        threads_back = {r[1] for k in ("inbox", "older") for r in rows[k]}
        rows["later"] = [r for r in rows["later"] if r[0] in threads_back]
    cutoff = (datetime.now(UTC) - ARCHIVED_FOR).isoformat()
    with transaction() as c:
        _kv_save(c, UNDO_KEY, [b for b in _kv_list(c, UNDO_KEY) if b["batch"] != last["batch"]]
                 + ([{**last, "by_account": {a: last["by_account"][a] for a in failed}}] if failed else []))
        _forget_archived(c, back)
        _kv_save(c, PUT_BACK_KEY, [b for b in _kv_list(c, PUT_BACK_KEY) if b["at"] > cutoff]
                 + [{"at": datetime.now(UTC).isoformat(), "rows": rows}])
        _put_rows(c, rows)
        # One archived before mail could be kept until a day has no day.
        c.executemany("""INSERT INTO mail_threads (thread_id, later, later_at, until) VALUES (?, 1, ?, ?)
                         ON CONFLICT(thread_id) DO UPDATE SET later = 1, later_at = excluded.later_at, until = excluded.until""",
                      [(*r, None)[:3] for r in rows["later"]])
    queue_refresh()
    if failed:
        raise next(iter(failed.values()))
    return count


def mark_read(thread_id: str, read: bool = True) -> None:
    with gdrive.using(account_of_thread(thread_id)):
        _mark_read(thread_id, read)


def _mark_read(thread_id: str, read: bool) -> None:
    _check()
    with connect() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM mail_inbox WHERE thread_id = ?", (thread_id,))]
    if not ids:
        # Not in the inbox: opened from a search, or from another place.
        from . import browse

        found = [m["id"] for m in browse.shown(browse._messages(thread_id))]
        return mailboxes.current().mark(found if read else found[-1:], read=read)
    mailboxes.current().mark(ids, read=read)
    with transaction() as c:
        c.execute("UPDATE mail_inbox SET unread = ? WHERE thread_id = ?", (int(not read), thread_id))


def kept_later(thread_id: str) -> dict:
    """Whether a conversation is kept for later, and the day it was kept until."""
    with connect() as c:
        r = c.execute("SELECT until FROM mail_threads WHERE thread_id = ? AND later = 1", (thread_id,)).fetchone()
    return {"later": r is not None, "until": r["until"] if r and r["until"] and r["until"] > now() else None}


def set_later(thread_id: str, later: bool, until: str | None = None) -> None:
    """Keep a conversation to reply to later, in sight, or with `until` out of the way until then."""
    with transaction() as c:
        c.execute("""INSERT INTO mail_threads (thread_id, later, later_at, until) VALUES (?, ?, ?, ?)
                     ON CONFLICT(thread_id) DO UPDATE SET later = excluded.later, later_at = excluded.later_at,
                         until = excluded.until""",
                  (thread_id, int(later), now() if later else None, until if later else None))


def set_box(address: str, box: str | None) -> None:
    """Send a sender's mail (or a whole domain's, as "@example.com") to a place from now on, or let Harbour decide."""
    address = address.strip().lower()
    with transaction() as c:
        if box is None:
            c.execute("DELETE FROM mail_senders WHERE address = ?", (address,))
        else:
            c.execute("""INSERT INTO mail_senders (address, box, updated_at) VALUES (?, ?, ?)
                         ON CONFLICT(address) DO UPDATE SET box = excluded.box, updated_at = excluded.updated_at""",
                      (address, box, now()))
