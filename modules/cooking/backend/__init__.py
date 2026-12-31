"""Cooking: recipes in one note layout, a meal plan for the week, and the shopping list made from it."""

import sqlite3
from datetime import date

from bs4 import BeautifulSoup

from app import items
from app.db import kv_get, transaction
from app.modules import Module

from . import mealplan, page_data, page_text, photos, recipes, records, shopping
from .routes import routes
from .spoken import spoken, typed
from .tools import save_recipe

SCHEMA = """
-- Recipes planned for each day. `scale` multiplies the recipe's amounts, as the servings control does.
CREATE TABLE IF NOT EXISTS meal_plan (
    id TEXT PRIMARY KEY,
    day TEXT NOT NULL,
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    scale REAL NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS meal_plan_day ON meal_plan(day);
-- The lines Harbour wrote on the shopping list (shopping.py), so making it again changes only those.
CREATE TABLE IF NOT EXISTS meal_shopping (
    task_id TEXT PRIMARY KEY,
    place TEXT NOT NULL,
    key TEXT NOT NULL,
    text TEXT NOT NULL,
    start TEXT NOT NULL,
    until TEXT NOT NULL
);
"""


def _start_library() -> None:
    with transaction() as c:
        recipes.recipes_notebook(c)


def _clip_page(html: str, url: str, *, title: str, notebook_id: str | None, tags: list[str] | None) -> dict | None:
    """Save a page that publishes recipe data as a recipe note."""
    recipe = page_data.from_html(html, url)
    if not recipe:
        return None
    with transaction() as c:
        item_id = recipes.create_note(c, recipe, url, title=title, notebook_id=notebook_id, tags=tags,
                                      source="web", source_ref=url)
    return {"id": item_id, "existing": False, "recipe": True}


def _clipped_note(c: sqlite3.Connection, item_id: str, html: str, url: str) -> bool:
    """A page without recipe data that still reads like a recipe is left for the local model to lay out."""
    text = page_text.visible_text(html)
    if not page_text.looks_like_recipe(text):
        return False
    image = page_data.page_image(BeautifulSoup(html, "html.parser"), url)
    items.enqueue(c, "recipe", item_id, {"text": text, "image": image}, priority=items.PRIORITY_SOON)
    return True


def _read_recipe(item_id: str, payload: dict) -> None:
    recipes.detect(item_id, payload.get("text") or "", payload.get("image") or "")


def _save_image(item_id: str, payload: dict) -> None:
    recipes.save_image(item_id, payload["image"])


def _make_photo(item_id: str, payload: dict) -> None:
    photos.make(item_id)


def _tick() -> bool:
    shopping.change_units()
    shopping.fill_cupboard()
    return photos.tick()


def _brief(day: date) -> dict:
    return {"meals": mealplan.entries(day.isoformat(), days=1)}


module = Module(
    name="cooking",
    optional=True,
    routes=routes,
    schema=SCHEMA,
    jobs={"recipe": _read_recipe, "recipe_image": _save_image, photos.JOB: _make_photo},
    tick=_tick,
    units_changed=shopping.change_units,
    start_library=_start_library,
    capabilities=lambda: {"recipes_notebook": kv_get("recipes_notebook")},
    brief=_brief,
    clip_page=_clip_page,
    clipped_note=_clipped_note,
    clip_fields={"recipe": False},
    records=records.records,
    exports=mealplan.part,
    spoken=spoken,
    typed=typed,
    tools=(save_recipe,),
    previews={recipes.TAG: recipes.preview},
    item_tables=("meal_plan",),
)
