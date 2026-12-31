"""Reading words about shopping: what to put on the shopping list, and whether two lines are the same thing.

The list itself is in shopping.py. This is apart from it because quickadd.py, which tasks are read with, needs it too."""

import re
from dataclasses import replace

from .aisles import aisle
from .ingredients import NUM, SIZED_TIN, UNIT_RE, UNITS, Need, bare_name, key_for, parse, plainly
from .measures import combine

# What people call it. A list by any of these names is the shopping list.
_CALLED = r"(?:(?:food |grocery )?shopping|grocer(?:y|ies))"
_NAMED = re.compile(rf"{_CALLED}(?: list)?", re.IGNORECASE)


def is_name(name: str | None) -> bool:
    """Whether a list's name says it is for shopping, someone else's ("Shopping · Sam") too."""
    return bool(name) and _NAMED.fullmatch(name.split(" · ")[0].strip()) is not None


_NUMBERS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_NUMBERS |= {"half a dozen": 6, "a dozen": 12, "a couple of": 2, "a couple": 2, "another": 1, "a": 1, "an": 1}
# "two more onions", but not "two extra large onions"
_MORE = r"(?:(?:more|extra)\s+(?!(?:virgin|large|small|strong|mature|hot|lean|firm|thick|thin|long|fine|soft|dry)\b))"
_WORD = re.compile(rf"^({'|'.join(sorted(_NUMBERS, key=len, reverse=True))})\s+{_MORE}?(?=\S)", re.IGNORECASE)
_DIGITS = re.compile(rf"^({NUM})\s*(?:x\s+(?!\d)|\s{_MORE})(?=\S)", re.IGNORECASE)
_VAGUE = re.compile(r"^(?:(?:some|more|a\s+few|a\s+little|a\s+bit\s+of|a\s+lot\s+of|lots\s+of|plenty\s+of)\s+)+(?=\S)", re.IGNORECASE)
# "2% milk", "7up" and "3-in-1 oil" say no amount.
_IN_A_NAME = re.compile(rf"^\d+(?:%|-?(?!(?:{UNIT_RE})\b)[a-z])", re.IGNORECASE)
_PART = rf"{NUM}(?:\s*(?:{UNIT_RE})\b)?"
# "3 + 400 g onions", as `combine` writes what can't be added up.
_PARTS = re.compile(rf"^({_PART}(?:\s*\+\s*{_PART})+)\s+(.+)$", re.IGNORECASE)
_NOTE = re.compile(rf"\s*\((?!{NUM}\s*(?:{UNIT_RE})\b)[^)]*\)$", re.IGNORECASE)


def _plain(text: str) -> str:
    return _VAGUE.sub("", " ".join(text.split()))


def _counted(text: str) -> str:
    """With how many as a number at the front: "another onion" is "1 onion"."""
    text = plainly(_plain(text))
    if m := _WORD.match(text):
        rest = text[m.end():]
        text = rest if rest[0].isdigit() and m[1].lower() in ("a", "an") else f"{_NUMBERS[m[1].lower()]} {rest}"
    return SIZED_TIN.sub(lambda t: f"{t[1] or 1} {t[2]}", _DIGITS.sub(r"\1 ", text))


def _what(text: str) -> str:
    """The thing without its amount: "2 pints of milk" is "milk"."""
    text = _counted(text)
    parts = _PARTS.match(text)
    what = re.sub(r"^of\s+(?=\S)", "", bare_name(parts[2] if parts else text), flags=re.IGNORECASE)
    # "4 garlic cloves" and "4 cloves garlic" are both garlic.
    return re.sub(r"\s+cloves?$", "", what) if re.match(rf"{NUM}\s", text) and parse(text).unit == "clove" else what


def thing(text: str) -> str:
    """What a line is for, however it is written and however much of it: "3 onions" and "some onion" are the same."""
    return key_for(_what(text)) or text.strip().lower()


def amounts(text: str) -> list[Need]:
    """How much a line says to buy: nothing for "onions", one for "an onion", and two for "3 + 400 g onions"."""
    text = _counted(text)
    if not re.match(NUM, text) or _IN_A_NAME.match(text):
        return []
    parts = _PARTS.match(text)
    needs = [parse(f"{p} {parts[2]}") for p in parts[1].split("+")] if parts else [parse(text)]
    return [n for n in needs if n.quantity]


def is_bare(text: str) -> bool:
    """Whether a line says only what to buy, not how much."""
    return not amounts(text)


def together(line: str, more: str) -> str:
    """Two lines for the same thing as one: "3 onions" and "an onion" are "4 onions". Without an amount, "onions" adds none."""
    there, extra = amounts(line), amounts(more)
    if not (there and extra):
        return line if there or not extra else more
    name = max(_what(line), _what(more), key=len)
    [label] = combine([replace(n, name=name, key=name) for n in there + extra])
    notes = dict.fromkeys(m[0].strip() for t in (line, more) if (m := _NOTE.search(t)))
    return " ".join([label, *notes])


def restated(line: str) -> str:
    """A line in the units the person has chosen now. One without an amount stays as it is."""
    needs = amounts(line)
    if not needs:
        return line
    name = _what(line)
    return combine([replace(n, name=name, key=name) for n in needs])[0]


def aisle_of(line: str) -> str:
    return aisle(_what(line), line)


def same(one: str, other: str) -> bool:
    """Whether two lines say the same, give or take what rounding does to an amount that is added to more than once."""
    if one == other:
        return True

    def sizes(text: str) -> dict[str, float]:
        found: dict[str, float] = {}
        for n in amounts(text):
            kind, size, _ = UNITS.get(n.unit, (n.unit, 1, ""))
            found[kind] = found.get(kind, 0) + n.quantity * size
        return found

    a, b = sizes(one), sizes(other)
    return bool(a) and thing(one) == thing(other) and a.keys() == b.keys() and all(abs(a[k] - b[k]) <= 0.03 * a[k] for k in a)


# ---------- reading what was said or typed ----------

_THE = r"(?:(?:the|my|our)\s+)?"
# "shopping-onions", "shopping list: onions, milk"
JOTTED = re.compile(rf"^\s*{_CALLED}(?:[ -]list)?\s*[-–:]\s*(?!(?:list|shopping|cent(?:re|er)|trip|bags?)\b)(?=\S)", re.IGNORECASE)
# The end of "add onions to the shopping list"
ONTO = re.compile(rf"(?<!\s)\s+(?:to|on(?:to)?)\s+{_THE}{_CALLED}(?:\s+list)?(?:\s+please)?[\s.!?]*$", re.IGNORECASE)
ADDING = re.compile(r"^\s*(?:please\s+)?(?:add|put|stick|pop)\s+(?=\S)", re.IGNORECASE)
_ADD_TO = re.compile(rf"^(?:add\s+to|put\s+on(?:to)?)\s+{_THE}{_CALLED}(?:\s+list)?\s*[,:–-]?\s+(?P<things>.+)$", re.IGNORECASE)
_WE_ARE_OUT = (r"(?:we|i)(?:['’](?:re|m|ve)|\s+(?:are|am|have))?\s+(?:(?:just|nearly|almost|completely|all|now)\s+)*"
               r"(?:(?:run|ran|running|getting)\s+)?(?:out of|low on)\s+"
               r"(?!(?:the|my|office|town|time|space|room|ideas|here|there|it|this|that|luck|order|touch|work|battery|money|cash)\b)")
_OUT = re.compile(rf"^{_WE_ARE_OUT}(?P<things>.+)$", re.IGNORECASE)
# How a request for the list begins, where it can't be mistaken for part of something else being said.
STARTS = rf"(?:add|put)\s+[^.;!?]+?\s+(?:to|on(?:to)?)\s+(?:the|my|our)\s+{_CALLED}\b|{_WE_ARE_OUT}\S"

# One thing to buy, for all its "and".
_TOGETHER = re.compile(r"\b(salt|cheese|mac(?:aroni)?|ham|sweet|half|fish|sage|oil|bubble)\s+and\s+"
                       r"(?=(?:vinegar|onion|cheese|sour|half|chips|squeak)\b)", re.IGNORECASE)


def _written(text: str) -> str:
    """As it goes on the list: "another onion" is "1 onion" there, while "an onion" and "a card for Mum" stay as said."""
    text = _plain(text)
    return text if re.match(r"an?\s+(?!dozen|couple)", text, re.IGNORECASE) and not re.match(rf"an?\s+{_MORE}", text, re.IGNORECASE) else _counted(text)


def things(text: str, spoken: bool = True) -> list[str]:
    """The things in "milk, eggs and some bread", each with any amount said. Typed, only commas part them: "and" is often in a name."""
    text = _TOGETHER.sub(lambda m: f"{m[1]}\x00", text)
    parts = re.split(r"[,;]\s*(?:and\s+)?|\.\s+|\s+(?:and|plus)\s+" if spoken else r"\s*,\s*(?:and\s+)?", text)
    return [t for p in parts if (t := _written(p.replace("\x00", " and ")).strip(" .,;!?"))]


def read(request: str) -> tuple[str, list[str]] | None:
    """The list a request names and what to put on it, or None when it isn't for the shopping list."""
    request = request.strip(" ,.?!")
    if m := JOTTED.match(request):
        return "shopping", things(request[m.end():])
    if (lead := ADDING.match(request)) and (end := ONTO.search(request)) and end.start() > lead.end():
        what = request[lead.end():end.start()]
        if re.search(r"[.!?]\s", what):
            return None  # More than one thing was said.
        return _NAMED.search(end[0])[0], things(what)
    if (m := _ADD_TO.match(request)) or (m := _OUT.match(request)):
        return "shopping", things(m["things"])
    return None
