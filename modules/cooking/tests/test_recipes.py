import json
import os

import pytest
from fastapi.testclient import TestClient

from app import clipper, titles, worker
from app.modules.cooking.backend import page_data, page_text, recipe, recipes


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("recipes"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app
    from app.search.vocabulary import vocabulary

    init_db()
    vocabulary().reset()
    yield TestClient(app)
    get_settings.cache_clear()


def run_jobs():
    while worker.run_once():
        pass


LD = {
    "@context": "https://schema.org",
    "@graph": [
        {"@type": "WebPage", "name": "Site"},
        {
            "@type": ["Recipe", "NewsArticle"],
            "name": "Lemon drizzle cake",
            "description": "A zesty &amp; moist loaf.",
            "recipeYield": ["8", "8 slices"],
            "prepTime": "PT20M",
            "cookTime": "PT1H5M",
            "image": {"@type": "ImageObject", "url": "/img/cake.jpg"},
            "author": {"@type": "Person", "name": "Mary"},
            "recipeIngredient": ["225g unsalted butter", "225g caster sugar", "4 eggs", "1 lemon (, zested)"],
            "recipeInstructions": [
                {"@type": "HowToSection", "name": "Cake:", "itemListElement": [
                    {"@type": "HowToStep", "text": "Beat the butter and sugar until pale."},
                    {"@type": "HowToStep", "text": "Add the eggs one at a time."},
                ]},
                {"@type": "HowToSection", "name": "Drizzle", "itemListElement": [
                    {"@type": "HowToStep", "text": "Pour the lemon syrup over the warm cake."},
                ]},
            ],
        },
    ],
}
RECIPE_PAGE = f"""<html><head><title>Lemon drizzle cake | Bakes</title>
<script type="application/ld+json">{json.dumps(LD)}</script></head>
<body><article><h1>Lemon drizzle cake</h1><p>My grandmother made this every summer.</p></article></body></html>"""

PLAIN_RECIPE_PAGE = """<html><head><title>Nan's flapjacks</title>
<meta property="og:image" content="https://cdn.example.com/flapjack.jpg"></head><body><article>
<h1>Nan's flapjacks</h1><p>These keep for a week in a tin.</p><p>Serves 12</p><p>Prep time: 10 mins</p>
<h2>Ingredients</h2><ul><li>250g porridge oats</li><li>125g butter</li><li>125g light brown sugar</li>
<li>2 tbsp golden syrup</li></ul>
<h2>Method</h2><ol><li>Heat the oven to 180C.</li><li>Melt the butter, sugar and syrup in a pan.</li>
<li>Stir in the oats, press into a tin and bake for 20 minutes.</li></ol></article></body></html>"""


def test_recipe_data_is_read_into_one_format():
    r = page_data.from_html(RECIPE_PAGE, "https://bakes.example/lemon")
    assert r.name == "Lemon drizzle cake" and r.description == "A zesty & moist loaf."
    assert (r.servings, r.prep, r.cook) == ("8 slices", "20 min", "1 hr 5 min")
    assert r.ingredients == [("", ["225g unsalted butter", "225g caster sugar", "4 eggs", "1 lemon (zested)"])]
    assert r.steps == [("Cake", ["Beat the butter and sugar until pale.", "Add the eggs one at a time."]),
                       ("Drizzle", ["Pour the lemon syrup over the warm cake."])]
    assert r.image == "https://bakes.example/img/cake.jpg" and r.author == "Mary"
    html = recipes.to_html(r, "https://www.bakes.example/lemon")
    assert "<strong>Makes</strong> 8 slices · <strong>Prep</strong> 20 min · <strong>Cook</strong> 1 hr 5 min" in html
    assert html.index("<h2>Ingredients</h2>") < html.index("<h2>Method</h2>") < html.index("<h2>Notes</h2>")
    assert "<h3>Drizzle</h3><ol><li><p>Pour the lemon syrup" in html
    assert 'From <a href="https://www.bakes.example/lemon">bakes.example</a>, by Mary' in html


@pytest.mark.parametrize("value,expected", [("PT45M", "45 min"), ("PT2H", "2 hr"), ("P1DT2H", "26 hr"),
                                            ("20 mins", "20 min"), ("1 hour 30 minutes", "1 hr 30 min"),
                                            ("overnight", ""), ("None provided", ""), ("", ""), ("PT0S", "")])
def test_durations(value, expected):
    assert page_data.duration(value) == expected


def test_ordinary_pages_are_not_recipes():
    assert page_data.from_html("<html><body><p>Hello</p></body></html>", "https://x.example") is None
    assert not page_text.looks_like_recipe("Fill the kettle with 1 part vinegar and boil it. Then rinse.")
    assert page_text.looks_like_recipe(page_text.visible_text(PLAIN_RECIPE_PAGE))


def test_clipping_a_recipe_page_makes_a_recipe_note(client, monkeypatch):
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        return url, b"\xff\xd8\xff photo", "image/jpeg"

    monkeypatch.setattr(clipper, "fetch", fake_fetch)
    note = client.post("/api/clip", json={"url": "https://bakes.example/lemon", "html": RECIPE_PAGE}).json()
    assert note["recipe"] and note["title"] == "Lemon drizzle cake"
    assert "recipe" in note["tags"] and note["notebook_name"] == "Recipes"
    assert client.get("/api/settings").json()["recipes_notebook"] == note["notebook_id"]

    run_jobs()
    assert fetched == ["https://bakes.example/img/cake.jpg"]
    body = client.get(f"/api/items/{note['id']}").json()["body_html"]
    assert body.startswith('<img src="/api/files/')
    hits = client.get("/api/items", params={"q": "caster sugar drizzle"}).json()["items"]
    assert hits[0]["id"] == note["id"]


def test_new_recipe_is_an_empty_template(client):
    note = client.post("/api/recipes").json()
    assert note["notebook_name"] == "Recipes" and note["tags"] == ["recipe"]
    for section in ("Ingredients", "Method", "Notes"):
        assert f"<h2>{section}</h2>" in note["body_html"]


def fake_model(ingredients: list[str], steps: list[str]):
    def generate(messages, max_new_tokens):
        if messages[-1]["content"].endswith(page_text.INGREDIENTS_PROMPT):
            return "\n".join(f"- {line}" for line in ingredients)
        return "\n".join(f"{n}. {line}" for n, line in enumerate(steps, 1))
    return generate


def test_page_without_recipe_data_is_read_by_the_local_model(client, monkeypatch):
    monkeypatch.setattr(titles, "model_available", lambda: True)
    monkeypatch.setattr(titles, "generate", fake_model(
        ["250g porridge oats", "125g butter", "125g light brown sugar", "2 tbsp golden syrup"],
        ["Heat the oven to 180C.", "Melt the butter, sugar and syrup in a pan.",
         "Stir in the oats, press into a tin and bake for 20 minutes."],
    ))
    monkeypatch.setattr(clipper, "fetch", lambda url: (url, b"\xff\xd8\xff photo", "image/jpeg"))

    note = client.post("/api/clip", json={"url": "https://nan.example/flapjacks", "html": PLAIN_RECIPE_PAGE}).json()
    assert not note["recipe"] and "recipe" not in note["tags"]
    run_jobs()
    item = client.get(f"/api/items/{note['id']}").json()
    assert "recipe" in item["tags"] and item["notebook_name"] == "Recipes"
    body = item["body_html"]
    assert body.startswith("<img") and "<li><p>Heat the oven to 180C.</p></li>" in body
    assert "<li><p>250g porridge oats</p></li>" in body
    assert "<strong>Serves</strong> 12 · <strong>Prep</strong> 10 min" in body
    # The page as first saved is kept in the note's history.
    assert client.get(f"/api/items/{note['id']}/revisions").json()


def test_a_recipe_the_model_made_up_is_not_used(client, monkeypatch):
    monkeypatch.setattr(titles, "model_available", lambda: True)
    monkeypatch.setattr(titles, "generate", fake_model(["300g jumbo oats", "100g honey", "50g raisins"],
                                                       ["Toast the oats.", "Fold in the raisins."]))
    page = PLAIN_RECIPE_PAGE.replace("Nan's", "Gran's")
    note = client.post("/api/clip", json={"url": "https://gran.example/flapjacks", "html": page}).json()
    run_jobs()
    item = client.get(f"/api/items/{note['id']}").json()
    assert "recipe" not in item["tags"] and "<h2>Ingredients</h2>" in item["body_html"]

    r = client.post(f"/api/items/{note['id']}/recipe")
    assert r.status_code == 422 and "couldn't find a recipe" in r.json()["detail"]


def test_a_saved_page_can_be_laid_out_as_a_recipe(client, monkeypatch):
    plain = "<html><head><title>Lemon cake</title></head><body><p>Lemon cake, see below.</p></body></html>"
    note = client.post("/api/clip", json={"url": "https://bakes.example/later", "html": plain}).json()
    assert "recipe" not in note["tags"]
    monkeypatch.setattr(clipper, "fetch", lambda url: (url, RECIPE_PAGE.encode(), "text/html"))
    item = client.post(f"/api/items/{note['id']}/recipe").json()
    assert item["title"] == "Lemon drizzle cake" and "recipe" in item["tags"]
    assert "<h3>Cake</h3>" in item["body_html"]


def test_names_and_ingredients_are_tidied():
    assert page_data.clean_name("Kung Pao Chicken Recipe - Chinese Restaurant Quality") == "Kung Pao Chicken"
    assert page_data.clean_name("Chop Suey - Chicken Stir Fry") == "Chop Suey - Chicken Stir Fry"
    assert page_data.clean_name("Pasta (with Video) - Budget Bytes", "https://www.budgetbytes.com/x") == "Pasta"
    assert page_data.clean_name("Best Cookies (Popular Recipe!) - Sally's Baking",
                              "https://sallysbakingaddiction.com/x") == "Best Cookies"
    assert recipe.plain("1 tsp oregano ($0.04)") == "1 tsp oregano"
    assert recipe.plain("¼ tsp black pepper (coarse ground, $0.02)") == "¼ tsp black pepper (coarse ground)"
    assert recipe.plain("1 tbsp wine (OR Mirin (Note 5))") == "1 tbsp wine (OR Mirin (Note 5))"


def test_recipe_card_groups_and_notes_are_kept():
    ld = {"@type": "Recipe", "name": "Fried rice", "recipeIngredient": ["1 cup rice", "2 eggs", "2 tbsp soy sauce"],
          "recipeInstructions": ["Cook the rice.", "Fry it all."]}
    card = """<div class="wprm-recipe">
      <div class="wprm-recipe-ingredient-group"><h4 class="wprm-recipe-group-name">RICE:</h4>
        <ul><li class="wprm-recipe-ingredient">1 cup rice</li><li class="wprm-recipe-ingredient">2 eggs</li></ul></div>
      <div class="wprm-recipe-ingredient-group"><h4 class="wprm-recipe-group-name">Sauce</h4>
        <ul><li class="wprm-recipe-ingredient">2 tbsp soy sauce</li></ul></div>
      <div class="wprm-recipe-notes"><p>Day-old rice fries best.</p></div></div>"""
    page = f'<html><head><script type="application/ld+json">{json.dumps(ld)}</script></head><body>{card}</body></html>'
    r = page_data.from_html(page, "https://x.example/rice")
    assert r.ingredients == [("Rice", ["1 cup rice", "2 eggs"]), ("Sauce", ["2 tbsp soy sauce"])]
    assert r.notes == ["Day-old rice fries best."]


def test_the_models_list_is_cut_where_the_recipe_list_ends():
    ingredients = ["Sauce:", "2 tbsp soy sauce", "1 tsp sugar", "Stir fry:", "1 onion", "2 tbsp soy sauce",
                   "Soy sauce adds salt and depth, so taste before you add any more salt to the pan."]
    assert page_text._tidy(ingredients, ingredients=True) == [
        ("Sauce", ["2 tbsp soy sauce", "1 tsp sugar"]), ("Stir fry", ["1 onion", "2 tbsp soy sauce"])]
    steps = ["Mix.", "Fry.", "Serve.", "Mix.", "Fry.", "Serve.", "Notes", "Keeps for a day."]
    assert page_text._tidy(steps, ingredients=False) == [("", ["Mix.", "Fry.", "Serve."])]
    assert page_text._tidy(["Mix.", "Fry.", "Which pan is best?", "A non-stick one."], ingredients=False) == [
        ("", ["Mix.", "Fry."])]
    summary = ["1 onion", "2 carrots", "Onion", "Carrot", "Garlic", "Rice"]
    assert page_text._tidy(summary, ingredients=True) == [("", ["1 onion", "2 carrots"])]


def test_deeply_nested_recipe_data_is_ignored():
    page = '<html><script type="application/ld+json">' + "[" * 100_000 + "</script><p>hi</p></html>"
    assert page_data.from_html(page, "https://example.com/") is None



def test_a_recipe_previews_its_contents_not_its_empty_layout(client):
    blank = client.post("/api/items", json={"title": "New recipe", "body_html": recipes.blank_note(),
                                            "tags": [recipes.TAG]}).json()["id"]
    soup = recipes.Recipe(name="Leek soup", servings="2", prep="20 min", ingredients=[("", ["200 g leeks"])])
    filled = client.post("/api/items", json={"title": "Leek soup", "body_html": recipes.to_html(soup),
                                             "tags": [recipes.TAG]}).json()["id"]

    rows = {i["id"]: i for i in client.get("/api/items", params={"tag": recipes.TAG}).json()["items"]}
    assert rows[blank]["preview"] == ""
    assert rows[filled]["preview"].startswith("Serves 2 · Prep 20 min\n200 g leeks")


def _discard(client, item_id):
    return client.post(f"/api/items/{item_id}/discard-if-empty").json()["discarded"]


def test_a_recipe_left_blank_is_deleted(client):
    note = client.post("/api/recipes").json()
    assert _discard(client, note["id"])
    assert client.get(f"/api/items/{note['id']}").status_code == 404


def test_a_recipe_with_anything_filled_in_stays(client):
    def changed(**changes):
        note = client.post("/api/recipes").json()
        client.patch(f"/api/items/{note['id']}", json=changes)
        return note["id"]

    blank = recipes.blank_note()
    planned = client.post("/api/recipes").json()["id"]
    assert client.post("/api/meal-plan", json={"day": "2026-12-24", "item_id": planned}).is_success
    for kept in [
        changed(title="Nan's trifle"),
        changed(body_html=blank.replace("Serves</strong> –", "Serves</strong> 4")),
        changed(body_html=blank.replace("<ul><li><p>", "<ul><li><p>2 eggs")),
        changed(body_html=blank + "<p>Rest it overnight</p>"),
        planned,
    ]:
        assert not _discard(client, kept)
        assert client.get(f"/api/items/{kept}").status_code == 200
