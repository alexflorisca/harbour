"""Saving a recipe for an AI agent."""

from urllib.parse import urlsplit

from app import private
from app.db import transaction

from . import recipes
from .recipe import Group, Recipe


def _groups(lines: list[str]) -> list[Group]:
    """Lines under their headings: a line ending in a colon starts a new part."""
    groups: list[Group] = []
    for line in (" ".join(line.split()) for line in lines):
        if line.endswith(":"):
            groups.append((line[:-1].strip(), []))
        elif line:
            if not groups:
                groups.append(("", []))
            groups[-1][1].append(line)
    return [g for g in groups if g[1]]


def _web(address: str, what: str) -> str:
    address = address.strip()
    if address and (urlsplit(address).scheme not in ("http", "https") or not urlsplit(address).hostname):
        raise ValueError(f"{what} must start with http:// or https://")
    return address


def save_recipe(name: str, ingredients: list[str], steps: list[str], servings: str = "", prep: str = "", cook: str = "",
                total: str = "", description: str = "", notes: list[str] | None = None, source_url: str = "",
                author: str = "", image_url: str = "") -> dict:
    """Save a recipe, laid out the way Harbour shows recipes, in the Recipes notebook. Use this rather than create_note
    for anything to cook or bake. For a recipe on a web page, try save_web_page with its address first: it brings the page's
    own ingredients, steps and photo. Use this when that says "recipe": false or fails, or when the recipe isn't from one page.

    Args:
        name: the dish, without the site's name.
        ingredients: one per line, amount first: "200 g spaghetti". Keep the recipe's own amounts. A line ending in a
            colon starts a new part: "For the sauce:".
        steps: the method in order, one step each, without numbers. A line ending in a colon starts a new part.
        servings: "4" or "12 muffins".
        prep: preparation time, such as "15 min". Likewise cook and total. Leave out what the recipe doesn't say.
        cook: cooking time.
        total: total time.
        description: a sentence on the dish.
        notes: tips, swaps, storage.
        source_url: the page it came from. Always give it when there is one. Saving the same page again returns the first.
        author: who wrote it.
        image_url: a photo of the dish from that page. Without one Harbour may make its own.
    """
    url, image = _web(source_url, "source_url"), _web(image_url, "image_url")
    recipe = Recipe(name=name.strip(), description=description.strip(), servings=servings.strip(), prep=prep.strip(),
                    cook=cook.strip(), total=total.strip(), ingredients=_groups(ingredients), steps=_groups(steps),
                    notes=[n.strip() for n in notes or [] if n.strip()], image=image, author=author.strip())
    if not recipe.name or not recipe.complete():
        raise ValueError("a recipe needs a name, ingredients and steps")
    with transaction() as c:
        had = url and c.execute("SELECT id, title, trashed_at, edited_at FROM items WHERE source = 'web' AND source_ref = ?",
                                (url,)).fetchone()
        if had and not had["trashed_at"] and recipes.is_recipe(c, had["id"]):
            return {"id": had["id"], "title": private.masked(had["title"]), "already_saved": True}
        if not had or had["trashed_at"] or had["edited_at"]:
            # One in the bin, or that the person has written in, is left as it is, and keeps the address as its own.
            item_id = recipes.create_note(c, recipe, url, source="mcp" if had or not url else "web",
                                          source_ref=None if had else url or None)
            return {"id": item_id, "title": recipe.name, "already_saved": False}
    # The page was saved before as a plain note, which this makes a recipe of. The old version stays in its history.
    recipes.convert(had["id"], recipe, url)
    return {"id": had["id"], "title": recipe.name, "already_saved": False}
