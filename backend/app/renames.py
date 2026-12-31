"""Keeps the names written for people, notes and files up to date: when one is renamed, wherever that happens (here, in
Google Drive, in Google Contacts), "@Boat trip" on a task and in the links of a note becomes its new name.

`mention_links` has what each task and note names, by what it is rather than what it's called. `mention_names` has what
each of those is called now and was called before. Only a name exactly as Harbour or the person wrote it from the list is
changed: a link with words of its own keeps them, and so does everything around a name. Mentions are read in mentions.py."""

import html
import logging
import re
import sqlite3
from collections.abc import Iterable
from urllib.parse import parse_qs, urlsplit

from . import contacts, modules
from .db import connect, transaction

log = logging.getLogger(__name__)

# What starts the target of a person, whose id has kinds of its own: "contact:people/1". Something a
# module keeps is its address, "/plants?plant=1", and any other target is an item's id.
PERSON = "contact:"
# A link of plain words, whatever they are formatted as.
_LINK = re.compile(r"""(<a\b[^>]*\bhref="([^"]*)"[^>]*>(?:<(?!/?a\b)[^<>]*>)*)([^<>]+)(?=(?:</(?!a\b)[^<>]*>)*</a>)""")
_ITEM = re.compile(r"[?&]item=([0-9a-f]{32})")
_DRIVE = re.compile(r"https://(?:docs|drive)\.google\.com/[\w/-]*/d/([\w-]+)")
# The longest a task can be (tasks._valid_text).
_LONGEST = 500


def tidy(name: str) -> str:
    """A name as it's written on one line."""
    return " ".join(name.split())


# ---------- what is named ----------


def person(target: str) -> dict | None:
    """The person a target is, also after someone known from email was saved as a contact."""
    id_ = target.removeprefix(PERSON)
    if found := contacts.by_id().get(id_):
        return found
    address = id_.removeprefix("mail:")
    return next((p for p in contacts.known() if address in p["emails"]), None) if id_ != address else None


def _name_now(c: sqlite3.Connection, target: str) -> str | None:
    """What it is called; None when it's gone, or has no name to write."""
    if target.startswith(PERSON):
        p = person(target)
        return tidy(p["name"]) if p and "@" not in p["name"] else None
    if target.startswith("/"):
        return next((tidy(n.name) for n in modules.named() if n.address == target), None) or None
    row = c.execute("SELECT title FROM items WHERE id = ?", (target,)).fetchone()
    return (row and tidy(row["title"])) or None


def _target_of(c: sqlite3.Connection, href: str) -> str | None:
    """What a link in a note opens."""
    href = html.unescape(href)
    if m := _ITEM.search(href):
        return m[1]
    if m := _DRIVE.match(href):
        row = c.execute("SELECT item_id FROM drive_files WHERE id = ?", (m[1],)).fetchone()
        return row["item_id"] if row else None
    url = urlsplit(href)
    id_ = parse_qs(url.query).get("contact") if url.path == "/contacts" and not url.netloc else None
    if id_:
        return PERSON + id_[0]
    return href if href.startswith("/") and any(n.address == href for n in modules.named()) else None


def _keep(c: sqlite3.Connection, holder: str, named: Iterable[tuple[str, str]]) -> None:
    """Records what a task or a note names, as (target, the name as written), in place of what it did."""
    c.execute("DELETE FROM mention_links WHERE holder = ?", (holder,))
    for target, name in dict(((t, n.lower()), (t, n)) for t, n in named).values():
        c.execute("INSERT INTO mention_links (holder, target, name) VALUES (?, ?, ?)", (holder, target, name))
        if (now := _name_now(c, target)) and not c.execute(
                "SELECT 1 FROM mention_names WHERE target = ? AND current = 1", (target,)).fetchone():
            c.execute("INSERT OR REPLACE INTO mention_names (target, name, current) VALUES (?, ?, 1)", (target, now))


# ---------- tasks ----------


def in_task(c: sqlite3.Connection, task_id: str, text: str, only_sure: bool = False) -> None:
    """Records what a task's words name, whenever they're written. A name that was there before still means what it did.
    `only_sure` leaves out a title that several notes have."""
    from . import mentions

    if "@" in text:
        _keep(c, task_id, mentions.whole_names(text, of_task(c, task_id), only_sure))
    else:
        c.execute("DELETE FROM mention_links WHERE holder = ?", (task_id,))


def of_task(c: sqlite3.Connection, task_id: str) -> dict[str, str]:
    """What a task's names mean, by name in lower case."""
    return {r["name"].lower(): r["target"] for r in c.execute("SELECT name, target FROM mention_links WHERE holder = ?", (task_id,))}


def _in_words(text: str, names: list[str], was: str, now: str) -> str:
    """The text with one of its names replaced where it follows an @, but not where a longer one of `names` does."""
    out, at = "", 0
    longer = [n.lower() for n in names if len(n) > len(was)]
    for m in re.finditer("@" + re.escape(was), text, re.IGNORECASE):
        after = text[m.start() + 1:].lower()
        if (m.start() < at or text[m.end():m.end() + 1].isalnum() or not contacts.after_at(text, m.start() + 1)
                or any(after.startswith(n) for n in longer)):
            continue
        out += text[at:m.start()] + "@" + now
        at = m.end()
    return out + text[at:]


# ---------- notes ----------


def _names_of(c: sqlite3.Connection, target: str) -> tuple[set[str], str | None]:
    """Everything a target has been called, and what it is called now."""
    rows = c.execute("SELECT name, current FROM mention_names WHERE target = ?", (target,)).fetchall()
    now = _name_now(c, target) or next((r["name"] for r in rows if r["current"]), None)
    return {r["name"] for r in rows} | ({now} if now else set()), now


def in_note(c: sqlite3.Connection, item_id: str, body: str) -> None:
    """Records what a note's links name, whenever it's saved. A link with words of its own isn't one of them."""
    named = []
    for _, href, words in _LINK.findall(body or ""):
        target = _target_of(c, href)
        name = tidy(html.unescape(words)).removeprefix("@")
        if target and target != item_id and name in _names_of(c, target)[0]:
            named.append((target, name))
    _keep(c, item_id, named)


def names_now(c: sqlite3.Connection, body: str) -> str:
    """A note's HTML with each name in it as it is now. A page open since before something was renamed saves the old
    name, and an earlier version put back has it too."""
    def name(m: re.Match) -> str:
        target = _target_of(c, m[2])
        words = tidy(html.unescape(m[3]))
        old = words.removeprefix("@")
        if not target:
            return m[0]
        names, now = _names_of(c, target)
        if not now or old == now or old not in names:
            return m[0]
        return m[1] + html.escape(("@" if words != old else "") + now, quote=False)

    return _LINK.sub(name, body) if "<a " in (body or "") else body


def same_but_for_names(c: sqlite3.Connection, item_id: str, version: str) -> bool:
    """Whether nothing but names has changed in a note's body since this version of it."""
    return bool(c.execute("SELECT 1 FROM renamed_bodies WHERE item_id = ? AND version = ?", (item_id, version)).fetchone())


def _rename_in_note(c: sqlite3.Connection, item_id: str) -> None:
    from . import items

    row = c.execute("SELECT body_html FROM items WHERE id = ?", (item_id,)).fetchone()
    if not row or (new := names_now(c, row["body_html"])) == row["body_html"]:
        return
    c.execute("INSERT OR IGNORE INTO renamed_bodies (item_id, version) VALUES (?, ?)", (item_id, items.body_version(row["body_html"])))
    # The person didn't edit it, so it keeps its date and its place in the list.
    c.execute("UPDATE items SET body_html = ?, body_text = ? WHERE id = ?", (new, items.html_to_text(new), item_id))
    in_note(c, item_id, new)
    items.reindex(c, item_id)


# ---------- when something is renamed ----------


def _renamed(c: sqlite3.Connection) -> list[tuple[str, str]]:
    """What has another name than the one written for it, with the new one."""
    found = [(r["target"], tidy(r["title"])) for r in c.execute(
        "SELECT n.target, n.name, i.title FROM mention_names n JOIN items i ON i.id = n.target "
        "WHERE n.current = 1 AND i.title != n.name") if tidy(r["title"]) not in ("", r["name"])]
    for r in c.execute("SELECT target, name FROM mention_names WHERE current = 1 AND substr(target, 1, ?) = ?",
                       (len(PERSON), PERSON)).fetchall():
        p = person(r["target"])
        # The name of someone known only from email is whichever their emails have most often, which nobody chose.
        if p and p["source"] != "email" and "@" not in p["name"] and tidy(p["name"]) not in ("", r["name"]):
            found.append((r["target"], tidy(p["name"])))
    if things := {r["target"]: r["name"] for r in c.execute(
            "SELECT target, name FROM mention_names WHERE current = 1 AND substr(target, 1, 1) = '/'")}:
        found += [(n.address, tidy(n.name)) for n in modules.named()
                  if n.address in things and tidy(n.name) not in ("", things[n.address])]
    return found


def follow() -> int:
    """Brings the names on tasks and in notes up to date with whatever was renamed. Quick when nothing was."""
    with connect() as c:
        if not _renamed(c):
            return 0
    with transaction() as c:
        renamed = _renamed(c)
        for target, name in renamed:
            c.execute("UPDATE mention_names SET current = 0 WHERE target = ?", (target,))
            c.execute("INSERT OR REPLACE INTO mention_names (target, name, current) VALUES (?, ?, 1)", (target, name))
            for r in c.execute("SELECT l.holder, l.name, t.text FROM mention_links l LEFT JOIN tasks t ON t.id = l.holder "
                               "WHERE l.target = ?", (target,)).fetchall():
                if r["text"] is None:
                    _rename_in_note(c, r["holder"])
                    continue
                # Read again, as another of the task's names may just have been changed.
                text = c.execute("SELECT text FROM tasks WHERE id = ?", (r["holder"],)).fetchone()["text"]
                new = _in_words(text, list(of_task(c, r["holder"])), r["name"], name)
                # When it names two things that were called the same, which is which can't be told.
                shared = c.execute("SELECT 1 FROM mention_links WHERE holder = ? AND target != ? AND name = ? COLLATE NOCASE",
                                   (r["holder"], target, r["name"])).fetchone()
                if not shared and new != text and len(new) <= _LONGEST:
                    c.execute("UPDATE tasks SET text = ? WHERE id = ?", (new, r["holder"]))
                    c.execute("UPDATE OR REPLACE mention_links SET name = ? WHERE holder = ? AND target = ? AND name = ?",
                              (name, r["holder"], target, r["name"]))
    log.info("brought tasks and notes up to date with %d new names", len(renamed))
    return len(renamed)


def record_all() -> None:
    """Records what tasks and notes written before this was kept already name, where that is clear."""
    with connect() as c:
        tasks = [r["id"] for r in c.execute("SELECT id FROM tasks WHERE text LIKE '%@%'")]
        notes = [r["id"] for r in c.execute(
            "SELECT id FROM items WHERE id IN (SELECT src FROM links) OR (source NOT IN ('drive', 'gmail') AND "
            "(body_html LIKE '%/contacts?contact=%' OR body_html LIKE '%.google.com/%'))")]
    for start in range(0, len(tasks), 200):
        with transaction() as c:
            for i in tasks[start:start + 200]:
                if row := c.execute("SELECT text FROM tasks WHERE id = ?", (i,)).fetchone():
                    in_task(c, i, row["text"], only_sure=True)
    for start in range(0, len(notes), 200):
        with transaction() as c:
            for i in notes[start:start + 200]:
                if row := c.execute("SELECT body_html FROM items WHERE id = ?", (i,)).fetchone():
                    in_note(c, i, row["body_html"])
