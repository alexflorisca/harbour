"""Every conversation with one person, for under their details on the Contacts page.

The inbox copy only holds the last few weeks, so this reads Harbour's search index of Gmail instead, which reaches
back as far as Gmail was read in and knows who each email was from and to. Opening one reads it from Gmail as usual.
"""

import json
import re
from collections.abc import Collection

from app import contacts, gmail_index
from app.db import connect, placeholders

PAGE = 100
SNIPPET = 160


def _snippet(text: str | None) -> str:
    """The start of an email's own words, past the From and To lines kept with its text."""
    lines = (text or "").splitlines()
    while lines and (re.match(r"(From|To): ", lines[0]) or not lines[0].strip()):
        lines.pop(0)
    return re.sub(r"\s+", " ", " ".join(lines)).strip()[:SNIPPET]


def conversations(addresses: list[str], skip: int = 0, limit: int | None = None, between: int = 1,
                  leave_out: Collection[str] = ()) -> list[dict]:
    """Conversations that any of these addresses wrote in or was sent, newest first, shaped like the inbox's
    rows. `skip` leaves out that many of the newest, to carry on a list. `between` is how many of the
    addresses a conversation must have in it, and `leave_out` the ids of conversations to leave out."""
    addresses = sorted({a.strip().lower() for a in addresses if "@" in a})
    keep = gmail_index.accounts()
    if not addresses or not keep:
        return []
    who = placeholders(addresses)
    where = placeholders(keep)
    with connect() as c:
        rows = [dict(r) for r in c.execute(
            f"""WITH wanted AS (
                    SELECT g.thread_id, max(g.sent_at) AS last FROM gmail_addresses a
                    JOIN gmail_messages g ON g.id = a.message_id
                    WHERE a.address IN ({who}) AND g.account IN ({where})
                    AND g.thread_id NOT IN (SELECT value FROM json_each(?))
                    GROUP BY g.thread_id HAVING count(DISTINCT a.address) >= ? ORDER BY last DESC, g.thread_id LIMIT ? OFFSET ?)
                SELECT g.id, g.thread_id, g.sender, g.sent_at, g.account, i.title,
                       substr(untext(i.extracted_text), 1, 1200) AS text,
                       (SELECT a.address FROM gmail_addresses a WHERE a.message_id = g.id AND a.role = 'from') AS address,
                       EXISTS (SELECT 1 FROM gmail_attachments f WHERE f.message_id = g.id) AS files
                FROM gmail_messages g JOIN wanted w ON w.thread_id = g.thread_id
                LEFT JOIN items i ON i.id = g.item_id
                ORDER BY g.sent_at""", (*addresses, *keep, json.dumps([*leave_out]), between, limit or PAGE, skip))]
        threads = sorted({r["thread_id"] for r in rows})
        inbox = {r[0]: (r[1], r[2]) for r in c.execute(
            f"SELECT id, unread, starred FROM mail_inbox WHERE thread_id IN ({placeholders(threads)})",
            threads)} if threads else {}
    me = contacts.my_addresses()
    link = gmail_index.link_maker()
    by_thread: dict[str, list[dict]] = {}
    for r in rows:
        by_thread.setdefault(r["thread_id"], []).append(r)
    out = []
    for thread_id, msgs in by_thread.items():
        mine = [m for m in msgs if (m["address"] or "") in me]
        theirs = [m for m in msgs if m not in mine]
        last_in = theirs[-1] if theirs else msgs[-1]
        last = msgs[-1]
        flags = [inbox.get(m["id"]) for m in msgs]
        out.append({
            "id": thread_id, "box": "important",
            "subject": last_in["title"] or "(no subject)", "snippet": _snippet(last["text"]),
            "sender": last_in["sender"] or last_in["address"] or "", "address": last_in["address"] or "",
            "senders": list(dict.fromkeys(m["sender"] for m in theirs if m["sender"]))[-3:],
            "at": last["sent_at"], "count": len(msgs),
            "unread": any(f and f[0] for f in flags), "starred": any(f and f[1] for f in flags),
            "answered": bool(mine) and mine[-1]["sent_at"] >= last_in["sent_at"],
            "attachments": any(m["files"] for m in msgs), "later": False,
            "unsubscribe": None, "unsubscribed": False,
            "in_inbox": any(f is not None for f in flags),
            "link": link(thread_id, last["account"]),
            "account": None, "account_id": last["account"] or "main", "dealt_with": False,
        })
    out.sort(key=lambda t: t["at"], reverse=True)
    return out


def suggest(q: str, limit: int = 6) -> list[dict]:
    """People to write to whose name or address has a word starting with what's typed, most written to first."""
    q = " ".join(q.lower().split())
    if not q:
        return []
    found = {}
    for p in contacts.known():
        words = f" {p['name']} {' '.join(p['nicknames'])}".lower()
        for address in p["emails"]:
            if f" {q}" in words or address.lower().startswith(q) or f"@{q}" in address.lower():
                found.setdefault(address.lower(), (p["sent"], p["received"], {
                    "name": "" if p["name"].lower() == address.lower() else p["name"], "address": address}))
    return [x[2] for x in sorted(found.values(), key=lambda x: (-x[0], -x[1], x[2]["name"].lower()))[:limit]]
