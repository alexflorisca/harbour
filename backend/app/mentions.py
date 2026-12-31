"""People, notes and files named in something written: what to offer after an @, and what a task's words mean.

A task keeps the words that were typed: "@Sarah Jones", "@Boat trip", or "Sarah" for someone named without an @. What the
whole names after an @ mean is kept beside it, so they can follow a new name (renames.py); the rest is worked out as the
task is read, for whoever is reading. Notes hold links instead, made as one is picked."""

import re
import sqlite3
from collections.abc import Callable
from urllib.parse import urlencode

from . import contacts, heard, modules, renames
from .db import connect, placeholders

# Words with these in them are addresses, where a name isn't anyone being named.
_ADDRESS = re.compile(r"\S*(?:://|www\.|[\w.+-]@[\w-]+\.)\S*", re.IGNORECASE)
_GOOGLE_FILE = re.compile(r"application/vnd\.google-apps\.(document|spreadsheet|presentation)")
_COLUMNS = "i.id, i.title, i.icon, i.kind, i.source, i.updated_at, df.id AS file, df.mime"
_JOINS = "LEFT JOIN drive_files df ON df.item_id = i.id"
OFFERED = 6


# ---------- picking one ----------


def things(q: str, emails: bool = False) -> list[dict]:
    """Notes, what modules keep (such as plants) and Drive files, and emails when asked for, with a word starting with each
    word of `q` in their names, in that order and the newest first. With nothing typed yet, the latest notes."""
    words = _words(q)
    kept = "i.trashed_at IS NULL AND i.title != ''" + ("" if emails and words else " AND i.source != 'gmail'")
    with connect() as c:
        if not words:
            rows = c.execute(f"SELECT {_COLUMNS} FROM items i {_JOINS} WHERE {kept} AND i.source != 'drive' "
                             "ORDER BY i.updated_at DESC LIMIT ?", (OFFERED,)).fetchall()
        else:
            match = "title : (" + " AND ".join(f'"{w}"*' for w in words) + ")"
            rows = c.execute(
                f"""SELECT {_COLUMNS} FROM items_fts f JOIN items i ON i.rowid = f.rowid {_JOINS}
                    WHERE items_fts MATCH ? AND {kept}
                    ORDER BY i.source = 'gmail', i.source = 'drive', i.updated_at DESC LIMIT 60""", (match,)).fetchall()
    # The index matches words by their stems, which is looser than what has been typed.
    def fits(name: str) -> bool:
        return all(any(t.startswith(w) for t in _words(name)) for w in words)

    found = [{"name": renames.tidy(r["title"]), "to": _address(r), "icon": r["icon"], "kind": r["kind"], "source": r["source"]}
             for r in rows if fits(r["title"])]
    kept_by_modules = [{"name": n.name, "to": n.address, "icon": n.icon, "kind": "note", "source": "module", "label": n.label}
                       for n in modules.named() if fits(n.name)] if words else []
    own = [f for f in found if f["source"] not in ("drive", "gmail")]
    return [*own, *kept_by_modules, *(f for f in found if f["source"] in ("drive", "gmail"))][:OFFERED]


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def _address(r: sqlite3.Row) -> str:
    """Where it opens: a note in Harbour, and a Drive file by its address there, as links to one do everywhere."""
    if not r["file"]:
        return f"/?item={r['id']}"
    if google := _GOOGLE_FILE.fullmatch(r["mime"] or ""):
        kind = "spreadsheets" if google[1] == "spreadsheet" else google[1]
        return f"https://docs.google.com/{kind}/d/{r['file']}/edit"
    return f"https://drive.google.com/file/d/{r['file']}/view"


# ---------- reading them back ----------


def in_tasks(tasks: list[dict]) -> list[dict]:
    """The same tasks, each with `mentions`: [{"start", "end", "to"}], the places in its words that name someone or
    something known, in order, and where each opens."""
    book = contacts.by_name_alone() if tasks else {}
    # What someone else wrote on a list they share is about their notes, not the reader's.
    own = [t for t in tasks if not t.get("shared_by") and "@" in t["text"]]
    titles = _titles([t["text"] for t in own])
    with connect() as c:
        kept = {t["id"]: renames.of_task(c, t["id"]) for t in own}
        to = _addresses(c, {*titles.values(), *(x for names in kept.values() for x in names.values())})
    about = _about(tasks)
    out = []
    for t in tasks:
        # What was meant when it was written, unless that has gone since.
        meant = {n: x for n, x in kept.get(t["id"], {}).items() if x in to}
        found = _mentions(t["text"], book, titles if t["id"] in kept else {}, meant)
        if (own_name := about.get(t["id"])) and (at := t["text"].find(own_name[0])) >= 0:
            start, end = at - (t["text"][at - 1:at] == "@"), at + len(own_name[0])
            found = sorted([f for f in found if f[1] <= start or f[0] >= end] + [(start, end, own_name[1])])
        out.append({**t, "mentions": [{"start": _place(t["text"], s), "end": _place(t["text"], e), "to": x if x.startswith("/") else to.get(x) or _person_page(x)}
                                      for s, e, x in found]})
    return out


def _about(tasks: list[dict]) -> dict[str, tuple[str, str]]:
    """What the tasks that modules made are about, such as the plant to water."""
    own = [t for t in tasks if not t.get("shared_by")]
    found: dict[str, tuple[str, str]] = {}
    for m in modules.on():
        if m.task_names and own:
            found |= m.task_names(own)
    return found


def _person_page(target: str) -> str:
    return "/contacts?" + urlencode({"contact": target.removeprefix(renames.PERSON)})


def _addresses(c: sqlite3.Connection, targets: set[str]) -> dict[str, str]:
    """Where each opens, without those that are gone or in the trash."""
    out = {t: _person_page(renames.PERSON + p["id"]) for t in targets if t.startswith(renames.PERSON) and (p := renames.person(t))}
    if any(t.startswith("/") for t in targets):
        out |= {n.address: n.address for n in modules.named() if n.address in targets}
    items = [t for t in targets if not t.startswith((renames.PERSON, "/"))]
    for i in range(0, len(items), 500):
        some = items[i:i + 500]
        for r in c.execute(f"SELECT {_COLUMNS} FROM items i {_JOINS} WHERE i.id IN ({placeholders(some)}) "
                           "AND i.trashed_at IS NULL", some):
            out[r["id"]] = _address(r)
    return out


def whole_names(text: str, meant: dict[str, str], only_sure: bool = False) -> list[tuple[str, str]]:
    """What a text names after an @ by its whole name, as (target, the name as written). `meant` is what names in it are
    already known to mean."""
    found = _mentions(text, contacts.by_name_alone(), _titles([text], only_sure), meant)
    whole = contacts.by_whole_name()
    names = [(x, text[s + 1:e]) for s, e, x in found if text[s] == "@"]
    # A first name alone means whoever it does when it's read.
    return [(x, n) for x, n in names if not x.startswith(renames.PERSON) or n.lower() in meant or n.lower() in whole]


def blanked(text: str) -> tuple[str, Callable[[str], str]]:
    """The text with what follows each @ blanked out, so a date in a note's title isn't read as a task's, and what puts
    the names back into the words left."""
    if "@" not in text:
        return text, str
    names = [text[s:e] for s, e, _ in _mentions(text, contacts.by_name_alone(), _titles([text])) if text[s] == "@"]
    blank, at = text, 0
    for name in names:
        at = text.index(name, at)
        blank = blank[:at] + "\ue000".ljust(len(name), "\ue001") + blank[at + len(name):]
        at += len(name)
    left = iter(names)
    return blank, lambda words: re.sub("\ue000\ue001*", lambda _: next(left), words)


def _mentions(text: str, book: dict[str, list[dict]], titles: dict[str, str],
              meant: dict[str, str] | None = None) -> list[tuple[int, int, str]]:
    """The places in a text that name something, each with its target (renames.py). `meant` is what names in it are
    already known to mean."""
    found, meant = _people(text, book), meant or {}
    for start, names in _after_ats(text):
        name = next((n for n in names if n.lower() in meant or n.lower() in titles), None)
        if not name:
            continue
        end, sure = start + len(name), name.lower() in meant
        # Whichever says more: "@Sarah's party" is the note, and "@Sarah Jones" is her.
        if not any(s < end and (e > end if sure else e >= end) for s, e, _ in found):
            found = [f for f in found if not start <= f[0] + 1 <= end]
            found.append((start - 1, end, meant[name.lower()] if sure else titles[name.lower()]))
    return sorted(found)


def _people(text: str, book: dict[str, list[dict]]) -> list[tuple[int, int, str]]:
    addresses = [m.span() for m in _ADDRESS.finditer(text)]
    out = []
    for c in contacts.names_in(text, book):
        if not c.person or any(start <= c.start < end for start, end in addresses):
            continue
        tagged = contacts.after_at(text, c.start)
        if tagged or c.in_full or text[c.start:c.end].lower() in heard.FAMILY or heard.is_a_name(text, c):
            out.append((c.start - tagged, c.end, renames.PERSON + c.person["id"]))
    return out


def _after_ats(text: str) -> list[tuple[int, list[str]]]:
    """For each @, where the words after it start, and every name they could begin with, longest first."""
    out = []
    for at in re.finditer("@", text):
        start = at.end()
        if contacts.after_at(text, start) and text[start:start + 1].strip():
            ends = [n for n in range(start + 1, len(text) + 1) if not (text[n - 1].isalnum() and text[n:n + 1].isalnum())]
            out.append((start, [text[start:n] for n in reversed(ends) if not text[n - 1].isspace()]))
    return out


def _titles(texts: list[str], only_sure: bool = False) -> dict[str, str]:
    """The notes, files and things of modules that these texts name after an @, by title in lower case. Of several with one title, it is
    the person's own, then the latest, or none of them when `only_sure`."""
    names = list({n for text in texts if "@" in text for _, names in _after_ats(text) for n in names})
    out: dict[str, str] = {}
    several = set()
    with connect() as c:
        for i in range(0, len(names), 500):
            some = names[i:i + 500]
            for r in c.execute(f"""SELECT i.id, i.title FROM items i
                                   WHERE i.title COLLATE NOCASE IN ({placeholders(some)}) AND i.trashed_at IS NULL
                                   AND i.source != 'gmail' ORDER BY i.source = 'drive', i.updated_at DESC""", some):
                title = r["title"].lower()
                if title in out:
                    several.add(title)
                out.setdefault(title, r["id"])
    if names:
        typed = {n.lower() for n in names}
        for n in modules.named():
            if (title := n.name.lower()) in typed:
                if title in out:
                    several.add(title)
                out.setdefault(title, n.address)
    return {t: i for t, i in out.items() if not (only_sure and t in several)}


def _place(text: str, at: int) -> int:
    """A place in the text as browsers count it, where an emoji is two."""
    return len(text[:at].encode("utf-16-le")) // 2
