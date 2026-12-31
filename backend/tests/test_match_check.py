"""scripts/match_check.py: what a change to the matching rules gains and loses, on a copy of the library."""

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from test_contacts import client, setup  # noqa: F401
from test_drive_and_trash import install  # noqa: F401

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "match_check.py"


@pytest.fixture()
def check():
    spec = importlib.util.spec_from_file_location("match_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_it_says_what_is_lost_and_what_should_not_show(check, client, capsys):  # noqa: F811
    note = client.post("/api/items", json={"title": "Quayside allotment rent", "body_html": "<p>x</p>"}).json()["id"]
    task = client.post("/api/tasks", json={"text": "Pay Quayside allotment rent"}).json()["id"]
    before = check.shown()
    assert before[f"task:{task}"]["shows"] == {f"item:{note}": "Quayside allotment rent"}
    assert check.compare(before, before) == 0 and "Lost nothing. Gained nothing." in capsys.readouterr().out

    client.post("/api/unrelated", json={"a": f"task:{task}", "b": f"item:{note}"})
    now = check.shown()
    assert check.compare(before, now) == 0
    said = capsys.readouterr().out
    assert "Lost 1 item." in said and "1 had something and now have nothing." in said and "Quayside" not in said

    # A version that forgets what was said.
    assert check.compare(now, {**now, f"task:{task}": {**before[f"task:{task}"], "wrong": [f"item:{note}"]}}, names=True) == 1
    assert "Quayside" in capsys.readouterr().out


def test_what_should_not_show_is_noticed(check, client, monkeypatch):  # noqa: F811
    from app import task_needs

    note = client.post("/api/items", json={"title": "Quayside allotment rent", "body_html": "<p>x</p>"}).json()["id"]
    task = client.post("/api/tasks", json={"text": "Pay Quayside allotment rent"}).json()["id"]
    client.post("/api/unrelated", json={"a": f"task:{task}", "b": f"item:{note}"})
    monkeypatch.setattr(task_needs, "_notes", lambda what: [note])
    assert check.shown()[f"task:{task}"]["wrong"] == [f"item:{note}"]


def test_the_copy_has_no_sign_ins(check, client, tmp_path):  # noqa: F811
    from app.config import get_settings
    from app.db import kv_set

    kv_set("gdrive_credentials", json.dumps({"refresh_token": "hidden", "scopes": ["gmail"]}))
    check.copy_library(get_settings().data_dir, tmp_path / "copy")
    c = sqlite3.connect(tmp_path / "copy" / "recall.db")
    assert json.loads(c.execute("SELECT value FROM kv WHERE key = 'gdrive_credentials'").fetchone()[0]) == {"scopes": ["gmail"]}
