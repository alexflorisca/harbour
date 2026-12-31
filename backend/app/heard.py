"""What spoken words name: people, task lists, and the notes there already are.

It works both ways. The speech model is told the names it is likely to hear, so it writes them as they are spelt
(`hints`). Then what was heard is matched to them: a first name to the person most likely meant, "the shopping list" to
the list, "my garden note" to the note to add to. Everything here is only a suggestion, which the person checks before it
is saved."""

import html
import logging
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from bs4 import BeautifulSoup

from . import contacts, listing, shopping_words
from .db import connect
from .first_names import ALSO_WORDS, FIRST_NAMES

log = logging.getLogger(__name__)

# ---------- names for the speech model ----------

# Whisper reads at most 224 tokens of context, and what was just said has to fit too.
MOST_PEOPLE, MOST_LISTS, MOST_NOTES = 220, 80, 150


def _lists() -> list[str]:
    """The names of the task lists."""
    # Imported here since tasks needs this module, by way of what goes with a task.
    from . import tasks

    return [x["name"] for x in tasks.lists()]


def _fit(names: list[str], chars: int) -> str:
    kept: list[str] = []
    for name in dict.fromkeys(names):
        if sum(map(len, kept)) + 2 * len(kept) + len(name) > chars:
            break
        kept.append(name)
    return ", ".join(kept)


def hints() -> str:
    """The names someone is most likely to say, as words the speech model reads before listening. Empty when there are
    none, or they can't be read: speech is heard without them."""
    try:
        people = sorted((p for p in contacts.known() if p["given"] and p["family"] and (p["sent"] or p["source"] != "email")),
                        key=lambda p: (p["sent"] + p["received"], p["sent"]), reverse=True)
        parts = [("People", _fit([_name(p) for p in people], MOST_PEOPLE)),
                 ("Lists", _fit(_lists(), MOST_LISTS)),
                 ("Notes", _fit([n["title"] for n in titled_notes(20) if len(n["title"]) <= 40], MOST_NOTES))]
    except Exception:
        log.exception("couldn't gather names for the speech model")
        return ""
    return " ".join(f"{label}: {names}." for label, names in parts if names)


# ---------- people ----------

# Written as they are said, whoever they are in the address book.
FAMILY = frozenset("mum mom mummy mommy dad daddy nan nana nanny gran granny grandma grandpa grandad granddad".split())
_TO_SOMEONE = re.compile(r"\b(?:call|ring|phone|text|email|message|ask|tell|see|meet|visit|thank|invite|remind|with|chase|contact)\s+$",
                         re.IGNORECASE)
_A_THING = re.compile(r"\b(?:the|a|an|this|that)\s+$", re.IGNORECASE)
MOST_CHOICES = 6


def _name(p: dict) -> str:
    return f"{p['given']} {p['family']}" if p["given"] and p["family"] else p["name"]


def is_a_name(text: str, called: contacts.Called) -> bool:
    """Whether a word is there as someone's name. Address books also hold plumbers, taxis and places, so a word that
    isn't a common first name has to be said as one: "call Ngozi", not "trip to Bristol"."""
    word, before = text[called.start:called.end].split()[0].lower(), text[:called.start]
    if word in FAMILY or _A_THING.search(before):
        return False
    return (word in FIRST_NAMES and (word not in ALSO_WORDS or bool(before.strip()))) or (
        text[called.start].isupper() and _TO_SOMEONE.search(before) is not None)


def with_people(text: str, book: dict[str, list[dict]] | None = None) -> tuple[str, list[dict]]:
    """The text with whoever it calls by first name written in full, and who they were taken to be, for the person to
    change: [{"said", "name", "options"}]. `name` is what the text now has; it is as said when it could be several people."""
    people: list[dict] = []
    out, at, seen = "", 0, set()
    for called in contacts.names_in(text, book, heard=True):
        if called.in_full or called.start < at or not is_a_name(text, called):
            continue
        said = text[called.start:called.end]
        options = list(dict.fromkeys(_name(p) for p in ([called.person] if called.person else []) + called.people))[:MOST_CHOICES]
        name = _name(called.person) if called.person else said
        if said.lower() in seen or options == [said]:
            continue
        seen.add(said.lower())
        out += text[at:called.start] + name
        at = called.end
        people.append({"said": said, "name": name, "options": options})
    return out + text[at:], people


# ---------- task lists ----------


def task_list(said: str) -> str | None:
    """The list that was meant, however it was heard: "food shop" for "Food shopping". None for one there isn't yet."""
    from . import shopping

    if shopping_words.is_name(said):
        return shopping.called(said)
    names = _lists()
    if (exact := next((n for n in names if _same(n, said)), None)) is not None:
        return exact
    words = title_words(said)
    part = [n for n in names if words and words <= title_words(n)]
    if len(part) == 1:
        return part[0]
    alike = [n for n in names if _alike(n, said) >= 0.8]
    return max(alike, key=lambda n: _alike(n, said)) if alike else None


def _same(a: str, b: str) -> bool:
    def plain(s: str) -> str:
        return re.sub(r"[\s_-]+", " ", s).strip().casefold()

    return plain(a) == plain(b)


def _alike(a: str, b: str) -> float:
    return SequenceMatcher(None, a.casefold(), b.casefold()).ratio()


# ---------- notes there already are ----------

_SMALL = {"a", "an", "the", "my", "our", "some", "and", "of", "for", "to", "with", "in", "on", "about", "note"}


def title_words(text: str) -> set[str]:
    """The words that tell one title from another, without plurals."""
    words = (re.sub(r"(?<=\w{3})s$", "", w) for w in re.findall(r"[^\W_]+", re.sub(r"['’]s\b", "", text.casefold())))
    return {w for w in words if w not in _SMALL}


def titled_notes(limit: int = -1) -> list[dict]:
    """Titled notes that can be written in, the one changed last first."""
    with connect() as c:
        rows = c.execute(
            """SELECT id, title FROM items WHERE kind = 'note' AND trashed_at IS NULL AND title != ''
               AND source NOT IN ('gmail', 'drive') ORDER BY coalesce(edited_at, updated_at) DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(r) for r in rows]


MOST_NOTES_OFFERED = 5


def recent_notes() -> list[dict]:
    """The notes changed last, to choose from when none was named."""
    return titled_notes(MOST_NOTES_OFFERED)


# Mishearings are only looked for among the notes used most recently, as comparing letters is slow.
MISHEARD_AMONG = 500
_LATEST = re.compile(r"^(?:last|latest|most recent|previous)$", re.IGNORECASE)


# A title in the middle of a request can have anything in it: commas, full stops, "to the". So one that is recognised stands
# as a single made-up word while the request is read, and is put back afterwards.
_STANDS_FOR = re.compile(r"\bzq([0-9a-f]{32})\b", re.IGNORECASE)
_WHERE_NAMED = re.compile(
    r"\b(?:(?P<called>notes?\s+(?:about|called|named|titled))|to|in|into|on|onto|update)\s+(?P<the>(?:the|my|our|that)\s+)?[^\w\s]*(?=\w)",
    re.IGNORECASE)
_IS_ADDING = re.compile(r"\b(?:add|append|put|write|save|jot|update)\b", re.IGNORECASE)
_THEN_NOTE = re.compile(r"[^\w\s]*\s+notes?\b", re.IGNORECASE)
_THEN_ENDS = re.compile(r"[^\w\s]*(?:\s*$|\s+(?:that|saying|to say|with)\b)|[^\w\s]*[.!?:;,]\s", re.IGNORECASE)
_TOKEN = re.compile(r"[^\W_]+")


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(_TOKEN.findall(text.casefold()))


def mark_titles(text: str) -> tuple[str, dict[str, str]]:
    """A request with the note titles it names each made one word, whatever punctuation they have or were said without, and
    what stood there for `unmark`. The start of a title is enough when it is called a note."""
    if not _IS_ADDING.search(text) or not (places := list(_WHERE_NAMED.finditer(text))):
        return text, {}
    lists = {_tokens(x) for x in _lists()}
    whole: dict[tuple[str, ...], str] = {}
    starts: dict[tuple[str, ...], str] = {}
    ends: dict[str, str] = {}
    for n in titled_notes():
        title = _tokens(n["title"])
        if len(title) > 1 and title not in lists and title[-1] != "list":
            whole.setdefault(title, n["id"])
            ends[n["id"]] = re.search(r"[^\w\s]*$", n["title"].rstrip())[0]
            for i in range(2, len(title)):
                starts.setdefault(title[:i], n["id"])
    longest = max(map(len, whole), default=0)
    out, at, said = "", 0, {}
    for place in places:
        if place.start() < at:
            continue
        words = []
        for m in _TOKEN.finditer(text, place.end()):
            words.append(m)
            if len(words) == longest:
                break
        for n in range(len(words), 1, -1):
            title, end = tuple(w[0].casefold() for w in words[:n]), words[n - 1].end()
            named = _THEN_NOTE.match(text, end) or place["called"]
            found = whole.get(title) if named or _THEN_ENDS.match(text, end) else None
            if found := found or (starts.get(title) if named else None):
                begin = place.end() - len(re.search(r"[^\w\s]*$", text[:place.end()])[0])
                if place["called"] and place["the"]:
                    begin = place.start("the")
                # The title's own closing bracket or question mark goes with it, not the comma or full stop after it.
                if text.startswith(ends[found], end) and title in whole:
                    end += len(ends[found])
                end += len(re.match(r"[^\w\s]*(?=\s+notes?\b)|[)\]}\"”’']*", text[end:], re.IGNORECASE)[0])
                said[found] = text[begin:end]
                out += f"{text[at:begin]}zq{found}"
                at = end
                break
    return out + text[at:], said


def unmark(text: str, said: dict[str, str]) -> str:
    return _STANDS_FOR.sub(lambda m: said.get(m[1].lower(), m[0]), text) if said else text


def _marked(word: str) -> dict | None:
    """The note a made-up word stands for."""
    if not (m := _STANDS_FOR.fullmatch(word.strip(" ,.;:!?"))):
        return None
    with connect() as c:
        row = c.execute("SELECT id, title FROM items WHERE id = ?", (m[1].lower(),)).fetchone()
    return dict(row) if row else None


def notes_called(said: str) -> tuple[dict | None, list[dict]]:
    """The note meant by "my garden note" or "the note about the garden", and the others it could be. None when nothing
    fits well enough to choose it for them."""
    if note := _marked(said):
        others = notes_called(note["title"])[1]
        return note, [note, *(n for n in others if n["id"] != note["id"])][:MOST_NOTES_OFFERED]
    notes = titled_notes()
    if _LATEST.match(said.strip()):
        return (notes[0] if notes else None), notes[:MOST_NOTES_OFFERED]
    if not (words := title_words(said)):
        return None, []
    scored: list[tuple[float, dict]] = []
    for i, n in enumerate(notes):
        title = title_words(n["title"])
        if title == words:
            scored.append((3, n))
        elif title and words <= title:
            scored.append((1 + len(words) / len(title), n))
        elif title and title <= words and len(title) > 1:
            scored.append((len(title) / len(words), n))
        elif i < MISHEARD_AMONG and title and all(max(_alike(w, t) for t in title) >= 0.8 for w in words):
            scored.append((0.5 * len(words) / len(title), n))
    # Between equals, the one changed last.
    scored.sort(key=lambda x: -x[0])
    found = [n for _, n in scored[:MOST_NOTES_OFFERED]]
    best = found[0] if found else None
    if not best:
        # Nothing is titled that, but a note may be about it. One is chosen only if it has every word that was said.
        rows = listing.list_items(q=" ".join(sorted(words)), kind="note", source="local", limit=MOST_NOTES_OFFERED)["items"]
        found = [{"id": r["id"], "title": r["title"]} for r in rows if r["title"]]
        with connect() as c:
            for n in found:
                text = c.execute("SELECT title || ' ' || body_text FROM items WHERE id = ?", (n["id"],)).fetchone()[0]
                if words <= title_words(text):
                    best = n
                    break
    return best, found


def _by_whole_title() -> dict[frozenset[str], dict]:
    """Notes by every word of their title, give or take plurals and small words. The one changed last has a shared title."""
    out: dict[frozenset[str], dict] = {}
    for n in titled_notes():
        if words := frozenset(title_words(n["title"])):
            out.setdefault(words, n)
    return out


_THE = r"(?:the|my|our|that|an existing)"
_ON = r"(?:to|in|into|on|onto)"
_NAME = r"(?:(?P<name>[^\s,.;:!?]+(?:\s+[^\s,.;:!?]+){0,6}?)\s+)?notes?\b"
_ABOUT = r"(?:\s+(?:about|called|named|titled)\s+(?P<about>[^,.;:!?]+?))?"
# How a request to add to a note begins, where it can't be mistaken for part of something else being said.
STARTS = (
    rf"(?:add|put|write|append)\b[^.;!?]*?\s{_ON}\s+{_THE}\s+(?:[^.;!?]+?\s)?notes?\b|"
    rf"(?:in|on|to)\s+{_THE}\s+(?:[^.;,!?]+?\s)?notes?\b[^.;!?]*?,?\s+(?:add|put|write)\b"
)
# "add buy more seeds to my garden note"
_ADD_THIS = re.compile(
    rf"^(?:add|put|write|append|save|jot)(?:\s+down)?\s+(?P<what>.+)\s+{_ON}\s+{_THE}\s+{_NAME}"
    r"(?:\s+(?:about|called|named|titled|on|for|from)\s+(?P<about>.+?))?[\s.!]*$", re.IGNORECASE | re.DOTALL)
# "add to my garden note that the fence needs painting"
_ADD_TO = re.compile(
    rf"^(?:(?:add|append)(?:\s+(?:this|the following|something|a line|a note))?\s+to|"
    rf"(?:write|put|add|jot)(?:\s+down)?(?:\s+this|\s+the following|\s+something)?\s+(?:in|into|on))\s+{_THE}\s+{_NAME}(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL)
_ABOUT_THEN = re.compile(r"^\s+(?:about|called|named|titled)\s+(?P<about>.+?)(?:\s*[,.:;]\s*|\s+(?=(?:that|saying|to say)\b)|\s*$)(?P<rest>.*)$",
                         re.IGNORECASE | re.DOTALL)
# "in my garden note, write that …" and "update my garden note with …"
_IN_IT = re.compile(
    rf"^(?:in|on|to)\s+{_THE}\s+{_NAME}{_ABOUT},?\s+(?:add|put|write|note|jot)(?:\s+down)?\b(?P<rest>.*)$", re.IGNORECASE | re.DOTALL)
_UPDATE = re.compile(rf"^update\s+{_THE}\s+{_NAME}{_ABOUT}\s*(?::|\b(?=with\b|to say\b|saying\b))(?P<rest>.*)$", re.IGNORECASE | re.DOTALL)
_BARE_ADD = re.compile(rf"\s+{_ON}\s+(?:{_THE}\s+)?(?=(?P<title>[^,.;:!?]+)[.!]*$)", re.IGNORECASE)
_BARE_TO = re.compile(rf"^(?:add|append)\s+to\s+(?:{_THE}\s+)?(?P<rest>.+)$", re.IGNORECASE | re.DOTALL)
_LEADS_IN = re.compile(r"^[\s:,.;–-]*(?:(?:that|saying|to say|with)\b[\s:,]*)?", re.IGNORECASE)
_SOMETHING_ELSE = re.compile(r"^(?:a|an|another)\s+(?:new\s+)?(?:task|to-?do|reminder|event|appointment|journal|diary)\b", re.IGNORECASE)
_A_NOTE = re.compile(r"^(?:a|another)\s+(?:quick\s+)?(?:note|line)\b(?:\s+(?:to say|saying|that))?\s*", re.IGNORECASE)
# More words than this after "the note about" is what to write, not what the note is about.
LONG_NAME = 6


@dataclass(frozen=True)
class Added:
    """A request to add to a note."""
    text: str
    #: What the note was called, or "" for "my notes", which could be any.
    called: str
    note: dict | None
    options: list[dict]
    #: Whether what is said next belongs to it: "add to my garden note. The fence …"
    goes_on: bool

    def action(self) -> dict:
        if self.note:
            detail = f"Adds to “{self.note['title']}”"
        else:
            detail = f"No “{self.called}” note found, so a new one" if self.called else "New note"
        return {"type": "note", "text": self.text, "into": self.note, "options": self.options, "detail": detail}


def _added(text: str, called: str, goes_on: bool) -> Added:
    called = called.strip(" ,.")
    note, options = notes_called(called) if called else (None, [])
    return Added(text.strip(), called, note, options, goes_on)


def adds_to_note(request: str) -> Added | None:
    """What a request that says "note" adds to one, or None for any other request."""
    request = request.strip()
    if m := _ADD_TO.match(request):
        name, rest = m["name"] or "", m["rest"]
        if about := _ABOUT_THEN.match(rest):
            name, rest = f"{name} {about['about']}".strip(), about["rest"]
            if (first := name.split(" ", 1)) and len(first) > 1 and _marked(first[0]):
                name, rest = first[0], f"{first[1]} {rest}"
            if not rest and len(name.split()) > LONG_NAME:
                # No telling where the name ends: "the note about the garden the fence needs painting".
                name, rest = _title_first(name, _by_whole_title())
        return _added(_LEADS_IN.sub("", rest), name, True)
    if m := _IN_IT.match(request) or _UPDATE.match(request):
        return _added(_LEADS_IN.sub("", m["rest"]), f"{m['name'] or ''} {m['about'] or ''}", True)
    if (m := _ADD_THIS.match(request)) and not _SOMETHING_ELSE.match(m["what"]):
        what = _A_NOTE.sub("", m["what"]).strip(" :,")
        if what:
            return _added(re.sub(r"^that\s+", "", what, flags=re.IGNORECASE), f"{m['name'] or ''} {m['about'] or ''}", False)
    return None


def _title_first(words: str, titled: dict[frozenset[str], dict]) -> tuple[str, str]:
    """Words that begin with a note's title, as the title and what follows. All of it follows when none does."""
    said = words.split()
    if len(said) > 1 and _marked(said[0]):
        return said[0].strip(" ,.;:!?"), " ".join(said[1:])
    for n in range(min(len(said), 10), 0, -1):
        # Not ending in "the", which begins what follows.
        if title_words(said[n - 1]) and frozenset(title_words(" ".join(said[:n]))) in titled:
            return " ".join(said[:n]), " ".join(said[n:])
    return "", words


def adds_by_title(request: str) -> tuple[str, str | dict, str] | None:
    """A request that names a list or a note without saying which it is: "add oat milk to groceries". Only by its whole name.
    Returns ("list", its name, what to add) or ("note", the note, what to add)."""
    if not re.match(r"(?:add|append)\s", request, re.IGNORECASE):
        return None
    titled = _by_whole_title()
    if m := _BARE_TO.match(request):
        title, rest = _title_first(m["rest"], titled)
        if title and rest:
            return "note", _marked(title) or titled[frozenset(title_words(title))], _LEADS_IN.sub("", rest)
    lists = _lists()
    for m in _BARE_ADD.finditer(request):
        what = re.sub(r"^(?:add|append)\s+", "", request[:m.start()], flags=re.IGNORECASE)
        if what == request[:m.start()] or _SOMETHING_ELSE.match(what):
            continue
        title = m["title"].strip()
        if name := next((n for n in lists if _same(n, title) or _same(f"{n} list", title)), None):
            return "list", name, what
        if note := _marked(title) or titled.get(frozenset(title_words(title))):
            return "note", note, what
    return None


# ---------- writing it in ----------

# A longer thing than this is a paragraph, even in a note that ends with a list.
LIST_LINE_WORDS = 14


def written_in(body: str, text: str) -> str:
    """A note's body with `text` at the end. A note that ends with a list gets it as lines of that list, not ticked."""
    body = re.sub(r"(?:<p>(?:\s|&nbsp;|<br\s*/?>)*</p>\s*)+$", "", body)
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    top = BeautifulSoup(body, "html.parser").find_all(recursive=False)
    last = top[-1] if top else None
    closing = re.search(r"</(?:ul|ol)>\s*$", body, re.IGNORECASE)
    if last is None or last.name not in ("ul", "ol") or not closing or any(
            len(line.split()) > LIST_LINE_WORDS or re.search(r"[.!?]\s", line) for line in lines):
        return body + "".join(f"<p>{html.escape(line)}</p>" for line in lines)
    # "milk, eggs and bread" is three things; "salt and vinegar" may be one.
    things = [t.strip(" .") for line in lines for t in (re.split(r",\s*(?:and\s+)?|\s+and\s+", line) if "," in line else [line])]
    ticks = last.get("data-type") == "taskList"
    start = '<li data-type="taskItem" data-checked="false">' if ticks else "<li>"
    added = "".join(f"{start}<p>{html.escape(t[:1].upper() + t[1:])}</p></li>" for t in things if t)
    return body[:closing.start()] + added + body[closing.start():]
