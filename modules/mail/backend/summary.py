"""What's come into the inbox and is still unread, in as few words as it takes: the emails that matter, one short
line each, then a line for the rest. There is no headline, so nothing is said twice.

Without AI it is written from the sorting alone. With AI set up, a refresh asks it to pick and word the emails that
matter, only when there's unread mail it hasn't seen. Reading or archiving mail takes its line away.
"""

import json
import logging
from datetime import UTC, datetime, timedelta

from app import ai, private
from app.db import kv_get, kv_set

log = logging.getLogger(__name__)

HOURS = 24
MAX_FOR_AI = 40
MAX_POINTS = 4
KEY = "mail_summary"

SYSTEM = f"""You write the short summary at the top of someone's email inbox, in calm, friendly, plain British
English. You get the unread conversations from the last day, each with an id, where it was sorted (important: people
they know; new: someone writing for the first time; feed: newsletters; promo: offers; paper: receipts, bookings and notifications),
who it's from, the subject and a preview.

Pick the ones worth knowing about now, most important first: people who need a reply or a decision, then anything
with a deadline or a problem to fix. Usually that's one to three, never more than {MAX_POINTS}. Leave out newsletters, offers,
receipts and routine notifications; the page mentions those itself. If nothing is worth knowing, give no points.

Each point is about one conversation and is one short sentence, about ten words, saying what someone wants or what
happened: "Sam asks if Friday works for the viewing", "Your Arc account closes today". It must make sense on its
own. Don't add advice, don't join two things together and don't invent details. No exclamation marks."""

SCHEMA = {
    "type": "object",
    "properties": {
        "points": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"text": {"type": "string"}, "thread_id": {"type": "string"}},
                "required": ["text", "thread_id"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["points"],
    "additionalProperties": False,
}


def _waiting(found: list[dict]) -> list[dict]:
    """The last day's mail that hasn't been read or put off until a day, newest first."""
    since = (datetime.now(UTC) - timedelta(hours=HOURS)).isoformat()
    return [t for t in found if t["at"] >= since and t["unread"] and not t["answered"] and not t["until"]]


def _names(threads: list[dict], limit: int = 2) -> str:
    names = list(dict.fromkeys(t["sender"] for t in threads))
    shown = names[:limit]
    if len(names) > limit:
        shown.append(f"{len(names) - limit} more")
    return _join(shown)


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _rest(threads: list[dict], also: bool) -> str:
    """One line for the mail without a point of its own: "Also newsletters and receipts". Empty when there's none."""
    people = [t for t in threads if t["box"] in ("important", "new")]
    feed = [t for t in threads if t["box"] == "feed"]
    promo = [t for t in threads if t["box"] == "promo"]
    paper = [t for t in threads if t["box"] == "paper"]
    kinds = [("a newsletter", ["newsletters"], feed), ("an offer", ["promotions"], promo), ("a notice", ["receipts", "notices"], paper)]
    kinds = [k for k in kinds if k[2]]
    if sum(len(found) for *_, found in kinds) == 1:
        quiet = f"{kinds[0][0]} from {kinds[0][2][0]['sender']}"
    else:
        quiet = _join([word for _, words, _ in kinds for word in words]) if kinds else ""
    if people:
        return f"{'Also mail' if also else 'Mail'} from {_names(people)}" + (f", plus {quiet}" if quiet else "")
    return f"{'Also' if also else 'Just'} {quiet}" if quiet else ""


def _plain(waiting: list[dict]) -> list[dict]:
    """The points from the sorting alone: unread mail from people they know."""
    return [{"text": f"{t['sender']}: {t['subject']}", "thread_id": t["id"]}
            for t in waiting if t["box"] == "important"][:MAX_POINTS]


def _cached() -> dict | None:
    """What the AI last said, and the mail it was shown: each conversation's id and when its last message came."""
    cached = json.loads(kv_get(KEY) or "null")
    return cached if cached and "seen" in cached else None


def current(found: list[dict]) -> dict:
    """The summary of these conversations, which may be one account's alone. The AI's points stand until their mail is
    read or gets another message; anything it hasn't seen yet is in the line for the rest."""
    waiting = _waiting(found)
    at = {t["id"]: t["at"] for t in waiting}
    cached = _cached() if ai.available() else None
    points = [p for p in cached["points"] if at.get(p["thread_id"]) == cached["seen"][p["thread_id"]]] if cached else []
    by = "claude" if points else "harbour"
    points = points or _plain(waiting)
    said = {p["thread_id"] for p in points}
    return {"points": points, "rest": _rest([t for t in waiting if t["id"] not in said], also=bool(points)), "by": by}


def prepare() -> None:
    """Ask the AI for a fresh summary when there's unread mail it hasn't seen."""
    from . import inbox

    if not ai.available():
        return
    waiting = _waiting(inbox.threads()[0])
    if ai.elsewhere():
        waiting = [t for t in waiting if not private.sensitive(t["subject"], t["snippet"])]
    seen = {t["id"]: t["at"] for t in waiting}
    cached = _cached()
    if not waiting or (cached and seen.items() <= cached["seen"].items()):
        return
    lines = [json.dumps({"id": t["id"], "place": t["box"], "from": t["sender"], "subject": t["subject"],
                         "preview": t["snippet"]}) for t in waiting[:MAX_FOR_AI]]
    try:
        answer = ai.ask_json(system=SYSTEM, content="<conversations>\n" + "\n".join(lines) + "\n</conversations>",
                             schema=SCHEMA, max_tokens=1500, fallback=False, read_cut_off=True)
    except Exception:
        log.warning("couldn't summarise the inbox", exc_info=True)
        return
    if answer:
        # One point for each conversation, and only for ones it was shown.
        points = {}
        for p in answer["points"]:
            if p["thread_id"] in seen and p["text"].strip():
                points.setdefault(p["thread_id"], {"text": p["text"].strip().rstrip("."), "thread_id": p["thread_id"]})
        kv_set(KEY, json.dumps({"seen": seen, "points": list(points.values())[:MAX_POINTS]}))
