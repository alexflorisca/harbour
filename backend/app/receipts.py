"""Receipts: every receipt, scanned or emailed, laid out the same way, with reminders before the last day to
return something and before its warranty ends.

The layout mirrors recipes: a line of facts (shop, date, total), then Items, Details and Notes. A scanned
receipt keeps its scan; the layout goes in its text above it. An emailed receipt becomes a note of its own
that links back to the email.
"""

import html as htmllib
import logging
import sqlite3
from collections.abc import Collection, Mapping
from datetime import date, datetime, timedelta
from functools import lru_cache

from bs4 import BeautifulSoup

from . import items
from .dates import written_date
from .db import connect, day_of, kv_get, new_id, now, placeholders, transaction
from .receipt_text import (
    EMAIL_SUBJECT, WEAK_TOTAL, Receipt, add_years, looks_like_receipt, parse_date, pence, read, read_email, same_words,
    shop_from_sender,
)

log = logging.getLogger(__name__)

NOTEBOOK = "Receipts"
TAG = "receipt"
RETURN_WARNING_DAYS = 3
WARRANTY_WARNING_DAYS = 30
SAME_WITHIN = 24  # days between emails about one purchase


def receipts_notebook(c: sqlite3.Connection) -> str:
    """The Receipts notebook, made if missing. Found by id, so renaming it keeps receipts going there."""
    row = c.execute(
        "SELECT n.id FROM kv JOIN notebooks n ON n.id = kv.value WHERE kv.key = 'receipts_notebook'"
    ).fetchone()
    if row:
        return row["id"]
    nb_id = items.ensure_notebook(c, NOTEBOOK)
    c.execute("INSERT OR REPLACE INTO kv (key, value) VALUES ('receipts_notebook', ?)", (nb_id,))
    return nb_id


def is_receipt(c: sqlite3.Connection, item_id: str) -> bool:
    return c.execute(
        "SELECT 1 FROM item_tags it JOIN tags t ON t.id = it.tag_id WHERE it.item_id = ? AND t.name = ?",
        (item_id, TAG),
    ).fetchone() is not None


# ---------- the layout ----------


def _esc(text: str) -> str:
    return htmllib.escape(text, quote=True)


def nice_date(iso: str) -> str:
    try:
        return written_date(date.fromisoformat(iso), '%-d %b %Y')
    except ValueError:
        return iso


def to_html(r: Receipt, link: str = "", link_label: str = "") -> str:
    facts = [("Shop", r.shop or "–"), ("Date", nice_date(r.day) if r.day else "–"), ("Total", r.total or "–")]
    parts = ["<p>" + " · ".join(f"<strong>{k}</strong> {_esc(v)}" for k, v in facts) + "</p>"]
    # A name with a dash of its own and no price ends in one, so its last words aren't read back as the price.
    lines = [f"{what} — {price}".rstrip() if price or " — " in what else what for what, price in r.lines]
    parts.append("<h2>Items</h2><ul>" + "".join(f"<li><p>{_esc(x)}</p></li>" for x in lines or [""]) + "</ul>")
    # Most things have no warranty, so the line is there only when the receipt gives one.
    details = [("Order", r.order), ("Paid with", r.paid_with), ("Return by", r.return_by)]
    if r.warranty_until:
        details.append(("Warranty until", r.warranty_until))
    parts.append("<h2>Details</h2><ul>" + "".join(
        f"<li><p><strong>{k}</strong> {_esc(v or '–')}</p></li>" for k, v in details) + "</ul>")
    parts.append("<h2>Notes</h2>" + ("".join(f"<p>{_esc(n)}</p>" for n in r.notes) or "<p></p>"))
    if link:
        parts.append(f'<p>From <a href="{_esc(link)}">{_esc(link_label or "the original")}</a></p>')
    return "".join(parts)


def preview(text: str) -> str:
    """A receipt's list preview: where, when and for how much, then what was bought and any details filled in."""
    from .previews import laid_out

    return laid_out(text, {"Items", "Details", "Notes"}, fact_labels=False)


def source_link(soup: BeautifulSoup):
    """The "From …" link at the end of the layout, not a link the user put in their notes."""
    for p in reversed(soup.find_all("p")):
        a = p.find("a", href=True, recursive=False)
        if a and p.get_text(strip=True).startswith("From"):
            return a
    return None


def from_html(body_html: str) -> Receipt:
    """Read the layout back, as edited by hand."""
    soup = BeautifulSoup(body_html or "", "html.parser")
    r = Receipt()
    _read_facts(soup, r)
    source = source_link(soup)
    section = ""
    for el in soup.find_all(["h2", "li", "p"]):
        if el.name == "h2":
            section = el.get_text(strip=True).lower()
            continue
        if el.name == "p" and (el.find_parent("li") or section != "notes" or (source and source.parent is el)):
            continue
        text = el.get_text(" ", strip=True)
        if not text:
            continue
        if section == "notes":
            r.notes.append(text)
        elif section == "items":
            what, _, price = f"{text} ".rpartition(" — ")
            r.lines.append((what, price.strip()) if what else (text, ""))
        elif section == "details" and (strong := el.find("strong")):
            label = strong.get_text(strip=True)
            _read_detail(r, label.lower(), _filled(text[len(label):]))
    return r


def _filled(value: str) -> str:
    """A field's value; the layout shows an empty one as a dash."""
    value = value.strip()
    return "" if value == "–" else value


def _read_facts(soup: BeautifulSoup, r: Receipt) -> None:
    """The first line: each fact is a label in bold, then its value up to the next label."""
    first = soup.find("p")
    for strong in first.find_all("strong") if first else []:
        value = ""
        for sib in strong.next_siblings:
            if getattr(sib, "name", None) == "strong":
                break
            value += sib.get_text() if hasattr(sib, "get_text") else str(sib)
        value = _filled(value.replace("·", ""))
        match strong.get_text(strip=True).lower():
            case "shop":
                r.shop = value
            case "total":
                r.total = value
            case "date":
                r.day = parse_date(value) or ""


def _read_detail(r: Receipt, label: str, value: str) -> None:
    match label:
        case "order":
            r.order = value
        case "paid with":
            r.paid_with = value
        case "return by":
            r.return_by = parse_date(value) or value
        case "warranty until":
            r.warranty_until = parse_date(value) or value


# ---------- saving ----------


def title_for(r: Receipt) -> str:
    return " · ".join(x for x in (r.shop or "Receipt", r.total) if x)


def set_reminders(c: sqlite3.Connection, item_id: str, r: Receipt) -> None:
    """Reminders a few days before the last day to return, and a month before the warranty ends. Ones already
    passed are skipped; changing the dates replaces them. Unchanged ones are kept, with any calendar event."""
    what = r.shop or "this purchase"
    today = date.today()
    wanted = set()
    for until, days, text in ((r.return_by, RETURN_WARNING_DAYS, f"Last days to return {what}"),
                              (r.warranty_until, WARRANTY_WARNING_DAYS, f"Warranty ends soon: {what}")):
        try:
            end = date.fromisoformat(until)
        except (TypeError, ValueError):
            continue
        if end >= today:
            wanted.add((max(today, end - timedelta(days=days)).isoformat(), text))
    for row in c.execute("SELECT id, due, text FROM reminders WHERE item_id = ? AND source = 'receipt' AND done = 0",
                         (item_id,)).fetchall():
        if (row["due"], row["text"]) in wanted:
            wanted.discard((row["due"], row["text"]))
        else:
            c.execute("DELETE FROM reminders WHERE id = ?", (row["id"],))
    for due, text in wanted:
        c.execute(
            "INSERT OR IGNORE INTO reminders (id, item_id, due, text, source, created_at) "
            "VALUES (?, ?, ?, ?, 'receipt', ?)", (new_id(), item_id, due, text, now()))


def convert(item_id: str, r: Receipt, link: str = "", link_label: str = "", file: bool = False,
            by_hand: bool = False) -> None:
    """Lay an existing item out as a receipt. Its scan, if it has one, stays attached. With `file`, it moves to
    the Receipts notebook even if it was already in another one. Edits `by_hand` keep revisions the way typing
    does, rather than one for every field."""
    with transaction() as c:
        current = c.execute("SELECT title, title_is_auto, notebook_id, body_html FROM items WHERE id = ?",
                            (item_id,)).fetchone()
        if not current:
            raise items.NotFound(item_id)
        if current["body_html"]:
            items.save_revision(c, item_id, force=not by_hand)
        body = to_html(r, link, link_label)
        auto_title = current["title_is_auto"] or not current["title"]
        c.execute(
            "UPDATE items SET title = ?, body_html = ?, body_text = ?, notebook_id = ?, updated_at = ? WHERE id = ?",
            (title_for(r) if auto_title else current["title"], body, items.html_to_text(body),
             receipts_notebook(c) if file or not current["notebook_id"] else current["notebook_id"], now(), item_id),
        )
        items.set_tags(c, item_id, [TAG], replace=False)
        set_reminders(c, item_id, r)
        items.reindex(c, item_id)


@lru_cache(maxsize=4000)
def _facts(body_html: str) -> dict:
    """A receipt's facts, kept because reading a few hundred layouts takes long enough to notice."""
    r = from_html(body_html)
    amount, currency = pence(r.total)
    return {"shop": r.shop, "day": r.day, "total": r.total, "amount": amount, "currency": currency,
            "return_by": r.return_by, "warranty_until": r.warranty_until, "what": [what for what, _ in r.lines], "lines": r.lines}


SLIP_LINES = 3


def slip(body_html: str) -> dict | None:
    """What a list shows of a receipt, or None for one whose layout has been written over."""
    if "<h2>Items</h2>" not in body_html:
        return None
    f = _facts(body_html)
    lines = f["lines"]
    # "Cost: £8.10" as all that was bought says only what the total does.
    if len(lines) == 1 and lines[0][0].lower().strip(" :") in WEAK_TOTAL and pence(lines[0][1])[0] in (None, f["amount"]):
        lines = []
    # "And 1 more" would take the room of the line itself.
    shown = lines if len(lines) <= SLIP_LINES + 1 else lines[:SLIP_LINES]
    return {**{k: f[k] for k in ("shop", "day", "total", "return_by", "warranty_until")},
            "lines": [{"what": what, "price": price} for what, price in shown], "more": len(lines) - len(shown)}


def purchases(c: sqlite3.Connection) -> list[dict]:
    """Every receipt that says where or how much, with its `amount` in pence (None if there isn't one) and
    `currency` ("" if it doesn't say)."""
    rows = c.execute("SELECT i.id, i.title, i.body_html FROM items i JOIN item_tags it ON it.item_id = i.id "
                     "JOIN tags t ON t.id = it.tag_id WHERE t.name = ? AND i.trashed_at IS NULL", (TAG,)).fetchall()
    found = [{"id": r["id"], "title": r["title"], **_facts(r["body_html"] or "")} for r in rows]
    return [r for r in found if r["shop"] or r["amount"]]


def find_duplicate(c: sqlite3.Connection, r: Receipt, sent_day: str, subject: str = "") -> str | None:
    """An emailed receipt already made for the same purchase: the same order number and amount from the same
    shop, or the same shop and total within a few days ("we're processing your order", then the receipt, or a
    forward). A month apart is the next bill or instalment. Two with the same `subject` and no order numbers are two purchases, such as parking twice in a day."""
    try:
        bought, sent = date.fromisoformat(r.day), date.fromisoformat(sent_day)
    except ValueError:
        return None
    rows = c.execute(
        "SELECT i.id, i.body_html, e.title AS subject FROM items i LEFT JOIN gmail_messages g ON g.id = i.source_ref "
        "LEFT JOIN items e ON e.id = g.item_id WHERE i.source = 'receipt' AND i.trashed_at IS NULL AND i.created_at >= ? "
        "AND i.created_at < ?", ((sent - timedelta(days=SAME_WITHIN)).isoformat(), (sent + timedelta(days=SAME_WITHIN + 1)).isoformat()))
    for row in rows:
        other = from_html(row["body_html"])
        if not same_words(other.shop, r.shop):
            continue
        # A different amount under the same reference is another payment, such as tax paid against one UTR.
        if r.order and same_words(other.order, r.order) and (not r.total or not other.total or r.total == other.total):
            return row["id"]
        if subject and row["subject"] == subject and not r.order and not other.order:
            continue
        if (r.total and other.total == r.total and other.day and (not r.order or not other.order)
                and abs((date.fromisoformat(other.day) - bought).days) <= 3):
            return row["id"]
    return None


def _email(gmail_item_id: str) -> sqlite3.Row | None:
    with connect() as c:
        return c.execute(
            """SELECT i.title, untext(i.extracted_text) AS extracted_text, i.created_at, g.id AS message_id, g.thread_id, g.sender, g.account
               FROM items i JOIN gmail_messages g ON g.item_id = i.id WHERE i.id = ?""", (gmail_item_id,)).fetchone()


def _read_email(row: sqlite3.Row, sure: bool = False) -> Receipt | None:
    from .importers import gdrive

    return read_email(row["extracted_text"] or "", row["title"], row["sender"], day_of(row["created_at"]),
                      kv_get(gdrive.key("gmail_address", row["account"])) or "", sure)


def _layout(row: sqlite3.Row, r: Receipt) -> str:
    from .gmail_index import web_link

    return to_html(r, web_link(row["thread_id"], row["account"]), "Gmail")


def _add(c: sqlite3.Connection, row: sqlite3.Row, r: Receipt, body: str, updated_at: str, item_id: str | None = None) -> str:
    item_id = items.create_item(
        c, kind="note", title=title_for(r), body_html=body, item_id=item_id,
        notebook_id=receipts_notebook(c), tags=[TAG], source="receipt", source_ref=row["message_id"],
        created_at=row["created_at"], updated_at=updated_at,
    )
    set_reminders(c, item_id, r)
    return item_id


def _untouched(old: sqlite3.Row) -> bool:
    return old["updated_at"] == old["created_at"] and not old["trashed_at"]


def _rewrite(c: sqlite3.Connection, item_id: str, r: Receipt, body: str) -> None:
    c.execute("UPDATE items SET title = ?, body_html = ?, body_text = ? WHERE id = ?",
              (title_for(r), body, items.html_to_text(body), item_id))
    set_reminders(c, item_id, r)
    items.reindex(c, item_id)


def from_email(gmail_item_id: str, ids: Mapping[str, str] | None = None) -> str | None:
    """A receipt note for an emailed receipt, linking to the email. None if it isn't one, or is done already. A
    receipt already made for it, or for the same purchase, gets the total if it was missing one, since an
    attachment read later or the receipt after an order confirmation can have what the first email lacked.
    `ids` gives the note's id by message, for one being made again."""
    row = _email(gmail_item_id)
    r = _read_email(row) if row else None
    if not r:
        return None
    body = _layout(row, r)
    with transaction() as c:
        # Checked inside the write, since a rebuild, a new email and its attachments can each get here at once.
        mine = c.execute("SELECT id FROM items WHERE source = 'receipt' AND source_ref = ?",
                         (row["message_id"],)).fetchone()
        if target := (mine["id"] if mine else find_duplicate(c, r, day_of(row["created_at"]), row["title"])):
            old = c.execute("SELECT body_html, created_at, updated_at, trashed_at FROM items WHERE id = ?",
                            (target,)).fetchone()
            if r.total and not from_html(old["body_html"]).total and _untouched(old):
                _rewrite(c, target, r, body)
            return None
        return _add(c, row, r, body, row["created_at"], (ids or {}).get(row["message_id"]))


def for_payment(gmail_item_id: str, paid: str, taken: Collection[str] = ()) -> str | None:
    """The receipt in an email that a payment of `paid` ("£69.60") is known to be for, made if there isn't one yet.
    None if someone threw it away, or it's a forward of someone else's. `taken` are receipts that belong to other
    payments. A total misread as less than what was paid is put right; more than that can be an order charged in
    parts, so it's left."""
    row = _email(gmail_item_id)
    r = _read_email(row, sure=True) if row else None
    if not r:
        return None
    amount, currency = pence(paid)

    def short(total: str) -> bool:
        written, other = pence(total)
        return written is None or (other in ("", currency) and written < amount)

    if short(r.total):
        r.total = paid
    body = _layout(row, r)
    # Kept by rebuild_from_emails as if edited, since the email alone wouldn't give the same receipt again.
    kept = (datetime.fromisoformat(row["created_at"]) + timedelta(seconds=1)).isoformat(timespec="seconds")
    with transaction() as c:
        mine = c.execute("SELECT id, body_html, created_at, updated_at, trashed_at FROM items "
                         "WHERE source = 'receipt' AND source_ref = ?", (row["message_id"],)).fetchone()
        if not mine:
            same = find_duplicate(c, r, day_of(row["created_at"]), row["title"])
            return same if same and same not in taken else _add(c, row, r, body, kept)
        if mine["trashed_at"]:
            return None
        if _untouched(mine) and short(from_html(mine["body_html"]).total):
            _rewrite(c, mine["id"], r, body)
            c.execute("UPDATE items SET updated_at = ? WHERE id = ?", (kept, mine["id"]))
        return mine["id"]


def rebuild_from_emails() -> tuple[int, int]:
    """Make the emailed receipts again with the current rules, oldest email first so an order confirmation
    and the receipt after it end up as one. Only receipts nobody has touched are remade: one edited, trashed,
    tagged, moved, pinned, linked to, given a file, task or reminder of its own, or whose email has gone is kept as it is, and stands in for its email.
    One made again keeps its id, so what points at it (a payment, say) still does. Returns (removed, made)."""
    untouched = """i.source = 'receipt' AND i.updated_at = i.created_at AND i.edited_at IS NULL
               AND i.trashed_at IS NULL AND i.pinned = 0 AND i.icon = '' AND i.summary = ''
               AND i.notebook_id IS (SELECT value FROM kv WHERE key = 'receipts_notebook')
               AND NOT EXISTS (SELECT 1 FROM files f WHERE f.item_id = i.id)
               AND NOT EXISTS (SELECT 1 FROM tasks t WHERE t.item_id = i.id)
               AND NOT EXISTS (SELECT 1 FROM links l WHERE l.dst = i.id)
               AND EXISTS (SELECT 1 FROM gmail_messages g JOIN items e ON e.id = g.item_id
                           WHERE g.id = i.source_ref AND e.trashed_at IS NULL)
               AND NOT EXISTS (SELECT 1 FROM reminders r WHERE r.item_id = i.id
                               AND (r.calendar_link IS NOT NULL OR r.source != 'receipt'))
               AND NOT EXISTS (SELECT 1 FROM item_tags it JOIN tags t ON t.id = it.tag_id
                               WHERE it.item_id = i.id AND t.name != ?)"""
    with connect() as c:
        ids = {r["source_ref"]: r["id"] for r in c.execute(f"SELECT i.id, i.source_ref FROM items i WHERE {untouched}", (TAG,))}
        # The subject rules out most emails without reading their text.
        candidates = [r["id"] for r in c.execute(
            """SELECT i.id, i.title FROM gmail_messages g JOIN items i ON i.id = g.item_id
               WHERE i.trashed_at IS NULL ORDER BY g.sent_at""") if EMAIL_SUBJECT.search(r["title"] or "")]
    stale = list(ids.values())
    for start in range(0, len(stale), 500):
        batch = stale[start:start + 500]
        with transaction() as c:
            # Asked again, as one may have been changed since the list was made.
            batch = [r[0] for r in c.execute(
                f"SELECT i.id FROM items i WHERE i.id IN ({placeholders(batch)}) AND {untouched}", (*batch, TAG))]
            for item_id in batch:
                items.unindex(c, item_id)
            c.execute(f"DELETE FROM items WHERE id IN ({placeholders(batch)})", batch)
    made = sum(1 for item_id in candidates if from_email(item_id, ids))
    return len(stale), made


def detect(item_id: str) -> bool:
    """After a scan's text is read: if it is a receipt, lay it out as one."""
    with connect() as c:
        row = c.execute("SELECT untext(extracted_text) AS extracted_text, body_text, created_at FROM items "
                        "WHERE id = ? AND trashed_at IS NULL", (item_id,)).fetchone()
        # A note with words of the person's own isn't a receipt because a photo in it is one.
        if not row or row["body_text"].strip() or is_receipt(c, item_id):
            return False
    text = row["extracted_text"] or ""
    if not looks_like_receipt(text):
        return False
    # Found on its own, so it belongs with the other receipts wherever it was uploaded or auto-filed.
    convert(item_id, read(text, day=day_of(row["created_at"])), file=True)
    return True


def lay_out_added(item_id: str, text: str) -> None:
    """Lay out a file added as a receipt, which is one whatever its text looks like. A photo nothing could be read
    in becomes a receipt to fill in by hand."""
    with connect() as c:
        row = c.execute("SELECT body_html, created_at FROM items WHERE id = ? AND trashed_at IS NULL", (item_id,)).fetchone()
        if not row or row["body_html"].strip() or not is_receipt(c, item_id):
            return
    convert(item_id, read(text, day=day_of(row["created_at"])))


def lay_out(item_id: str) -> None:
    """Lay out any item as a receipt on request, from whatever its text gives."""
    item = items.get_item(item_id)
    text = "\n".join(t for t in (item["extracted_text"], item["body_text"]) if t)
    r = read(text, day=day_of(item["created_at"]))
    if item["email"]:
        r.shop = r.shop or shop_from_sender(item["email"]["from"])
    convert(item_id, r)


def set_warranty(item_id: str, years: int) -> None:
    item = items.get_item(item_id)
    r = from_html(item["body_html"])
    bought = date.fromisoformat(r.day) if r.day else date.fromisoformat(day_of(item["created_at"]))
    r.warranty_until = add_years(bought, years).isoformat() if years else ""
    link = source_link(BeautifulSoup(item["body_html"], "html.parser"))
    convert(item_id, r, link["href"] if link else "", link.get_text() if link else "")


def save(item_id: str, r: Receipt) -> None:
    """Save a receipt edited in place, keeping the link back to where it came from. A receipt still called
    "New receipt" takes its title from the shop and total, as one read from a scan does."""
    item = items.get_item(item_id)
    r.day = parse_date(r.day) or "" if r.day else ""
    r.return_by = parse_date(r.return_by) or r.return_by if r.return_by else ""
    r.warranty_until = parse_date(r.warranty_until) or r.warranty_until if r.warranty_until else ""
    r.lines = [(what.strip(), price.strip()) for what, price in r.lines if what.strip() or price.strip()]
    r.notes = [n.strip() for n in r.notes if n.strip()]
    link = source_link(BeautifulSoup(item["body_html"] or "", "html.parser"))
    if item["title"] == "New receipt" and (r.shop or r.total):
        with transaction() as c:
            c.execute("UPDATE items SET title_is_auto = 1 WHERE id = ?", (item_id,))
    convert(item_id, r, link["href"] if link else "", link.get_text() if link else "", by_hand=True)


def refresh_reminders(item_id: str) -> None:
    """Keep reminders in step with dates edited by hand in the layout."""
    with transaction() as c:
        row = c.execute("SELECT body_html FROM items WHERE id = ?", (item_id,)).fetchone()
        if row and is_receipt(c, item_id):
            set_reminders(c, item_id, from_html(row["body_html"]))


def blank() -> str:
    return to_html(Receipt())


def notebook_id() -> str | None:
    return kv_get("receipts_notebook")
