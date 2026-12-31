"""The meal plan's ingredients on the Shopping list in Tasks: Harbour changes its own lines and nobody else's."""

from datetime import date, timedelta

import pytest
from test_mealplan import recipe
from test_recipes import client  # noqa: F401

from app.dates import written_date
from app.modules.cooking.backend import shopping

MONDAY = date.today() + timedelta(days=7 - date.today().weekday())
WEEK = MONDAY.isoformat()


def day(n):
    return (MONDAY + timedelta(days=n)).isoformat()


def plan(client, title, ingredients, on=0):
    made = client.post("/api/meal-plan", json={"day": day(on), "item_id": recipe(client, title, 4, ingredients)})
    return made.json()["id"]


def make(client, start=WEEK, days=7):
    made = client.post("/api/meal-plan/shopping-list", json={"start": start, "days": days})
    assert made.status_code == 200, made.text
    return made.json()


def on_list(client, name="Shopping", done=False):
    return {t["text"]: t for t in client.get("/api/tasks", params={"list": name, "done": done}).json()}


def add(client, text, name="Shopping"):
    return client.post("/api/tasks", json={"text": text, "list": name}).json()


def test_ingredients_go_on_the_shopping_list_added_up(client):
    add(client, "Candles", "shopping")
    plan(client, "Soup", ["2 onions, chopped", "1 cup red lentils", "Salt and pepper", "Water"])
    plan(client, "Curry", ["1 onion", "400 g chicken thighs", "2 tsp curry powder"], on=2)
    assert make(client) == {"list": "Shopping", "added": 5, "note": None}
    tasks = on_list(client)
    assert [t for t in tasks if t != "Candles"][:3] == ["400 g chicken thighs", "3 onions", "190 g red lentils"]
    assert set(tasks) == {"Candles", "3 onions", "190 g red lentils", "400 g chicken thighs", "Check the cupboard",
                          "Salt and pepper", "2 tsp curry powder"}
    cupboard = tasks["Check the cupboard"]["id"]
    assert {t["text"] for t in tasks.values() if t["parent_id"] == cupboard} == {"Salt and pepper", "2 tsp curry powder"}
    before = {t["id"] for t in tasks.values()}
    assert make(client)["added"] == 0
    assert {t["id"] for t in on_list(client).values()} == before


def test_making_it_again_follows_the_plan(client):
    plan(client, "Soup", ["2 onions", "Salt"])
    curry = plan(client, "Curry", ["1 onion", "400 g chicken"], on=2)
    make(client)
    onions = on_list(client)["3 onions"]["id"]
    client.delete(f"/api/meal-plan/{curry}")
    make(client)
    tasks = on_list(client)
    assert set(tasks) == {"2 onions", "Check the cupboard", "Salt"} and tasks["2 onions"]["id"] == onions


def test_what_people_did_to_the_list_stays(client):
    soup = plan(client, "Soup", ["2 onions", "3 apples", "1 lemon", "4 eggs", "5 pears", "6 figs", "Salt"])
    add(client, "Milk")
    add(client, "4 Eggs")
    make(client)
    tasks = on_list(client)
    assert "8 eggs" in tasks and "4 Eggs" not in tasks
    patch = lambda line, **changes: client.patch(f"/api/tasks/{tasks[line]['id']}", json=changes)
    patch("2 onions", done=True)
    patch("3 apples", text="3 green apples")
    patch("5 pears", due=WEEK)
    client.post("/api/tasks", json={"text": "the ripe ones", "parent_id": tasks["6 figs"]["id"]})
    client.post("/api/tasks", json={"text": "Bin bags", "parent_id": tasks["Check the cupboard"]["id"]})
    client.delete(f"/api/tasks/{tasks['1 lemon']['id']}")
    theirs = {"Milk", "8 eggs", "3 green apples", "5 pears", "6 figs", "the ripe ones", "Check the cupboard", "Bin bags"}

    assert make(client)["added"] == 0
    assert set(on_list(client)) == theirs | {"Salt"}
    # Even with the meal gone, only Harbour's own untouched line goes.
    client.delete(f"/api/meal-plan/{soup}")
    make(client)
    assert set(on_list(client)) == theirs - {"8 eggs"} | {"4 Eggs"}
    assert set(on_list(client, done=True)) == {"2 onions"}


def test_a_line_moved_to_another_list_is_left_there(client):
    soup = plan(client, "Soup", ["2 onions", "3 apples"])
    make(client)
    client.patch(f"/api/tasks/{on_list(client)['3 apples']['id']}", json={"list": "House"})
    assert make(client)["added"] == 0
    client.delete(f"/api/meal-plan/{soup}")
    make(client)
    assert set(on_list(client)) == set() and set(on_list(client, "House")) == {"3 apples"}


def test_clearing_what_was_bought_doesnt_bring_it_back(client):
    plan(client, "Soup", ["2 onions", "3 apples"])
    make(client)
    client.patch(f"/api/tasks/{on_list(client)['2 onions']['id']}", json={"done": True})
    client.post("/api/tasks/clear-done")
    make(client)
    assert set(on_list(client)) == {"3 apples"}


def test_shopping_done_for_the_week_holds_as_its_meals_are_eaten(client):
    plan(client, "Soup", ["2 onions"])
    plan(client, "Curry", ["3 onions", "1 lime"], on=4)
    make(client)
    client.patch(f"/api/tasks/{on_list(client)['5 onions']['id']}", json={"done": True})
    plan(client, "Pie", ["3 apples"], on=5)
    make(client, day(3), 4)
    assert set(on_list(client)) == {"1 lime", "3 apples"}
    # More of it than was bought has to be bought.
    plan(client, "Tart", ["6 onions"], on=6)
    make(client, day(3), 4)
    assert "9 onions" in on_list(client)


def test_two_weeks_are_kept_apart_and_a_past_one_goes(client, monkeypatch):
    plan(client, "Soup", ["2 onions"])
    plan(client, "Pie", ["3 apples"], on=7)
    make(client)
    make(client, day(7))
    assert set(on_list(client)) == {"2 onions", "3 apples"}

    class Later(date):
        @classmethod
        def today(cls):
            return MONDAY + timedelta(days=7)

    monkeypatch.setattr(shopping, "date", Later)
    make(client, day(7))
    assert set(on_list(client)) == {"3 apples"}


def test_something_asked_for_and_needed_is_one_line_with_the_amount(client):
    add(client, "Onions")
    add(client, "Salt")
    add(client, "2 lemons")
    soup = plan(client, "Soup", ["3 onions", "1 lemon", "1 tsp salt", "2 apples"])
    make(client)
    assert set(on_list(client)) == {"3 onions", "Salt", "3 lemons", "2 apples"}
    # Asked for once the meals had put it there: it's on the list already, and stays wanted without them.
    assert add(client, "apples")["text"] == "2 apples"
    client.delete(f"/api/meal-plan/{soup}")
    make(client)
    assert set(on_list(client)) == {"Onions", "Salt", "2 lemons", "apples"}


def test_an_extra_one_stays_on_top_of_what_the_meals_need(client):
    soup = plan(client, "Soup", ["3 onions", "1.7 kg potatoes"])
    make(client)
    onions = on_list(client)["3 onions"]["id"]
    assert add(client, "an onion")["text"] == "4 onions" and add(client, "onions")["already"]
    add(client, "1 lb potatoes")
    add(client, "300 g potatoes")
    make(client)
    assert len(on_list(client)) == 2 and on_list(client)["4 onions"]["id"] == onions
    curry = plan(client, "Curry", ["2 onions"], on=2)
    assert "6 onions" in on_list(client)
    assert add(client, "2 onions")["text"] == "8 onions"
    # Bought, it does for the meals too.
    client.patch(f"/api/tasks/{onions}", json={"done": True})
    make(client)
    assert not any("onion" in text for text in on_list(client))
    client.patch(f"/api/tasks/{onions}", json={"done": False})
    for meal in (soup, curry):
        client.delete(f"/api/meal-plan/{meal}")
    assert set(on_list(client)) == {"3 onions", "755 g potatoes"} and on_list(client)["3 onions"]["id"] == onions


def test_the_list_follows_the_plan_once_made(client):
    first = plan(client, "Soup", ["2 onions"])
    assert not on_list(client)
    make(client)
    plan(client, "Curry", ["1 onion", "1 lime"], on=3)
    assert set(on_list(client)) == {"3 onions", "1 lime"}
    client.patch(f"/api/meal-plan/{first}", json={"scale": 2})
    assert set(on_list(client)) == {"5 onions", "1 lime"}
    # Another week hasn't been asked for.
    plan(client, "Pie", ["3 apples"], on=8)
    assert set(on_list(client)) == {"5 onions", "1 lime"}
    # Moved out of the week, and with nothing left in it, it still follows.
    for meal in client.get("/api/meal-plan", params={"start": WEEK}).json()["entries"]:
        client.patch(f"/api/meal-plan/{meal['id']}", json={"day": day(9)})
    assert not on_list(client)
    plan(client, "Tart", ["4 figs"], on=1)
    assert set(on_list(client)) == {"4 figs"}


def old_note(client, lines):
    """The note the list was before, with what Harbour wrote in it."""
    import json

    from app.db import kv_set

    items = "".join(f'<li data-type="taskItem" data-checked="{str(ticked).lower()}"><p>{text}</p></li>' for text, ticked, _ in lines)
    last = MONDAY + timedelta(days=6)
    note = client.post("/api/items", json={"title": f"Shopping list · {written_date(MONDAY, '%-d %b')} – {written_date(last, '%-d %b')}",
                                           "body_html": f'<ul data-type="taskList">{items}</ul>'}).json()
    kv_set("shopping_list_note", note["id"])
    kv_set("shopping_list_lines", json.dumps([text for text, _, harbours in lines if harbours]))
    return note


def test_the_list_that_was_a_note_comes_along_once(client):
    plan(client, "Soup", ["2 onions", "3 apples"])
    note = old_note(client, [("2 onions", True, True), ("3 apples", False, True), ("Candles", False, False), ("Tape", True, False)])
    make(client)
    assert set(on_list(client)) == {"3 apples", "Candles"}
    assert client.get(f"/api/items/{note['id']}").json()["body_html"] == note["body_html"]
    client.delete(f"/api/tasks/{on_list(client)['Candles']['id']}")
    make(client)
    assert set(on_list(client)) == {"3 apples"}


@pytest.fixture
def shared_with_sam(client, monkeypatch, tmp_path):
    """Runs `fn` as the person and as Sam, who share a Shopping list that is Sam's."""
    from app import accounts, tenant
    from app.config import get_settings

    monkeypatch.setenv("HARBOUR_OWNER_EMAIL", "robin@example.com")
    monkeypatch.setenv("HARBOUR_DATA_DIR", str(tmp_path / "home"))
    get_settings.cache_clear()
    tenant.forget_ready()
    robin = accounts.signed_in("g-robin", "robin@example.com", "Robin", None)
    sam = accounts.signed_in("g-sam", "sam@example.com", "Sam", None)
    yield robin, sam
    monkeypatch.undo()
    get_settings.cache_clear()
    tenant.forget_ready()


def test_the_list_shared_at_home_is_the_one_used(shared_with_sam):
    from app import accounts, items, tasks, tenant
    from app.db import transaction
    from app.modules.cooking.backend import mealplan, recipes

    robin, sam = shared_with_sam

    def names(who, **kw):
        with tenant.use(who):
            return {(t["list"], t["text"]) for t in tasks.list_tasks(**kw)}

    with tenant.use(robin):
        with transaction() as c:
            soup = items.create_item(c, kind="note", title="Soup", tags=[recipes.TAG], notebook_id=recipes.recipes_notebook(c),
                                     body_html="<h2>Ingredients</h2><ul><li>2 onions</li><li>3 apples</li><li>Salt</li></ul>")
        mealplan.add(WEEK, soup)
        tasks.add("Surprise cake", list_name="Shopping")
        shopping.make(WEEK)
    with tenant.use(sam):
        tasks.add("Milk", list_name="Shopping")
    accounts.share_list("g-sam", "Shopping", "robin@example.com")

    # Harbour's lines move to the shared list. What Robin wrote stays where only Robin sees it.
    with tenant.use(robin):
        assert shopping.make(WEEK)["list"] == "Shopping · Sam"
    wrote = {"2 onions", "3 apples", "Salt", "Check the cupboard"}
    assert names(sam) == {("Shopping", t) for t in wrote | {"Milk"}}
    assert ("Shopping", "Surprise cake") in names(robin) and len(names(robin)) == 6

    with tenant.use(sam):
        [onions] = [t for t in tasks.list_tasks() if t["text"] == "2 onions"]
        tasks.update(onions["id"], {"done": True})
    with tenant.use(robin):
        assert shopping.make(WEEK)["added"] == 0
    assert ("Shopping", "2 onions") not in names(sam)

    # No longer shared: the ingredients go back on Robin's own list.
    accounts.unshare_list("g-sam", "Shopping", "robin@example.com")
    with tenant.use(robin):
        shopping.make(WEEK)
    assert ("Shopping", "3 apples") in names(robin) and ("Shopping", "Milk") in names(sam)


def test_the_list_is_in_the_units_chosen(client):
    plan(client, "Curry", ["1 cup basmati rice", "1 lb potatoes", "2 onions"])
    make(client)
    add(client, "2 lb carrots")
    assert client.get("/api/settings").json()["units"] == "metric"
    assert set(on_list(client)) == {"190 g basmati rice", "455 g potatoes", "2 onions", "2 lb carrots"}
    reworded = on_list(client)["455 g potatoes"]["id"]
    client.patch(f"/api/tasks/{reworded}", json={"text": "A big bag of potatoes"})

    # What someone wrote themselves stays as they put it.
    assert client.put("/api/settings/units", json={"units": "imperial"}).json() == {"units": "imperial"}
    lines = on_list(client)
    assert {"2 onions", "2 lb carrots", "A big bag of potatoes"} < set(lines) and len(lines) == 4
    assert any("oz basmati rice" in t or "cup basmati rice" in t for t in lines)
    assert make(client)["added"] == 0 and len(on_list(client)) == 4
    client.put("/api/settings/units", json={"units": "metric"})
    assert "190 g basmati rice" in on_list(client)
    assert client.put("/api/settings/units", json={"units": "stones"}).status_code == 422


def test_a_list_from_before_the_choice_turns_metric(client):
    from app import measures
    from app.db import kv_set
    from app.modules.cooking.backend import _tick

    kv_set(measures.KEY, "imperial")
    plan(client, "Curry", ["1 cup basmati rice"])
    make(client)
    assert set(on_list(client)) == {"1 cup basmati rice"}
    kv_set(measures.KEY, "metric")
    _tick()
    assert set(on_list(client)) == {"190 g basmati rice"}
    assert make(client)["added"] == 0


@pytest.mark.parametrize("others", [[], ["Salt"]])
def test_oils_and_spices_already_on_the_list_move_to_the_cupboard_once(client, monkeypatch, others):
    from app.modules.cooking.backend import _tick, mealplan

    staple = mealplan.staple
    monkeypatch.setattr(mealplan, "staple", lambda name, label="": name == "Salt")
    plan(client, "Curry", ["2 tsp ghee", "1 tbsp sesame oil", "¼ tsp hing", "2 onions", *others])
    make(client)
    asked = add(client, "3 tsp ghee")
    assert asked["parent_id"] is None
    monkeypatch.setattr(mealplan, "staple", staple)
    _tick()
    tasks = on_list(client)
    cupboard = tasks["Check the cupboard"]["id"]
    assert {t["text"] for t in tasks.values() if t["parent_id"] == cupboard} == {"1 tbsp sesame oil", "¼ tsp hing", *others}
    # What someone asked for as well stays among what to buy.
    assert {t["text"] for t in tasks.values() if not t["parent_id"]} == {"5 tsp ghee", "2 onions", "Check the cupboard"}
    assert client.patch(f"/api/tasks/{tasks['1 tbsp sesame oil']['id']}", json={"parent_id": None}).status_code == 200
    _tick()
    assert on_list(client)["1 tbsp sesame oil"]["parent_id"] is None
