"""Meal planning: recipes put on days of the week, and what they need added up.

Ingredients that are the same thing ("2 onions" and "1 onion, diced") are added together. shopping.py puts them on the
shopping list.
"""

import re
from datetime import date, timedelta

from bs4 import BeautifulSoup

from app.db import connect, new_id, now, placeholders, transaction
from app.export import Files, Part, table
from app.ingredients import bare_name, parse
from app.aisles import SPICES as HERBS_AND_SPICES
from app.aisles import aisle
from app.measures import combine
from app.portable import Kept

from . import recipes

# ---------- staples ----------

# Usually in the cupboard already; listed apart to check rather than buy.
STAPLES = re.compile(r"^(?:salt|sea salt|kosher salt|table salt|pepper|black pepper|white pepper|salt and pepper|"
                     r"sugar|water|ice)$", re.I)
# Any oil, and ghee, but not what comes in it ("tuna in olive oil", "oil-packed anchovies").
OILS = re.compile(r"\b(?:oils?|ghee)\b(?![- ]packed)", re.I)
IN_OIL = re.compile(r"\b(?:in|with)\b.*", re.I)
# Dried spices and herbs, also kept in the cupboard. Fresh herbs ("a bunch of thyme", "fresh basil") are bought.
SPICES = re.compile(
    r"\b(?:cayenne|paprika|cumin|turmeric|garam masala|curry powder|chil[il]i (?:powder|flakes)|red pepper flakes|"
    r"chipotle powder|cinnamon|nutmeg|ground cloves|allspice|cardamom|ground ginger|ginger powder|garlic powder|"
    r"onion powder|garlic granules|oregano|thyme|rosemary|dried basil|bay lea(?:f|ves)|mixed herbs|mixed spice|"
    r"italian seasoning|herbes de provence|five spice|fennel seeds?|mustard seeds?|coriander seeds?|ground coriander|"
    r"sage|dill|marjoram|za'?atar|sumac|cajun seasoning|star anise|saffron|peppercorns?|seasoning)\b", re.I)
FRESH = re.compile(r"\b(?:fresh|sprigs?|bunch(?:es)?|handfuls?|leaves)\b", re.I)
SKIP = re.compile(r"^(?:water|ice|cold water|warm water|hot water|boiling water)$", re.I)


def staple(name: str, label: str = "") -> bool:
    """Whether it's usually in the cupboard already. `label` is the whole line, which says if a herb is fresh."""
    if STAPLES.match(name) or (re.search(r"\bsalt\b", name, re.I) and not re.search(r"salted", name, re.I)):
        return True
    if OILS.search(IN_OIL.sub("", name)):
        return True
    return bool(SPICES.search(name) or aisle(name, label) == HERBS_AND_SPICES) and not FRESH.search(re.sub(r"\bbay lea(?:f|ves)\b", "", label or name, flags=re.I))



# ---------- the plan ----------


def week_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def entries(start: str, days: int = 7) -> list[dict]:
    end = (date.fromisoformat(start) + timedelta(days=days)).isoformat()
    with connect() as c:
        rows = c.execute(
            """SELECT m.id, m.day, m.item_id, m.scale, i.title, i.body_html FROM meal_plan m
               JOIN items i ON i.id = m.item_id WHERE m.day >= ? AND m.day < ? AND i.trashed_at IS NULL
               ORDER BY m.day, m.created_at""", (start, end)).fetchall()
    out = []
    for r in rows:
        soup = BeautifulSoup(r["body_html"] or "", "html.parser")
        img = soup.find("img")
        out.append({"id": r["id"], "day": r["day"], "item_id": r["item_id"], "scale": r["scale"],
                    "title": r["title"] or "Untitled recipe", "image": img.get("src") if img else None,
                    "servings": _servings(r["body_html"])})
    return out


def _servings(body_html: str) -> int | None:
    m = re.search(r"<strong>(?:Serves|Makes)</strong>\s*(\d+)", body_html or "")
    return int(m[1]) if m else None


def add(day: str, item_id: str, scale: float = 1) -> dict:
    date.fromisoformat(day)
    with transaction() as c:
        if not recipes.is_recipe(c, item_id):
            raise ValueError("only recipes can go in the meal plan")
        entry_id = new_id()
        c.execute("INSERT INTO meal_plan (id, day, item_id, scale, created_at) VALUES (?, ?, ?, ?, ?)",
                  (entry_id, day, item_id, scale, now()))
    return next(e for e in entries(day, 1) if e["id"] == entry_id)


def day_of(entry_id: str) -> str | None:
    with connect() as c:
        row = c.execute("SELECT day FROM meal_plan WHERE id = ?", (entry_id,)).fetchone()
    return row["day"] if row else None


def update(entry_id: str, *, day: str | None = None, scale: float | None = None) -> None:
    with transaction() as c:
        if day:
            date.fromisoformat(day)
            c.execute("UPDATE meal_plan SET day = ? WHERE id = ?", (day, entry_id))
        if scale:
            c.execute("UPDATE meal_plan SET scale = ? WHERE id = ?", (max(0.1, scale), entry_id))


def remove(entry_id: str) -> None:
    with transaction() as c:
        c.execute("DELETE FROM meal_plan WHERE id = ?", (entry_id,))


def recipe_ingredients(body_html: str) -> list[str]:
    """The lines under a recipe note's Ingredients heading."""
    soup = BeautifulSoup(body_html or "", "html.parser")
    lines, inside = [], False
    for el in soup.find_all(["h1", "h2", "li"]):
        if el.name in ("h1", "h2"):
            inside = el.get_text(strip=True).lower().startswith("ingredient")
        elif inside and (text := el.get_text(" ", strip=True)):
            lines.append(text)
    return lines


def shopping_lines(start: str, days: int = 7) -> list[tuple[str, bool]]:
    """What to buy for these days' meals, by ingredient from A to Z, and whether each is usually in the cupboard already."""
    plan = entries(start, days)
    with connect() as c:
        bodies = {r["id"]: r["body_html"] for r in c.execute(
            f"SELECT id, body_html FROM items WHERE id IN ({placeholders(plan)})", [e["item_id"] for e in plan])}
    needs = []
    for e in plan:
        for line in recipe_ingredients(bodies.get(e["item_id"], "")):
            need = parse(line, e["scale"])
            if need.name and not SKIP.match(need.name):
                needs.append(need)
    labels = sorted(combine(needs), key=lambda x: bare_name(x).lower())
    return [(label, staple(bare_name(label), label)) for label in labels]


# ---------- the export ----------


def _write() -> Files:
    with connect() as c:
        rows = c.execute("""SELECT m.day, i.title, m.scale, i.body_html FROM meal_plan m JOIN items i ON i.id = m.item_id
                            WHERE i.trashed_at IS NULL ORDER BY m.day DESC, m.created_at""").fetchall()
    yield "Meal plan.csv", table(("Day", "Recipe", "Servings"), (
        [r["day"], r["title"] or "Untitled recipe", round(n * r["scale"]) if (n := _servings(r["body_html"])) else ""] for r in rows))


part = Part("cooking", "Meal plan", "What was planned for each day", ("meal_plan",), _write, (
    Kept("meal_plan", order="day", refs={"item_id": "items"}, same=("day", "item_id"), called="Planned meals"),
    Kept("meal_shopping", refs={"task_id": "tasks"}, with_new="task_id"),
))
