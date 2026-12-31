"""Email: the Gmail inbox sorted into the people who matter, new senders, newsletters, offers and paper trail, with a
summary of what came in and one tap to archive everything that's been dealt with."""

from typing import TYPE_CHECKING

from app.mailboxes import LOOK_IN_SENT
from app.modules import Module

from . import drafts, exported, inbox, nudges, offers, unsubscribe, waiting
from .alerts import alerts
from .routes import routes
from .typed import typed

if TYPE_CHECKING:
    import sqlite3

SCHEMA = """
-- A light copy of the inbox's last few weeks, and your replies in those conversations. No bodies.
CREATE TABLE IF NOT EXISTS mail_messages (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    sender TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    reply_to TEXT NOT NULL DEFAULT '',
    to_line TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '',
    sent_at TEXT NOT NULL,
    labels TEXT NOT NULL DEFAULT '[]',
    bulk INTEGER NOT NULL DEFAULT 0,
    unsubscribe TEXT NOT NULL DEFAULT '',
    mine INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS mail_messages_thread ON mail_messages (thread_id);

-- Which of those messages are in the inbox now.
CREATE TABLE IF NOT EXISTS mail_inbox (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    unread INTEGER NOT NULL DEFAULT 0,
    starred INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS mail_inbox_thread ON mail_inbox (thread_id);

-- Inbox messages that carry files, rebuilt with each refresh.
CREATE TABLE IF NOT EXISTS mail_attached (
    id TEXT PRIMARY KEY
) WITHOUT ROWID;

-- Older mail still in the inbox, by conversation, so archiving a conversation takes all of it.
CREATE TABLE IF NOT EXISTS mail_older (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS mail_older_thread ON mail_older (thread_id);

-- Where a sender's mail goes, once someone has chosen. An address, or "@domain" for everyone there.
CREATE TABLE IF NOT EXISTS mail_senders (
    address TEXT PRIMARY KEY,
    box TEXT NOT NULL,
    updated_at TEXT NOT NULL
) WITHOUT ROWID;

-- Mailing lists left from Harbour, by sender (see left.key), and how.
CREATE TABLE IF NOT EXISTS mail_unsubscribed (
    address TEXT PRIMARY KEY,
    how TEXT NOT NULL,
    at TEXT NOT NULL
) WITHOUT ROWID;

-- Conversations kept to reply to later.
CREATE TABLE IF NOT EXISTS mail_threads (
    thread_id TEXT PRIMARY KEY,
    later INTEGER NOT NULL DEFAULT 0,
    later_at TEXT
) WITHOUT ROWID;

-- Emails sent with a reminder in case nobody answers. State: waiting; due (no answer came, so it's back on the page);
-- done (put away, kept a day for Undo). seen_to is how far the conversation's mail has been looked through.
CREATE TABLE IF NOT EXISTS mail_nudges (
    thread_id TEXT PRIMARY KEY,
    account TEXT NOT NULL DEFAULT '',
    sent_id TEXT NOT NULL,
    at TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'waiting',
    to_line TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    sent_at TEXT NOT NULL,
    seen_to TEXT NOT NULL DEFAULT '',
    done_at TEXT NOT NULL DEFAULT ''
) WITHOUT ROWID;

-- Whether someone is waiting for a reply, as the conversation stood when its latest message came (`at`). `said` is the
-- AI's word: yes, no or unsure; or why it wasn't asked: copied (not sent to you) or private. `person` is the person's
-- own word, yes or no, which wins; `checked` when they gave it while going over the AI's.
CREATE TABLE IF NOT EXISTS mail_waiting (
    thread_id TEXT PRIMARY KEY,
    at TEXT NOT NULL,
    said TEXT NOT NULL DEFAULT '',
    about TEXT NOT NULL DEFAULT '',
    person TEXT NOT NULL DEFAULT '',
    checked INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;

-- What a promotion has on offer, as the conversation stood when its latest message came (`at`). `said`: saves (money, or
-- something free); shows (products or news, at the usual price); unsure; or private, not shown to the AI. `offer` is it in
-- a few words, and `ends` its last day.
CREATE TABLE IF NOT EXISTS mail_offers (
    thread_id TEXT PRIMARY KEY,
    at TEXT NOT NULL,
    said TEXT NOT NULL DEFAULT '',
    offer TEXT NOT NULL DEFAULT '',
    ends TEXT NOT NULL DEFAULT ''
) WITHOUT ROWID;

-- New emails being written. People are lists of {name, address}. Status: draft; waiting (sent, but can still be
-- taken back); sending; failed, with why in error; discarded, kept a day.
CREATE TABLE IF NOT EXISTS mail_drafts (
    id TEXT PRIMARY KEY,
    account TEXT NOT NULL DEFAULT '',
    to_people TEXT NOT NULL DEFAULT '[]',
    cc_people TEXT NOT NULL DEFAULT '[]',
    bcc_people TEXT NOT NULL DEFAULT '[]',
    subject TEXT NOT NULL DEFAULT '',
    html TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft',
    error TEXT NOT NULL DEFAULT '',
    -- Which press of Send the queued job belongs to, so one taken back never goes out.
    token TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) WITHOUT ROWID;

-- Their files, kept in the library's mail-drafts folder until the email is sent.
CREATE TABLE IF NOT EXISTS mail_draft_files (
    id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL,
    name TEXT NOT NULL,
    mime TEXT NOT NULL DEFAULT '',
    size INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS mail_draft_files_draft ON mail_draft_files (draft_id);
"""

# Which Google account each row came from, '' for the main one.
ACCOUNT = {"account": "TEXT NOT NULL DEFAULT ''"}

LEFT = {
    "sender": "TEXT NOT NULL DEFAULT ''",
    "status": "TEXT NOT NULL DEFAULT 'done'",
    # Where to finish by hand, when nothing confirmed it.
    "page": "TEXT NOT NULL DEFAULT ''",
    "tries": "INTEGER NOT NULL DEFAULT 1",
    "tried_at": "TEXT NOT NULL DEFAULT ''",
    # A message that came since, to leave by.
    "pending": "TEXT NOT NULL DEFAULT ''",
    "account": "TEXT NOT NULL DEFAULT ''",
    # Mail kept out of the inbox since: how many, when last, and the latest ones, to put back.
    "kept": "INTEGER NOT NULL DEFAULT 0",
    "kept_at": "TEXT NOT NULL DEFAULT ''",
    "kept_ids": "TEXT NOT NULL DEFAULT '[]'",
}


def tick() -> bool:
    drafts.forget_discarded()
    nudges.forget_done()
    return inbox.tick()


def upgrade(conn: "sqlite3.Connection") -> None:
    """The first table of senders' places allowed only the places there were then."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'mail_senders'").fetchone()
    if "CHECK" not in row[0]:
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("ALTER TABLE mail_senders RENAME TO mail_senders_old")
        conn.execute("CREATE TABLE mail_senders (address TEXT PRIMARY KEY, box TEXT NOT NULL, updated_at TEXT NOT NULL) WITHOUT ROWID")
        conn.execute("INSERT INTO mail_senders SELECT address, box, updated_at FROM mail_senders_old")
        conn.execute("DROP TABLE mail_senders_old")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def forget_unsent(conn: "sqlite3.Connection") -> None:
    """Emails on their way become drafts to check, and archives and unsubscribes under way are dropped."""
    conn.execute("DELETE FROM jobs WHERE type IN ('mail_send', 'mail_unsubscribe')")
    conn.execute("UPDATE mail_drafts SET status = 'failed', error = ? WHERE status IN ('waiting', 'sending')",
                 ("It was being sent when this backup was made. " + LOOK_IN_SENT,))
    conn.execute("UPDATE mail_unsubscribed SET pending = ''")
    conn.execute("DELETE FROM kv WHERE key = ?", (inbox.UNDER_WAY_KEY,))


def joined(c: "sqlite3.Connection", thread: str, into: str) -> None:
    """A conversation turned out to be part of another: what is kept about it goes there."""
    for table in ("mail_messages", "mail_inbox", "mail_older"):
        c.execute(f"UPDATE {table} SET thread_id = ? WHERE thread_id = ?", (into, thread))
    # Kept for later if either was.
    c.execute("""INSERT INTO mail_threads (thread_id, later, later_at, until)
                 SELECT ?, later, later_at, until FROM mail_threads WHERE thread_id = ?
                 ON CONFLICT(thread_id) DO UPDATE SET later = 1, later_at = excluded.later_at, until = excluded.until
                 WHERE excluded.later = 1 AND mail_threads.later = 0""", (into, thread))
    c.execute("DELETE FROM mail_threads WHERE thread_id = ?", (thread,))
    # A reminder still to come isn't lost to one that's over.
    c.execute("""DELETE FROM mail_nudges WHERE thread_id = ? AND state = 'done'
                 AND EXISTS (SELECT 1 FROM mail_nudges WHERE thread_id = ? AND state != 'done')""", (into, thread))
    for table in ("mail_nudges", "mail_waiting", "mail_offers"):
        c.execute(f"UPDATE OR IGNORE {table} SET thread_id = ? WHERE thread_id = ?", (into, thread))
        c.execute(f"DELETE FROM {table} WHERE thread_id = ?", (thread,))


module = Module(
    name="mail",
    optional=True,
    routes=routes,
    schema=SCHEMA,
    upgrade=upgrade,
    columns={"mail_messages": ACCOUNT, "mail_inbox": ACCOUNT, "mail_attached": ACCOUNT, "mail_older": ACCOUNT,
             "mail_unsubscribed": LEFT,
             # When mail kept for later comes back. Without a day it stays in sight.
             "mail_threads": {"until": "TEXT"},
             # When to be reminded, once it's sent, if nobody answers.
             "mail_drafts": {"nudge_at": "TEXT"},
             # When it was found that nobody had answered, which is late when the computer was asleep.
             "mail_nudges": {"due_at": "TEXT NOT NULL DEFAULT ''"}},
    jobs={"mail_refresh": inbox.refresh_job, "mail_unsubscribe": unsubscribe.job,
          "mail_send": drafts.send_job, "mail_nudges": nudges.look, "mail_waiting": waiting.judge,
          "mail_offers": offers.read_new},
    tick=tick,
    watch=inbox.watch,
    new_mail=inbox.new_mail,
    forget_unsent=forget_unsent,
    mail_joined=joined,
    alerts=alerts,
    exports=exported.part,
    typed=typed,
)
