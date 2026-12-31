"""Changed keyboard shortcuts are kept with the library, so they're the same on every computer."""

from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


def test_shortcuts_are_kept_with_the_library(client):  # noqa: F811
    assert client.get("/api/settings").json()["shortcuts"] is None
    keys = {"app.note": ["⌘J", "⌥N"], "mail.e": []}
    assert client.put("/api/settings/shortcuts", json={"keys": keys}).json() == {"shortcuts": keys}
    assert client.get("/api/settings").json()["shortcuts"] == keys

    assert client.put("/api/settings/shortcuts", json={"keys": {}}).json() == {"shortcuts": None}


def test_shortcuts_are_short_and_few(client):  # noqa: F811
    for keys in ({"app.note": ["x" * 40]}, {"app.note": ["N"] * 20}, {"app.note": "N"}):
        assert client.put("/api/settings/shortcuts", json={"keys": keys}).status_code == 422
