"""Meal plans, and adding up what they need."""

import pytest

from app.modules.cooking.backend import mealplan
from test_recipes import client  # noqa: F401


def recipe(client, title, serves, ingredients):
    note = client.post("/api/recipes").json()
    lis = "".join(f"<li><p>{line}</p></li>" for line in ingredients)
    body = (f"<p><strong>Serves</strong> {serves}</p><h2>Ingredients</h2><ul>{lis}</ul>"
            "<h2>Method</h2><ol><li><p>Cook.</p></li></ol>")
    client.patch(f"/api/items/{note['id']}", json={"title": title, "body_html": body})
    return note["id"]


@pytest.mark.parametrize("lines,expected", [
    (["2 onions", "1 large onion, diced"], ["3 onions"]),
    (["4 garlic cloves", "3 cloves garlic, minced"], ["7 cloves garlic"]),
    (["1 cup milk", "200 ml milk"], ["440 ml milk"]),
    (["1/2 cup sugar", "¼ cup sugar"], ["150 g sugar"]),
    (["1 lb chicken breast", "2 cups chicken broth"], ["455 g chicken breast", "480 ml chicken broth"]),
    (["8 oz cream cheese", "2 tbsp butter"], ["225 g cream cheese", "2 tbsp butter"]),
    (["400g tin chopped tomatoes", "1 tin chopped tomatoes"], ["2 tins tomatoes"]),
    (["2 x 400g cans chickpeas, drained", "1 can chickpeas"], ["3 cans chickpeas"]),
    (["200 g flour", "1 kg flour"], ["1.2 kg flour"]),
    (["Salt, to taste"], ["Salt"]),
    # Two names for one spice.
    (["¼ tsp hing", "¼ tsp asafoetida powder"], ["½ tsp hing"]),
    # UK recipes give both measures; the second is the same amount again.
    (["200g/7oz butter", "100g / 3½oz butter"], ["300 g butter"]),
    (["1kg/2lb 4oz potatoes"], ["1 kg potatoes"]),
    (["300ml/½ pint milk"], ["300 ml milk"]),
    # The juice or zest of a fruit is shopped for as the fruit.
    (["juice of 1 lemon", "Juice of a lemon", "juice of half a lemon"], ["2½ lemons"]),
    (["zest and juice of 2 limes", "1 lime"], ["3 limes"]),
])
def test_ingredients_are_added_up(lines, expected):
    assert sorted(mealplan.combine([mealplan.parse(x) for x in lines], "metric")) == sorted(expected)


@pytest.mark.parametrize("line,metric,imperial", [
    ("1 cup basmati rice", "190 g basmati rice", "1 cup basmati rice"),
    ("1 and 1/2 cups milk", "360 ml milk", "1½ cups milk"),
    ("2 lb potatoes", "905 g potatoes", "2 lb potatoes"),
    ("500 g beef mince", "500 g beef mince", "1 lb beef mince"),
    ("1 inch ginger", "2.5 cm ginger", "1 inch ginger"),
    ("2 tbsp soy sauce", "2 tbsp soy sauce", "2 tbsp soy sauce"),
    ("3 onions", "3 onions", "3 onions"),
])
def test_amounts_are_in_the_units_chosen(line, metric, imperial):
    needs = [mealplan.parse(line)]
    assert mealplan.combine(needs, "metric") == [metric] and mealplan.combine(needs, "imperial") == [imperial]


def test_recipes_are_planned_for_a_week(client):
    soup = recipe(client, "Lentil soup", 4, ["2 onions, chopped", "1 cup red lentils", "1 litre vegetable stock",
                                              "Salt and pepper", "Water"])
    curry = recipe(client, "Curry", 2, ["1 onion", "400 g chicken thighs", "2 tsp curry powder"])
    assert client.post("/api/meal-plan", json={"day": "2026-12-07", "item_id": soup}).status_code == 201
    client.post("/api/meal-plan", json={"day": "2026-12-09", "item_id": curry, "scale": 2})
    plain = client.post("/api/items", json={"title": "Not a recipe", "body_html": "<p>hi</p>"}).json()
    assert client.post("/api/meal-plan", json={"day": "2026-12-09", "item_id": plain["id"]}).status_code == 400

    week = client.get("/api/meal-plan", params={"start": "2026-12-10"}).json()
    assert week["start"] == "2026-12-07"
    assert [(e["title"], e["scale"], e["servings"]) for e in week["entries"]] == [("Lentil soup", 1, 4), ("Curry", 2, 2)]


def test_thousands_and_broken_fractions_are_read_sensibly():
    from app.ingredients import amount, parse

    assert parse("1,000 g flour").quantity == 1000
    assert amount("1,5") == 1.5
    assert amount("1/0") == 1


@pytest.mark.parametrize("label,cupboard", [
    ("2 tsp smoked paprika", True),
    ("¼ tsp cayenne pepper", True),
    ("1 tsp thyme", True),
    ("2 bay leaves", True),
    ("½ tsp garlic powder", True),
    ("1 bunch thyme", False),
    ("3 sprigs rosemary", False),
    ("fresh dill", False),
    ("4 cloves garlic", False),
    ("1 lb chicken breast (455 g)", False),
    ("¼ tsp black pepper", True),
    ("2 tsp ghee", True),
    ("¼ tsp hing", True),
    ("a pinch of asafoetida", True),
    ("½ tsp coriander powder", True),
    ("1 handful coriander leaves", False),
    ("1 red pepper", False),
    ("1 clove garlic", False),
    ("2½ tbsp mild frying olive oil", True),
    ("1 tbsp toasted sesame oil", True),
    ("⅓ tbsp rapeseed oil or ghee", True),
    ("2 tins tuna in olive oil", False),
    ("50 g oil-packed anchovies", False),
])
def test_spices_go_in_the_cupboard(label, cupboard):
    assert mealplan.staple(mealplan.bare_name(label), label) is cupboard


def test_bad_dates_and_amounts_are_refused(client):
    assert client.get("/api/meal-plan", params={"start": "not-a-date"}).status_code == 422
    note = client.post("/api/items", json={"title": "Soup", "body_html": "<p>x</p>"}).json()
    assert client.post("/api/meal-plan", json={"day": "2026-01-01", "item_id": note["id"], "scale": 0}).status_code == 422


def test_the_brief_lists_todays_meals(client):
    from datetime import date

    today = date.today().isoformat()
    for entry in client.get("/api/meal-plan", params={"start": today}).json()["entries"]:
        client.delete(f"/api/meal-plan/{entry['id']}")
    assert client.get("/api/brief").json()["meals"] == []
    stew = recipe(client, "Bean stew", 2, ["1 tin beans"])
    client.post("/api/meal-plan", json={"day": today, "item_id": stew})
    assert [m["title"] for m in client.get("/api/brief").json()["meals"]] == ["Bean stew"]


def test_a_meal_is_planned_by_saying_so(client):
    from datetime import date, timedelta

    recipe(client, "Red lentil soup", 4, ["1 cup red lentils"])
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    [action] = client.post("/api/voice/plan", json={"text": "let's have lentil soup for dinner tomorrow"}).json()["actions"]
    assert (action["kind"], action["text"], action["detail"]) == ("meal", "Red lentil soup", "Tomorrow")
    client.post("/api/voice/apply", json={"actions": [action]})
    planned = client.get("/api/meal-plan", params={"start": tomorrow}).json()["entries"]
    assert [(e["title"], e["day"]) for e in planned] == [("Red lentil soup", tomorrow)]
