"""Answer questions from the user's own items, citing the items used: with Claude, or the local model without it."""

import json
import logging
import re
from collections.abc import Iterator

import numpy as np

from . import ai, ask_plan, contacts, embeddings, items, listing, private, records, voice
from .db import connect, day_of

log = logging.getLogger(__name__)

MAX_SOURCES = 8
CHARS_PER_SOURCE = 4000
MAX_HISTORY = 10

SYSTEM = """You answer questions using the user's personal knowledge base: their notes, scanned letters and \
documents, emails, voice memo transcripts, calendar events, tasks, reminders, contacts and the records their apps \
keep (bank transactions, habits, plants, meals). The relevant ones are given as numbered sources.

- Answer from the sources. Cite each fact with the source number in square brackets, like [2] or [1][3].
- If the sources don't contain the answer, say so plainly and suggest what to search for instead. Don't guess.
- Be concise and direct. Lead with the answer; use a short list only when there are several distinct facts.
- Dates, amounts, reference numbers and names matter: quote them exactly as they appear.
- A calendar event or task is often the record of when something happened ("Stopped the cream"): its date is the answer.
- Things change, so sources can disagree about a price, a date, an address or a number. Go by the newest one that says it: when an email was sent, a note last edited or, if it wasn't, saved. Then say briefly what the older one says and from when, like "£54 a month since March [2]; your 2023 note says £48 [5]". A newer source that only mentions the subject doesn't outdate an older one that answers.
- When the only source for something that may have changed is over a year old, say how old it is.
- [private] marks a detail Harbour cut out before sending. If it, or a source marked as not shown to you, may hold the answer, \
say it is kept private and to open the source.
- Today's date is {today}."""


def retrieval_query(question: str, history: list[dict]) -> str:
    """Follow-up questions ("and when is it due?") need the earlier question for context to find anything."""
    previous = [m["content"] for m in history if m.get("role") == "user"][-1:]
    return " ".join([*previous, question])


def _best_text(item: dict, query_vec: np.ndarray | None) -> str:
    """The most relevant part of an item that fits in its share of the prompt."""
    full = "\n\n".join(t for t in (item["body_text"], item["extracted_text"]) if t)
    if len(full) <= CHARS_PER_SOURCE or query_vec is None:
        return full[:CHARS_PER_SOURCE]
    with connect() as c:
        rows = c.execute("SELECT idx, text, vec FROM chunks WHERE item_id = ? ORDER BY idx", (item["id"],)).fetchall()
    if not rows:
        return full[:CHARS_PER_SOURCE]
    vecs = np.vstack([embeddings.vector(r["vec"]) for r in rows])
    texts = [embeddings.unpack_text(r["text"]) for r in rows]
    order = np.argsort(-(vecs @ query_vec))
    picked, used = [], 0
    for pos in order:
        text = texts[pos]
        if used + len(text) > CHARS_PER_SOURCE and picked:
            break
        picked.append(int(pos))
        used += len(text)
    # Back in document order so the excerpt reads naturally.
    return "\n…\n".join(texts[p] for p in sorted(picked))


RECORD_SOURCES = 6
PLANNED_ITEMS = 4
MAX_PLANNED_SOURCES = 16


def gather_sources(query: str, plan: dict | None = None) -> list[dict]:
    """Items that match the question, with calendar events, tasks and other records that do. Records that mention
    every word of the question come first, as they are usually the answer itself; records that match part of it
    take every other place among the items.

    With a plan (see ask_plan), each of its searches ranks its own matches, and the lists are fused by reciprocal
    rank, the question's own list counting most: what several searches find rises, and a planned search's best
    match lands among the question's top few. A period of the calendar or a sum of payments comes first."""
    searches = [(query, None, None, MAX_SOURCES, QUESTION_WEIGHT)]
    if plan:
        searches += [(s["words"], s["from"], s["to"], PLANNED_ITEMS, 1.0) for s in plan["searches"]]
    special = []
    if plan and plan.get("calendar"):
        special.append(ask_plan.calendar_source(plan["calendar"]["from"], plan["calendar"]["to"]))
    if plan and plan.get("spending"):
        sp = plan["spending"]
        special.append(ask_plan.spending_source(sp["words"], sp["from"], sp["to"]))
    fused: dict[tuple, float] = {}
    sources: dict[tuple, dict] = {}
    for words, start, end, limit, weight in searches:
        for rank, source in enumerate(_one_search(words, start, end, limit)):
            key = _key(source)
            sources.setdefault(key, source)
            fused[key] = fused.get(key, 0.0) + weight / (FUSION_K + rank + 1)
    ordered = [_record_source(r) for r in special if r]
    ordered += [sources[k] for k in sorted(fused, key=lambda k: -fused[k])]
    ordered = ordered[:MAX_PLANNED_SOURCES if plan else MAX_SOURCES + RECORD_SOURCES]
    return [{**s, "n": n} for n, s in enumerate(ordered, 1)]


QUESTION_WEIGHT = 1.5
# Small, so a list's first places count for much more than its last.
FUSION_K = 10


def _key(source: dict) -> tuple:
    return source.get("record", "item"), source["id"]


def _one_search(words: str, start, end, limit: int) -> list[dict]:
    """One search's sources in order: records matching every word, then items with part-matching records taking
    every other place (often they are the answer in other words, and one left at the end could be cut off)."""
    try:
        found = [r for r in records.find(words, most=RECORD_SOURCES) if ask_plan.within(r, start, end)]
    except Exception:
        log.exception("ask: could not search calendar, tasks and other records")
        found = []
    best = [_record_source(r) for r in found if r["score"] >= 1]
    partial = [_record_source(r) for r in sorted((r for r in found if r["score"] < 1), key=lambda r: -r["score"])]
    items_found = _item_sources(ask_plan.item_query(words, start, end), limit)
    out = list(best)
    while items_found or partial:
        if items_found:
            out.append(items_found.pop(0))
        if partial:
            out.append(partial.pop(0))
    seen, unique = set(), []
    for s in out:
        if _key(s) not in seen:
            seen.add(_key(s))
            unique.append(s)
    return unique


RECORD_KINDS = {"calendar": "calendar for a period", "spending": "payments added up", "event": "calendar event", "task": "task", "reminder": "reminder", "contact": "contact",
                "transaction": "bank transaction", "goal": "savings goal", "habit": "habit", "plant": "plant", "trip": "trip",
                "meal": "meal plan"}


def _record_source(r: dict) -> dict:
    return {"id": r["id"], "title": r["title"], "kind": r["kind"], "source": "record", "notebook": None,
            "created_at": r["date"] or "", "summary": None, "text": r.get("text") or "", "link": r.get("link"),
            "record": RECORD_KINDS.get(r["kind"], r["kind"])}


# How far down the matches to look for a later email from someone whose older one is a source, and how many to add.
LOOK_FOR_NEWER = 30
MOST_NEWER = 2


def _newer(sources: list[dict], rest: list[dict]) -> list[dict]:
    """The latest matching email of each sender whose emails among the sources are all older, for when this year's renewal is
    worded less like the question than last year's."""
    latest: dict[str, str] = {}
    for s in sources:
        if sender := (s.get("email") or {}).get("from"):
            latest[sender] = max(latest.get(sender, ""), s["created_at"])
    newer: dict[str, dict] = {}
    for s in rest:
        sender = (s.get("email") or {}).get("from")
        if sender in latest and s["created_at"] > max(latest[sender], newer.get(sender, {}).get("created_at", "")):
            newer[sender] = s
    return list(newer.values())[:MOST_NEWER]


def _item_sources(query: str, limit: int = MAX_SOURCES) -> list[dict]:
    found = listing.list_items(q=query, limit=max(limit, LOOK_FOR_NEWER))["items"]
    hits = found[:limit] + _newer(found[:limit], found[limit:])
    query_vec = None
    if embeddings.semantic_available() and hits:
        try:
            query_vec = embeddings.query_vector(query).astype(np.float32)
        except Exception:
            log.exception("could not embed the question; using the start of each item")
    sources = []
    for hit in hits:
        item = items.get_item(hit["id"])
        email = item["email"] or {}
        sources.append({
            "id": item["id"], "title": item["title"] or "Untitled", "kind": item["kind"], "source": item["source"],
            "notebook": item["notebook_name"], "created_at": item["created_at"], "edited_at": item.get("edited_at"), "summary": item["summary"],
            "text": _best_text(item, query_vec), "whole": f"{item['body_text']}\n{item['extracted_text']}",
            "link": email.get("link"), "from": email.get("from"),
        })
    return sources


def _dates(s: dict) -> list[str]:
    """How old what it says is, so the newest of two that disagree can be told."""
    made, edited = day_of(s["created_at"]), day_of(s["edited_at"]) if s.get("edited_at") else ""
    if s["source"] == "gmail":
        return [f"Sent: {made}"]
    return [f"Saved: {made}"] + ([f"Last edited: {edited}"] if edited > made else [])


def _source_block(s: dict) -> str:
    if s.get("record"):
        meta = [f"Title: {s['title']}", f"Type: {s['record']}"]
        return f'<source n="{s["n"]}">\n' + "\n".join(meta) + f"\n{s.get('sent', s['text'])}\n</source>"
    meta = [f"Title: {s['title']}", f"Type: {'email' if s['source'] == 'gmail' else s['kind']}", *_dates(s)]
    if s["notebook"]:
        meta.append(f"Notebook: {s['notebook']}")
    if s["summary"]:
        meta.append(f"Summary: {s['summary']}")
    return f'<source n="{s["n"]}">\n' + "\n".join(meta) + f"\n\n{s.get('sent', s['text'])}\n</source>"


LOCAL_SOURCES = 4
LOCAL_CHARS_PER_SOURCE = 1500
LOCAL_SYSTEM = """Answer the question using only the numbered sources from the user's notes, emails, calendar and tasks.
Cite the source number in square brackets after each fact, like [2]. Quote dates, amounts and names exactly.
Only use a source that is about what the question asks. If none is, reply exactly: I couldn't find that in your notes.
If two sources disagree, answer from the newer one and say the older one differs.
Never fill in details the sources don't give. Keep it to a few sentences.
Today's date is {today}."""


def mode() -> str | None:
    """Who answers: the chosen AI ("claude", whichever provider it is) when it's set up, else the small model on this machine, else nobody."""
    from .titles import model_available

    return "claude" if ai.available() else "local" if model_available() else None


# What the page gets of each source.
SHOWN = ("n", "id", "title", "kind", "source", "notebook", "created_at", "link", "from")


def _event(kind: str, data) -> str:
    return f"event: {kind}\ndata: {json.dumps(data)}\n\n"


def _done(answer: str, cited: list[int], sources: list[dict]) -> str:
    """The end of an answer: the sources it cites, and the people it is about. A person whose contact is a source
    has its number (`n`)."""
    try:
        people = contacts.named_in(answer)
        have = {p["id"]: p for p in people}
        for s in sources:
            if s["kind"] == "contact" and s.get("record") and s["n"] in cited and (p := contacts.person(s["id"])):
                if p["id"] not in have:
                    have[p["id"]] = {**p, "said": None}
                    people.append(have[p["id"]])
                have[p["id"]].update(n=s["n"], reach=True)
    except Exception:  # noqa: BLE001 - the answer stands without them
        log.exception("ask: could not look up the people in an answer")
        people = []
    return _event("done", {"cited": cited, "people": people})


def reply_stream(question: str, history: list[dict]) -> Iterator[str]:
    """What comes back for something typed or spoken to Ask. When it asks for something to be added ("remind me to …"), that
    is an `actions` event for the person to check, worked out on this computer. Otherwise it's the answer."""
    # Something the person pasted in isn't a request, and is slow to look through.
    if len(question) <= voice.MAX_INPUT_CHARS:
        try:
            actions = []
            if voice.asks_to_add(question):
                yield _event("status", {"step": "adding"})
                actions = voice.plan(question)
        except Exception:
            log.exception("ask: couldn't tell whether something was to be added")
            actions = []
        if actions:
            yield _event("actions", {"actions": actions, **voice.choices()})
            return
    yield from answer_stream(question, history)


def answer_stream(question: str, history: list[dict]) -> Iterator[str]:
    """Server-sent events: `sources` once, `kept` for any the AI isn't shown, then `text` deltas, then `done` (or `error`)."""
    from datetime import date

    question = question.strip()
    history = [m for m in history if m.get("role") in ("user", "assistant") and m.get("content")][-MAX_HISTORY:]
    local = mode() == "local"
    query = retrieval_query(question, history)
    try:
        sources = gather_sources(query)
        if not local and ask_plan.wanted(question, history, len(sources)):
            yield _event("status", {"step": "planning"})
            plan = ask_plan.make(question, history)
            if plan:
                yield _event("plan", ask_plan.steps(plan))
                sources = gather_sources(query, plan)
        kept = []
        if not local and ai.elsewhere():
            kept = [s for s in sources if not s.get("record") and private.withheld(s["title"], s["whole"])]
            sources = [{**s, "n": n, "sent": private.masked(s["text"], s.get("whole") or "")}
                       for n, s in enumerate((s for s in sources if s not in kept), 1)]
        if local:
            sources = [{**s, "text": s["text"][:LOCAL_CHARS_PER_SOURCE]} for s in sources[:LOCAL_SOURCES]]
    except Exception as e:
        log.exception("ask: retrieval failed")
        yield _event("error", {"message": f"Search failed: {e}"})
        return
    yield _event("sources", [{k: s.get(k) for k in SHOWN}
                             for s in sources])

    if kept:
        yield _event("kept", [{k: s.get(k) for k in SHOWN} for s in kept])

    context = "\n\n".join(_source_block(s) for s in sources) or "(No items matched this question.)"
    if kept:
        context += f"\n\n({len(kept)} more matched but {'is' if len(kept) == 1 else 'are'} not shown to you, as private.)"
    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append({"role": "user", "content": f"<sources>\n{context}\n</sources>\n\nQuestion: {question}"})
    if local and not sources:
        yield _event("text", "I couldn't find anything about that in your notes or emails.")
        yield _event("done", {"cited": [], "people": []})
        return
    if local:
        missing = missing_words(question, sources)
        if missing:
            messages[-1]["content"] += (f"\n\n(None of the sources mention: {', '.join(missing)}. If that is what the "
                                        "question is about, say you couldn't find it.)")
        yield from _answer_locally(messages, sources, date.today())
        return
    try:
        with ai.client().beta.messages.stream(
            model=ai.model(),
            max_tokens=16000,
            system=SYSTEM.format(today=date.today().isoformat()),
            messages=messages,
            output_config={"effort": "low"},
            **ai.FALLBACK,
        ) as stream:
            for text in stream.text_stream:
                yield _event("text", text)
            final = stream.get_final_message()
        if final.stop_reason == "refusal":
            yield _event("error", {"message": "The AI declined to answer this one."})
            return
        answer = ai.text_of(final)
        yield _done(answer, _cited(answer, len(sources)), sources)
    except Exception as e:
        log.exception("ask: the AI call failed")
        yield _event("error", {"message": ai.explain(e)})


def _cited(text: str, count: int) -> list[int]:
    found = re.findall(r"\[(\d+)\]|\bsources? (\d+)\b", text, re.IGNORECASE)
    return sorted({int(a or b) for a, b in found if 0 < int(a or b) <= count})


STOPWORDS = set("""what when where which who whom whose why how does did do is are was were will would could should can
the and for with from that this have has had about into over your you my mine our their there them they need much many
long take make made cook cooking get got any some all more most than then also just like time times goes going
put use used using find tell know show give need needed want says said into does done""".split())


def missing_words(question: str, sources: list[dict]) -> list[str]:
    """Words of the question that no source mentions. The small model happily answers about a carbonara from a
    different pasta recipe, so it is told outright when the sources never name the thing asked about."""
    words = {w for w in re.findall(r"[a-z]{4,}", question.lower()) if w not in STOPWORDS}
    blob = " ".join(f"{s['title']} {s['text']}" for s in sources).lower()
    return sorted(w for w in words if w.rstrip("s") not in blob)


def _named(answer: str, sources: list[dict]) -> list[int]:
    """The small model rarely writes [n], so a source counts as used when the answer names what its title names."""
    if answer.lstrip().startswith("I couldn't find"):
        return []
    text = answer.lower()
    return [s["n"] for s in sources
            if any(w in text for w in re.findall(r"[a-z]{4,}", s["title"].lower()) if w not in STOPWORDS)]


def _answer_locally(messages: list[dict], sources: list[dict], today) -> Iterator[str]:
    count = len(sources)
    from .titles import generate_stream

    # The small model loses the thread with a long history, so it sees only the latest question.
    chat = [{"role": "system", "content": LOCAL_SYSTEM.format(today=today.isoformat())}, messages[-1]]
    written = []
    try:
        for text in generate_stream(chat, max_new_tokens=400):
            written.append(text)
            yield _event("text", text)
        answer = "".join(written)
        yield _done(answer, _cited(answer, count) or _named(answer, sources), sources)
    except Exception:
        log.exception("ask: the local model failed")
        yield _event("error", {"message": "The local model couldn't answer. Try again."})
