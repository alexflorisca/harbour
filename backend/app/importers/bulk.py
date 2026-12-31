"""Import every file of an archive or folder: notes from another app, or any files at all.

Markdown and text files, and the notes of apps with a format of their own (see apps.py and notion.py), become notes
that can be edited, linked to each other as they were and holding the pictures and files they show. Every other file
becomes a note holding that file.
"""

import contextlib
import hashlib
import io
import logging
import posixpath
import re
import unicodedata
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import BinaryIO
from urllib.parse import unquote

from bs4 import BeautifulSoup

from .. import items, markdown_io, portable
from ..db import connect, transaction
from .apps import ARRANGE, is_note
from .archive import Archive, open_folder, open_tar, open_zip
from .notes import PICTURE, Draft, clean_name, text_note
from .notion import notion
from .run import Run

log = logging.getLogger(__name__)

# Folders that hold what notes show, rather than being anyone's notebook.
FILES_FOLDER = re.compile(r"^_?(attachments?|assets?|files|images?|img|media|resources)$| files$", re.IGNORECASE)
ADDRESS = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//|/\?item=|#)", re.IGNORECASE)
UNTITLED = {"", "untitled", "new page", "new note"}


@dataclass
class _Note:
    """A note of the archive with the id it will have, and the files it shows or links to, by path."""

    draft: Draft
    ref: str
    id: str
    exists: bool
    files: list[str] = field(default_factory=list)


def import_zip(stream: BinaryIO, notebook_name: str | None = None, folders_as_notebooks: bool = True,
               run: Run | None = None) -> dict:
    """Bring in a zip. Harbour's own export brings back everything in it, tasks and the rest as well as notes."""
    with contextlib.suppress(zipfile.BadZipFile), zipfile.ZipFile(stream) as z:
        if folder := portable.folder_of(z):
            return portable.restore(z, folder, run or Run())
    stream.seek(0)
    with open_zip(stream) as archive:
        return _import_all(archive, notebook_name, folders_as_notebooks, run or Run())


def import_jex(stream: BinaryIO, notebook_name: str | None = None, run: Run | None = None) -> dict:
    with open_tar(stream) as archive:
        return _import_all(archive, notebook_name, True, run or Run())


def import_directory(root: Path, notebook_name: str | None = None, folders_as_notebooks: bool = True,
                     run: Run | None = None) -> dict:
    return _import_all(open_folder(root), notebook_name, folders_as_notebooks, run or Run())


def _import_all(archive: Archive, notebook_name: str | None, folders_as_notebooks: bool, run: Run) -> dict:
    archive.notebook = notebook_name
    # Files the archive can't give at all are told apart from those that are there and wouldn't make a note.
    run.skipped += sum(archive.left_out.values())
    for arrange in [*ARRANGE, notion]:
        arrange(archive)
    find = _Files(archive)
    notes = _read_notes(archive, find, run)
    for path, note in notes.items():
        _point_at_archive(note, path, find, notes)
    _link_by_name(notes)
    shown = {f for n in notes.values() for f in n.files}
    rest = [p for p in archive.entries if p not in notes and p not in shown]
    run.expect(len(notes) + len(rest), archive.left_out)
    notebooks = _Notebooks(archive, [*notes, *rest], folders_as_notebooks, run)

    for path, note in notes.items():
        _try(run, path, lambda path=path, note=note: _save(archive, note, notebooks.of(path, note.draft), run))
    # Only now are the notes linked to all there to be linked to.
    for note in notes.values():
        if not note.exists and "/?item=" in note.draft.body_html:
            with transaction() as c:
                items.update_links(c, note.id, note.draft.body_html)
    for path in rest:
        _try(run, path, lambda path=path: _save_file(archive, path, notebooks.of(path), run))
    return run.counts


def _try(run: Run, path: str, save: Callable[[], bool | None]) -> None:
    """Saves one file and counts it. None from `save` means it has done its own counting."""
    try:
        saved = save()
    except Exception as e:
        _skip_or_raise(e, path)
        saved = False
    if saved:
        run.created += 1
    elif saved is not None:
        run.skipped += 1


def _skip_or_raise(e: Exception, path: str) -> None:
    """A damaged or encrypted file is skipped so the rest still come in. A failure that may pass, or a disk
    problem, stops the import so it's tried again."""
    from ..jobs.queue import transient

    if isinstance(e, OSError) or transient(e):
        raise e
    log.warning("skipped %s: %s", path, e)


class _Files:
    """Finds the file of an archive that a note means."""

    def __init__(self, archive: Archive) -> None:
        self.archive = archive
        self.by_name: dict[str, str] = {}
        self.by_stem: dict[str, str] = {}
        for path in archive.entries:
            p = PurePosixPath(path)
            self.by_name.setdefault(p.name.lower(), path)
            if p.suffix.lower() in PICTURE:
                self.by_stem.setdefault(str(p.with_suffix("")).lower(), path)

    def is_file(self, name: str) -> bool:
        path = self.by_name.get(PurePosixPath(_typed(name)).name.lower())
        return path is not None and not is_note(path)

    def __call__(self, ref: str, note: str) -> str | None:
        """The path a link or picture in the note at `note` leads to: relative to it, as most apps write them, or by
        name alone, wherever the file is, as Obsidian may."""
        for lookup in self.archive.lookups:
            if path := lookup(ref):
                return path
        if not ref or ADDRESS.match(ref):
            return None
        typed = _typed(ref)
        for ref in (typed, re.sub(r"[?#].*$", "", typed)):
            path = posixpath.normpath(posixpath.join(posixpath.dirname(note), ref))
            for found in (path, f"{path}.md"):
                if found in self.archive.entries:
                    return found
            if path := self.by_name.get(PurePosixPath(ref).name.lower()):
                return path
            # Takeout calls a picture .jpeg in the note and .jpg beside it.
            beside = posixpath.normpath(posixpath.join(posixpath.dirname(note), ref))
            if PurePosixPath(ref).suffix.lower() in PICTURE and (path := self.by_stem.get(posixpath.splitext(beside)[0].lower())):
                return path
        return None


def _typed(ref: str) -> str:
    return unicodedata.normalize("NFC", unquote(ref))


def _read_notes(archive: Archive, find: _Files, run: Run) -> dict[str, _Note]:
    notes: dict[str, _Note] = {}
    seen: set[str] = set()
    for path, entry in list(archive.entries.items()):
        if path.lower().endswith(".enex") or not (entry.note or is_note(path)):
            continue
        try:
            data = entry.read()
            draft = entry.note(data) if entry.note else text_note(path, data, find.is_file)
        except Exception as e:
            _skip_or_raise(e, path)
            archive.drop(path)
            run.skipped += 1
            continue
        if draft is None:
            continue
        empty = not items.html_to_text(draft.body_html).strip() and "<img" not in draft.body_html
        if draft.trashed or (empty and draft.title.strip().lower() in UNTITLED):
            archive.drop(path, None if draft.trashed else "empty")
            continue
        if draft.created_at is None and draft.updated_at is None:
            draft.created_at = draft.updated_at = entry.modified
        ref = hashlib.sha256(draft.title.encode() + b"\0" + data).hexdigest()
        if ref in seen:
            archive.drop(path)
            run.skipped += 1
            continue
        seen.add(ref)
        existing = _imported_before(ref, hashlib.sha256(data).hexdigest(), draft.title)
        notes[path] = _Note(draft, ref, existing or run.id_for(ref), bool(existing))
    return notes


def _imported_before(ref: str, older_ref: str, title: str) -> str | None:
    """The note an earlier import made of the same file. Before 25 Dec 2026 its contents alone told it apart, which
    took two notes with the same text for one."""
    with connect() as c:
        row = c.execute("""SELECT id FROM items WHERE source = 'import' AND (source_ref = ? OR (source_ref = ? AND title = ?))""",
                        (ref, older_ref, title)).fetchone()
        return row["id"] if row else None


def _point_at_archive(note: _Note, path: str, find: _Files, notes: dict[str, _Note]) -> None:
    """Points a note's links to other notes at the notes they will be, and notes which files it shows. A link that leads
    nowhere outside its old app is left as words, and a picture that isn't in the archive as its name."""
    if "<a" not in note.draft.body_html and "<img" not in note.draft.body_html:
        return
    soup = BeautifulSoup(note.draft.body_html, "html.parser")
    for tag, attr in (("img", "src"), ("a", "href")):
        for el in soup.find_all(tag):
            ref = str(el.get(attr) or "")
            target = find(ref, path)
            if target is None:
                if not ADDRESS.match(ref) or ref.startswith((":/", "#", "archive:")):
                    el.replace_with(el.get("alt") or PurePosixPath(unquote(ref)).name) if tag == "img" else el.unwrap()
            elif target in notes and tag == "a":
                el[attr] = f"/?item={notes[target].id}"
            elif target not in notes:
                el[attr] = f"archive:{len(note.files)}"
                note.files.append(target)
    note.draft.body_html = str(soup)


def _link_by_name(notes: dict[str, _Note]) -> None:
    """Turns each [[Note]] into a link: to an imported note of that title, file name, path or alias, or else to a note
    of that title already in Harbour."""
    linking = [n for n in notes.values() if "[[" in n.draft.body_html]
    if not linking:
        return
    names: dict[str, str] = {}
    for path, n in notes.items():
        stem = posixpath.splitext(path)[0]
        parts = stem.split("/")
        places = ["/".join(parts[i:]) for i in range(len(parts))]
        for name in (*places, clean_name(parts[-1]), n.draft.title, *n.draft.aliases):
            names.setdefault(name.lower(), n.id)

    with connect() as c:

        def find(name: str) -> str | None:
            name = _typed(name).removesuffix(".md")
            if hit := names.get(name.lower()):
                return hit
            row = c.execute("SELECT id FROM items WHERE title = ? COLLATE NOCASE AND kind = 'note' AND trashed_at IS NULL"
                            " ORDER BY updated_at DESC LIMIT 1", (name,)).fetchone()
            return row["id"] if row else None

        for n in linking:
            n.draft.body_html = markdown_io.link_notes(n.draft.body_html, find) or n.draft.body_html


class _Notebooks:
    """The notebook for each file of an archive: the folder it is in, unless its app says otherwise."""

    def __init__(self, archive: Archive, paths: Iterable[str], by_folder: bool, run: Run) -> None:
        self.archive, self.by_folder, self.run = archive, by_folder, run
        self.ids: dict[str, str] = {}
        folders = {f for p in paths if (f := self._folder(p))}
        same: dict[str, set[str]] = {}
        for f in folders:
            same.setdefault(clean_name(f.rsplit("/", 1)[-1]).lower(), set()).add(f)
        self.names = {f: self._name(f, len(same[clean_name(f.rsplit("/", 1)[-1]).lower()]) > 1) for f in folders}

    @staticmethod
    def _folder(path: str) -> str:
        parts = path.split("/")[:-1]
        while parts and FILES_FOLDER.search(parts[-1]):
            parts.pop()
        return "/".join(parts)

    @staticmethod
    def _name(folder: str, shared: bool) -> str:
        """A folder's own name, with its parent's before it where the archive has two folders of that name."""
        parts = [clean_name(p) for p in folder.split("/")]
        return " / ".join(parts[-2:]) if shared else parts[-1]

    def of(self, path: str, draft: Draft | None = None) -> str | None:
        name = draft.notebook if draft else None
        if name is None and self.by_folder and (folder := self._folder(path)) and folder not in self.archive.loose:
            name = self.names.get(folder)
        name = name or self.archive.notebook
        if not name:
            return None
        if name not in self.ids:
            with transaction() as c:
                self.ids[name] = self.run.notebook(c, name)
        return self.ids[name]


def _save(archive: Archive, note: _Note, notebook_id: str | None, run: Run) -> bool:
    if note.exists:
        with connect() as c:
            return run.already(c, note.id)
    # Its files are stored before the transaction, as uploads are, so it doesn't hold the write lock.
    stored: dict[str, items.StoredFile] = {}
    try:
        for path in dict.fromkeys(note.files):
            entry = archive.entries[path]
            stored[path] = items.put_file(note.id, entry.filename or PurePosixPath(path).name, entry.read())
        if stored:
            _point_at_stored(note, stored)
        with transaction() as c:
            items.create_item(c, kind="note", notebook_id=notebook_id, source="import", source_ref=note.ref, item_id=note.id,
                              status="processing" if stored else "ready", **note.draft.fields())
            run.made(c, note.id)
            for f in stored.values():
                items.record_file(c, f)
            if stored:
                items.enqueue(c, "process", note.id, priority=items.PRIORITY_EXTRACT)
    except BaseException:
        for f in stored.values():
            f.discard()
        raise
    return True


def _point_at_stored(note: _Note, stored: dict[str, items.StoredFile]) -> None:
    """The note's pictures and links to its files, pointed at the copies now stored with it."""
    soup = BeautifulSoup(note.draft.body_html, "html.parser")
    for tag, attr in (("img", "src"), ("a", "href")):
        for el in soup.find_all(tag):
            ref = str(el.get(attr) or "")
            if ref.startswith("archive:"):
                f = stored[note.files[int(ref.removeprefix("archive:"))]]
                el[attr] = f"/api/files/{f.id}/content"
                if tag == "a":
                    el["data-file-id"] = f.id
    note.draft.body_html = str(soup)


def _save_file(archive: Archive, path: str, notebook_id: str | None, run: Run) -> bool | None:
    entry = archive.entries[path]
    data = entry.read()
    if path.lower().endswith(".enex"):
        from .enex import import_enex

        import_enex(io.BytesIO(data), PurePosixPath(path).stem, run)
        return None
    ref = hashlib.sha256(data).hexdigest()
    item_id = items.ingest_file(entry.filename or PurePosixPath(path).name, data, notebook_id=notebook_id, source="import",
                                source_ref=ref, created_at=entry.modified, made=run.made)
    return bool(item_id)
