"""Recipes: one note format for every recipe, and keeping recipes as notes. page_data.py and page_text.py read a web
page into it: from the data most recipe sites publish for search engines, or else from the page's text.
"""

import html as htmllib
import logging
import re
import sqlite3
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app import items
from app.db import now, transaction
from app.previews import laid_out

from .page_data import from_html, page_image
from .page_text import from_text, looks_like_recipe, visible_text
from .recipe import Group, Recipe

log = logging.getLogger(__name__)

NOTEBOOK = "Recipes"
TAG = "recipe"


class RecipeError(Exception):
    pass


# ---------- the notebook ----------


def recipes_notebook(c: sqlite3.Connection) -> str:
    """The Recipes notebook, made if missing. Found by id, so renaming it keeps recipes going there."""
    row = c.execute(
        "SELECT n.id FROM kv JOIN notebooks n ON n.id = kv.value WHERE kv.key = 'recipes_notebook'"
    ).fetchone()
    if row:
        return row["id"]
    nb_id = items.ensure_notebook(c, NOTEBOOK)
    c.execute("INSERT OR REPLACE INTO kv (key, value) VALUES ('recipes_notebook', ?)", (nb_id,))
    return nb_id


def is_recipe(c: sqlite3.Connection, item_id: str) -> bool:
    return c.execute(
        "SELECT 1 FROM item_tags it JOIN tags t ON t.id = it.tag_id WHERE it.item_id = ? AND t.name = ?",
        (item_id, TAG),
    ).fetchone() is not None


# ---------- the note format ----------


def _esc(text: str) -> str:
    return htmllib.escape(text, quote=True)


def _list(groups: list[Group], tag: str) -> str:
    out = []
    for heading, lines in groups:
        if heading:
            out.append(f"<h3>{_esc(heading)}</h3>")
        out.append(f"<{tag}>" + "".join(f"<li><p>{_esc(line)}</p></li>" for line in lines or [""]) + f"</{tag}>")
    return "".join(out)


def _servings_label(servings: str) -> tuple[str, str]:
    if re.fullmatch(r"[\d\s/–-]+", servings):
        return "Serves", servings
    plain = re.sub(r"\b(serves|servings?|people|persons|portions)\b", "", servings, flags=re.IGNORECASE).strip(" :,")
    if plain != servings.strip() and plain:
        return "Serves", plain
    return "Makes", re.sub(r"^(makes|yields?)\s*:?\s*", "", servings, flags=re.IGNORECASE)


def to_html(r: Recipe, url: str = "", image_src: str = "") -> str:
    """The recipe note: photo, a line of facts, ingredients, method, notes, then where it came from."""
    parts = []
    if image_src:
        parts.append(f'<img src="{_esc(image_src)}" alt="{_esc(r.name)}">')
    facts = []
    if r.servings:
        facts.append(_servings_label(r.servings))
    facts += [(label, value) for label, value in (("Prep", r.prep), ("Cook", r.cook), ("Total", r.total)) if value]
    if not facts:
        facts = [("Serves", "–"), ("Prep", "–"), ("Cook", "–")]
    parts.append("<p>" + " · ".join(f"<strong>{label}</strong> {_esc(value)}" for label, value in facts) + "</p>")
    if r.description:
        parts.append(f"<p><em>{_esc(r.description)}</em></p>")
    parts.append("<h2>Ingredients</h2>" + _list(r.ingredients or [("", [])], "ul"))
    parts.append("<h2>Method</h2>" + _list(r.steps or [("", [])], "ol"))
    parts.append("<h2>Notes</h2>" + ("".join(f"<p>{_esc(n)}</p>" for n in r.notes) or "<p></p>"))
    if url:
        host = urlsplit(url).hostname or url
        host = host.removeprefix("www.")
        by = f", by {_esc(r.author)}" if r.author else ""
        parts.append(f'<p>From <a href="{_esc(url)}">{_esc(host)}</a>{by}</p>')
    return "".join(parts)


def preview(text: str) -> str:
    """A recipe's list preview: its facts and description, then the ingredients, without the empty layout."""
    return laid_out(text, {"Ingredients", "Method", "Notes"})


def blank_note() -> str:
    return to_html(Recipe())


# ---------- saving ----------


def create_note(c: sqlite3.Connection, r: Recipe, url: str, *, title: str = "", notebook_id: str | None = None,
                tags: list[str] | None = None, source: str = "web", source_ref: str | None = None) -> str:
    item_id = items.create_item(
        c, kind="note", title=(r.name or title).strip()[:300], body_html=to_html(r, url),
        notebook_id=notebook_id or recipes_notebook(c), tags=[TAG, *(tags or [])],
        source=source, source_ref=source_ref,
    )
    if r.image:
        items.enqueue(c, "recipe_image", item_id, {"image": r.image}, priority=items.PRIORITY_SOON)
    return item_id


def convert(item_id: str, r: Recipe, url: str) -> None:
    """Rewrite an existing note as a recipe, keeping the old version in its history."""
    with transaction() as c:
        current = c.execute("SELECT title, notebook_id FROM items WHERE id = ?", (item_id,)).fetchone()
        if not current:
            raise items.NotFound(item_id)
        items.save_revision(c, item_id, force=True)
        body = to_html(r, url)
        c.execute(
            "UPDATE items SET title = ?, body_html = ?, body_text = ?, notebook_id = ?, updated_at = ? WHERE id = ?",
            ((r.name or current["title"])[:300], body, items.html_to_text(body),
             current["notebook_id"] or recipes_notebook(c), now(), item_id),
        )
        items.set_tags(c, item_id, [TAG], replace=False)
        items.reindex(c, item_id)
        if r.image:
            items.enqueue(c, "recipe_image", item_id, {"image": r.image}, priority=items.PRIORITY_SOON)


def detect(item_id: str, text: str = "", image: str = "") -> bool:
    """Background check of a clipped page with no recipe data: if the model finds a recipe, convert the note."""
    from app.titles import model_available

    item = items.get_item(item_id)
    with transaction() as c:
        # One changed since it was clipped is the person's own by now.
        edited = c.execute("SELECT edited_at FROM items WHERE id = ?", (item_id,)).fetchone()["edited_at"]
        if edited or is_recipe(c, item_id):
            return False
    text = text or item["body_text"]
    if not model_available() or not looks_like_recipe(text):
        return False
    r = from_text(text, item["title"], item["source_ref"] or "")
    if not r:
        return False
    r.image = r.image or image
    convert(item_id, r, item["source_ref"] or "")
    return True


def make_recipe(item_id: str) -> None:
    """Turn a saved web page into a recipe on request: the page's recipe data if it has any, else the model."""
    from app import clipper
    from app.titles import model_available
    from trafilatura.utils import decode_file

    item = items.get_item(item_id)
    url = item["source_ref"] if item["source"] == "web" else ""
    r, image, text = None, "", item["body_text"]
    if url:
        try:
            final, body, _ = clipper.fetch(url)
            html = decode_file(body)
            r = from_html(html, final)
            image = page_image(BeautifulSoup(html, "html.parser"), final)
            text = visible_text(html)
        except Exception:
            log.warning("couldn't download %s again; reading the saved text instead", url, exc_info=True)
    if r is None:
        if not model_available():
            raise RecipeError("this page has no recipe data, and reading pages needs the local model (HARBOUR_AUTO_TITLES=local)")
        r = from_text(text, item["title"], url)
        if r is None:
            raise RecipeError("couldn't find a recipe in this note")
        r.image = image
    convert(item_id, r, url)


def save_image(item_id: str, image_url: str) -> None:
    """Download the recipe's photo into Harbour and put it at the top of the note."""
    from app import clipper

    _, data, mime = clipper.fetch(image_url)
    if not mime.startswith("image/") or mime == "image/svg+xml":
        return
    name = urlsplit(image_url).path.rsplit("/", 1)[-1] or "photo"
    attach_photo(item_id, name[:100], data, mime)


def attach_photo(item_id: str, name: str, data: bytes, mime: str) -> None:
    """Put a photo at the top of a recipe note, unless it has a picture already."""
    with transaction() as c:
        row = c.execute("SELECT title, body_html FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row or "<img" in row["body_html"]:
            return
        file_id = items.store_file(c, item_id, name, data, mime)
        # A photo isn't text to search, so it skips OCR.
        c.execute("UPDATE files SET processed = 1 WHERE id = ?", (file_id,))
        img = f'<img src="/api/files/{file_id}/content" alt="{_esc(row["title"])}">'
        c.execute("UPDATE items SET body_html = ?, updated_at = ? WHERE id = ?", (img + row["body_html"], now(), item_id))
