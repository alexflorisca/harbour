"""Recipes saved by an AI agent."""

import pytest
from test_recipes import client  # noqa: F401

URL = "https://recipes.example/leek-soup"


def save(**changed):
    from app.modules.cooking.backend.tools import save_recipe

    return save_recipe(**{"name": "Leek soup", "ingredients": ["2 leeks", "For the top:", "1 tbsp chives"],
                          "steps": ["Boil  the leeks.", "Blend."], "servings": "4", "source_url": URL, **changed})


def test_it_is_laid_out_like_any_other_recipe(client):  # noqa: F811
    saved = client.get(f"/api/items/{save()['id']}").json()
    assert saved["title"] == "Leek soup" and saved["notebook_name"] == "Recipes" and saved["tags"] == ["recipe"]
    body = saved["body_html"]
    assert "<strong>Serves</strong> 4" in body and "<h3>For the top</h3><ul><li><p>1 tbsp chives</p></li></ul>" in body
    assert "<li><p>Boil the leeks.</p></li>" in body and f'<a href="{URL}">recipes.example</a>' in body


def test_the_same_page_is_saved_once(client):  # noqa: F811
    first = save()
    assert save(name="Leek soup again") == {**first, "already_saved": True}


def test_one_in_the_bin_stays_there(client):  # noqa: F811
    first = save()
    client.delete(f"/api/items/{first['id']}")
    again = save()
    assert again["id"] != first["id"] and not again["already_saved"]


def test_a_page_saved_as_a_plain_note_becomes_the_recipe_unless_written_in(client):  # noqa: F811
    from app import items
    from app.db import transaction

    with transaction() as c:
        note = items.create_item(c, kind="note", title="A page", body_html="<p>Leeks.</p>", source="web", source_ref=URL)
        c.execute("UPDATE items SET edited_at = NULL WHERE id = ?", (note,))
    assert save()["id"] == note
    assert "Ingredients" in client.get(f"/api/items/{note}").json()["body_html"]
    with transaction() as c:
        mine = items.create_item(c, kind="note", title="Mine", body_html="<p>My words.</p>", source="web", source_ref=URL + "/2")
    items.update_item(mine, {"body_html": "<p>My own words.</p>"})
    assert save(source_url=URL + "/2")["id"] != mine
    assert client.get(f"/api/items/{mine}").json()["body_html"] == "<p>My own words.</p>"


@pytest.mark.parametrize("changed", [{"name": " "}, {"ingredients": []}, {"steps": ["For the sauce:"]},
                                     {"source_url": "javascript:alert(1)"}, {"image_url": "file:///etc/passwd"}])
def test_half_a_recipe_or_a_bad_address_is_refused(client, changed):  # noqa: F811
    with pytest.raises(ValueError):
        save(**changed)


def test_words_from_a_page_cant_become_markup(client):  # noqa: F811
    body = client.get(f"/api/items/{save(name='<b>x', steps=['<script>alert(1)</script>'], source_url='')['id']}").json()["body_html"]
    assert "<script" not in body


def test_the_tool_is_there_for_agents_and_goes_with_cooking(client):  # noqa: F811
    import asyncio

    from app.mcp_server import mcp

    tool = {t.name: t for t in asyncio.run(mcp.list_tools())}["save_recipe"]
    assert set(tool.input_schema["required"]) == {"name", "ingredients", "steps"}
    client.put("/api/settings/modules/cooking", json={"on": False})
    with pytest.raises(Exception, match="turned the cooking part"):
        asyncio.run(mcp.call_tool("save_recipe", {"name": "x", "ingredients": ["y"], "steps": ["z"]}))
