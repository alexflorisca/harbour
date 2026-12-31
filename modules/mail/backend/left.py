"""Mailing lists you've left, and keeping them left.

Lists don't always stop: some ignore the request and some take days. Harbour watches for mail that comes from a list
after you left it and:

- takes it out of the inbox (archived, never deleted), and counts it so the Email page can say so
- leaves again, trying every way the list offers

Only the list you left: a company's other lists are never touched, as nobody asked to leave them. And only mailings:
orders, bookings, codes and anything a person wrote stay in the inbox, as does mail from a sender you've starred,
answered or sorted yourself.
"""

import json
from datetime import UTC, datetime, timedelta

from app import contacts, mailboxes
from app.db import connect, now, transaction
from app.importers import gdrive

from . import inbox, sorting

# A list gets this long to act on a request before Harbour asks again, and is asked this many times at most.
TRY_AGAIN = timedelta(days=3)
MAX_TRIES = 4
KEPT_IDS = 50
# The status of a list let back in.
ALLOWED = "allowed"
# Whether a list was left because someone asked. Harbour once left a company's other lists by itself too: those were
# remembered from the email that came, and first tried some time after it, or not yet.
ASKED = "(tries > 1 OR (tries = 1 AND (tried_at = '' OR julianday(tried_at) - julianday(at) < 1.0 / 1440)))"

# Services that send for many people or companies: someone leaving one newsletter there hasn't left the others.
SHARED = {
    "substack.com", "wordpress.com", "medium.com", "beehiiv.com", "ghost.io", "buttondown.email", "buttondown.com", "patreon.com",
    "kickstarter.com", "eventbrite.com", "eventbrite.co.uk", "meetup.com", "judge.me", "kajabimail.net", "mykajabi.com",
    "convertkit.com", "convertkit-mail.com", "convertkit-mail2.com", "kit.com", "mailchimpapp.com", "mcsv.net", "mailerlite.com",
    "sendgrid.net", "amazonses.com", "mailgun.org", "hubspotemail.net", "shopifyemail.com", "squarespace.com", "wixemails.com",
    "constantcontact.com", "ccsend.com", "activehosted.com", "sendinblue.com", "brevosend.com", "klaviyomail.com", "mailjet.com",
    "gumroad.com", "teachable.com", "thinkific.com", "podia.com", "circle.so", "mn.co", "tinyletter.com", "revue.email",
}
# Leaving here means one conversation or group, never everything they send.
ONE_THREAD = {"github.com", "gitlab.com", "bitbucket.org", "googlegroups.com", "groups.io", "atlassian.net"}
SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu", "ltd", "plc", "me", "nhs", "or", "ne", "gob", "asso"}


def domain(address: str) -> str:
    """The name an organisation registered: deliveroo.com for hello@updates.deliveroo.com."""
    parts = address.lower().rpartition("@")[2].split(".")
    if len(parts) > 3 and parts[-2:] == ["sch", "uk"]:
        return ".".join(parts[-4:])
    if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def shared(address: str) -> bool:
    d = domain(address)
    return d in SHARED or d in ONE_THREAD or d.split(".")[0] in contacts.PERSONAL_DOMAINS


def key(address: str, sender: str) -> str:
    """What a list is remembered by: its address, with its name too where one address sends for many."""
    address = address.lower()
    local = address.partition("@")[0]
    if shared(address) and (contacts.AUTOMATED.match(local) or sorting.NOTICE_SENDER.match(local)):
        return f"{address}|{' '.join(sender.lower().split())}"
    return address


def remember(address: str, sender: str, out: dict) -> None:
    """A list you've just left."""
    with transaction() as c:
        c.execute("""INSERT INTO mail_unsubscribed (address, sender, how, at, status, page, tries, tried_at, account)
                     VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                     ON CONFLICT(address) DO UPDATE SET sender = excluded.sender, how = excluded.how, at = excluded.at,
                         status = excluded.status, page = excluded.page, tries = 1, tried_at = excluded.tried_at,
                         pending = '', account = excluded.account, kept = 0, kept_at = '', kept_ids = '[]'""",
                  (key(address, sender), sender, out["how"], now(), out["status"], out["page"] or "", now(), gdrive.current()))
        # Where their mail used to go doesn't matter any more, and would keep it in.
        c.execute("DELETE FROM mail_senders WHERE address = ?", (address.lower(),))


def has_left(address: str, sender: str) -> bool:
    """Whether you've left the list that sends from this address."""
    with connect() as c:
        return bool(c.execute(f"SELECT 1 FROM mail_unsubscribed WHERE address = ? AND status != ? AND {ASKED}",
                              (key(address, sender), ALLOWED)).fetchone())


def waiting() -> list[dict]:
    """The lists to leave again in the account in effect, each with the message to leave by."""
    with connect() as c:
        return [dict(r) for r in c.execute(f"SELECT * FROM mail_unsubscribed WHERE pending != '' AND account = ? AND {ASKED}",
                                           (gdrive.current(),))]


def settle(list_key: str, out: dict | None) -> None:
    """How leaving again went; None when it couldn't be tried."""
    with transaction() as c:
        c.execute("UPDATE mail_unsubscribed SET pending = '' WHERE address = ?", (list_key,))
        if out:
            c.execute("""UPDATE mail_unsubscribed SET how = ?, status = ?, page = ?, tries = tries + 1, tried_at = ?
                         WHERE address = ?""", (out["how"], out["status"], out["page"] or "", now(), list_key))


def _mailing(m: dict) -> bool:
    labels = set(json.loads(m["labels"] or "[]"))
    # Some promotions only say how to leave in their own text.
    if not (m["unsubscribe"] or sorting.PROMOTIONS in labels) or "CATEGORY_FORUMS" in labels or domain(m["address"]) in ONE_THREAD:
        return False
    return sorting.kind_of(m) in sorting.MAILINGS


def keep_out() -> int:
    """Take mail from lists you've left out of the inbox of the account in effect, and queue leaving them again.
    Returns how many messages went."""
    from app.scheduler import queue_once

    if not inbox.can_act():
        return 0
    account = gdrive.current()
    with connect() as c:
        rows = {r["address"]: dict(r) for r in c.execute(f"SELECT * FROM mail_unsubscribed WHERE status != ? AND {ASKED}", (ALLOWED,))}
        if not rows:
            return 0
        came = [dict(r) for r in c.execute(
            """SELECT m.* FROM mail_messages m JOIN mail_inbox i ON i.id = m.id
               WHERE m.account = ? AND m.mine = 0 AND i.starred = 0 AND m.sent_at > ?
                 AND m.thread_id NOT IN (SELECT thread_id FROM mail_messages WHERE mine = 1)
                 AND m.thread_id NOT IN (SELECT thread_id FROM mail_threads WHERE later = 1)
               ORDER BY m.sent_at""", (account, min(r["at"] for r in rows.values())))]
        rules = {r["address"]: r["updated_at"] for r in c.execute("SELECT address, updated_at FROM mail_senders")}
        # Archiving takes a whole conversation, so one that also holds a starred email or someone else's stays.
        starred, senders = set(), {}
        for r in c.execute("""SELECT m.thread_id, m.address, m.sender, i.starred FROM mail_messages m
                              JOIN mail_inbox i ON i.id = m.id WHERE m.account = ?""", (account,)):
            senders.setdefault(r["thread_id"], set()).add(key(r["address"], r["sender"]))
            if r["starred"]:
                starred.add(r["thread_id"])
    going: dict[str, list[dict]] = {}
    for m in came:
        k = key(m["address"], m["sender"])
        by = rows.get(k)
        if not by or m["sent_at"] <= by["at"] or not _mailing(m):
            continue
        if m["thread_id"] in starred or senders[m["thread_id"]] != {k}:
            continue
        # A choice made for the sender since leaving stands.
        if max(rules.get(m["address"], ""), rules.get("@" + m["address"].rpartition("@")[2], "")) > by["at"]:
            continue
        going.setdefault(k, []).append(m)
    if not going:
        return 0
    inbox.archive([m["thread_id"] for ms in going.values() for m in ms], undoable=False)
    if _record_kept_out(account, going, rows):
        queue_once("mail_unsubscribe")
    return sum(map(len, going.values()))


def _record_kept_out(account: str, going: dict[str, list[dict]], rows: dict[str, dict]) -> bool:
    """Count the mail kept out of each list, and mark the lists worth leaving again. Whether there are any."""
    retry = (datetime.now(UTC) - TRY_AGAIN).isoformat(timespec="seconds")
    leaving = False
    with transaction() as c:
        for k, ms in going.items():
            r, latest = rows[k], ms[-1]
            ids = [*json.loads(r["kept_ids"]), *([account, m["id"]] for m in ms)][-KEPT_IDS:]
            c.execute("UPDATE mail_unsubscribed SET kept = kept + ?, kept_at = ?, kept_ids = ? WHERE address = ?",
                      (len(ms), now(), json.dumps(ids), k))
            if r["tries"] < MAX_TRIES and latest["sent_at"] > retry and (r["tried_at"] or r["at"]) < retry:
                c.execute("UPDATE mail_unsubscribed SET pending = ?, account = ? WHERE address = ?", (latest["id"], account, k))
                leaving = True
    return leaving


def lists() -> list[dict]:
    """Every list left, those that kept writing first. One Harbour left by itself is there while it has mail to put
    back, as "other"."""
    with connect() as c:
        rows = c.execute(f"""SELECT address, sender, at, page, kept, kept_at, CASE WHEN {ASKED} THEN status ELSE 'other' END AS status
                             FROM mail_unsubscribed WHERE status != ? AND (kept > 0 OR {ASKED})
                             ORDER BY kept_at DESC, at DESC""", (ALLOWED,)).fetchall()
    return [{"list": r["address"], "address": r["address"].partition("|")[0], "sender": r["sender"] or r["address"].partition("|")[0],
             "at": r["at"], "status": r["status"], "page": r["page"] or None, "kept": r["kept"], "kept_at": r["kept_at"] or None}
            for r in rows]


def counts() -> dict:
    with connect() as c:
        r = c.execute("SELECT count(*), coalesce(sum(kept), 0) FROM mail_unsubscribed "
                      f"WHERE status != ? AND {ASKED}", (ALLOWED,)).fetchone()
    return {"lists": r[0], "kept": r[1]}


def allow(list_key: str) -> int:
    """Let a list's mail in again, and put back what was kept out lately. Returns how many messages came back."""
    with connect() as c:
        r = c.execute("SELECT * FROM mail_unsubscribed WHERE address = ?", (list_key,)).fetchone()
    if not r:
        return 0
    kept = json.loads(r["kept_ids"])
    for account in {a for a, _ in kept} & set(inbox.accounts()):
        ids = [i for a, i in kept if a == account]
        with gdrive.using(account):
            inbox._check()
            try:
                mailboxes.current().put_back([], None, ids, dict.fromkeys(ids, ""))
            except mailboxes.PartlyMoved as e:
                raise e.why from e
        inbox.forget_archived(set(ids))
    with transaction() as c:
        c.execute("""UPDATE mail_unsubscribed SET status = ?, pending = '', kept = 0, kept_at = '', kept_ids = '[]'
                     WHERE address = ?""", (ALLOWED, list_key))
    inbox.queue_refresh()
    return len(kept)
