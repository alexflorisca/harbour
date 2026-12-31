"""Reading a recipe from a page's text, for pages without recipe data. The local model finds the ingredients and
steps, and its answer is kept only if what it lists is on the page."""

import logging
import re

from bs4 import BeautifulSoup

from .page_data import clean_name, duration
from .recipe import Group, Recipe, plain

log = logging.getLogger(__name__)


MAX_MODEL_INPUT = 6000
MAX_PAGE_TEXT = 60_000


UNIT = (r"(?:cups?|tbsps?|tablespoons?|tsps?|teaspoons?|g|grams?|kg|ml|l|litres?|liters?|oz|ounces?|lbs?|pounds?"
        r"|cloves?|pinch(?:es)?|handfuls?|tins?|cans?|sticks?|slices?|bunch(?:es)?|sprigs?)")
# No open-ended numbers or gaps, here or in the headings below: a page made of nothing else would take minutes to look
# through, with the whole server waiting.
QTY = r"(?:\d{1,6}(?:[./]\d{1,6})?|[½¼¾⅓⅔⅛])"
QTY_UNIT_LINE = re.compile(rf"^[^\S\n]*[-•*▢□☐]?\s{{0,20}}{QTY}(?:\s{{0,20}}{QTY})?\s{{0,20}}{UNIT}\b", re.IGNORECASE | re.MULTILINE)
QTY_LINE = re.compile(rf"^[^\S\n]*[-•*▢□☐]?\s{{0,20}}{QTY}\s{{0,20}}[a-z]", re.IGNORECASE | re.MULTILINE)
METHOD_HEADING = re.compile(r"\b(method|instructions|directions|steps|preparation)\b", re.IGNORECASE)


BLOCKS = ["p", "div", "li", "ul", "ol", "tr", "td", "th", "table", "section", "article", "aside", "header", "main",
          "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "blockquote", "pre", "figure", "figcaption"]


def visible_text(html: str) -> str:
    """All the visible text of a page. Readable-text extraction drops ingredient lists on some sites, so recipe
    reading starts from everything and lets the model pick."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(["script", "style", "noscript", "nav", "footer", "form", "svg", "template"]):
        tag.decompose()
    # Lines break only at block elements: recipe cards put an amount and its ingredient in separate inline
    # elements, and "300ml" and "milk" on lines of their own read to the model as two ingredients.
    for tag in soup.find_all(BLOCKS):
        tag.insert_before("\n")
        tag.insert_after("\n")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    text = re.sub(r"[ \t\xa0]+", " ", (soup.body or soup).get_text(" "))
    return re.sub(r" *\n[\s]*", "\n", text).strip()[:MAX_PAGE_TEXT]


INGREDIENTS_HEADING = re.compile(r"^[^\S\n]*ingredients?\b.{0,30}$", re.IGNORECASE | re.MULTILINE)


def _window(text: str) -> str:
    """The part of a page the model reads. Blogs mention ingredients long before the recipe card, so it starts at
    the "Ingredients" heading followed by the most quantity lines."""
    best, start = -1, 0
    for m in INGREDIENTS_HEADING.finditer(text):
        score = len(QTY_LINE.findall(text, m.start(), m.start() + 3000))
        if score > best:
            best, start = score, m.start()
    if best < 0:
        at = text.lower().find("ingredient")
        start = max(at, 0)
    start = max(0, start - 600)
    return text[start:start + MAX_MODEL_INPUT]


def looks_like_recipe(text: str) -> bool:
    """A cheap check before asking the model, so ordinary pages never wait on it."""
    headings = "ingredient" in text.lower() and METHOD_HEADING.search(text)
    return bool(headings and len(QTY_LINE.findall(text)) >= 3) or len(QTY_UNIT_LINE.findall(text)) >= 5


# A way out ("reply NONE if…") makes the small model give up on real recipes, so there is none; the check that
# the lines are on the page throws out what it makes of a page that isn't a recipe.
INGREDIENTS_PROMPT = (
    "Copy out every ingredient in this recipe's ingredient list, one per line, word for word, with nothing else: "
    "no headings, no numbering, no comments."
)
STEPS_PROMPT = (
    "Copy out every step of this recipe's method, one step per line, word for word, with nothing else: no "
    "headings, no numbering, no comments."
)
METHOD_HEADING_LINE = re.compile(
    r"^[^\S\n]*(method|instructions|directions|steps|preparation|how to make it)\b.{0,25}$", re.IGNORECASE | re.MULTILINE
)
TIME = r"(\d+\s*(?:hours?|hrs?|h)\b(?:\s*(?:and\s*)?\d+\s*(?:minutes?|mins?|m)\b)?|\d+\s*(?:minutes?|mins?|m)\b)"
FACTS = {
    "servings": re.compile(r"\b(?:serves|servings|yield|yields|makes)\s*:?\s*(\d[^\n·|]{0,30}?)(?=\s{2,}|\s+(?:prep|cook|total|course|cuisine|calories)\b|$)", re.IGNORECASE),
    "prep": re.compile(rf"\bprep(?:aration)?(?:\s+time)?\s*:?\s*{TIME}", re.IGNORECASE),
    "cook": re.compile(rf"\bcook(?:ing)?(?:\s+time)?\s*:?\s*{TIME}", re.IGNORECASE),
    "total": re.compile(rf"\btotal(?:\s+time)?\s*:?\s*{TIME}", re.IGNORECASE),
}


WORD = re.compile(r"[^\W\d_]{3,}")
STEP_NUMBER = re.compile(r"^\s*(step\s*)?\d+[.):]?\s+", re.IGNORECASE)


def _on_page(line: str, words: set[str]) -> bool:
    found = WORD.findall(line.lower())
    return bool(found) and sum(w in words for w in found) / len(found) >= 0.75


def _grounded(lines: list[str], page: str, share: float) -> list[str] | None:
    """The lines made of words that are on the page, or None if too few are: the model then invented rather
    than copied, and none of its answer is trusted."""
    words = set(WORD.findall(page.lower()))
    kept = [line for line in lines if _on_page(line, words)]
    return kept if lines and len(kept) >= share * len(lines) else None


def _strs(value) -> list[str]:
    lines = [t for t in (plain(v) for v in value) if t] if isinstance(value, list) else []
    return [line[:1].upper() + line[1:] for line in lines]


def _ask_lines(prompt: str, page: str) -> list[str]:
    from app.titles import generate

    reply = generate([
        {"role": "system", "content": "You copy parts of recipe web pages out exactly as written."},
        {"role": "user", "content": f"Recipe page:\n\n{page}\n\n---\n\n{prompt}"},
    ], max_new_tokens=900)
    lines = [re.sub(r"^\s*(?:[-•*▢□]|\d+[.)])\s*", "", line) for line in reply.splitlines()]
    return _strs([line for line in lines if line.strip()])


GROUP_HEADING = re.compile(r"^[^.]{1,40}:$")
STEPS_END = re.compile(r"^(notes?|recipe notes|recipe tips|tips|nutrition|see how|video|faqs?)\b", re.IGNORECASE)
HAS_AMOUNT = re.compile(r"[\d½¼¾⅓⅔⅛⅜⅝⅞]")


def _tidy(lines: list[str], ingredients: bool) -> list[Group]:
    """The model's list cut where the recipe's own list ends, with "Sauce:" style lines made into groups.

    The small model tends to run on past the list it was asked for: into the notes, related links, or a second
    copy of the same list that the page repeats."""
    seen = set()
    for i in range(len(lines) - 2):
        run = tuple(lines[i:i + 3])
        if run in seen:
            lines = lines[:i]
            break
        seen.add(run)
    heading = next((i for i, line in enumerate(lines) if ingredients and INGREDIENTS_HEADING.fullmatch(line)), -1)
    lines = lines[heading + 1:]
    groups: list[Group] = [("", [])]
    for i, line in enumerate(lines):
        if not ingredients and (STEPS_END.match(line) or line.endswith("?")):
            break
        if ingredients and line.endswith(".") and len(line.split()) > 8:
            break
        # Four lines in a row without amounts after a list with them is a summary panel, not more ingredients.
        run = lines[i:i + 4]
        if ingredients and len(groups[-1][1]) >= 2 and len(run) == 4 and not any(
                HAS_AMOUNT.search(x) or GROUP_HEADING.match(x) for x in run):
            break
        if GROUP_HEADING.match(line) and len(line.split()) <= 6:
            groups.append((line[:-1].strip(), []))
        else:
            groups[-1][1].append(line)
    return [g for g in groups if g[1]]


def _split_merged(lines: list[str], page: str) -> list[str]:
    """Lines the model ran together, split back at the page's own line breaks."""
    page_lines = [line.strip() for line in page.splitlines() if len(line.strip()) > 3]
    out = []
    for line in lines:
        parts = sorted({p for p in page_lines if p in line and p != line}, key=line.find)
        parts = [p for i, p in enumerate(parts) if not any(p in q for q in parts[:i] + parts[i + 1:])]
        if len(parts) >= 2 and sum(map(len, parts)) >= 0.6 * len(line):
            out.extend(parts)
        else:
            out.append(line)
    return out


def _facts(text: str, at: int) -> dict[str, str]:
    """Servings and times, read from the text around the start of the recipe, where recipe cards show them."""
    area = re.sub(r"\s*\n\s*", "  ", text[max(0, at - 2500):at + 1500])
    out = {}
    for key, pattern in FACTS.items():
        m = pattern.search(area)
        if m:
            out[key] = m.group(1).strip(" ,.;:")
    return out


def from_text(text: str, title: str = "", url: str = "") -> Recipe | None:
    """Ask the local model for the recipe in a page's text; None if it isn't one or the answer isn't on the page.

    Ingredients and steps are asked for separately as plain lists: a small model copies a list far more
    reliably than it writes one long structured answer."""
    ingredients_page = _window(text)
    ingredients = _tidy(_grounded(_ask_lines(INGREDIENTS_PROMPT, ingredients_page[:3500]), ingredients_page, 0.7)
                        or [], ingredients=True)
    lines = [line for _, group in ingredients for line in group]
    # A list mostly without amounts is something else the model picked up, such as a "related" panel.
    if len(lines) < 2 or sum(bool(HAS_AMOUNT.search(line)) for line in lines) < len(lines) / 2:
        log.info("the model found no ingredients on the page; keeping it as an ordinary note")
        return None
    at = text.find(ingredients_page[:200])
    method = next((m.start() for m in METHOD_HEADING_LINE.finditer(text, at + 50)), at)
    steps_page = text[method:method + MAX_MODEL_INPUT]
    steps = _grounded([STEP_NUMBER.sub("", s) for s in _ask_lines(STEPS_PROMPT, steps_page)], steps_page, 0.6)
    steps = _tidy(_split_merged(steps or [], steps_page), ingredients=False)
    if not steps:
        log.info("the model's method isn't on the page; keeping it as an ordinary note")
        return None
    facts = _facts(text, at + 600)
    return Recipe(
        name=clean_name(title, url), servings=plain(facts.get("servings")), prep=duration(facts.get("prep")),
        cook=duration(facts.get("cook")), total=duration(facts.get("total")),
        ingredients=ingredients, steps=steps,
    )
