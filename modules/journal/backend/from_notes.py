"""Brings a notebook of ordinary notes into the journal, for someone who kept one before there was a journal.

    cd backend && uv run python -m app.modules.journal.backend.from_notes "Journal"

Each note becomes an entry on the day it was made, with its files. The notes are only read: it then checks every entry
against its note and lists any that didn't arrive whole, so the notebook can be deleted once there are none. Running it
again changes nothing already brought in.
"""

import hashlib
import re
import sys
from datetime import datetime

from bs4 import BeautifulSoup

from app.db import connect, transaction
from app.items import html_to_text
from app.storage import get_storage

# What a line of a list starts with.
MARK = r"(?:•|☑|☐|\d+\.)"

UNNAMED = {"", "untitled", "untitled note", "new note"}


def as_text(body_html: str) -> str:
    """A note's body as plain text that keeps what its layout said: bullets, numbers, ticks and where links go."""
    soup = BeautifulSoup(body_html or "", "lxml")
    for box in soup.select("input[type=checkbox]"):
        box.replace_with("☑ " if box.has_attr("checked") else "☐ ")
    for li in soup.find_all("li"):
        # An editor puts a paragraph inside each bullet, which would leave a gap after it.
        if len(inside := li.find_all("p", recursive=False)) == 1:
            inside[0].unwrap()
        if li.get("data-type") == "taskItem" or li.has_attr("data-checked"):
            if not li.get_text().lstrip().startswith(("☑", "☐")):
                li.insert(0, "☑ " if li.get("data-checked") == "true" else "☐ ")
        elif li.parent and li.parent.name == "ol":
            li.insert(0, f"{len(li.find_previous_siblings('li')) + 1}. ")
        else:
            li.insert(0, "• ")
    for nested in soup.select("li > ul, li > ol"):
        nested.insert_before("\n")
    for a in soup.find_all("a", href=re.compile(r"^(https?|mailto):", re.IGNORECASE)):
        if a["href"].rstrip("/") not in a.get_text():
            a.append(f" ({a['href']})")
    # A bullet whose words are in a block of their own would be left on a line by itself.
    text = html_to_text(str(soup))
    text = re.sub(rf"^({MARK}) ?\n+(?=\S)", r"\1 ", text, flags=re.MULTILINE)
    # Lists within lists each end with a break, which adds up to a gap.
    return re.sub(rf"^({MARK} .*)\n\n(?={MARK} )", r"\1\n", text, flags=re.MULTILINE)


def _entry(note: dict) -> dict:
    text, title = as_text(note["body_html"]), note["title"].strip()
    # A title Harbour made up from the text, or that only repeats its first words, adds nothing.
    says_more = title.lower() not in UNNAMED and not note["title_is_auto"] and not text.lower().startswith(title.lower())
    if title and (says_more or not text):
        text = f"{title}\n\n{text}".strip()
    made = datetime.fromisoformat(note["created_at"])
    return {"id": note["id"], "day": made.astimezone().date().isoformat(), "text": text, "written_at": note["created_at"]}


def _notes(notebook: str) -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute(
            """SELECT i.id, i.title, i.title_is_auto, i.body_html, i.created_at FROM items i
               JOIN notebooks n ON n.id = i.notebook_id WHERE n.name = ? AND i.trashed_at IS NULL""", (notebook,))]


def _files(note_id: str) -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT id, storage_key, filename, mime, sha256 FROM files "
                                           "WHERE item_id = ? AND role = 'original' ORDER BY created_at, rowid", (note_id,))]


def bring_in(notebook: str) -> dict:
    """Copies the notebook's notes, then says how many arrived and which didn't arrive whole."""
    notes = _notes(notebook)
    for note in notes:
        entry, storage = _entry(note), get_storage()
        files = [(f["id"], note["id"], f["filename"], f["mime"], storage.read(f["storage_key"]))
                 for f in _files(note["id"]) if storage.exists(f["storage_key"])]
        with transaction() as c:
            if c.execute("INSERT OR IGNORE INTO journal_entries (id, day, text, written_at) "
                         "VALUES (:id, :day, :text, :written_at)", entry).rowcount:
                c.executemany("INSERT INTO journal_files (id, entry_id, filename, mime, data) VALUES (?, ?, ?, ?, ?)", files)
    wrong = {n["id"]: why for n in notes if (why := problem(n))}
    return {"notes": len(notes), "arrived": len(notes) - len(wrong), "problems": wrong}


def _says_all(text: str, original: str) -> bool:
    """Whether every letter and digit of the original is in the text, in order. What the text adds (numbers on a list,
    where links go) and how each breaks into words don't matter."""
    rest = iter(text)
    return all(ch in rest for ch in re.sub(r"[\W_]", "", original))


def problem(note: dict) -> str | None:
    """What of a note is missing from its entry, looking at what is really stored."""
    with connect() as c:
        entry = c.execute("SELECT day, text, written_at FROM journal_entries WHERE id = ?", (note["id"],)).fetchone()
        kept = {r["id"]: hashlib.sha256(r["data"]).hexdigest()
                for r in c.execute("SELECT id, data FROM journal_files WHERE entry_id = ?", (note["id"],))}
    if not entry:
        return "it isn't in the journal"
    if not _says_all(entry["text"], html_to_text(note["body_html"])):
        return "some of its text is missing"
    made = datetime.fromisoformat(note["created_at"])
    if datetime.fromisoformat(entry["written_at"]) != made or entry["day"] != made.astimezone().date().isoformat():
        return "its date is different"
    files = _files(note["id"])
    if any(kept.get(f["id"]) != f["sha256"] for f in files):
        return "a file is missing or different"
    shown = set(re.findall(r"/api/files/([0-9a-f]{32})", note["body_html"]))
    if shown - {f["id"] for f in files}:
        return "it shows a file that belongs to another note"
    if not entry["text"] and not files:
        return "there is nothing in it"
    return None


if __name__ == "__main__":
    result = bring_in(sys.argv[1])
    if not result["notes"]:
        sys.exit("There are no notes in a notebook of that name.")
    print(f"{result['arrived']} of {result['notes']} notes are in the journal, whole.")
    for note_id, why in result["problems"].items():
        print(f"{note_id}: {why}")
    sys.exit(1 if result["problems"] else 0)
