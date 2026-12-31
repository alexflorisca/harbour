"""Setting Google up by pasting the client in Settings, rather than editing .env and restarting."""

import os

import pytest
from test_accounts import server  # noqa: F401
from test_drive_and_trash import install  # noqa: F401

ID = "123-abc.apps.googleusercontent.com"
CLIENT = {"client_id": f" {ID}\n", "client_secret": " shh "}


@pytest.fixture
def client(install, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import app

    monkeypatch.delenv("HARBOUR_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("HARBOUR_GOOGLE_CLIENT_SECRET", raising=False)
    get_settings.cache_clear()
    yield TestClient(app)
    get_settings.cache_clear()


def test_a_pasted_client_is_the_one_google_sees(client):
    from app.config import get_settings

    assert client.get("/api/settings").json()["gdrive_configured"] is False
    assert client.get("/api/integrations/google/connect").status_code == 400
    assert client.put("/api/integrations/google/client", json=CLIENT).status_code == 204
    caps = client.get("/api/settings").json()
    assert caps["gdrive_configured"] and caps["google_client_saved"]
    assert "shh" not in str(caps)
    assert ID in client.get("/api/integrations/google/connect").json()["url"]
    saved = get_settings().data_dir / "google-client.json"
    assert os.name == "nt" or saved.stat().st_mode & 0o077 == 0, "only this computer's user can read the secret"


def test_a_mistyped_client_is_refused_and_can_be_put_right(client):
    r = client.put("/api/integrations/google/client", json={**CLIENT, "client_id": "GOCSPX-that-is-the-secret"})
    assert r.status_code == 400 and "client ID" in r.json()["detail"]
    client.put("/api/integrations/google/client", json=CLIENT)
    other = "456-def.apps.googleusercontent.com"
    client.put("/api/integrations/google/client", json={**CLIENT, "client_id": other})
    assert other in client.get("/api/integrations/google/connect").json()["url"]


def test_the_client_in_env_wins_and_cannot_be_replaced(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("HARBOUR_GOOGLE_CLIENT_ID", "from-env")
    monkeypatch.setenv("HARBOUR_GOOGLE_CLIENT_SECRET", "secret")
    get_settings.cache_clear()
    assert client.put("/api/integrations/google/client", json=CLIENT).status_code == 409
    assert "from-env" in client.get("/api/integrations/google/connect").json()["url"]


def test_nobody_can_swap_the_client_people_sign_in_through(server):  # noqa: F811
    r = server().put("/api/integrations/google/client", json=CLIENT, headers={"Authorization": "Bearer owner-token-long-enough"})
    assert r.status_code == 403
