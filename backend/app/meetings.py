"""Meetings: a recording of a conversation turned into a note with a summary and the whole conversation, speaker by
speaker.

A meeting starts as a note holding the recording. The "meeting" job then transcribes it word by word, tells the
voices apart (speakers.py), asks the AI who each voice is and what was agreed, and writes the note. Without an AI
set up, the note still gets the conversation, with voices named Speaker 1, Speaker 2 and so on.
"""

import html
import json
import logging
import re
import sqlite3
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

from bs4 import BeautifulSoup

from . import ai, extract, items, private, quickadd, speakers, tenant
from .dates import written_date
from .db import connect, kv_get, kv_set, placeholders, transaction
from .organise import MAX_INPUT_CHARS

log = logging.getLogger(__name__)

TAG = "meeting"
SOURCE = "meeting"
JOB = "meeting"
# The AI reads at most this much of the conversation; past it, the start and the end are kept.
MOST_FOR_AI = max(MAX_INPUT_CHARS, 120_000)


class AlreadyBegun(Exception):
    """Another device is recording the meeting."""


def start(*, title: str = "", event: dict | None = None, notebook_id: str | None = None, by_itself: bool = False) -> str:
    """A note for a meeting about to be recorded, to write in while it goes on. `event` is the calendar event it
    belongs to, as gcal shapes events, so the note gets its title, time and the names of the people invited. An event has
    one note: recording it again adds to that. `by_itself` is for a planned meeting that nobody pressed anything for,
    which only one device may record."""
    event = _clean_event(event)
    when = _when(event)
    given = title.strip()
    title = (given or (event or {}).get("title") or f"Meeting {written_date(when, '%-d %b %Y, %H:%M')}").strip()[:200]
    ref = _ref(event)
    with transaction() as c:
        if by_itself and ref and _begun(c, [ref]):
            raise AlreadyBegun
        # One in the trash stays there, and makes way for a new one.
        c.execute("UPDATE items SET source_ref = NULL WHERE source = ? AND source_ref = ? AND trashed_at IS NOT NULL", (SOURCE, ref))
        had = c.execute("SELECT id FROM items WHERE source = ? AND source_ref = ?", (SOURCE, ref)).fetchone()
        item_id = had["id"] if had else items.create_item(
            c, kind="note", title=title, title_is_auto=not event and not given, notebook_id=notebook_id, tags=[TAG],
            source=SOURCE, source_ref=ref)
        if event:
            for key, value in {f"meeting_event:{item_id}": json.dumps(event), f"{BEGUN}{item_id}": datetime.now(UTC).isoformat()}.items():
                c.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
    if event:
        plan(event["id"], False)
    return item_id


def event_of(item_id: str) -> dict | None:
    raw = kv_get(f"meeting_event:{item_id}")
    return json.loads(raw) if raw else None


def add_call(item_id: str, filename: str, data, mime: str | None) -> None:
    """Keep the call's sound, recorded apart from the microphone, until the recording comes to join it. It isn't one
    of the note's files: it's only ever heard joined to the microphone."""
    with connect() as c:
        if not c.execute("SELECT 1 FROM items WHERE id = ? AND trashed_at IS NULL", (item_id,)).fetchone():
            raise items.NotFound(item_id)
    stored = items.put_file(item_id, filename, data, mime)
    earlier = _call_of(item_id)
    kv_set(f"meeting_call:{item_id}", json.dumps({"storage_key": stored.key, "filename": stored.filename}))
    if earlier:
        _forget_call(item_id, earlier)
        kv_set(f"meeting_call:{item_id}", json.dumps({"storage_key": stored.key, "filename": stored.filename}))


def _call_of(item_id: str) -> dict | None:
    raw = kv_get(f"meeting_call:{item_id}")
    return json.loads(raw) if raw else None


def _forget_call(item_id: str, call: dict) -> None:
    from .storage import get_storage

    kv_set(f"meeting_call:{item_id}", None)
    try:
        get_storage().delete(call["storage_key"])
    except Exception:  # noqa: BLE001 - only space is lost
        log.exception("couldn't delete the call's sound for %s", item_id)


def add_recording(item_id: str, filename: str, data, mime: str | None, call_offset: float = 0.0) -> None:
    """Put the meeting's recording in its note and queue writing it up."""
    stored = items.put_file(item_id, filename, data, mime)
    try:
        with transaction() as c:
            row = c.execute("SELECT source_ref FROM items WHERE id = ? AND trashed_at IS NULL", (item_id,)).fetchone()
            if not row:
                raise items.NotFound(item_id)
            items.record_file(c, stored)
            c.execute("UPDATE items SET status = 'processing', error = NULL WHERE id = ?", (item_id,))
            items.enqueue(c, JOB, item_id, {"file_id": stored.id, "call_offset": call_offset}, priority=items.PRIORITY_EXTRACT)
    except BaseException:
        stored.discard()
        raise


def _clean_event(event: dict | None) -> dict | None:
    if not event or not event.get("id"):
        return None
    return {
        "id": str(event["id"])[:200],
        "title": str(event.get("title") or "")[:200],
        "start": str(event.get("start") or "")[:40],
        "end": str(event.get("end") or "")[:40],
        "attendees": [str(a)[:100] for a in (event.get("attendees") or [])][:50],
    }


def _ref(event: dict | None) -> str | None:
    """One note per meeting: a recurring meeting's occurrences share an id prefix but not a start."""
    return f"{event['id']}@{event['start']}" if event else None


def _when(event: dict | None) -> datetime:
    try:
        return datetime.fromisoformat(event["start"]).astimezone() if event else datetime.now().astimezone()
    except (KeyError, ValueError):
        return datetime.now().astimezone()


# When recording a meeting last began, by its note.
BEGUN = "meeting_begun:"
# A recording from longer before a meeting than this wasn't of it: someone was trying it out.
EARLY = timedelta(hours=1)


def recorded_for(refs: list[str]) -> set[str]:
    """Which of these events (as `_ref` names them) have been recorded, or are being, so they aren't offered again."""
    if not refs:
        return set()
    with connect() as c:
        return _begun(c, refs)


def _begun(c: sqlite3.Connection, refs: list[str]) -> set[str]:
    rows = c.execute(
        "SELECT source_ref, coalesce(kv.value, created_at) AS begun FROM items LEFT JOIN kv ON kv.key = ? || items.id "
        f"WHERE source = ? AND trashed_at IS NULL AND source_ref IN ({placeholders(refs)})", (BEGUN, SOURCE, *refs)).fetchall()
    return {r["source_ref"] for r in rows if _in_time(r["begun"], r["source_ref"].rpartition("@")[2])}


def _in_time(begun: str, start: str) -> bool:
    try:
        return datetime.fromisoformat(begun).astimezone() >= datetime.fromisoformat(start).astimezone() - EARLY
    except ValueError:
        return True


# ---------- meetings to transcribe when they start ----------

PLANS = "meeting_plans"
PLANS_KEPT = timedelta(days=400)


def planned() -> list[str]:
    """The events to transcribe when they start, by their id alone: one that is moved is still planned, at its new time,
    and one that is cancelled never comes up."""
    return list(json.loads(kv_get(PLANS) or "{}"))


def plan(event_id: str, on: bool) -> None:
    """Have an event transcribed when it starts, or no longer. A device with a microphone does it: see `Meetings` in the
    Mac app."""
    with transaction() as c:
        row = c.execute("SELECT value FROM kv WHERE key = ?", (PLANS,)).fetchone()
        old = (datetime.now(UTC) - PLANS_KEPT).isoformat()
        plans = {k: v for k, v in json.loads(row["value"] if row else "{}").items() if k != event_id and v > old}
        if on:
            plans[event_id] = datetime.now(UTC).isoformat()
        c.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                  (PLANS, json.dumps(plans)))


def note_for(event: dict) -> dict | None:
    """The meeting note made from an event, as {id, title}, even if the event has been moved since."""
    ref = f"{event['id']}@"
    with connect() as c:
        r = c.execute("SELECT id, title FROM items WHERE source = ? AND trashed_at IS NULL "
                      "AND substr(source_ref, 1, length(?)) = ? ORDER BY created_at DESC LIMIT 1", (SOURCE, ref, ref)).fetchone()
    return {"id": r["id"], "title": r["title"]} if r else None


# ---------- what was agreed, as tasks ----------


def _owner() -> str:
    """The name of whoever's library it is, when it is known."""
    return (getattr(tenant.current(), "name", "") or "").strip()


def to_do(item_id: str) -> list[dict]:
    """The action items in a meeting's note that aren't ticked or dealt with yet, as tasks for the person to check. The
    note is read as it stands, so items reworded or added by hand count. Each has the `key` that `dealt_with` takes, and
    `keep` is false when it is for someone else."""
    with connect() as c:
        row = c.execute("SELECT body_html, created_at FROM items WHERE id = ? AND source = ? AND trashed_at IS NULL",
                        (item_id, SOURCE)).fetchone()
    if not row:
        raise items.NotFound(item_id)
    event = event_of(item_id)
    day = (_when(event) if event else datetime.fromisoformat(row["created_at"]).astimezone()).date()
    owner = _owner().lower()
    me = {"me", owner, owner.split()[0]} if owner else {"me"}
    dealt = _dealt(item_id)
    found = []
    for li in BeautifulSoup(row["body_html"], "html.parser").select('li[data-type="taskItem"]'):
        action = _action(li, day, me)
        if li.get("data-checked") != "true" and action and action["key"] not in dealt:
            found.append(action)
    # Without a name to go by, everyone's are as likely to be the person's.
    known = bool(owner)
    return [{**a, "keep": a["keep"] or not known} for a in found]


def _action(li, day: date, me: set[str]) -> dict | None:
    """One tick box: "Sam: send the plans (by Friday)", as `to_html` writes it or as someone typed it."""
    # Boxes under this one are actions of their own.
    parts = [p for p in li.find_all(["p", "strong"]) if p.find_parent("li") is li]
    said = " ".join(" ".join(p.get_text() for p in parts if p.name == "p").split())
    if not said:
        return None
    text, whose = said, True
    name = next((p.get_text().strip() for p in parts if p.name == "strong"), "")
    if name and said.startswith(f"{name}:"):
        whose = name.lower() in me
        if whose:
            text = said[len(name) + 1:].strip()
    read = {"due": None, "time": None}
    if when := re.search(r"\s*\(([^()]{1,60})\)$", text):
        read = quickadd.parse(when[1], today=day)
        if read["due"]:
            text = text[:when.start()]
    return {"type": "task", "key": said, "text": text[:1].upper() + text[1:], "due": read["due"], "time": read["time"],
            "repeat": None, "list": None, "priority": 0, "keep": whose} if text else None


def _dealt(item_id: str) -> list[str]:
    return json.loads(kv_get(f"meeting_dealt:{item_id}") or "[]")


def dealt_with(item_id: str, keys: list[str]) -> None:
    """Don't offer these action items again: they were made into tasks or events, or passed over."""
    kv_set(f"meeting_dealt:{item_id}", json.dumps(list(dict.fromkeys([*_dealt(item_id), *keys]))))


# ---------- the job ----------


def process(item_id: str, payload: dict) -> None:
    from . import extract

    event = event_of(item_id)
    f = recording_of(item_id, payload.get("file_id") or "")
    if call := _call_of(item_id):
        f = _join_call(item_id, f, call, float(payload.get("call_offset") or 0))
    with on_disk(f) as path:
        stereo = extract.decode_audio(path, channels=2)
    stereo = stereo[: len(stereo) // 2 * 2].reshape(-1, 2)
    samples = stereo.mean(axis=1)

    def heard_so_far(text: str) -> None:
        with connect() as c:
            c.execute("UPDATE items SET extracted_text = packtext(?) WHERE id = ?", (text, item_id))

    words = extract.transcribe_words(samples, heard_so_far) if extract.transcription_available() else []
    speech = extract.speech(samples, min_silence_ms=300) if words else []
    attendees = (event or {}).get("attendees") or []
    turns, windows, labels = speakers.diarise(samples, words, speech, most=len(attendees) + 2 if attendees else None)
    me = _recorder(stereo, windows, labels)
    owner = _owner()
    names = _fallback_names(turns, me, owner)
    notes = None
    if turns and ai.available():
        try:
            notes = _ask_ai(turns, names, (event or {}).get("title") or "", attendees, owner, me) or None
        except Exception as e:  # noqa: BLE001 - the conversation is still worth having without the summary
            log.warning("couldn't summarise meeting %s: %s", item_id, e)
        if notes:
            names.update({int(k): v for k, v in notes.get("speakers", {}).items() if str(k).isdigit() and v})
    write_up(item_id, f["id"], to_html(turns, names, notes, event, attendees), notes)


def recording_of(item_id: str, file_id: str) -> sqlite3.Row:
    """The recording a job was queued for; else the latest, for a job queued before it said which."""
    with connect() as c:
        f = c.execute(
            "SELECT * FROM files WHERE item_id = ? AND role = 'original' ORDER BY id = ? DESC, created_at DESC LIMIT 1",
            (item_id, file_id),
        ).fetchone()
    if not f:
        raise items.NotFound(item_id)
    return f


def write_up(item_id: str, file_id: str, body: str, notes: dict | None) -> None:
    """Put the finished write-up in the note, with the title the AI gave it unless the person chose one."""
    with transaction() as c:
        row = c.execute("SELECT title, title_is_auto, body_html FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise items.NotFound(item_id)
        # Notes typed while the meeting was being transcribed stay, above what was made from the recording.
        mine = row["body_html"].strip()
        if mine:
            items.save_revision(c, item_id, force=True)
        new_body = f"{mine}\n{body}" if mine else body
        title = row["title"]
        if row["title_is_auto"] and notes and (notes.get("title") or "").strip():
            title = notes["title"].strip()[:200]
        c.execute("UPDATE files SET text = '', processed = 1 WHERE id = ?", (file_id,))
        # What was said is in the note now. Other files with it, such as slides, are still found by their text.
        texts = [r["text"] for r in c.execute(
            "SELECT text FROM files WHERE item_id = ? AND role = 'original' AND text != '' ORDER BY created_at", (item_id,))]
        c.execute(
            "UPDATE items SET body_html = ?, body_text = ?, title = ?, extracted_text = packtext(?), status = 'ready', "
            "error = NULL WHERE id = ?",
            (new_body, items.html_to_text(new_body), title, "\n\n".join(texts), item_id),
        )
        items.update_links(c, item_id, new_body)
        items.reindex(c, item_id)
        if ai.available():
            items.enqueue(c, "organise", item_id)


@contextmanager
def on_disk(f):
    """A path to a stored file: where it is, or a temporary copy when storage is elsewhere (S3)."""
    import tempfile

    from .storage import get_storage

    storage = get_storage()
    local = storage.local_path(f["storage_key"])
    if local and local.is_file():
        yield str(local)
        return
    with tempfile.NamedTemporaryFile(delete_on_close=False) as tmp:
        tmp.write(storage.read(f["storage_key"]))
        tmp.close()  # Windows lets nothing else read it while it's open.
        yield tmp.name


def _duration(path: str) -> float:
    import subprocess

    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", *extract.ffmpeg_input(path)],
                         capture_output=True, encoding="utf-8", errors="replace", timeout=120).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def join_command(mic: str, call: str, offset: float, length: float, out: str) -> list[str]:
    """ffmpeg joining the microphone (left) and the call (right) into one stereo recording. `offset` is how many
    seconds after the microphone the call started: the call is delayed by that much, or cut when negative."""
    shift = (f"adelay=delays={int(offset * 1000)}:all=1" if offset > 0
             else f"atrim=start={-offset:.3f},asetpts=PTS-STARTPTS" if offset < 0 else "anull")
    graph = (f"[0:a]aresample=48000,aformat=channel_layouts=mono,apad=whole_dur={length:.3f}[l];"
             f"[1:a]aresample=48000,aformat=channel_layouts=mono,{shift},apad=whole_dur={length:.3f}[r];"
             "[l][r]join=inputs=2:channel_layout=stereo[a]")
    return ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *extract.ffmpeg_input(mic), *extract.ffmpeg_input(call), "-filter_complex", graph,
            "-map", "[a]", "-t", f"{length:.3f}", "-c:a", "aac", "-b:a", "96k", out]


def _join_call(item_id: str, mic, call, offset: float):
    """One recording from the microphone and the call's sound, in place of the two. Returns its file row."""
    import os
    import subprocess
    import tempfile

    with on_disk(mic) as mic_path, on_disk(call) as call_path, tempfile.TemporaryDirectory() as folder:
        length = max(_duration(mic_path), _duration(call_path) + offset)
        out = os.path.join(folder, "joined.m4a")
        done = subprocess.run(join_command(mic_path, call_path, offset, length, out), capture_output=True, timeout=1800)
        if done.returncode != 0 or not os.path.exists(out):
            # The microphone alone still makes a note; the call's sound stays attached for another try.
            log.warning("couldn't join the call's sound to %s: %s", item_id, done.stderr.decode(errors="replace")[-300:])
            return mic
        name = os.path.splitext(mic["filename"])[0] + ".m4a"
        with open(out, "rb") as fh:
            stored = items.put_file(item_id, name, fh, "audio/mp4")
    with transaction() as c:
        items.record_file(c, stored)
        row = c.execute("SELECT * FROM files WHERE id = ?", (stored.id,)).fetchone()
    items.remove_file(mic["id"])
    _forget_call(item_id, call)
    return row


def _recorder(stereo, windows: list[tuple[float, float]], labels: list[int]) -> int | None:
    """The voice of whoever recorded, when the recording kept their microphone on the left and the call's sound on
    the right: the speaker who is mostly louder on the left. None for an ordinary recording."""
    import numpy as np

    if not windows or len(stereo) == 0:
        return None
    left, right = stereo[:, 0], stereo[:, 1]
    # A mono recording, or one with the same sound on both sides, says nothing about who is who.
    if float(np.mean(np.abs(left - right))) < 0.05 * (float(np.mean(np.abs(left))) + 1e-6):
        return None
    rate = speakers.SAMPLE_RATE
    louder_left: dict[int, list[bool]] = {}
    for (s, e), who in zip(windows, labels):
        a, b = int(s * rate), int(e * rate)
        louder_left.setdefault(who, []).append(float(np.sqrt(np.mean(left[a:b] ** 2))) >
                                               2 * float(np.sqrt(np.mean(right[a:b] ** 2))))
    share = {who: sum(v) / len(v) for who, v in louder_left.items() if v}
    best = max(share, key=share.get, default=None)
    return best if best is not None and share[best] >= 0.6 else None


def _fallback_names(turns: list[speakers.Turn], me: int | None, owner: str) -> dict[int, str]:
    heard = sorted({t.speaker for t in turns})
    names: dict[int, str] = {}
    n = 1
    for who in heard:
        if who == me:
            names[who] = owner.split()[0] if owner else "Me"
        else:
            names[who] = f"Speaker {n}"
            n += 1
    if len(heard) == 1 and me is None:
        names[heard[0]] = "Speaker"
    return names


def _stamp(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def transcript_text(turns: list[speakers.Turn], names: dict[int, str], numbered: bool = False) -> str:
    """The conversation as plain text, a line a turn. `numbered` labels voices by number, for the AI to name."""
    return "\n".join(f"[{_stamp(t.start)}] {f'Speaker {t.speaker}' if numbered else names.get(t.speaker, '?')}: {t.text}"
                     for t in turns)


SYSTEM = """You write up meetings from their transcripts. The transcript was made by speech recognition, which \
mishears words now and then, and its voices were told apart by machine, as numbered speakers.

Give:
- speakers: a name for each numbered speaker, only where the conversation shows who they are (people address \
each other, introduce themselves, or the invited people make it clear). Otherwise leave that speaker out.
- title: a short title for the meeting (at most 8 words), in the meeting's language.
- summary: two to four sentences on what the meeting was about and where it landed.
- key_points: the main things discussed, each one short sentence.
- decisions: what was agreed, each one short sentence. Empty when nothing was decided.
- action_items: what someone said they or another person would do, each with who (a name, or "" if unclear), \
what, and when if a time was said ("" otherwise).
Write in the meeting's own language. Leave out small talk. Never make up anything that wasn't said."""

SCHEMA = {
    "type": "object",
    "properties": {
        "speakers": {"type": "object", "additionalProperties": {"type": "string"}},
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "decisions": {"type": "array", "items": {"type": "string"}},
        "action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"who": {"type": "string"}, "what": {"type": "string"}, "when": {"type": "string"}},
                "required": ["who", "what", "when"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["speakers", "title", "summary", "key_points", "decisions", "action_items"],
    "additionalProperties": False,
}


def _ask_ai(turns: list[speakers.Turn], names: dict[int, str], title: str, attendees: list[str], owner: str,
            me: int | None) -> dict | None:
    if ai.elsewhere():
        turns = [t for t in turns if not private.sensitive("", t.text)]
        if not turns:
            return None
    text = transcript_text(turns, names, numbered=True)
    if len(text) > MOST_FOR_AI:
        half = MOST_FOR_AI // 2
        text = f"{text[:half]}\n[… the middle of the meeting is left out …]\n{text[-half:]}"
    facts = [f"Meeting: {title}" if title else "No calendar event: the meeting's subject is unknown."]
    if attendees:
        facts.append(f"Invited: {', '.join(attendees)}")
    if owner:
        facts.append(f"Recorded by: {owner}" + (f", who is speaker {me}" if me is not None else ""))
    return ai.ask_json(
        system=SYSTEM, content="\n".join(facts) + f"\n\n<transcript>\n{text}\n</transcript>", schema=SCHEMA, max_tokens=6000)


def to_html(turns: list[speakers.Turn], names: dict[int, str], notes: dict | None, event: dict | None,
            attendees: list[str]) -> str:
    """The note: when and with whom, the summary and what was agreed, then the whole conversation."""
    e = html.escape
    parts: list[str] = []
    facts = []
    when = _when(event) if event else None
    if when:
        facts.append(written_date(when, '%A %-d %B %Y, %H:%M'))
    if turns:
        minutes = max(1, round((turns[-1].end - turns[0].start) / 60))
        facts.append(f"{minutes} min")
    people = attendees or [n for n in dict.fromkeys(names.values()) if not n.startswith("Speaker")]
    if people:
        facts.append("with " + ", ".join(people))
    if facts:
        parts.append(f"<p><em>{e(' · '.join(facts))}</em></p>")
    if not turns:
        parts.append("<p>No speech was heard in this recording.</p>")
        return "\n".join(parts)
    if notes:
        if (notes.get("summary") or "").strip():
            parts += ["<h2>Summary</h2>", f"<p>{e(notes['summary'].strip())}</p>"]
        for heading, key in (("Key points", "key_points"), ("Decisions", "decisions")):
            found = [x.strip() for x in notes.get(key) or [] if x and x.strip()]
            if found:
                parts += [f"<h2>{heading}</h2>", "<ul>" + "".join(f"<li><p>{e(x)}</p></li>" for x in found) + "</ul>"]
        actions = [a for a in notes.get("action_items") or [] if (a.get("what") or "").strip()]
        if actions:
            parts.append("<h2>Action items</h2>")
            rows = []
            for a in actions:
                line = (f"<strong>{e(a['who'].strip())}</strong>: " if (a.get("who") or "").strip() else "") + e(a["what"].strip())
                if (a.get("when") or "").strip():
                    line += f" ({e(a['when'].strip())})"
                rows.append(f'<li data-type="taskItem" data-checked="false"><p>{line}</p></li>')
            parts.append('<ul data-type="taskList">' + "".join(rows) + "</ul>")
    return "\n".join([*parts, "<h2>Conversation</h2>", conversation(turns, names)])


def conversation(turns: list[speakers.Turn], names: dict[int, str]) -> str:
    """Who said what and when, a paragraph a turn."""
    return "\n".join(f"<p><strong>{html.escape(names.get(t.speaker, 'Speaker'))}</strong> "
                     f"<span>{_stamp(t.start)}</span><br>{html.escape(t.text)}</p>" for t in turns)
