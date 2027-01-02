"""Listing and searching items: what a list is limited to and sorted by, and the rows it shows. The search itself is
in search/; storing and changing items is in items.py."""

import re
import sqlite3

from . import embeddings, receipts, rerank
from .db import connect, placeholders
from .items import _previews, list_preview
from .search import ranking
from .search.filters import ITEM_COLUMNS, ITEM_JOINS, SORTS, Filters
from .search.fts import is_exclusion
from .search.query import ParsedQuery, parse
from .search.snippets import HIT_END, HIT_START
from .search.spelling import corrected, corrected_text, quoted
from .search.vocabulary import common_word


def list_items(
    *, q: str | None = None, kind: str | None = None, notebook_id: str | None = None, tag: str | None = None,
    trashed: bool = False, pinned: bool | None = None, source: str | None = None, limit: int = 50, offset: int = 0,
    semantic: bool | None = None, sort: str | None = None, pinned_first: bool = True,
    latest_mail: bool = False,
) -> dict:
    """List or search items. Searches combine keyword and meaning matches unless `semantic` is False.

    `kind` may list several, comma-separated. `source` "local" leaves out indexed Drive files and emails.
    `sort` is "updated" (the default when browsing), "created", "oldest" or "title"; searches default to relevance
    and otherwise sort their matches that way. `latest_mail` puts the emails a search finds newest first, for a
    list someone reads; Ask and AI agents want the best matches instead."""
    parsed = parse(q) if q else ParsedQuery(text="")
    text = parsed.text
    terms = re.findall(r'"[^"]+"|\S+', text)
    if all(is_exclusion(t) for t in terms):
        # Only exclusions: everything but those, as a list rather than a search.
        text = ""
    pinned = pinned if pinned is not None else parsed.pinned
    filters = _filters(parsed, searching=bool(text), kind=kind or parsed.kind, notebook_id=notebook_id,
                       tag=tag or parsed.tag, source=source or parsed.source, pinned=pinned, trashed=trashed)
    filters.add_required_words(terms, parsed.any_terms)
    fixes: dict[str, list[str]] = {}
    respelt = None
    pending = False
    with connect() as c:
        if text:
            fixes, match = corrected(text, parsed.any_terms)
            respelt = corrected_text(text, fixes) if fixes else None
            wanted = ranking.understand(text, respelt or text, match, fixes, parsed.any_terms,
                                        semantic is not False and embeddings.semantic_available())
            # The first search after a start or a long pause would wait a second or two for the model and index to
            # load. It gets keyword results at once instead, and the list asks again once they're ready.
            if wanted.semantic and not embeddings.ready():
                embeddings.wake()
                rerank.wake()
                wanted.semantic, pending = False, True
            rows = ranking.search(c, wanted, filters, limit, offset, sort=sort if sort in SORTS else None,
                                  latest_mail=latest_mail)
        else:
            order = SORTS.get(sort or "updated", SORTS["updated"])[0]
            rows = c.execute(
                f"""SELECT {ITEM_COLUMNS}, NULL AS snippet, NULL AS match
                    FROM items i {ITEM_JOINS}
                    WHERE {filters.sql}
                    ORDER BY {"i.pinned DESC, " if pinned_first else ""}{order}
                    LIMIT ? OFFSET ?""", (*filters.params, limit, offset)).fetchall()
        return {"items": _list_rows(c, rows), "hit_markers": [HIT_START, HIT_END],
                "corrected": respelt, "meaning_pending": pending,
                "uncorrected": quoted(q, fixes) if fixes else None,
                "understood": [{"label": label, "without": without} for label, without in parsed.understood]}


def _filters(parsed: ParsedQuery, *, searching: bool, kind: str | None, notebook_id: str | None, tag: str | None,
             source: str | None, pinned: bool | None, trashed: bool) -> Filters:
    filters = Filters(trashed)
    if source == "local":
        filters.add("i.source NOT IN ('drive', 'gmail')")
    elif source:
        filters.add("i.source = ?", source)
    elif not (searching or pinned or notebook_id or tag or trashed or parsed.has_filters):
        # Indexed Drive files and emails can number in the tens of thousands; they show up in search (and Drive
        # files in the Drive browser), and in plain lists only once pinned, tagged or filed in a notebook.
        filters.add("i.source NOT IN ('drive', 'gmail')")
    if kind:
        filters.add_kinds(kind.split(","))
    if notebook_id:
        filters.add("i.notebook_id = ?", notebook_id)
    if pinned is not None:
        # A literal, not a parameter, so SQLite can use the index of pinned items.
        filters.add(f"i.pinned = {int(bool(pinned))}")
    if tag:
        filters.add_tag(tag)
    filters.add_operators(parsed)
    return filters


def wake() -> None:
    """Run a small keyword search. After a quiet minute the first one takes several times as long as the next."""
    if word := common_word():
        list_items(q=word, limit=5, semantic=False)


def _list_rows(c: sqlite3.Connection, rows: list) -> list[dict]:
    """List rows with their tags and first file, fetched for all rows in two queries."""
    out = [dict(r) for r in rows]
    if not out:
        return out
    ids = [d["id"] for d in out]
    marks = placeholders(ids)
    tags: dict[str, list[str]] = {}
    for r in c.execute(f"SELECT it.item_id, t.name FROM item_tags it JOIN tags t ON t.id = it.tag_id "
                       f"WHERE it.item_id IN ({marks}) ORDER BY t.name", ids):
        tags.setdefault(r[0], []).append(r[1])
    # SQLite returns the other columns from the row that has the MIN.
    files = {r["item_id"]: r for r in c.execute(
        f"SELECT item_id, id, mime, MIN(created_at) FROM files WHERE role = 'original' AND item_id IN ({marks}) "
        f"GROUP BY item_id", ids)}
    links = None
    shapes = _previews()
    receipt_ids = [i for i in ids if receipts.TAG in tags.get(i, ())]
    slips = {r["id"]: receipts.slip(r["body_html"] or "") for r in c.execute(
        f"SELECT id, body_html FROM items WHERE id IN ({placeholders(receipt_ids)})", receipt_ids)} if receipt_ids else {}
    editable: dict[str, bool] = {}
    for d in out:
        if d.get("preview"):
            d["preview"] = list_preview(d["preview"], tags.get(d["id"], ()), shapes)
        d["receipt"] = slips.get(d["id"])
        d["pinned"] = bool(d["pinned"])
        d["tags"] = tags.get(d["id"], [])
        f = files.get(d["id"])
        d["file"] = {"id": f["id"], "mime": f["mime"], "url": f"/api/files/{f['id']}/content"} if f else None
        drive_id, drive_mime, drive = d.pop("drive_id", None), d.pop("drive_mime", None), d.pop("drive_account", None) or ""
        if drive_id and drive not in editable:
            from .importers.gdrive import can_edit

            editable[drive] = can_edit(drive)
        d["drive"] = {"id": drive_id, "mime": drive_mime, "can_edit": editable[drive]} if drive_id else None
        thread, sender = d.pop("gmail_thread", None), d.pop("gmail_sender", None)
        account = d.pop("gmail_account", None) or ""
        if thread and links is None:
            from .gmail_index import link_maker

            links = link_maker()
        d["email"] = {"link": links(thread, account), "from": sender} if thread else None
    return out


def list_by_ids(ids: list[str]) -> list[dict]:
    """List rows for these items, in the order given."""
    if not ids:
        return []
    with connect() as c:
        rows = {r["id"]: r for r in c.execute(
            f"""SELECT {ITEM_COLUMNS}, NULL AS snippet, NULL AS match FROM items i {ITEM_JOINS}
                WHERE i.id IN ({placeholders(ids)})""", ids)}
        return _list_rows(c, [rows[i] for i in ids if i in rows])
