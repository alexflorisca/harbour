"""The sidebar's order and look are kept with the library, so every device shows the same one."""

from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


def test_sidebar_layout_is_kept_with_the_library(client):
    assert client.get("/api/settings").json()["sidebar"] is None

    layout = {
        "order": ["tasks", "home", "library"],
        "show": {"contacts": "hidden", "pinned": "more"},
        "display": {"library": "section"},
        "group": {"link:Tasks": "", "link:Habits": "Daily"},
    }
    assert client.put("/api/settings/sidebar", json=layout).json() == {"sidebar": layout}
    assert client.get("/api/settings").json()["sidebar"] == layout

    # Back to the usual sidebar.
    assert client.put("/api/settings/sidebar", json={}).json() == {"sidebar": None}
    assert client.get("/api/settings").json()["sidebar"] is None


def test_sidebar_layout_rejects_unknown_choices(client):
    assert client.put("/api/settings/sidebar", json={"show": {"home": "sideways"}}).status_code == 422
    assert client.put("/api/settings/sidebar", json={"display": {"tags": "grid"}}).status_code == 422
