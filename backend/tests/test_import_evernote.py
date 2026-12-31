"""Bringing in a connected Evernote account, against a stand-in for Evernote's server."""

import base64
import hashlib
import json
import os
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

HERE = {"origin": "http://localhost:8000"}
PICTURE = b"\x89PNG\r\n\x1a\n" + b"made up"
MD5 = hashlib.md5(PICTURE).hexdigest()


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("evernote"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app
    init_db()
    return TestClient(app, base_url="http://localhost:8000")


def note(title: str, text: str, **more) -> dict:
    return {"title": title, "content": f"<en-note>{text}</en-note>", "createdAt": 1741046400000, "updatedAt": "2025-04-05T06:07:08Z", **more}


class Evernote:
    """Signs in, checking what a real server would, and answers the tools Harbour uses."""

    def __init__(self) -> None:
        self.notebooks = {"nb1": "Garden", "nb2": "Work"}
        self.inside = {"nb1": ["n1", "n2"], "nb2": ["n3"]}
        self.notes = {
            "n1": note("Beds", f'<div><en-todo checked="true"/>Dig</div><en-media type="image/png" hash="{MD5}"/>',
                       tags=[{"id": "t", "label": "veg"}], resources=[{"hash": MD5, "name": "bed.png"}]),
            "n2": note("Seeds", "<div>Beans</div>"),
            "n3": note("Rota", "<div>Monday</div>"),
        }
        self.access, self.refresh, self.sessions = "a1", "r1", 0
        self.asked: list[str] = []
        self.revoked: list[str] = []
        self.challenge = ""
        self.fail = lambda request, call: None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        if url.path == "/.well-known/oauth-protected-resource":
            return httpx.Response(200, json={"resource": "https://mcp.evernote.com/mcp", "authorization_servers": ["https://accounts.evernote.com"]})
        if url.path == "/.well-known/oauth-authorization-server":
            return httpx.Response(200, json={f"{k}_endpoint": f"https://accounts.evernote.com/{k}"
                                             for k in ("registration", "authorization", "token", "revocation")})
        if url.path == "/registration":
            self.back = json.loads(request.content)["redirect_uris"][0]
            return httpx.Response(201, json={"client_id": "c1"})
        if url.path in ("/token", "/revocation"):
            sent = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if url.path == "/revocation":
                self.revoked.append(sent["token"])
                return httpx.Response(200)
            return self.token(sent)
        if url.host == "files.example":
            assert "authorization" not in request.headers
            return httpx.Response(200, content=PICTURE)
        assert request.headers["authorization"].startswith("Bearer ")
        if request.headers["authorization"] != f"Bearer {self.access}":
            return httpx.Response(401)
        call = json.loads(request.content)
        if failed := self.fail(request, call):
            return failed
        if call["method"] == "initialize":
            self.sessions += 1
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": call["id"], "result": {}}, headers={"mcp-session-id": f"s{self.sessions}"})
        if "id" not in call:
            return httpx.Response(202)
        assert request.headers["mcp-session-id"] == f"s{self.sessions}"
        name, args = call["params"]["name"], call["params"]["arguments"]
        self.asked.append(args.get("noteId") or name)
        answer = {"jsonrpc": "2.0", "id": call["id"], "result": self.tool(name, args)}
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              text=f": hello\n\nevent: message\ndata: {json.dumps(answer)}\n\n")

    def token(self, sent: dict) -> httpx.Response:
        if sent["grant_type"] == "refresh_token":
            if sent["refresh_token"] != self.refresh:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.access, self.refresh = self.access + "+", self.refresh + "+"
        else:
            made = base64.urlsafe_b64encode(hashlib.sha256(sent["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            assert (made, sent["redirect_uri"], sent["code"]) == (self.challenge, self.back, "yes")
        return httpx.Response(200, json={"access_token": self.access, "refresh_token": self.refresh, "expires_in": 3600})

    def tool(self, name: str, args: dict) -> dict:
        if name == "search_notebooks":
            return {"structuredContent": {"hits": [{"notebookId": k, "label": v} for k, v in self.notebooks.items()]}}
        if name == "search_notes":
            ids = self.inside[args["query"].split('"')[1]]
            start = args["startIndex"]
            page = [{"noteId": i} for i in ids[start:start + args["maxResults"]]]
            return {"content": [{"type": "text", "text": json.dumps({"hits": page, "totalResultCount": len(ids)})}]}
        if name == "get_attachment":
            return {"structuredContent": {"downloadUrl": "https://files.example/bed"}}
        return {"structuredContent": self.notes[args["noteId"]]}


@pytest.fixture
def evernote(monkeypatch):
    from app.importers import evernote as module

    there = Evernote()
    monkeypatch.setattr(module, "_http", lambda: httpx.Client(transport=httpx.MockTransport(there)))
    monkeypatch.setattr("app.worker.worker.wake", lambda: None)
    waited: list[float] = []
    monkeypatch.setattr(module.time, "sleep", waited.append)
    there.waited = waited
    return there


def connect(client, evernote) -> httpx.Response:
    url = urlparse(client.post("/api/import/evernote", headers=HERE).json()["url"])
    asked = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert url.netloc == "accounts.evernote.com" and asked["scope"] == "read" and asked["redirect_uri"] == "http://localhost:8000/settings/evernote"
    evernote.challenge = asked["code_challenge"]
    return client.post("/api/import/evernote/finish", json={"state": asked["state"], "code": "yes"})


def work() -> None:
    """Runs the import as the queue does, once."""
    from app import worker
    from app.db import connect as db

    with db() as c:
        c.execute("UPDATE jobs SET run_after = NULL WHERE type = 'import_evernote'")
        c.execute("UPDATE jobs SET status = 'done' WHERE type <> 'import_evernote'")
    assert worker.run_once(long=True)


def kept(key="evernote_account"):
    from app.db import kv_get

    return kv_get(key)


def notes(client) -> dict:
    return {i["title"]: client.get(f"/api/items/{i['id']}").json() for i in client.get("/api/items", params={"limit": 200}).json()["items"]}


def test_a_connected_account_comes_in_whole_and_is_then_forgotten(client, evernote):
    assert connect(client, evernote).status_code == 202
    assert client.get("/api/imports").json()[0]["state"] == "running"
    work()
    run = client.get("/api/imports").json()[0]
    assert (run["state"], run["created"], run["total"], run["left_out"], run["notebooks"]) == ("done", 3, 3, {}, ["Garden", "Work"])
    beds = notes(client)["Beds"]
    assert 'data-checked="true"' in beds["body_html"] and "/api/files/" in beds["body_html"]
    assert (beds["tags"], beds["created_at"][:10], beds["updated_at"][:10]) == (["veg"], "2025-03-04", "2025-04-05")
    assert beds["files"][0]["mime"] == "image/png"
    assert kept() is None and kept("evernote_sign_in") is None and evernote.revoked == ["r1"]

    # Connected again, nothing comes in twice.
    connect(client, evernote)
    work()
    assert client.get("/api/imports").json()[0]["created"] == 0
    assert len(notes(client)) == 3


def test_a_sign_in_works_once_and_only_for_whoever_started_it(client, evernote):
    client.post("/api/import/evernote", headers=HERE)
    assert client.post("/api/import/evernote/finish", json={"state": "made up", "code": "yes"}).status_code == 400
    assert client.post("/api/import/evernote", headers={"origin": "http://harbour.lan"}).status_code in (400, 403)
    assert connect(client, evernote).status_code == 202
    assert "already coming in" in client.post("/api/import/evernote", headers=HERE).json()["detail"]


def test_it_carries_on_from_where_evernote_stopped_answering(client, evernote):
    from app.jobs import queue

    connect(client, evernote)
    evernote.fail = lambda request, call: httpx.Response(429, headers={"retry-after": "7"}) if "n3" in str(call) else None
    work()
    run = client.get("/api/imports").json()[0]
    assert (run["state"], run["created"]) == ("running", 2) and 7 in evernote.waited and kept()
    evernote.fail, evernote.asked = lambda request, call: None, []
    work()
    assert "n3" in evernote.asked and "n1" not in evernote.asked
    run = client.get("/api/imports").json()[0]
    assert (run["state"], run["created"], run["skipped"]) == ("done", 3, 0)
    assert queue.claim(long=True) is None and kept() is None


def test_it_gives_up_after_a_day_and_forgets_the_account(client, evernote, monkeypatch):
    from app.importers import evernote as module

    connect(client, evernote)
    monkeypatch.setattr(module, "KEEP_TRYING", 0)
    evernote.fail = lambda request, call: httpx.Response(503)
    work()
    run = client.get("/api/imports").json()[0]
    assert run["state"] == "failed" and "Connect again" in run["error"] and kept() is None


def test_it_signs_in_again_and_starts_a_new_session_when_asked(client, evernote):
    connect(client, evernote)
    evernote.access = "a2"
    dropped = []

    def drop(request, call):
        if "n2" in str(call) and not dropped:
            dropped.append(1)
            return httpx.Response(404)

    evernote.fail = drop
    work()
    assert client.get("/api/imports").json()[0]["created"] == 3 and evernote.sessions == 2


@pytest.mark.parametrize(("status", "said"), [(403, "paid Evernote plan"), (401, "signed Harbour out")])
def test_a_refusal_is_explained(client, evernote, status, said):
    connect(client, evernote)
    evernote.fail = lambda request, call: httpx.Response(status)
    work()
    run = client.get("/api/imports").json()[0]
    assert run["state"] == "failed" and said in run["error"] and kept() is None


def test_what_cant_come_across_is_said(client, evernote):
    evernote.notebooks["nb3"], evernote.inside["nb3"] = "Bare", []
    evernote.inside["nb2"] = ["n3", "gone", "binned", "tasks"]
    evernote.notes |= {
        "gone": None, "binned": note("Old", "x", active=False),
        "tasks": note("To do", '<div style="--en-task-group:true; --en-id:1"></div><div>Hi</div>'),
        "n1": note("Beds", "<div>Hi</div>", resources=[{"hash": "0" * 32, "name": "plan.pdf"}]),
    }
    connect(client, evernote)
    work()
    run = client.get("/api/imports").json()[0]
    assert run["created"] == 4 and run["left_out"] == {
        "notebooks Evernote says are empty": 1, "Evernote couldn’t open": 1, "in Evernote’s Trash": 1,
        "attachments Evernote didn’t hand over": 1, "lists of Evernote tasks, which only come across in an export": 1}
    assert "[plan.pdf didn’t come across from Evernote]" in notes(client)["Beds"]["body_html"]


def test_a_big_notebook_is_read_to_its_end(client, evernote):
    evernote.inside["nb1"] = [f"m{i}" for i in range(250)]
    evernote.notes |= {f"m{i}": note(f"Note {i}", f"{i}") for i in range(250)}
    connect(client, evernote)
    work()
    assert client.get("/api/imports").json()[0]["created"] == 251


def test_only_evernotes_own_addresses_are_signed_in_to():
    from app.importers.archive import Refused
    from app.importers.evernote import _evernotes

    for url in ("https://evernote.com.example/token", "http://accounts.evernote.com/token", "https://notevernote.com/x", None):
        with pytest.raises(Refused):
            _evernotes(url)


def test_the_account_stays_out_of_the_drive_backup():
    import fnmatch

    from app import drive_backup
    from app.importers import evernote as module

    assert all(any(fnmatch.fnmatch(k, p) for p in drive_backup.SECRET_KEYS) for k in (module.ACCOUNT, module.SIGN_IN))
