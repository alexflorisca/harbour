"""Jobs that go back over what is already stored, after the rules for reading it changed or something new was added."""

import logging
from datetime import date, timedelta

from .. import email_dates, entities, gmail_attachments, items, receipts, renames
from ..article import CLIP_ATTR, reformat_evernote_clip
from ..contacts import my_addresses
from ..db import connect, day_of, placeholders, transaction
from ..gmail_attachments import body_of
from ..titles import needs_title, titles_available
from .registry import handler, once_per_version

log = logging.getLogger(__name__)


# Bump when how a note's HTML becomes its text changes, so notes it affects get their text again once at startup.
BODY_TEXT_VERSION = "2"


@handler("body_text_refresh")
@once_per_version("body_text_version", BODY_TEXT_VERSION)
def body_text_refresh(item_id: str | None, payload: dict) -> None:
    """A table row reads as one line rather than one line per cell (1), also when the HTML has line breaks between
    its tags, as imported Markdown and Evernote notes do (2). Only notes with tables change."""
    with connect() as c:
        ids = [r["id"] for r in c.execute(
            "SELECT id FROM items WHERE trashed_at IS NULL AND source NOT IN ('drive', 'gmail') AND body_html LIKE '%<td%'")]
    for start in range(0, len(ids), 200):
        with transaction() as c:
            for i in ids[start:start + 200]:
                row = c.execute("SELECT body_html, body_text FROM items WHERE id = ?", (i,)).fetchone()
                text = items.html_to_text(row["body_html"]) if row else None
                if row and text != row["body_text"]:
                    c.execute("UPDATE items SET body_text = ? WHERE id = ?", (text, i))
                    items.index_keywords(c, i)
    if ids:
        log.info("read the text of %d notes with tables again", len(ids))


@handler("mentions_recorded")
@once_per_version("mentions_version", "1")
def mentions_recorded(item_id: str | None, payload: dict) -> None:
    renames.record_all()


# Bump when the way imported Evernote web clips are laid out changes, so they are made again once at startup.
EVERNOTE_CLIPS_VERSION = "1"


@handler("evernote_clips_refresh")
@once_per_version("evernote_clips_version", EVERNOTE_CLIPS_VERSION)
def evernote_clips_refresh(item_id: str | None, payload: dict) -> None:
    """Lay out web clips imported from Evernote as Harbour's own clips are: the article with its layout, without
    the page's header, menus, sidebars and footer. The note as it was is kept as a revision, so it can be restored
    from its history. Notes edited in Harbour since they were imported are left alone."""
    with connect() as c:
        ids = [r["id"] for r in c.execute(
            "SELECT id FROM items WHERE source = 'evernote' AND trashed_at IS NULL AND edited_at IS NULL "
            "AND body_html LIKE '%style=%' AND body_html NOT LIKE ?", (f"%{CLIP_ATTR}=%",))]
    done = 0
    for i in ids:
        with connect() as c:
            row = c.execute("SELECT body_html FROM items WHERE id = ?", (i,)).fetchone()
        try:
            new = reformat_evernote_clip(row["body_html"]) if row else None
        except Exception:  # noqa: BLE001 - one odd note mustn't stop the rest
            log.exception("couldn't lay out the Evernote clip %s", i)
            continue
        if not new:
            continue
        with transaction() as c:
            now_row = c.execute("SELECT body_html FROM items WHERE id = ?", (i,)).fetchone()
            if not now_row or now_row["body_html"] != row["body_html"]:
                continue
            items.save_revision(c, i, force=True)
            c.execute("UPDATE items SET body_html = ?, body_text = ? WHERE id = ?", (new, items.html_to_text(new), i))
            items.index_keywords(c, i)
            items.queue_embed(c, i, priority=-1)
        done += 1
    log.info("laid out %d web clips imported from Evernote", done)


# Bump when the rules for reading emailed receipts change, so the receipts are made again once at startup.
RECEIPTS_VERSION = "3"


@handler("receipts_refresh")
@once_per_version("receipts_version", RECEIPTS_VERSION)
def receipts_refresh(item_id: str | None, payload: dict) -> None:
    if my_addresses():
        removed, made = receipts.rebuild_from_emails()
        log.info("remade emailed receipts: %d removed, %d made", removed, made)


# Bump when the rules for reminders found in emails change, so recent emails are re-read once at startup.
EMAIL_DATES_VERSION = "5"


@handler("email_dates_refresh")
@once_per_version("email_dates_version", EMAIL_DATES_VERSION)
def email_dates_refresh(item_id: str | None, payload: dict) -> None:
    since = (date.today() - timedelta(days=180)).isoformat()
    with connect() as c:
        ids = [r[0] for r in c.execute(
            """SELECT i.id FROM gmail_messages g JOIN items i ON i.id = g.item_id
               WHERE i.trashed_at IS NULL AND g.sent_at >= ? ORDER BY g.sent_at""", (since,))]
    # The texts are read 200 at a time, since months of email can be hundreds of megabytes.
    for start in range(0, len(ids), 200):
        batch = ids[start:start + 200]
        with transaction() as c:
            rows = c.execute(
                f"""SELECT i.id, i.title, untext(i.extracted_text) AS extracted_text, g.sender, g.sent_at FROM gmail_messages g
                    JOIN items i ON i.id = g.item_id WHERE i.id IN ({placeholders(batch)}) ORDER BY g.sent_at""",
                batch).fetchall()
            for r in rows:
                email_dates.refresh(c, r["id"], r["title"], body_of(c, r["id"], r["extracted_text"] or ""),
                                    date.fromisoformat(day_of(r["sent_at"])), r["sender"])
    log.info("re-read %d recent emails for reminders", len(ids))


@handler("title_backfill")
def title_backfill(item_id: str | None, payload: dict) -> None:
    """Title items that arrived untitled before automatic titles existed, such as "Untitled Note" from Evernote."""
    if not titles_available():
        return
    with connect() as c:
        rows = c.execute(
            "SELECT id, title, title_is_auto FROM items WHERE trashed_at IS NULL AND source NOT IN ('drive', 'gmail') "
            "AND (body_text != '' OR extracted_text != '')"
        ).fetchall()
        queued = {r["item_id"] for r in c.execute("SELECT item_id FROM jobs WHERE type = 'title' AND status = 'pending'")}
    todo = [r["id"] for r in rows if needs_title(r["title"], bool(r["title_is_auto"])) and r["id"] not in queued]
    with transaction() as c:
        for i in todo:
            items.enqueue(c, "title", i, priority=-1)
    if todo:
        log.info("queued titles for %d untitled items", len(todo))


@handler("entities_backfill")
def entities_backfill(item_id: str | None, payload: dict) -> None:
    """Read the people and things in items saved before this existed, or changed while it was off."""
    if n := entities.backfill():
        log.info("queued people and things for %d items", n)


@handler("gmail_attachments_backfill")
def gmail_attachments_backfill(item_id: str | None, payload: dict) -> None:
    gmail_attachments.backfill()
