"""Reading an ingredient or a line of shopping: how much, of what. "2 onions, chopped" is two of "onions".

`key_for` is the same for two ways of writing the same thing, so they can be added up (measures.py) and the shopping
list can hold each thing once (shopping.py).
"""

import re
from dataclasses import dataclass

VULGAR = {"½": 1 / 2, "¼": 1 / 4, "¾": 3 / 4, "⅓": 1 / 3, "⅔": 2 / 3, "⅛": 1 / 8, "⅜": 3 / 8, "⅝": 5 / 8, "⅞": 7 / 8}
_G = "".join(VULGAR)
NUM = rf"(?:\d+\s+\d+/\d+|\d+\s*[{_G}]|\d+/\d+|[{_G}]|\d+(?:[.,]\d+)?)"

# Each unit: what it measures, and how many grams, millilitres or of itself one is.
UNITS: dict[str, tuple[str, float, str]] = {}
for names, kind, size, show in [
    (("g", "gram", "grams", "gr"), "mass", 1, "g"),
    (("kg", "kilogram", "kilograms", "kilo", "kilos"), "mass", 1000, "kg"),
    (("oz", "ounce", "ounces"), "mass", 28.35, "oz"),
    (("lb", "lbs", "pound", "pounds"), "mass", 453.6, "lb"),
    (("ml", "millilitre", "millilitres", "milliliter", "milliliters"), "volume", 1, "ml"),
    (("l", "litre", "litres", "liter", "liters"), "volume", 1000, "l"),
    (("tsp", "tsps", "teaspoon", "teaspoons"), "volume", 4.93, "tsp"),
    (("tbsp", "tbsps", "tablespoon", "tablespoons", "tbs"), "volume", 14.79, "tbsp"),
    (("cup", "cups"), "volume", 240, "cup"),
    (("fl oz", "fluid ounce", "fluid ounces"), "volume", 29.57, "fl oz"),
    (("pint", "pints"), "volume", 473, "pint"),
    (("quart", "quarts"), "volume", 946, "quart"),
    (("inch", "inches"), "length", 2.54, "inch"),
    (("cm", "centimetre", "centimetres", "centimeter", "centimeters"), "length", 1, "cm"),
]:
    for name in names:
        UNITS[name] = (kind, size, show)
# Counted units are only added to the same unit: three cans, two bunches.
COUNTED = {"clove": "clove", "can": "can", "tin": "tin", "slice": "slice", "stick": "stick", "bunch": "bunch",
           "sprig": "sprig", "pinch": "pinch", "handful": "handful", "piece": "piece", "head": "head",
           "part": "part", "packet": "packet", "pack": "pack", "jar": "jar", "bag": "bag"}

_unit_names = sorted([*UNITS, *COUNTED, *(f"{c}s" for c in COUNTED), "bunches", "pinches"], key=len, reverse=True)
UNIT_RE = "|".join(re.escape(u) for u in _unit_names)
LINE = re.compile(
    rf"^\s*(?:about\s+|approx\.?\s+)?(?P<a>{NUM})(?:\s*(?:-|–|to)\s*(?P<b>{NUM}))?\s*"
    rf"(?:\((?P<paren>[^)]*)\)\s*)?(?:(?:thin|thick|heaped|level|large|small)\s+(?=(?:{UNIT_RE})\b))?"
    rf"(?:(?P<unit>{UNIT_RE})\.?(?![a-z]))?\s*(?:of\s+)?(?P<rest>.*)$",
    re.IGNORECASE,
)
SIZE_WORDS = re.compile(r"^(?:(?:large|medium|small|big|extra[- ]large|heaped|level|generous|good|whole|warm)\s+)+",
                        re.I)
# Preparation said in the name rather than after a comma: "finely chopped onion" is still an onion.
PREP_WORDS = re.compile(
    r"\b(?:finely|roughly|thinly|freshly|coarsely|lightly|chopped|diced|minced|sliced|grated|crushed|peeled|"
    r"cubed|halved|quartered|shredded|melted|softened|cooked|uncooked|rinsed|drained|beaten|ground|fresh|dried)\b",
    re.I,
)


def amount(s: str) -> float:
    s = s.strip()
    # "1,000" is a thousand; "1,5" is one and a half, as written in much of Europe.
    s = s.replace(",", "") if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", s) else s.replace(",", ".")
    if m := re.fullmatch(r"(\d+)\s+(\d+)/(\d+)", s):
        return int(m[1]) + (int(m[2]) / int(m[3]) if int(m[3]) else 0)
    if m := re.fullmatch(rf"(\d+)\s*([{_G}])", s):
        return int(m[1]) + VULGAR[m[2]]
    if m := re.fullmatch(r"(\d+)/(\d+)", s):
        return int(m[1]) / int(m[2]) if int(m[2]) else int(m[1])
    return VULGAR.get(s) or float(s)


def singular(word: str) -> str:
    w = word.lower()
    if w in ("leaves", "halves", "loaves"):
        return w[:-3] + "f"
    for end, repl in (("ies", "y"), ("oes", "o"), ("ches", "ch"), ("shes", "sh")):
        if w.endswith(end) and len(w) > len(end) + 2:
            return w[: -len(end)] + repl
    return w[:-1] if w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 3 else w


def _name(rest: str) -> str:
    """The thing itself: "onions, finely diced (about 2 cups)" is "onions"."""
    rest = re.sub(r"\([^)]*\)", "", rest)
    rest = re.split(r",|;|\bfor\b|\bto serve\b", rest, maxsplit=1)[0]
    rest = SIZE_WORDS.sub("", rest.strip())
    rest = PREP_WORDS.sub("", rest)
    rest = re.sub(r"\bextra-\s*", "", rest)
    return re.sub(r"\s+", " ", rest).strip(" .-*")


_ASAFOETIDA = {"hing", "heeng", "asafoetida", "asafetida"}


def key_for(name: str) -> str:
    words = [singular(w) for w in re.findall(r"[a-zà-ÿ]+", name.lower())]
    # Two names for one spice, which some recipes give both of: "asafoetida or hing powder".
    if _ASAFOETIDA & {*words} and {*words} <= _ASAFOETIDA | {"or", "powder", "powdered", "ground"}:
        return "asafoetida"
    return " ".join(words)


@dataclass
class Need:
    name: str
    key: str
    unit: str = ""  # a UNITS or COUNTED name, or "" for a plain count ("3 eggs")
    quantity: float | None = None


# "2 x 400g tins chickpeas" and "400g tin tomatoes" are counted in tins: the size is the one the shop sells.
SIZED_TIN = re.compile(r"^\s*(?:(\d+)\s*[x×]\s*)?\d+\s*(?:g|ml)\s+((?:tin|can|jar|pack|packet)s?)\b", re.IGNORECASE)


# UK recipes give both measures, "200g/7oz butter" or "300ml/½ pint milk": the second is the same amount again.
SECOND_MEASURE = re.compile(rf"^(\s*{NUM}\s*(?:{UNIT_RE})\.?)\s*/(?:\s*{NUM}\s*(?:{UNIT_RE})\.?(?![a-z]))+", re.IGNORECASE)


# "Juice of 1 lemon" is shopped for as a lemon.
PART_OF = re.compile(r"^\s*(?:the\s+)?(?:finely\s+grated\s+)?(?:juice|zest|rind)(?:\s+and\s+(?:juice|zest|rind))?\s+of\s+"
                     rf"(?=(?:{NUM}|an?\s|half\s))", re.IGNORECASE)


def plainly(line: str) -> str:
    """With its amount as a number at the front: "1 and 1/2 cups" and "a handful of"."""
    line = re.sub(rf"^(\s*\d+)\s+and\s+(?=\d+/\d|[{_G}])", r"\1 ", line)
    return re.sub(r"^\s*(?:an?\s+)?(?=(?:handful|bunch|pinch|sprig)\s+(?:of\s+)?\S)", "1 ", line, flags=re.IGNORECASE)


def parse(line: str, scale: float = 1) -> Need:
    line = line[:500]  # a page can put anything in its recipe, and no ingredient is longer
    if part := PART_OF.match(line):
        # "juice of a lemon" is one lemon, "of half a lemon" half of one.
        line = re.sub(r"^(?:half\s+an?|an?)\s+", lambda m: "½ " if m[0].lower().startswith("half") else "1 ",
                      line[part.end():], flags=re.IGNORECASE)
    line = plainly(line)
    line = SECOND_MEASURE.sub(r"\1 ", line)
    line = SIZED_TIN.sub(lambda t: f"{t[1] or 1} {t[2]}", line)
    m = LINE.match(line)
    if not m or not m["rest"].strip():
        name = _name(line) or line.strip()
        return Need(name=name, key=key_for(name))
    quantity = max(amount(m["a"]), amount(m["b"]) if m["b"] else 0) * scale
    unit = (m["unit"] or "").lower()
    unit = COUNTED.get(singular(unit), unit) if unit not in UNITS else unit
    name = _name(m["rest"])
    # "4 garlic cloves" is the same as "4 cloves garlic".
    if not unit and (c := re.fullmatch(r"(.+?)\s+cloves?", name, re.I)):
        unit, name = "clove", c[1]
    if unit == "stick" and "butter" in name.lower():
        unit, quantity = "oz", quantity * 4
    return Need(name=name, key=key_for(name), unit=unit, quantity=quantity)


def plural(name: str) -> str:
    name = name[:500]
    if m := re.match(r"(.+?)((?:,|\s+(?:of|for|with|from|in)\s|\s*\().*)", name):
        return plural(m[1]) + m[2]  # "loaves of bread"
    if name.lower() != singular(name) or " or " in name:
        return name
    if name.endswith(("loaf", "leaf")):
        return name[:-1] + "ves"
    if name.endswith(("ch", "sh", "tomato", "potato")):
        return name + "es"
    return name[:-1] + "ies" if name.endswith("y") and name[-2:-1] not in "aeiou" else name + "s"


def bare_name(label: str) -> str:
    """The ingredient without its amount: "2 tbsp olive oil" is "olive oil"."""
    bare = re.sub(rf"^[\d{_G}\s.+/–-]*(?:(?:{UNIT_RE})\b\.?\s+)?", "", label[:500], flags=re.I)
    bare = re.sub(r"\s*\([^)]*\)$", "", bare).strip()
    return bare or label
