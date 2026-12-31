from datetime import date

from fastapi import HTTPException
from pydantic import BaseModel, Field

from app import items
from app.db import transaction
from app.modules import Routes

from . import mealplan, recipes, shopping

routes = Routes()


class MealIn(BaseModel):
    day: str
    item_id: str
    scale: float = Field(1, gt=0, le=100, allow_inf_nan=False)


class MealPatch(BaseModel):
    day: str | None = None
    scale: float | None = Field(None, gt=0, le=100, allow_inf_nan=False)


class ShoppingIn(BaseModel):
    start: str
    days: int = 7


@routes.get("/api/meal-plan")
def meal_plan(start: str | None = None, days: int = 7):
    """A week of planned meals, starting on the Monday of `start` (today by default)."""
    try:
        day = date.fromisoformat(start) if start else date.today()
    except ValueError:
        raise HTTPException(422, "start must be a date like 2026-03-02")
    first = mealplan.week_of(day).isoformat()
    return {"start": first, "entries": mealplan.entries(first, min(days, 31))}


@routes.post("/api/meal-plan", status_code=201)
def meal_plan_add(body: MealIn):
    try:
        made = mealplan.add(body.day, body.item_id, body.scale)
    except ValueError as e:
        raise HTTPException(400, str(e))
    shopping.follow(made["day"])
    return made


@routes.patch("/api/meal-plan/{entry_id}", status_code=204)
def meal_plan_update(entry_id: str, body: MealPatch):
    was = mealplan.day_of(entry_id)
    try:
        mealplan.update(entry_id, day=body.day, scale=body.scale)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if was:
        shopping.follow(was, body.day or was)


@routes.delete("/api/meal-plan/{entry_id}", status_code=204)
def meal_plan_remove(entry_id: str):
    was = mealplan.day_of(entry_id)
    mealplan.remove(entry_id)
    if was:
        shopping.follow(was)


@routes.post("/api/meal-plan/shopping-list")
def shopping_list(body: ShoppingIn):
    """Put what these days' meals need on the Shopping list in Tasks."""
    try:
        return shopping.make(body.start, min(body.days, 31))
    except ValueError as e:
        raise HTTPException(400, str(e))


@routes.post("/api/recipes", status_code=201)
def new_recipe():
    """A new note laid out as an empty recipe, in the Recipes notebook."""
    with transaction() as c:
        item_id = items.create_item(c, kind="note", title="New recipe", body_html=recipes.blank_note(),
                                    notebook_id=recipes.recipes_notebook(c), tags=[recipes.TAG])
    return items.get_item(item_id)


@routes.post("/api/items/{item_id}/recipe")
def make_recipe(item_id: str):
    """Rewrite a saved page as a recipe: from the page's recipe data, or the local model reading its text."""
    # Imported here so that loading the module doesn't bring in the job runner and the libraries behind it,
    # which the command line tools do without.
    from app.worker import worker

    try:
        recipes.make_recipe(item_id)
    except recipes.RecipeError as e:
        raise HTTPException(422, str(e)) from None
    worker.wake()
    return items.get_item(item_id)
