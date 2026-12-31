"""Entries added by speaking or typing: "add a journal entry …". They are read here and never reach a model."""

import re
from datetime import UTC, date, datetime

from app.db import new_id
from app.spoken import Spoken

from . import entries

_STARTS = (
    r"(?:(?:make|add|write|create|start|do)(?: me)?\s+)?(?:(?:a|an|another)\s+)?(?:new\s+|quick\s+)?(?:journal|diary) entry\b|"
    r"(?:add|write|put|say)(?: this)? (?:to|in|into) my journal\b|dear (?:diary|journal)\b"
)
_LEAD = re.compile(
    rf"^(?:{_STARTS}|in my journal\b|journal(?=\s*[:,.]| that\b))(?:\s+(?:that says|to say|saying))?(?:\s+that\b)?[\s:,.]*",
    re.IGNORECASE)
_AROUND = re.compile(r"^(?:add|write|put|note)\s+(?P<text>.+?)\s+(?:to|in|into) my journal[.!]*$", re.IGNORECASE)
# "Today was lovely. Put that in my journal"
_BEFORE = re.compile(
    r"^(?P<text>.+?)[\s,.;:!?–-]+(?:(?:please|and|can you|could you)\s+)*(?:add|write|put|save|note)\s+(?:this|that|it|all that)\s+"
    r"(?:to|in|into) (?:my|the) journal(?: please)?[?.!]*$", re.IGNORECASE | re.DOTALL)


def _read(request: str) -> list[dict]:
    if m := _LEAD.match(request):
        return [{"text": request[m.end():]}]
    if m := _AROUND.match(request):
        return [{"text": m["text"]}]
    if m := _BEFORE.match(request):
        return [{"text": m["text"]}]
    return []


def _save(action: dict) -> None:
    entries.add(new_id(), date.today().isoformat(), action["text"], datetime.now(UTC))


spoken = Spoken(kind="journal", label="Journal", read=_read, save=_save, starts=_STARTS, dictated=True, private=r"\bjournal\b|\bdear diary\b|\bdiary entry\b")
