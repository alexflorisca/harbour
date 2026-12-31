"""Ask's search plan: before answering, the AI says what to look up, so a question can be searched several ways, within
dates, across the calendar for a period, and with spending added up. One extra AI call, then the searches run here.

The plan works the same with every AI (it is a JSON answer, not tool use), so it also works through Claude Code."""

import logging
import re
from datetime import date, timedelta

from . import gcal, records
from . import ai
from .dates import written_date

log = logging.getLogger(__name__)

MAX_SEARCHES = 4
MAX_EVENTS = 60
MAX_SPENDING = 80

SYSTEM = """You plan searches of a person's own data to answer their question: notes, scanned letters, emails, Drive \
files, voice memos, calendar events, tasks, reminders, contacts, bank transactions, habits, plants and meal plans.

Give 1 to 4 keyword searches. Each is a few words likely to appear in what answers the question: the names, \
things and actions, not the question words. Add other words for the same thing where they help ("steroid cream" \
might be written "hydrocortisone" or "eczema cream"; "car" might be the make). Resolve "her", "the boiler" and \
the like from earlier messages. Give dates (YYYY-MM-DD, inclusive) only when the question names a period \
("last November", "this year", "in 2018"). Otherwise leave them null: most questions are about the past, and a \
"when did…", "when is…" or "what day does…" question is answered by finding the thing, whenever it was.
Set calendar only when the question asks what happened or is planned in a named period ("what did we do at half \
term?", "am I free next Friday?"), at most 92 days. Never set it just to look for one event: a search finds that.
Set spending when the question is about how much was spent or paid, with the payee or words to look for and the \
period if one is given.
Today is {today}."""

SCHEMA = {
    "type": "object",
    "properties": {
        "searches": {"type": "array", "items": {
            "type": "object",
            "properties": {"words": {"type": "string"}, "from": {"type": ["string", "null"]}, "to": {"type": ["string", "null"]}},
            "required": ["words", "from", "to"], "additionalProperties": False}},
        "calendar": {"anyOf": [{"type": "null"}, {
            "type": "object", "properties": {"from": {"type": "string"}, "to": {"type": "string"}},
            "required": ["from", "to"], "additionalProperties": False}]},
        "spending": {"anyOf": [{"type": "null"}, {
            "type": "object",
            "properties": {"words": {"type": "string"}, "from": {"type": ["string", "null"]}, "to": {"type": ["string", "null"]}},
            "required": ["words", "from", "to"], "additionalProperties": False}]},
    },
    "required": ["searches", "calendar", "spending"],
    "additionalProperties": False,
}


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


# Questions a plan helps with: sums of money, what happened in a period, and follow-ups that say "it" or "she".
NEEDS_PLAN = re.compile(
    r"\b(how much|spen[dt]|cost|paid|pay|total|what did (?:we|i)|what have (?:we|i)|free on|busy on|"
    r"half term|holiday|weekend|last (?:week|month|year|summer|winter|spring|autumn)|this (?:week|month|year)|"
    r"next (?:week|month)|in (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|in (?:19|20)\d\d|since|between)\b",
    re.IGNORECASE)
FEW_SOURCES = 3


def wanted(question: str, history: list[dict], found: int) -> bool:
    """Whether planning is worth its few seconds. Measured on 79 real questions, a plan didn't find plain lookups
    any better than searching the question, so it is kept for follow-ups, sums, periods, and questions the plain
    search found little for."""
    return bool(history) or found < FEW_SOURCES or bool(NEEDS_PLAN.search(question))


def make(question: str, history: list[dict], today: date | None = None) -> dict | None:
    """The AI's plan for a question, cleaned up; None when it couldn't make one (the caller searches as before)."""
    today = today or date.today()
    earlier = [m for m in history if m.get("role") == "user"][-3:]
    content = "".join(f"Earlier question: {m['content']}\n" for m in earlier) + f"Question: {question}"
    try:
        plan = ai.ask_json(system=SYSTEM.format(today=today.isoformat()), content=content, schema=SCHEMA,
                           max_tokens=2000, read_cut_off=True)
    except Exception:  # noqa: BLE001 - planning is a help; without it Ask searches the question as it is
        log.exception("ask: could not plan the searches")
        return None
    return clean(plan)


def clean(plan) -> dict | None:
    if not isinstance(plan, dict):
        return None
    searches = []
    for s in plan.get("searches") or []:
        if isinstance(s, dict) and str(s.get("words") or "").strip():
            searches.append({"words": str(s["words"]).strip()[:200], "from": _day(s.get("from")), "to": _day(s.get("to"))})
    calendar = plan.get("calendar") if isinstance(plan.get("calendar"), dict) else None
    if calendar:
        start, end = _day(calendar.get("from")), _day(calendar.get("to"))
        calendar = {"from": start, "to": min(end, start + timedelta(days=92))} if start and end and end >= start else None
    spending = plan.get("spending") if isinstance(plan.get("spending"), dict) else None
    if spending:
        spending = {"words": str(spending.get("words") or "").strip()[:200], "from": _day(spending.get("from")),
                    "to": _day(spending.get("to"))}
        spending = spending if spending["words"] else None
    return {"searches": searches[:MAX_SEARCHES], "calendar": calendar, "spending": spending}


def steps(plan: dict) -> list[str]:
    """What the plan looks up, in words, shown while Ask works."""
    out = []
    for s in plan["searches"]:
        out.append(f"Searched for “{s['words']}”" + _period(s["from"], s["to"]))
    if plan["calendar"]:
        out.append("Read the calendar" + _period(plan["calendar"]["from"], plan["calendar"]["to"]))
    if plan["spending"]:
        out.append(f"Added up payments for “{plan['spending']['words']}”" + _period(plan["spending"]["from"], plan["spending"]["to"]))
    return out


def _period(start: date | None, end: date | None) -> str:
    if start and end:
        return f", {written_date(start, '%-d %b %Y')} to {written_date(end, '%-d %b %Y')}"
    if start:
        return f", from {written_date(start, '%-d %b %Y')}"
    if end:
        return f", up to {written_date(end, '%-d %b %Y')}"
    return ""


def item_query(words: str, start: date | None, end: date | None) -> str:
    """The search syntax for words within dates, inclusive."""
    q = words
    if start:
        q += f" after:{start - timedelta(days=1):%Y-%m-%d}"
    if end:
        q += f" before:{end + timedelta(days=1):%Y-%m-%d}"
    return q


def within(r: dict, start: date | None, end: date | None) -> bool:
    day = _day(r.get("date"))
    if not (start or end):
        return True
    return bool(day) and (not start or day >= start) and (not end or day <= end)


def calendar_source(start: date, end: date) -> dict | None:
    """Every event in a period as one source, for "what did we do..." questions."""
    found = gcal.events_between(start, end + timedelta(days=1))[:MAX_EVENTS]
    if not found:
        return None
    lines = []
    for e in found:
        when = e["start"][:10] + ("" if e["all_day"] else " " + e["start"][11:16])
        lines.append(f"- {when}: {e['title']}" + (f" ({e['location']})" if e.get("location") else ""))
    return {"kind": "calendar", "id": f"calendar:{start}:{end}", "title": f"Calendar, {written_date(start, '%-d %b')} to {written_date(end, '%-d %b %Y')}",
            "date": start.isoformat(), "text": "\n".join(lines), "link": "/calendar", "score": 1.0}


def spending_source(words: str, start: date | None, end: date | None) -> dict | None:
    """Payments that match, with their total, as one source."""
    # Words only: a payment that merely means something similar must not be added to the total.
    found = [r for r in records.find(words, most=MAX_SPENDING, per_kind=MAX_SPENDING, kinds={"transaction"}, meaning=False)
             if within(r, start, end)]
    if not found:
        return None
    totals: dict[str, int] = {}
    for r in found:
        if r.get("amount") is not None:
            totals[r.get("currency") or "GBP"] = totals.get(r.get("currency") or "GBP", 0) + r["amount"]
    lines = [f"- {r['date']}: {r['title']}, {r.get('money') or ''}" for r in found]
    total = "; ".join(f"{_money(v, k)}" for k, v in totals.items())
    head = f"{len(found)} matching transactions" + _period(start, end) + (f". Total: {total} (negative is money out)" if total else "")
    return {"kind": "spending", "id": f"spending:{words}:{start}:{end}", "title": f"Payments for “{words}”",
            "date": (start or _day(found[-1]["date"]) or date.today()).isoformat(),
            "text": head + "\n" + "\n".join(lines), "link": "/money?tab=transactions", "score": 1.0}


def _money(pence: int, currency: str) -> str:
    symbol = {"GBP": "£", "EUR": "€", "USD": "$"}.get(currency, currency + " ")
    return f"{'-' if pence < 0 else ''}{symbol}{abs(pence) / 100:,.2f}"
