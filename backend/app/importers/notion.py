"""Notion's "Markdown & CSV" export. Its pages become notes, linked to each other as they were. A database becomes a
note with its table in it, and each of its rows that has something written in it becomes a note too, linked from there.

The export is a folder for each teamspace, holding "Page <id>.md" with the pages inside it in a folder "Page" (or
"Page <id>"). A database is "Name <id>.csv", the view it was exported in, and "Name <id>_all.csv", with everything; its
rows are pages in its folder."""

import csv
import html
import io
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import PurePosixPath
from urllib.parse import quote, unquote

from .archive import Archive, Refused
from .notes import MARKDOWN, NOTION_ID, Draft, clean_name, markdown_note, properties, unique

DATABASE = re.compile(r"^(.*?)(_all)?\.csv$", re.DOTALL)
NOTION_LINK = re.compile(r"^https?://(?:www\.)?notion\.(?:so|com)/[^?#]*?([0-9a-f]{32})(?:[?#]|$)")
# A page named in a cell, as "Name (address)": another database's row, or a page or person mentioned.
RELATION = re.compile(r"([^,()]{1,300}) \((https?://(?:www\.)?notion\.(?:so|com)/[^()\s]{1,500}|[^()\s]{1,1000}\.(?:md|csv))\)")
FILE_CELL = re.compile(r"^[^,\s]{1,1000}\.\w{2,5}$")
# A table longer or wider than this is slow to open as a note, so the rest stays in the .csv attached to it.
MAX_ROWS, MAX_COLUMNS = 300, 20
HTML_EXPORT = "This is Notion’s HTML export. Export again and choose “Markdown & CSV”, which keeps your pages as notes you can edit."


def _key(path: str) -> str:
    """A page's place without its ending or id, which is also what the folder of its pages is called."""
    parent, _, name = path.rpartition("/")
    return f"{_folder(parent)}/{clean_name(name)}" if parent else clean_name(name)


def _folder(path: str) -> str:
    return "/".join(clean_name(part) for part in path.split("/"))


def _stem(path: str) -> str:
    return re.sub(r"(_all)?\.(csv|md|markdown)$", "", path, flags=re.IGNORECASE)


def notion(a: Archive) -> None:
    pages = [p for p in a.entries if p.lower().endswith(MARKDOWN) and NOTION_ID.search(_stem(p))]
    databases = _databases(a)
    if not pages and not databases:
        if any(p.lower().endswith(".html") and NOTION_ID.search(p[:-5]) for p in a.entries):
            raise Refused(HTML_EXPORT)
        return
    ids = {m[1]: p for p in [*pages, *databases] if (m := NOTION_ID.search(_stem(p)))}
    a.lookups.append(lambda ref: ids.get(m[1]) if (m := NOTION_LINK.match(ref)) else None)
    # A page may link to either of a database's two files.
    a.lookups.append(lambda ref: next((p for p in databases if ref.endswith(".csv") and
                                       _stem(p).rsplit("/", 1)[-1] == _stem(unquote(ref)).rsplit("/", 1)[-1]), None))

    page_keys = {_key(_stem(p)) for p in pages}
    # A folder with an id is a page's too, where only the pages inside it were exported.
    page_keys |= {_folder(str(f)) for p in pages for f in PurePosixPath(p).parents if NOTION_ID.search(f.name)}
    database_keys = {_key(_stem(p)) for p in databases}
    folders = {_folder(str(PurePosixPath(p).parent)) for p in [*pages, *databases]}

    def notebook(path: str) -> str:
        """The database a page is a row of, or else the page at the top of the tree it is in, so a page and all
        those inside it are together. A page on its own goes with the others like it."""
        key = _key(_stem(path))
        parts = key.split("/")
        above = ["/".join(parts[:n]) for n in range(1, len(parts) + 1)]
        for place in reversed(above[:-1]):
            if place in database_keys:
                return place.rsplit("/", 1)[-1]
        top = next((place for place in above if place in page_keys), None)
        return top.rsplit("/", 1)[-1] if top and top in folders else "Notion"

    for path in pages:
        entry = a.entries[path]
        a.entries[path] = replace(entry, modified=None, note=_page(path, notebook(path)))
    for path, table in databases.items():
        rows = [p for p in pages if _key(str(PurePosixPath(p).parent)) == _key(_stem(path))]
        _arrange_database(a, path, table, rows, notebook(path))


def _databases(a: Archive) -> dict[str, list[list[str]]]:
    """The databases, each by the path of its fullest file, as rows of cells. The other file is dropped."""
    found: dict[str, str] = {}
    for path in a.entries:
        if (m := DATABASE.match(path)) and NOTION_ID.search(m[1]) and (m[2] or m[1] not in found):
            found[m[1]] = path
    tables = {}
    for stem, path in found.items():
        for twin in (f"{stem}.csv", f"{stem}_all.csv"):
            if twin != path:
                a.drop(twin)
        try:
            text = a.entries[path].read().decode("utf-8-sig", "replace")
            rows = [r for r in csv.reader(io.StringIO(text, newline="")) if any(cell.strip() for cell in r)]
        except Exception:  # damaged, so its turn skips it and says so
            continue
        if rows:
            tables[path] = rows
    return tables


def _page(path: str, notebook: str) -> Callable[[bytes], Draft]:
    def read(data: bytes) -> Draft:
        draft = markdown_note(PurePosixPath(path).stem, data.decode("utf-8-sig", "replace"))
        draft.notebook = notebook
        return draft

    return read


def _heading(text: str) -> tuple[str, str]:
    """A page's title and what is under it."""
    first, _, rest = text.lstrip().partition("\n")
    return (first[1:].strip(), rest) if first.startswith("# ") else ("", text)


def _day(value: str) -> str | None:
    """A date as Notion writes it: "December 1, 2026 10:30 AM"."""
    for form in ("%B %d, %Y %I:%M %p", "%B %d, %Y %H:%M", "%B %d, %Y"):
        try:
            return datetime.strptime(value.strip(), form).replace(tzinfo=UTC).isoformat(timespec="seconds")
        except ValueError:
            continue
    return None


def _row(path: str, columns: list[str], notebook: str) -> Callable[[bytes], Draft]:
    """A row's page: its values, written as "Column: value" lines under its title, then its text."""

    def read(data: bytes) -> Draft:
        text = data.decode("utf-8-sig", "replace")
        values, body = _values(text, columns)
        title, _ = _heading(text)
        draft = markdown_note(title or clean_name(PurePosixPath(path).stem), body, titled=True)
        shown = []
        for name, value in values:
            kind = name.lower()
            if kind in ("tags", "tag"):
                draft.tags = unique([*(t.strip() for t in value.split(",")), *draft.tags])
            elif kind in ("created", "created time") and _day(value):
                draft.created_at = _day(value)
            elif kind in ("last edited time", "updated", "last edited") and _day(value):
                draft.updated_at = _day(value)
            else:
                shown.append((name, RELATION.sub(r"\1", value)))
        draft.body_html = properties(shown) + draft.body_html
        draft.notebook = notebook
        return draft

    return read


def _values(text: str, columns: list[str]) -> tuple[list[tuple[str, str]], str]:
    _, rest = _heading(text)
    lines = rest.lstrip("\n").split("\n")
    known, values, at = set(columns), [], 0
    while at < len(lines):
        name, colon, value = lines[at].partition(": ")
        if not colon or name not in known:
            break
        values.append((name, value.strip()))
        at += 1
    return values, "\n".join(lines[at:]).strip()


def _arrange_database(a: Archive, path: str, table: list[list[str]], pages: list[str], notebook: str) -> None:
    columns, rows = [c.strip() for c in table[0]], table[1:]
    name = clean_name(PurePosixPath(_stem(path)).name)
    by_title: dict[str, list[str]] = defaultdict(list)
    for page in pages:
        try:
            text = a.entries[page].read().decode("utf-8-sig", "replace")
        except Exception:  # damaged, so its turn skips it and says so
            continue
        title, _ = _heading(text)
        if not _values(text, columns)[1]:
            # Nothing but its values, which the table has.
            a.drop(page)
            continue
        by_title[title].append(page)
        a.entries[page] = replace(a.entries[page], note=_row(page, columns, name))

    if by_title:
        notebook = name
    used = [i for i in range(len(columns)) if i == 0 or any(i < len(r) and r[i].strip() for r in rows)]
    whole = len(rows) <= MAX_ROWS and len(used) <= MAX_COLUMNS
    here = PurePosixPath(path).parent
    out = ["<table><tbody><tr>", *(f"<th><p>{html.escape(columns[i])}</p></th>" for i in used[:MAX_COLUMNS]), "</tr>"]
    for row in rows[:MAX_ROWS]:
        out.append("<tr>")
        for i in used[:MAX_COLUMNS]:
            cell = row[i].strip() if i < len(row) else ""
            shown = _cell(cell)
            if i == 0 and by_title.get(cell):
                page = by_title[cell].pop(0)
                shown = f'<a href="{quote(str(PurePosixPath(page).relative_to(here)))}">{html.escape(cell or "Untitled")}</a>'
            out.append(f"<td><p>{shown}</p></td>")
        out.append("</tr>")
    out.append("</tbody></table>")
    if not whole:
        out.insert(0, f'<p>The first {min(len(rows), MAX_ROWS)} of {len(rows)} rows. All of it is in '
                      f'<a href="{quote(name)}.csv">{html.escape(name)}.csv</a>.</p>')
        full = f"{here}/{name}.csv" if str(here) != "." else f"{name}.csv"
        a.entries[full] = replace(a.entries[path])
    a.entries[path] = replace(a.entries[path], modified=None, note=lambda _: Draft(name, "".join(out), notebook=notebook))


def _cell(cell: str) -> str:
    """A cell's text, with the pages it names as links to them and web addresses as links."""
    out, at = [], 0
    for m in RELATION.finditer(cell):
        out += [html.escape(cell[at:m.start()]), f'<a href="{html.escape(m[2], quote=True)}">{html.escape(m[1].strip())}</a>']
        at = m.end()
    rest = cell[at:]
    if not at and re.fullmatch(r"https?://\S+", rest):
        return f'<a href="{html.escape(rest, quote=True)}">{html.escape(rest)}</a>'
    if not at and "/" in rest and FILE_CELL.match(rest):
        name = unquote(rest.rsplit("/", 1)[-1])
        return f'<a href="{html.escape(rest, quote=True)}">{html.escape(name)}</a>'
    return "".join(out) + html.escape(rest).replace("\n", "<br>")
