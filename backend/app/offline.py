"""What the apps keep on the device, to open at once and to read with no connection: recent and pinned notes in full."""

import hashlib

from . import items
from .db import connect

RECENT = 300
PINNED = 100
# Notes sent at a time, so the first download is several small answers rather than one large one.
BATCH = 40
# A note with more text than this (a scanned book, a long export) is left to open online.
LARGEST = 400_000


def notes(have: dict[str, str]) -> dict:
    """The ids of every note to keep, and in full the next few the device lacks or has an older version of."""
    with connect() as c:
        rows = c.execute(
            """WITH kept AS (
                 SELECT id FROM (SELECT id FROM items WHERE trashed_at IS NULL AND source NOT IN ('drive', 'gmail')
                                 ORDER BY updated_at DESC LIMIT ?)
                 UNION SELECT id FROM (SELECT id FROM items WHERE trashed_at IS NULL AND pinned = 1
                                       ORDER BY updated_at DESC LIMIT ?))
               SELECT i.id, i.updated_at, i.status, i.pinned, i.notebook_id, i.icon, length(i.summary) AS summary,
                      (SELECT group_concat(tag_id) FROM (SELECT tag_id FROM item_tags WHERE item_id = i.id ORDER BY tag_id)) AS tags,
                      (SELECT group_concat(id || done || due) FROM reminders WHERE item_id = i.id) AS reminders
               FROM items i JOIN kept USING (id)
               WHERE length(i.body_html) + length(i.extracted_text) <= ?
               ORDER BY i.updated_at DESC""", (RECENT, PINNED, LARGEST)).fetchall()
    versions = {r["id"]: hashlib.sha256(repr(tuple(r)).encode()).hexdigest()[:16] for r in rows}
    wanted = [i for i, version in versions.items() if have.get(i) != version]
    out = []
    for item_id in wanted[:BATCH]:
        try:
            out.append({"version": versions[item_id], "item": items.get_item(item_id)})
        except items.NotFound:  # Deleted since the list was made.
            continue
    return {"ids": list(versions), "notes": out, "more": len(wanted) > BATCH}
