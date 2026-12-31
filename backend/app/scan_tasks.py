"""Read a photo or scan of a handwritten to-do list and find the tasks on it, for the person to check before saving.
`read` is for a page the person says is a list; `look` decides whether one just scanned or uploaded is.

Claude reads handwriting well, so it does the reading when it's set up. Without it, Tesseract reads the page and each
line becomes a task; that copes with neat print but not with most handwriting."""

import io
import logging
import re
from datetime import date

from . import ai, private, quickadd, tasks
from .extract import ocr_available
from .pictures import open_picture

log = logging.getLogger(__name__)

MAX_PAGES = 5
MAX_TASKS = 50
# Claude reads images up to about this many pixels on the long edge; anything bigger is scaled down anyway.
MAX_EDGE = 1568

SYSTEM = """You read photos and scans of handwritten to-do lists and notes, and pick out the tasks on them.

For each task still to do, return:
- text: the task in the writer's own words, corrected only where the handwriting is clearly misspelt or \
abbreviated past reading ("ring dentist", "Buy milk"). Leave out bullets, checkboxes, numbers and any date, time, \
list or priority you return separately.
- due: the date it's due (YYYY-MM-DD) if the page gives one for it, or for the section it is in. Resolve weekdays \
and phrases like "tomorrow" or "next week" from today's date. Null if there's none.
- time: the time of day it's for (HH:MM, 24-hour) if the page gives one. Null if there's none.
- list: when the page or its section has a heading that names a kind of list ("Shopping", "Work", "House"), that \
heading, reusing the matching existing list's name when one fits. Null if there's none.
- priority: 1 when it's marked urgent or important (a star, "!!", underlined twice, "urgent"), else 0.

Leave out items that are ticked, crossed out or struck through, the headings themselves, and anything that isn't \
something to do (doodles, phone numbers on their own, the date at the top). If a task has sub-items, return each \
sub-item as its own task, with the parent's words added where they're needed to make sense ("Party: order cake").

Also return written: what the page says, line by line, as plain text."""

LOOK_SYSTEM = SYSTEM.replace("You read photos and scans of handwritten to-do lists and notes, and pick out the tasks on them.", """\
You look at a page someone has just scanned or photographed for their notes, and say whether it holds things for them \
to do.

First decide kind:
- "list": the page is a to-do, shopping or packing list: nearly all of it is things to do, get or bring.
- "some": it's the person's own notes about something else (a meeting, a project, measurements), with at least one \
thing they plainly wrote down to do.
- "none": anything else: a letter, form, receipt, bill, recipe, menu, timetable, book or article, a slide, a sign, a \
screenshot, a picture with no writing. Something a letter or notice asks the reader to do doesn't count.
When unsure between two, choose the later one. For "none", return no tasks.""") + " For \"none\", leave it empty."

SCHEMA = {
    "type": "object",
    "properties": {
        "written": {"type": "string"},
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "due": {"type": ["string", "null"]},
                    "time": {"type": ["string", "null"]},
                    "list": {"type": ["string", "null"]},
                    "priority": {"type": "integer"},
                },
                "required": ["text", "due", "time", "list", "priority"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["written", "tasks"],
    "additionalProperties": False,
}

LOOK_SCHEMA = {
    **SCHEMA,
    "properties": {"kind": {"type": "string", "enum": ["list", "some", "none"]}, **SCHEMA["properties"]},
    "required": ["kind", *SCHEMA["required"]],
}


class Unreadable(ValueError):
    """The file isn't an image or PDF that can be read."""


def available() -> str | None:
    """Who reads the page: Claude, Tesseract on this machine, or nobody."""
    return "claude" if ai.sees() else "ocr" if ocr_available() else None


def pages(data: bytes, filename: str, mime: str) -> list[bytes]:
    """The pages of a photo or PDF, as JPEGs small enough to send, in order."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    images = []
    if mime == "application/pdf" or filename.lower().endswith(".pdf"):
        import pymupdf

        try:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                for page in list(doc)[:MAX_PAGES]:
                    # No bigger than is sent on: a page can claim to be metres across, and fill the memory drawn at 150 dpi.
                    zoom = min(150 / 72, MAX_EDGE / max(page.rect.width, page.rect.height))
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                    images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
        except (pymupdf.FileDataError, RuntimeError) as e:
            raise Unreadable("That PDF couldn't be opened.") from e
    else:
        try:
            images.append(ImageOps.exif_transpose(open_picture(data)))
        except (UnidentifiedImageError, OSError) as e:
            raise Unreadable("That isn't a photo or PDF Harbour can read.") from e
    out = []
    for img in images:
        img = img.convert("RGB")
        img.thumbnail((MAX_EDGE, MAX_EDGE))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        out.append(buf.getvalue())
    if not out:
        raise Unreadable("That PDF has no pages.")
    return out


def _valid_due(value) -> str | None:
    try:
        return date.fromisoformat(str(value)).isoformat() if value else None
    except ValueError:
        return None


def _valid_time(value) -> str | None:
    return value if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(value or "")) else None


def _action(text: str, due: str | None = None, list_name: str | None = None, priority: int = 0,
            time: str | None = None) -> dict | None:
    text = re.sub(r"\s+", " ", text).strip(" -•*·,;")
    if not text:
        return None
    return {"type": "task", "text": text[:1].upper() + text[1:], "due": _valid_due(due), "time": _valid_time(time), "repeat": None,
            "list": (list_name or "").strip() or None, "priority": 1 if priority == 1 else 0}


def _ask(jpegs: list[bytes], question: str, system: str, schema: dict) -> dict | None:
    """The AI's answer about some pages, with the tasks in it as actions."""
    today = date.today()
    existing = [l["name"] for l in tasks.lists()]
    content = [ai.jpeg_block(j) for j in jpegs]
    content.append({"type": "text", "text": (
        f"Today is {today.strftime('%A')} {today.isoformat()}.\n"
        f"Existing task lists: {', '.join(existing) or '(none)'}\n\n{question}"
    )})
    found = ai.ask_json(system=system, content=content, schema=schema, max_tokens=8000)
    if found is None:
        return None
    actions = [a for t in found["tasks"] if (a := _action(t["text"], t.get("due"), t.get("list"), t.get("priority", 0), t.get("time")))]
    return {**found, "actions": actions[:MAX_TASKS]}


def _read_with_claude(jpegs: list[bytes]) -> dict:
    question = "Find the tasks on this page." if len(jpegs) == 1 else "Find the tasks on these pages, in order."
    found = _ask(jpegs, question, SYSTEM, SCHEMA)
    return {"text": found["written"].strip(), "actions": found["actions"]} if found else {"text": "", "actions": []}


# A ticked or crossed box at the start of a line, as Tesseract tends to read one: [x], ☑, ✓, ✔, ✗.
DONE_MARK = re.compile(r"^\s*(?:\[[xX✓✔]\]|[☑☒✓✔✗✘])")
BULLET = re.compile(r"^\s*(?:[-–—•*·>o□☐]|\[\s?\]|\(\s?\)|\d{1,2}[.)])\s+")


def lines_to_actions(text: str) -> list[dict]:
    """Each line of a page read without Claude, as a task, with any date in it read the way quick add reads one.
    A line that ends with a colon is a heading: the lines under it go on that list."""
    actions = []
    heading = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.endswith(":") and len(line) <= 40:
            heading = line[:-1].strip() or None
            continue
        if DONE_MARK.match(line) or len(re.sub(r"\W", "", line)) < 2:
            continue
        parsed = quickadd.parse(BULLET.sub("", line))
        if a := _action(parsed["text"], parsed["due"], parsed["list"] or heading, parsed["priority"], parsed["time"]):
            actions.append(a)
    return actions[:MAX_TASKS]


def _read_with_tesseract(jpegs: list[bytes]) -> dict:
    from .extract import _ocr_image

    text = "\n".join(_ocr_image(j) for j in jpegs).strip()
    return {"text": text, "actions": lines_to_actions(text)}


def read(data: bytes, filename: str, mime: str) -> dict:
    """The page's text and the tasks found on it: {"text", "actions"}, each action shaped like a spoken command's
    so it is saved the same way. Raises Unreadable for a file that isn't a page, and RuntimeError when nothing on
    this machine can read one."""
    who = available()
    if not who:
        raise RuntimeError("Reading handwriting needs Claude (ANTHROPIC_API_KEY) or Tesseract.")
    jpegs = pages(data, filename, mime)
    if who == "claude" and not (ai.elsewhere() and ocr_available()):
        return _read_with_claude(jpegs)
    here = _read_with_tesseract(jpegs)
    # A photo can't have details cut from it, so one that shows any is only read on this computer.
    return here if who == "ocr" or private.sensitive("", here["text"]) else _read_with_claude(jpegs)


# ---------- deciding whether a page is a list ----------

NOTHING = {"kind": "none", "actions": []}
# How sure Tesseract is of a page's words, out of 100, when it is print rather than handwriting. Neat handwriting can
# pass CLEAR but not CERTAIN, so between the two the shape of the page decides.
CLEAR = 75
CERTAIN = 95
CLEAR_WORDS = 30
SHORT_LINE = 8
PRICE = re.compile(r"\d[.,]\d\d\b")
BOX = re.compile(r"^\s*(?:[□☐☑☒✓✔]|\[[ xX✓✔]?\])")
LIST_HEADING = re.compile(r"^\W*(?:to[- ]?dos?(?: list)?|things to do|tasks|(?:shopping|packing) list)\W*$", re.I)


def _is_print(text: str, words: int, sureness: float) -> bool:
    """Whether a page is clear print, from how sure Tesseract was of it. One it is only fairly sure of may be a neatly
    handwritten list when nearly all its lines are short, unless it has prices down it, as a receipt does."""
    if words < CLEAR_WORDS or sureness < CLEAR:
        return False
    if sureness >= CERTAIN:
        return True
    lines = text.splitlines()
    short = sum(len(line.split()) <= SHORT_LINE for line in lines)
    return short < len(lines) * 3 / 4 or sum(bool(PRICE.search(line)) for line in lines) >= 2


def _read_here(jpegs: list[bytes]) -> tuple[str, bool]:
    """The pages' text as Tesseract reads it, and whether it is clear print, which it reads well."""
    import pytesseract
    from PIL import Image

    from .config import get_settings

    lines: dict[tuple, list[str]] = {}
    sure = letters = words = 0
    for n, jpeg in enumerate(jpegs):
        found = pytesseract.image_to_data(Image.open(io.BytesIO(jpeg)).convert("L"), lang=get_settings().ocr_languages,
                                          timeout=180, output_type=pytesseract.Output.DICT)
        for i, word in enumerate(found["text"]):
            if not word.strip():
                continue
            lines.setdefault((n, found["block_num"][i], found["par_num"][i], found["line_num"][i]), []).append(word)
            sure += max(float(found["conf"][i]), 0) * len(word)
            letters += len(word)
            words += 1
    text = "\n".join(" ".join(line) for line in lines.values())
    return text, _is_print(text, words, sure / letters if letters else 0)


def _printed_text(data: bytes, filename: str, mime: str) -> str:
    """The text a PDF already carries. One made on a computer has it; a scan doesn't."""
    if mime != "application/pdf" and not filename.lower().endswith(".pdf"):
        return ""
    import pymupdf

    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            # Nobody writes a to-do list this long, and it would be slow to read.
            return "too long" if doc.page_count > MAX_PAGES else "\n".join(page.get_text() for page in doc).strip()
    except (pymupdf.FileDataError, RuntimeError) as e:
        raise Unreadable("That PDF couldn't be opened.") from e


def _listed(text: str) -> dict:
    """Whether text read here is a list. Bullets alone aren't enough, since plenty of print has them."""
    lines = [line for line in text.splitlines() if line.strip()]
    heading = next((i for i, line in enumerate(lines[:3]) if LIST_HEADING.match(line)), None)
    if heading is None and sum(bool(BOX.match(line)) for line in lines) < max(2, len(lines) / 2):
        return NOTHING
    actions = lines_to_actions("\n".join(lines if heading is None else lines[heading + 1:]))
    return {"kind": "list", "actions": actions} if actions else NOTHING


def look(data: bytes, filename: str, mime: str, scanned: bool) -> dict:
    """Whether a page just added is a to-do list, or notes with things to do on them: {"kind": "list", "some" or
    "none", "actions"}. Nobody asked for it to be read this way, so it is sent to an AI only when it could be
    handwriting: never when it is clear print or shows anything private. `scanned` means taken with the document
    scanner, so it is a page rather than any old photo."""
    who = available()
    if not who or _printed_text(data, filename, mime):
        return NOTHING
    jpegs = pages(data, filename, mime)
    if ocr_available():
        text, clear = _read_here(jpegs)
        if private.sensitive(filename, text):
            return NOTHING
        # A photo of a view or a person has next to nothing Tesseract takes for writing.
        if not scanned and len(re.sub(r"[\W_]", "", text)) < 8:
            return NOTHING
        if clear or who == "ocr":
            return _listed(text)
    elif ai.elsewhere() and not scanned:
        return NOTHING
    found = _ask(jpegs, "What is on this page?" if len(jpegs) == 1 else "What is on these pages?", LOOK_SYSTEM, LOOK_SCHEMA)
    if not found or found["kind"] not in ("list", "some") or not found["actions"]:
        return NOTHING
    return {"kind": found["kind"], "actions": found["actions"]}
