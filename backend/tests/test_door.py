"""What the internet can reach when Harbour is opened to Claude, and how Claude signs in."""

import base64
import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from test_accounts import OWNER, server, sign_in  # noqa: F401
from test_drive_and_trash import install  # noqa: F401

CLAUDE = "160.79.104.20"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "a-long-random-verifier-that-only-claude-knows-0123456789"
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
HOST = "https://harbour.example.ts.net"


def outside(ip=CLAUDE, **more):
    """A request as `tailscale funnel` passes it on."""
    return {"Tailscale-Funnel-Request": "?1", "X-Forwarded-For": ip, "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "harbour.example.ts.net", **more}


def own_device(**more):
    """A request as `tailscale serve` passes it on, from the person's phone."""
    return {"X-Forwarded-For": "100.101.102.103", "X-Forwarded-Proto": "https", "Tailscale-User-Login": OWNER, **more}


@pytest.fixture
def harbour(server, monkeypatch):  # noqa: F811
    """Opened to Claude. Requests with no headers of their own come from the computer itself."""
    from app.core import common

    monkeypatch.setattr(common, "settings", common.settings.model_copy(update={"open_to_claude": True, "public_url": HOST}))

    def client():
        c = server()
        c.base_url = "https://localhost:8000"
        return c

    return client


def ask(**changed):
    return {"allow": True, "response_type": "code", "client_id": "claude", "redirect_uri": CALLBACK,
            "code_challenge": CHALLENGE, "code_challenge_method": "S256", "state": "xyz", "resource": HOST + "/mcp", **changed}


def token(client, ip=CLAUDE, **form):
    return client.post("/oauth/token", data=form, headers=outside(ip))


def connect(client, person):
    """The whole way in: the person says yes in Harbour, and Claude swaps the code for keys."""
    said = person.post("/api/claude/answer", json=ask())
    assert said.status_code == 200, said.text
    go = said.json()["go"]
    code = parse_qs(urlparse(go).query)["code"][0]
    return token(client, grant_type="authorization_code", code=code, code_verifier=VERIFIER, client_id="claude",
                 redirect_uri=CALLBACK).json()


def owner_of(harbour):  # noqa: F811
    c = harbour()
    sign_in(c, "g-owner", OWNER)
    return c


def call(client, key, tool, **arguments):
    """Use a tool the way Claude does."""
    headers = outside(Authorization=f"Bearer {key}", Accept="application/json, text/event-stream")
    hello = client.post("/mcp", headers=headers, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "Claude", "version": "1"}}})
    assert hello.status_code == 200, hello.text
    headers["Mcp-Session-Id"] = hello.headers["mcp-session-id"]
    headers["Mcp-Protocol-Version"] = "2025-06-18"
    client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    said = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                                      "params": {"name": tool, "arguments": arguments}})
    result = json.loads(next(line for line in said.text.splitlines() if line.startswith("data: {"))[6:])["result"]
    assert not result.get("isError"), result
    # A list comes as one part for each thing in it.
    return [json.loads(part["text"]) for part in result["content"]]


# ---------- what can be reached ----------


def everything():
    from app import main

    paths = {r.path.replace("{", "").replace("}", "").replace(":path", "") for r in main.app.routes if hasattr(r, "path")}
    return sorted(paths | {"/", "/index.html", "/api/health", "/api/settings", "/assets/x.js", "/sw.js", "/api/calendar.ics",
                           "//api/health", "/mcp/../api/health", "/mcp/api/health", "/mcp//", "/%6dcp/x", "/MCP", "/connect-claude/",
                           "/oauth", "/oauth/token/", "/oauth/authorize", "/.well-known/", "/.env"})


@pytest.mark.parametrize("signed_in", [False, True])
def test_from_outside_nothing_but_claudes_way_in_answers(harbour, signed_in):
    """Even with the owner's own session or the app token, and even from Claude's addresses."""
    client = owner_of(harbour) if signed_in else harbour()
    more = {"Authorization": "Bearer owner-token-long-enough"} if signed_in else {}
    # Signed in, as the same request from one of their own devices shows.
    assert client.get("/api/items", headers=own_device()).status_code == (200 if signed_in else 401)
    tried = 0
    for path in everything():
        if path in ("/mcp", "/mcp/", "/connect-claude"):
            continue
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
            said = client.request(method, "https://localhost:8000" + path, headers=outside(**more), follow_redirects=False)
            assert said.status_code == 404 and not said.content, f"{method} {path} answered {said.status_code}"
            tried += 1
    assert tried > 500


@pytest.mark.parametrize("path", ["/mcp", "/.well-known/oauth-authorization-server", "/.well-known/oauth-protected-resource/mcp",
                                  "/oauth/token", "/oauth/register", "/api/health"])
@pytest.mark.parametrize("ip", ["203.0.113.9", "160.79.112.1", "2001:db8::1", "100.101.102.103", "127.0.0.1", "nonsense", ""])
def test_only_claudes_addresses_get_an_answer(harbour, path, ip):
    said = harbour().get(path, headers=outside(ip))
    assert said.status_code == 404 and not said.content


@pytest.mark.parametrize("headers", [
    {"X-Forwarded-For": "203.0.113.9"},
    {"X-Forwarded-For": "100.101.102.103, 203.0.113.9"},
    {"X-Forwarded-For": ""},
    {"X-Forwarded-Proto": "https"},
    {"Host": "harbour.example.ts.net"},
    {"Host": "localhost.example.com"},
    {"Host": ""},
    {"Tailscale-Funnel-Request": "", "X-Forwarded-For": "100.101.102.103"},
])
def test_a_request_that_cant_be_placed_is_taken_to_be_from_outside(harbour, headers):
    assert harbour().get("/api/health", headers=headers).status_code == 404


@pytest.mark.parametrize("headers", [{}, own_device(), {"X-Forwarded-For": "fd7a:115c:a1e0::1234"}, {"Host": "127.0.0.1:8000"},
                                     {"Host": "[::1]:8000"}])
def test_the_persons_own_devices_open_harbour_as_before(harbour, headers):
    assert harbour().get("/api/health", headers=headers).json()["ok"]
    assert harbour().get("/api/items", headers=headers).status_code == 401


def test_a_live_connection_from_outside_is_closed(harbour):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect), harbour().websocket_connect("/api/anything", headers=outside()):
        pass


def test_with_the_setting_off_nothing_changes(server):  # noqa: F811
    client = server()
    assert client.get("/api/health", headers=outside("203.0.113.9")).status_code == 200
    assert client.post("/oauth/token", headers=outside()).status_code in (404, 405)
    sign_in(client, "g-owner", OWNER)
    assert client.get("/api/claude").json()["on"] is False
    assert client.post("/api/claude/answer", json=ask()).status_code == 409


def test_the_page_to_say_yes_on_asks_for_tailscale_when_it_is_off(harbour):
    said = harbour().get("/connect-claude?state=<script>", headers=outside("203.0.113.9"))
    assert said.status_code == 403 and "Turn on Tailscale" in said.text and "script" not in said.text


# ---------- signing in ----------


@pytest.mark.parametrize("typed", ["/mcp", "/mcp/"])
def test_claude_finds_its_own_way_to_the_sign_in(harbour, typed):
    client = harbour()
    refused = client.post(typed, json={}, headers=outside())
    assert refused.status_code == 401
    about = refused.headers["www-authenticate"].split('resource_metadata="')[1].split('"')[0]
    assert about.startswith(HOST)
    resource = client.get(urlparse(about).path, headers=outside()).json()
    assert resource["resource"] == HOST + typed
    said = client.get("/.well-known/oauth-authorization-server", headers=outside()).json()
    assert resource["authorization_servers"] == [said["issuer"]] == [HOST]
    assert said["authorization_endpoint"] == HOST + "/connect-claude"
    assert said["client_id_metadata_document_supported"] and "none" in said["token_endpoint_auth_methods_supported"]
    assert client.post(urlparse(said["registration_endpoint"]).path, json={"redirect_uris": [CALLBACK]},
                       headers=outside()).json()["client_id"]


def test_claude_reads_and_saves_once_the_person_says_yes(harbour, monkeypatch):
    from contextlib import asynccontextmanager

    from app import main
    from app.mcp_server import mcp

    # Only the MCP server runs, not the server's background work. It can run once, so this has one of its own.
    monkeypatch.setattr(mcp._lowlevel_server, "_session_manager", None)
    monkeypatch.setitem(door(main).kwargs, "mcp", main._mcp_app())
    monkeypatch.setattr(main.app, "middleware_stack", None)

    @asynccontextmanager
    async def running(app):
        async with mcp.session_manager.run():
            yield

    monkeypatch.setattr(main.app.router, "lifespan_context", running)
    owner, claude = owner_of(harbour), harbour()
    with claude:
        keys = connect(claude, owner)
        [saved] = call(claude, keys["access_token"], "save_recipe", name="Leek soup", ingredients=["2 leeks"], steps=["Boil."])
        assert owner.get(f"/api/items/{saved['id']}").json()["title"] == "Leek soup"

        # A friend's Claude opens the friend's library, not the owner's.
        owner.post("/api/accounts/invites", json={"email": "friend@example.com"})
        friend = harbour()
        sign_in(friend, "g-friend", "friend@example.com")
        theirs = connect(claude, friend)
        assert call(claude, theirs["access_token"], "recent_items") == []
        assert [i["title"] for i in call(claude, keys["access_token"], "recent_items")] == ["Leek soup"]


def test_only_someone_signed_in_can_say_yes(harbour):
    assert harbour().post("/api/claude/answer", json=ask()).status_code == 401


def test_another_site_cant_say_yes_for_them(harbour):
    said = owner_of(harbour).post("/api/claude/answer", json=ask(), headers={"Origin": "https://evil.example"})
    assert said.status_code == 403


@pytest.mark.parametrize("changed", [
    {"redirect_uri": "https://evil.example/api/mcp/auth_callback"}, {"redirect_uri": CALLBACK + "?x=1"},
    {"redirect_uri": "https://claude.ai.evil.example/api/mcp/auth_callback"}, {"redirect_uri": ""},
    {"code_challenge_method": "plain"}, {"code_challenge": ""}, {"response_type": "token"},
    {"resource": "https://other.example/mcp"}, {"client_id": ""},
])
@pytest.mark.parametrize("allow", [True, False])
def test_only_claude_asking_for_this_harbour_can_be_answered(harbour, changed, allow):
    said = owner_of(harbour).post("/api/claude/answer", json=ask(allow=allow, **changed))
    assert said.status_code == 400 and "go" not in said.json()


def test_saying_no_sends_claude_away_empty_handed(harbour):
    go = owner_of(harbour).post("/api/claude/answer", json=ask(allow=False)).json()["go"]
    assert go == CALLBACK + "?error=access_denied&state=xyz"


@pytest.mark.parametrize("wrong", [{"code_verifier": "guess"}, {"client_id": "other"}, {"redirect_uri": "https://claude.com/api/mcp/auth_callback"}])
def test_a_code_needs_whoever_asked_for_it_and_works_once(harbour, wrong):
    owner, claude = owner_of(harbour), harbour()

    def swap(code, **changed):
        return token(claude, **{"grant_type": "authorization_code", "code": code, "code_verifier": VERIFIER, "client_id": "claude",
                                "redirect_uri": CALLBACK, **changed})

    def code():
        return parse_qs(urlparse(owner.post("/api/claude/answer", json=ask()).json()["go"]).query)["code"][0]

    first = code()
    assert swap(first, **wrong).json()["error"] == "invalid_grant"
    assert swap(first).json()["error"] == "invalid_grant"
    second = code()
    assert swap(second).status_code == 200
    assert swap(second).json()["error"] == "invalid_grant"


def door(main):
    return next(m for m in main.app.user_middleware if m.cls.__name__ == "Door")


def works(client, key):
    return client.post("/mcp", json={}, headers=outside(Authorization=f"Bearer {key}")).status_code != 401


@pytest.fixture
def knock(monkeypatch):
    """Whether a key gets as far as the tools, without running them."""
    from starlette.responses import Response

    from app import main

    monkeypatch.setitem(door(main).kwargs, "mcp", Response(status_code=204))
    monkeypatch.setattr(main.app, "middleware_stack", None)
    return works


def renew(client, key, client_id="claude"):
    return token(client, grant_type="refresh_token", refresh_token=key, client_id=client_id)


def later(monkeypatch, **age):
    """Move claude_link's clock on."""
    from app import accounts, claude_link

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(**age)

    monkeypatch.setattr(claude_link, "datetime", Later)
    monkeypatch.setattr(claude_link, "_now", lambda: (datetime.now(UTC) + timedelta(**age)).isoformat(timespec="seconds"))
    assert accounts._now() < claude_link._now()


def test_keys_run_out_and_are_renewed(harbour, knock, monkeypatch):
    owner, claude = owner_of(harbour), harbour()
    keys = connect(claude, owner)
    assert knock(claude, keys["access_token"])
    later(monkeypatch, minutes=61)
    assert not knock(claude, keys["access_token"])
    fresh = renew(claude, keys["refresh_token"]).json()
    assert knock(claude, fresh["access_token"]) and fresh["refresh_token"] != keys["refresh_token"]
    later(monkeypatch, days=95)
    assert renew(claude, fresh["refresh_token"]).json()["error"] == "invalid_grant"


def test_a_renewal_that_got_lost_can_be_asked_for_again_but_a_copied_key_ends_the_connection(harbour, knock, monkeypatch):
    owner, claude = owner_of(harbour), harbour()
    keys = connect(claude, owner)
    assert renew(claude, keys["refresh_token"], client_id="other").json()["error"] == "invalid_grant"
    renew(claude, keys["refresh_token"])
    fresh = renew(claude, keys["refresh_token"]).json()
    assert knock(claude, fresh["access_token"])
    newest = renew(claude, fresh["refresh_token"]).json()
    later(monkeypatch, minutes=10)
    assert renew(claude, fresh["refresh_token"]).json()["error"] == "invalid_grant"
    assert not knock(claude, newest["access_token"]) and owner.get("/api/claude").json()["links"] == []


def test_disconnecting_stops_claude_at_once_and_only_your_own(harbour, knock):
    owner, friend, claude = owner_of(harbour), harbour(), harbour()
    owner.post("/api/accounts/invites", json={"email": "friend@example.com"})
    sign_in(friend, "g-friend", "friend@example.com")
    keys = connect(claude, owner)
    [link] = owner.get("/api/claude").json()["links"]
    assert friend.get("/api/claude").json()["links"] == []
    friend.delete(f"/api/claude/links/{link['id']}")
    assert knock(claude, keys["access_token"])
    owner.delete(f"/api/claude/links/{link['id']}")
    assert not knock(claude, keys["access_token"])
    assert renew(claude, keys["refresh_token"]).json()["error"] == "invalid_grant"


def test_someone_removed_takes_their_claude_with_them(harbour, knock):
    owner, friend, claude = owner_of(harbour), harbour(), harbour()
    owner.post("/api/accounts/invites", json={"email": "friend@example.com"})
    sign_in(friend, "g-friend", "friend@example.com")
    keys = connect(claude, friend)
    assert knock(claude, keys["access_token"])
    owner.delete("/api/accounts/users/g-friend")
    assert not knock(claude, keys["access_token"])
    assert renew(claude, keys["refresh_token"]).json()["error"] == "invalid_grant"


def test_neither_the_app_token_nor_a_session_is_a_key_from_outside(harbour, knock):
    owner, claude = owner_of(harbour), harbour()
    assert not knock(claude, "owner-token-long-enough")
    assert not knock(claude, owner.cookies["recall_session"])
    assert not knock(owner, "")
    # Nor does Claude's key open the app itself.
    key = connect(claude, owner)["access_token"]
    assert harbour().get("/api/items", headers={"Authorization": f"Bearer {key}"}).status_code == 401


@pytest.mark.parametrize("path", ["/oauth/token", "/oauth/register"])
@pytest.mark.parametrize("body", [b"", b"\xff\xfe", b"[]", b"{}", b"null", b'{"redirect_uris": 3}', b"[" * 50_000, b"a=1&" * 1000,
                                  b'{"redirect_uris": ["https://evil.example"]}', b'{"redirect_uris": []}', b"x" * 100_000])
def test_odd_requests_are_refused_in_words(harbour, path, body):
    said = harbour().post(path, content=body, headers=outside())
    assert said.status_code in (400, 413) and said.json()["error"]


# ---------- the plugin ----------


def test_the_plugin_holds_this_harbours_address(harbour):
    owner = owner_of(harbour)
    with zipfile.ZipFile(io.BytesIO(owner.get("/api/claude/plugin").content)) as z:
        assert json.loads(z.read(".claude-plugin/plugin.json"))["name"] == "harbour"
        assert json.loads(z.read(".mcp.json"))["mcpServers"]["harbour"] == {"type": "http", "url": HOST + "/mcp"}
        assert z.read("skills/harbour/SKILL.md").startswith(b"---\nname: harbour\n")


def test_the_skill_names_only_tools_there_are(harbour):
    import asyncio
    import re

    from app import main  # noqa: F401 - adds the modules' tools
    from app.core.claude_app import PLUGIN
    from app.mcp_server import mcp

    listed = asyncio.run(mcp.list_tools())
    tools = {t.name for t in listed} | {a for t in listed for a in t.input_schema["properties"]}
    named = set(re.findall(r"`([a-z]+_[a-z_]+)`", (PLUGIN / "skills/harbour/SKILL.md").read_text()))
    assert named and named <= tools
