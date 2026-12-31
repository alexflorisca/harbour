"""Recordings made in a phone's own recorder app, each turned into a note: what was said, with the recording attached.

The Android app sends every new one (Recordings.java). The same recording can come more than once, as when the phone
didn't hear the answer or is set up again, so a note is made for it only the first time."""

import html
import re
from datetime import UTC, datetime

from . import extract, items, meetings, speakers, titles
from .db import connect, transaction

SOURCE = "recorder"
JOB = "recording"
# About a paragraph of speech, in characters.
PARAGRAPH = 500


def keep(filename: str, data, mime: str | None, recorded_at: datetime, older: bool = False) -> tuple[str, bool]:
    """The note for a recording, and whether it was made now. `older` ones wait until nothing else needs reading."""
    recorded_at = min(recorded_at.astimezone(recorded_at.tzinfo or UTC), datetime.now(UTC))
    item_id = items.new_id()
    stored = items.put_file(item_id, filename, data, mime)
    kept = False
    try:
        with transaction() as c:
            if already := _note_with(c, stored.sha256):
                return already, False
            name = items.title_from_filename(filename)
            unnamed = titles.needs_title(name, True)
            # A name that says what it is was chosen in the recorder app, and stays.
            title = f"Recording {recorded_at:%Y-%m-%d %H.%M}" if unnamed else name[:200]
            made = recorded_at.astimezone(UTC).isoformat(timespec="seconds")
            items.create_item(c, kind="note", title=title, title_is_auto=unnamed, source=SOURCE, source_ref=stored.sha256,
                              status="processing", created_at=made, item_id=item_id)
            items.record_file(c, stored)
            items.enqueue(c, JOB, item_id, {"file_id": stored.id}, priority=-1 if older else items.PRIORITY_EXTRACT)
            kept = True
    finally:
        if not kept:
            stored.discard()
    return item_id, True


def _note_with(c, sha256: str) -> str | None:
    """The note this recording is already in, even one in the trash: throwing it away mustn't bring it back."""
    row = c.execute("SELECT id FROM items WHERE source = ? AND source_ref = ?", (SOURCE, sha256)).fetchone() or c.execute(
        "SELECT item_id AS id FROM files WHERE sha256 = ? AND role = 'original' LIMIT 1", (sha256,)).fetchone()
    return row["id"] if row else None


def process(item_id: str, payload: dict) -> None:
    """Write what was said into the note: in paragraphs, or speaker by speaker when there is more than one voice."""
    f = meetings.recording_of(item_id, payload.get("file_id") or "")
    turns: list[speakers.Turn] = []
    if extract.transcription_available():
        with meetings.on_disk(f) as path:
            samples = extract.decode_audio(path)

        def heard_so_far(text: str) -> None:
            with connect() as c:
                c.execute("UPDATE items SET extracted_text = packtext(?) WHERE id = ?", (text, item_id))

        words = extract.transcribe_words(samples, heard_so_far)
        speech = extract.speech(samples, min_silence_ms=300) if words else []
        turns, _, _ = speakers.diarise(samples, words, speech)
    meetings.write_up(item_id, f["id"], to_html(turns), None)
    _title(item_id)


def _title(item_id: str) -> None:
    """Have the note titled by what was said, unless it has a name."""
    with transaction() as c:
        item = c.execute("SELECT title, title_is_auto, body_text FROM items WHERE id = ?", (item_id,)).fetchone()
        if item and item["body_text"].strip() and titles.titles_available() and titles.needs_title(
                item["title"], bool(item["title_is_auto"])):
            items.enqueue(c, "title", item_id, priority=items.PRIORITY_SOON)


def to_html(turns: list[speakers.Turn]) -> str:
    voices = sorted({t.speaker for t in turns})
    if len(voices) > 1:
        return meetings.conversation(turns, {v: f"Speaker {n}" for n, v in enumerate(voices, start=1)})
    return "\n".join(f"<p>{html.escape(p)}</p>" for t in turns for p in _paragraphs(t.text))


def _paragraphs(text: str) -> list[str]:
    """Someone talking without a pause, cut between sentences into pieces that can be read."""
    found = [""]
    for sentence in re.split(r"(?<=[.!?…])\s+", text.strip()):
        if len(found[-1]) >= PARAGRAPH:
            found.append("")
        found[-1] = f"{found[-1]} {sentence}".strip()
    return [p for p in found if p]
