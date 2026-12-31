"""The journal as a Markdown file for each day, for the export."""

from datetime import datetime
from itertools import groupby
from urllib.parse import quote

from app.db import connect
from app.export import Files, Part, file_name
from app.portable import Attached, Kept


def _write() -> Files:
    with connect() as c:
        entries = c.execute("SELECT id, day, text, written_at FROM journal_entries ORDER BY day, written_at").fetchall()
        files: dict[str, list[tuple[str, str]]] = {}
        for f in c.execute("SELECT id, entry_id, filename FROM journal_files ORDER BY rowid"):
            files.setdefault(f["entry_id"], []).append((f["id"], f["filename"]))
    for day, written in groupby(entries, key=lambda e: e["day"]):
        said, taken = [f"# {day}"], set[str]()
        for e in written:
            said.append(f"## {datetime.fromisoformat(e['written_at']).astimezone():%H:%M}\n\n{e['text']}".rstrip())
            for file_id, filename in files.get(e["id"], []):
                name = file_name(filename, taken)
                with connect() as c:
                    kept = c.execute("SELECT data FROM journal_files WHERE id = ?", (file_id,)).fetchone()
                if kept:
                    yield f"Journal/{day} files/{name}", kept["data"], f"journal_files/{file_id}"
                    said.append(f"- [{name}]({quote(f'{day} files/{name}')})")
        yield f"Journal/{day}.md", "\n\n".join(said) + "\n"


part = Part("journal", "Journal", "Every entry, with its pictures", ("journal_entries",), _write, (
    Kept("journal_entries", order="day, written_at", called="Journal entries"),
    Kept("journal_files", refs={"entry_id": "journal_entries"}, leave=("data",),
         attached=Attached(lambda row: row["data"], lambda row, data: row.update(data=data))),
))
