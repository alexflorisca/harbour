"""Alerts for emails that come back: ones nobody answered, and ones kept for later until a day."""

from datetime import datetime
from urllib.parse import urlencode

from app.alerts import Alert
from app.db import connect, placeholders

from . import inbox, nudges


def alerts() -> list[Alert]:
    accounts = inbox.accounts()
    if not accounts:
        return []
    # One still waiting isn't announced ahead: an answer may come, and only Gmail knows, on the day. It alerts from when
    # that was found out, since phones leave out what is over an hour old.
    unanswered = [Alert(f"nudge:{n['id']}:{n['at']}", f"No reply from {n['to']}", n["subject"], datetime.fromisoformat(n["due_at"]),
                        _page(n["id"]), kind="email") for n in nudges.listing(accounts) if n["due"]]
    with connect() as c:
        # Not one that somebody has written in since, which has come back already. The bare columns are the latest
        # message's, as SQLite has it with max().
        kept = c.execute(
            f"""SELECT t.thread_id, t.until, m.sender, m.subject, max(m.sent_at) AS latest
                FROM mail_threads t JOIN mail_messages m ON m.thread_id = t.thread_id AND m.mine = 0
                WHERE t.later = 1 AND t.until IS NOT NULL AND t.thread_id IN (SELECT thread_id FROM mail_inbox)
                  AND m.account IN ({placeholders(accounts)})
                GROUP BY t.thread_id HAVING latest <= t.later_at""", accounts).fetchall()
    return unanswered + [Alert(f"later:{r['thread_id']}:{r['until']}", f"Reply to {r['sender']}", r["subject"] or "(no subject)",
                               datetime.fromisoformat(r["until"]), _page(r["thread_id"]), kind="email") for r in kept]


def _page(thread_id: str) -> str:
    return "/email?" + urlencode({"open": thread_id})
