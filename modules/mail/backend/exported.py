"""What only Harbour has about email: the ones being written, as Markdown files, and where each sender's go, for the
export. Every other email is in Gmail."""

import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import quote

from app import markdown_io
from app.db import connect
from app.export import Files, Part, file_name, front_matter, safe_name, table, unique_name
from app.portable import Attached, Kept

from . import drafts

UNSENT = "mail_drafts WHERE status IN ('draft', 'failed')"


def _write() -> Files:
    with connect() as c:
        unsent = c.execute(f"SELECT * FROM {UNSENT} ORDER BY created_at").fetchall()
        senders = c.execute("SELECT address, box FROM mail_senders ORDER BY address").fetchall()
        files: dict[str, list[tuple[str, str]]] = {}
        for f in c.execute("SELECT id, draft_id, name FROM mail_draft_files ORDER BY added_at, id"):
            files.setdefault(f["draft_id"], []).append((f["id"], f["name"]))
    taken: set[str] = set()
    for d in unsent:
        base = unique_name(safe_name(d["subject"], "No subject"), taken)
        text = front_matter({"subject": d["subject"], "updated": d["updated_at"], **{
            k: [p.get("address") or "" for p in json.loads(d[f"{k}_people"])] for k in ("to", "cc", "bcc")}})
        text += markdown_io.to_markdown(d["html"], heading_style="ATX") + "\n"
        names: set[str] = set()
        for file_id, filename in files.get(d["id"], []):
            name = file_name(filename, names)
            try:
                data = drafts.file_path(d["id"], file_id).read_bytes()
            except FileNotFoundError:
                text += f"\n- {name} (this file is missing)\n"
                continue
            yield f"Unsent emails/{base} files/{name}", data, f"mail_draft_files/{file_id}"
            text += f"\n- [{name}]({quote(f'{base} files/{name}')})\n"
        yield f"Unsent emails/{base}.md", text
    if senders:
        yield "Email senders.csv", table(("Sender", "Goes to"), senders)


def _check_draft(c: sqlite3.Connection, row: dict) -> bool:
    """Whatever it was, it is only a draft now: nothing is sent by being brought back."""
    row["status"], row["token"], row["error"] = "draft", "", ""
    return True


def _path(row: Mapping) -> Path:
    return drafts.file_path(row["draft_id"], row["id"])


def _read(row: Mapping) -> bytes | None:
    return _path(row).read_bytes() if _path(row).is_file() else None


def _put(row: Mapping, data: bytes) -> None:
    path = _path(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


part = Part("mail", "Unsent emails", "Drafts, and where you’ve said each sender’s mail goes. The rest is in Gmail",
            (UNSENT, "mail_senders"), _write, (
    Kept("mail_drafts", "status IN ('draft', 'failed')", check=_check_draft, called="Unsent emails"),
    Kept("mail_draft_files", f"draft_id IN (SELECT id FROM {UNSENT})", refs={"draft_id": "mail_drafts"}, with_new="draft_id",
         attached=Attached(_read, _put, lambda row: _path(row).unlink(missing_ok=True), fill=_put)),
    Kept("mail_senders"),
))
