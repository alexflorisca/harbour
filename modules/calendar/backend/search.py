"""Searching the calendar alone, for the search opened from its page."""

from datetime import UTC, date, datetime

from app import records


def _start(value: str) -> datetime:
    at = datetime.fromisoformat(value)
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def find(q: str, limit: int) -> list[dict]:
    """Events that mention enough of the words. A repeating event is listed at its next time, or its latest when it
    has none to come, since the rest of its times say nothing more."""
    words = records.keywords(q)
    if not words:
        return []
    weight = records.weights(words)
    found = [e for e in records.events(words) if records.score(words, f"{e['title']} {e['text']}", weight) >= records.enough(words)]
    # An all-day event today is still to come until the day is over.
    today = datetime.combine(date.today(), datetime.min.time(), UTC)
    ahead = sorted((e for e in found if _start(e["date"]) >= today), key=lambda e: _start(e["date"]))
    gone = sorted((e for e in found if _start(e["date"]) < today), key=lambda e: _start(e["date"]), reverse=True)
    kept, seen = [], set()
    for e in ahead + gone:
        title = e["title"].casefold().strip()
        if title not in seen:
            seen.add(title)
            kept.append({k: e[k] for k in ("id", "title", "date", "link")})
    return kept[:limit]
