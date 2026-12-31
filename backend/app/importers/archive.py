"""The files of an import, by path, whatever they came in: a zip, a zip of zips, a folder or a Joplin archive."""

import logging
import re
import struct
import tarfile
import tempfile
import unicodedata
import zipfile
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from ..config import get_settings
from .notes import Draft

log = logging.getLogger(__name__)

SKIP_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", "Icon\r"}
# Notion sends a zip that holds the export in further zips, "ExportBlock-…-Part-1.zip"; Bear's .textpack is a zipped
# .textbundle.
INNER_ZIP = re.compile(r"(?:^|/)ExportBlock-[^/]*\.zip$|-Part-\d+\.zip$|\.textpack$", re.IGNORECASE)


# A zip inside a zip may always unpack to this many bytes, however small it was.
MOST_UNPACKED = 100 * 1024 * 1024


class Refused(Exception):
    """An archive that can't come across cleanly, with what to do instead, for the person to read."""


@dataclass
class Entry:
    """One file of an archive."""

    read: Callable[[], bytes]
    # When the file was last changed, which is all that dates a note in most apps' exports.
    modified: str | None = None
    # What reads it, where its app has a way of its own. Otherwise what it's called decides.
    note: Callable[[bytes], Draft | None] | None = None
    # The name to keep it under, where the archive calls it something else.
    filename: str | None = None


@dataclass
class Archive:
    entries: dict[str, Entry]
    # What didn't come in and why, as {reason: how many}.
    left_out: Counter = field(default_factory=Counter)
    # Other ways this app's notes name a file of the archive than by its path: given the address, the path or None.
    lookups: list[Callable[[str], str | None]] = field(default_factory=list)
    # The notebook for what is in no folder, and folders that aren't notebooks.
    notebook: str | None = None
    loose: set[str] = field(default_factory=set)

    def drop(self, path: str, why: str | None = None) -> None:
        self.entries.pop(path, None)
        if why:
            self.left_out[why] += 1


def _skip(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return any(p.startswith(".") or p == "__MACOSX" for p in parts) or PurePosixPath(path).name in SKIP_NAMES


def _path(info: zipfile.ZipInfo) -> str:
    """A zip entry's path. The Mac's own Compress writes names in UTF-8 without saying so, and splits an accent from
    its letter; notes link to files by the name as typed."""
    name = info.filename
    if not info.flag_bits & 0x800:
        try:
            name = name.encode("cp437").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return unicodedata.normalize("NFC", name)


def _stamp(seconds: float) -> str | None:
    """A file's date as notes store theirs, or None for one that says nothing: before 1981 or yet to come."""
    now = datetime.now(UTC).timestamp()
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds") if 347155200 < seconds <= now + 86400 else None


def _modified(info: zipfile.ZipInfo) -> str | None:
    """When a zipped file was last changed: the exact time where the zip has it, otherwise the local time it gives."""
    extra, at = info.extra, 0
    while at + 4 <= len(extra):
        kind, size = struct.unpack_from("<HH", extra, at)
        if kind == 0x5455 and size >= 5 and at + 9 <= len(extra) and extra[at + 4] & 1:
            return _stamp(struct.unpack_from("<i", extra, at + 5)[0])
        at += 4 + size
    try:
        return _stamp(datetime(*info.date_time).timestamp())
    except (ValueError, OverflowError):
        return None


@contextmanager
def open_zip(stream: BinaryIO) -> Iterator[Archive]:
    """The files of a zip, and of the zips it is made of, readable while this is open."""
    archive = Archive({})
    opened: list = []
    try:
        zf = zipfile.ZipFile(stream)
        opened.append(zf)
        _add_zip(archive, zf, opened)
        yield archive
    finally:
        for f in reversed(opened):
            f.close()


def _add_zip(archive: Archive, zf: zipfile.ZipFile, opened: list, within: str = "", inner: bool = False) -> None:
    for info in zf.infolist():
        path = _path(info)
        if info.is_dir() or _skip(path):
            continue
        if not inner and INNER_ZIP.search(path):
            # A zip hardly gets smaller when zipped again. One that did was made to fill the disk.
            if info.file_size > max(MOST_UNPACKED, info.compress_size * 10):
                archive.left_out["damaged"] += 1
                continue
            part = tempfile.TemporaryFile()  # noqa: SIM115 (kept open while the archive is)
            opened.append(part)
            with zf.open(info) as f:
                while chunk := f.read(1 << 20):
                    part.write(chunk)
            try:
                part_zip = zipfile.ZipFile(part)
            except zipfile.BadZipFile:
                archive.left_out["damaged"] += 1
                continue
            opened.append(part_zip)
            _add_zip(archive, part_zip, opened, str(PurePosixPath(path).parent) if "/" in path else "", inner=True)
            continue
        # Checked before decompressing, so a small zip can't expand into more memory than the machine has.
        if info.file_size > get_settings().max_file_mb * 1024 * 1024:
            log.warning("skipped %s in the zip: larger than the file size limit", path)
            archive.left_out["larger than the file size limit"] += 1
            continue
        archive.entries[f"{within}/{path}" if within else path] = Entry(partial(zf.read, info), _modified(info))


@contextmanager
def open_tar(stream: BinaryIO) -> Iterator[Archive]:
    """The files of a tar, which is what a Joplin .jex is."""
    try:
        tar = tarfile.open(fileobj=stream)  # noqa: SIM115 (closed below)
    except tarfile.TarError:
        raise Refused("This file isn’t a Joplin export.") from None
    with tar:
        archive = Archive({})
        for info in tar:
            path = unicodedata.normalize("NFC", info.name.removeprefix("./"))
            if not info.isfile() or _skip(path):
                continue
            if info.size > get_settings().max_file_mb * 1024 * 1024:
                archive.left_out["larger than the file size limit"] += 1
                continue
            archive.entries[path] = Entry(partial(_read_tar, tar, info), _stamp(info.mtime))
        yield archive


def _read_tar(tar: tarfile.TarFile, info: tarfile.TarInfo) -> bytes:
    f = tar.extractfile(info)
    return f.read() if f else b""


def open_folder(root: Path) -> Archive:
    entries = {}
    for path in sorted(root.rglob("*")):
        rel = unicodedata.normalize("NFC", path.relative_to(root).as_posix())
        if path.is_file() and not _skip(rel):
            entries[rel] = Entry(path.read_bytes, _stamp(path.stat().st_mtime))
    return Archive(entries)
