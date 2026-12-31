"""Reading a recipe from the schema.org data most recipe sites publish for search engines."""

import html as htmllib
import json
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .recipe import Group, Recipe, plain

ISO_DURATION = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:[\d.]+S)?)?$", re.IGNORECASE)


def duration(value) -> str:
    """'PT1H30M' as '1 hr 30 min'. Text that isn't an ISO duration is kept if short ('20 mins')."""
    text = plain(value)[:200]
    m = ISO_DURATION.match(text)
    if m:
        days, hours, minutes = (int(g or 0) for g in m.groups())
        return _hours_minutes(days * 1440 + hours * 60 + minutes)
    words = WORDED_DURATION.findall(text)
    if words and WORDED_DURATION.sub("", text).strip(" ,and") == "":
        return _hours_minutes(sum(float(n) * (60 if unit.lower().startswith("h") else 1) for n, unit in words))
    # Without a number it isn't a time: "None provided", "N/A".
    return text if len(text) <= 30 and re.search(r"\d", text) else ""


WORDED_DURATION = re.compile(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b", re.IGNORECASE)


def _hours_minutes(total: float) -> str:
    hours, minutes = divmod(round(total), 60)
    return " ".join(p for p in (f"{hours} hr" if hours else "", f"{minutes} min" if minutes else "") if p)


def _yield(value) -> str:
    values = value if isinstance(value, list) else [value]
    texts = [plain(v) for v in values if plain(v)]
    # Sites often give both "4" and "4 servings"; the wordier one says more.
    return max(texts, key=len) if texts else ""


def _image(value, base: str) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    if isinstance(value, dict):
        value = value.get("url") or value.get("contentUrl") or ""
    value = str(value or "").strip()
    return urljoin(base, value) if value else ""


def _lines(value) -> list[str]:
    if isinstance(value, str):
        return [line for line in (plain(x) for x in re.split(r"\n+", htmllib.unescape(value))) if line]
    if isinstance(value, list):
        return [line for v in value for line in _lines(v)]
    if isinstance(value, dict):
        return [t] if (t := plain(value.get("text") or value.get("name"))) else []
    return []


def _steps(value) -> list[Group]:
    groups: list[Group] = [("", [])]

    def walk(node) -> None:
        if isinstance(node, list):
            for x in node:
                walk(x)
        elif isinstance(node, dict) and "HowToSection" in str(node.get("@type")):
            groups.append((plain(node.get("name")).rstrip(":"), []))
            walk(node.get("itemListElement") or [])
        elif isinstance(node, dict) and node.get("itemListElement") and not node.get("text"):
            walk(node["itemListElement"])
        else:
            groups[-1][1].extend(_lines(node))

    walk(value)
    return [g for g in groups if g[1]]


def _nodes(data):
    if isinstance(data, list):
        for x in data:
            yield from _nodes(x)
    elif isinstance(data, dict):
        yield data
        for key in ("@graph", "mainEntity"):
            if key in data:
                yield from _nodes(data[key])


def _is_recipe_type(node: dict) -> bool:
    types = node.get("@type")
    return any(str(t).lower().rsplit("/", 1)[-1] == "recipe" for t in (types if isinstance(types, list) else [types]))


def _from_json_ld(soup: BeautifulSoup, url: str) -> Recipe | None:
    for tag in soup.find_all("script", type=re.compile(r"ld\+json", re.IGNORECASE)):
        try:
            data = json.loads(tag.string or tag.get_text(), strict=False)
        except (ValueError, RecursionError):
            continue
        for node in _nodes(data):
            if not _is_recipe_type(node):
                continue
            r = Recipe(
                name=plain(node.get("name")),
                description=plain(node.get("description")),
                servings=_yield(node.get("recipeYield")),
                prep=duration(node.get("prepTime")),
                cook=duration(node.get("cookTime")),
                total=duration(node.get("totalTime")),
                ingredients=[("", _lines(node.get("recipeIngredient") or node.get("ingredients") or []))],
                steps=_steps(node.get("recipeInstructions") or []),
                image=_image(node.get("image"), url),
                author=plain(node.get("author")),
            )
            if r.complete():
                return r
    return None


def _from_microdata(soup: BeautifulSoup, url: str) -> Recipe | None:
    scope = soup.find(attrs={"itemtype": re.compile(r"schema\.org/Recipe$", re.IGNORECASE)})
    if not scope:
        return None

    def values(prop: str) -> list[str]:
        out = []
        for el in scope.find_all(attrs={"itemprop": prop}):
            out.append(el.get("content") or el.get("datetime") or el.get("src") or el.get_text(" "))
        return [t for t in (plain(v) for v in out) if t]

    def first(prop: str) -> str:
        return next(iter(values(prop)), "")

    r = Recipe(
        name=first("name"), description=first("description"), servings=first("recipeYield"),
        prep=duration(first("prepTime")), cook=duration(first("cookTime")), total=duration(first("totalTime")),
        ingredients=[("", values("recipeIngredient") or values("ingredients"))],
        steps=[("", values("recipeInstructions"))], image=_image(first("image"), url), author=first("author"),
    )
    return r if r.complete() else None


def clean_name(name: str, url: str = "") -> str:
    """"Kung Pao Chicken Recipe - Chinese Restaurant Quality" as "Kung Pao Chicken", and "Banana Bread (with
    Video) - Budget Bytes" as "Banana Bread"."""
    name = re.split(r"\s+[|–—]\s+", name[:500])[0]
    host = urlsplit(url).hostname or ""
    parts = name.rsplit(" - ", 1)
    if len(parts) == 2 and host and re.sub(r"[^a-z0-9]", "", parts[1].lower()) in host.replace(".", ""):
        name = parts[0]
    name = re.sub(r"\s*\((?:with\s+)?video\)|\s*\([^()]*\brecipe!?\)", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\s+recipe\b(\s*[-:(].*)?$", "", name, flags=re.IGNORECASE)
    return name.strip() or name


def _plugin_card(soup: BeautifulSoup):
    """The recipe card WP Recipe Maker or Tasty Recipes draws, which keeps the ingredient groups and notes that
    the structured data leaves out. Most food blogs use one of the two."""
    return soup.select_one(".wprm-recipe") or soup.select_one(".tasty-recipes")


def _card_groups(card, total: int) -> list[int] | None:
    """Headings and sizes of the card's ingredient groups, if they account for every ingredient."""
    groups: list[tuple[str, int]] = []
    wprm = card.select(".wprm-recipe-ingredient-group")
    if wprm:
        for g in wprm:
            name = g.select_one(".wprm-recipe-group-name")
            groups.append((plain(name.get_text(" ")) if name else "", len(g.select("li.wprm-recipe-ingredient"))))
    else:
        box = card.select_one(".tasty-recipes-ingredients-body") or card.select_one(".tasty-recipes-ingredients")
        for el in box.find_all(["h3", "h4", "li"]) if box else []:
            if el.name == "li":
                if not groups:
                    groups.append(("", 0))
                groups[-1] = (groups[-1][0], groups[-1][1] + 1)
            elif plain(el.get_text(" ")).lower() not in ("ingredients", "ingredient"):
                groups.append((plain(el.get_text(" ")), 0))
    groups = [g for g in groups if g[1]]
    if not any(h for h, _ in groups) or sum(n for _, n in groups) != total:
        return None
    return groups


def _card_notes(card) -> list[str]:
    box = card.select_one(".wprm-recipe-notes") or card.select_one(".tasty-recipes-notes-body") \
        or card.select_one(".tasty-recipes-notes")
    if not box:
        return []
    parts = box.find_all("li") or box.find_all("p")
    lines = [plain(p.get_text(" ")) for p in parts] if parts else [plain(t) for t in box.get_text("\n").splitlines()]
    return [line[:600] for line in lines if line and line.lower().rstrip(":") not in ("notes", "note")][:15]


def from_html(html: str, url: str) -> Recipe | None:
    """The recipe a page publishes as structured data, if any."""
    soup = BeautifulSoup(html, "html.parser")
    r = _from_json_ld(soup, url) or _from_microdata(soup, url)
    if not r:
        return None
    r.name = clean_name(r.name, url)
    if not r.image:
        r.image = page_image(soup, url)
    card = _plugin_card(soup)
    if card is not None:
        lines = [line for _, ls in r.ingredients for line in ls]
        sizes = _card_groups(card, len(lines))
        if sizes:
            r.ingredients, at = [], 0
            for heading, n in sizes:
                heading = heading.rstrip(":")
                r.ingredients.append((heading.title() if heading.isupper() else heading, lines[at:at + n]))
                at += n
        r.notes = r.notes or _card_notes(card)
    return r


def page_image(soup: BeautifulSoup, url: str) -> str:
    meta = soup.find("meta", attrs={"property": "og:image"}) or soup.find("meta", attrs={"name": "twitter:image"})
    return _image(meta.get("content") if meta else "", url)
