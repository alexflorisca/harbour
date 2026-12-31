"""What of Harbour the internet can reach, when it is opened to Claude: the MCP server and its sign-in, nothing else.

Claude's phone and web apps connect from Anthropic's servers, so Harbour's address has to be reachable from the internet
(`tailscale funnel`). The same address is where the person's own devices open Harbour, over Tailscale. With
HARBOUR_OPEN_TO_CLAUDE on, every request passes here first. One from the person's own network goes on to the app as
always. Any other is answered here and never reaches the app: it must come from Anthropic's addresses, ask for one of the
few things below, and bring a key the person gave Claude (`claude_link`).

Tailscale says where each request came from, and replaces whatever the sender claimed. What can't be told is taken to be
from outside.
"""

import ipaddress
import logging

from fastapi.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from . import claude_link, tenant
from .core import common

log = logging.getLogger(__name__)

# The addresses Tailscale gives a network's own devices, and this computer.
_OWN = [ipaddress.ip_network(n) for n in ("100.64.0.0/10", "fd7a:115c:a1e0::/48", "127.0.0.0/8", "::1/128")]
_HERE = {"localhost", "127.0.0.1", "[::1]"}
_MCP = ("/mcp", "/mcp/")
_ABOUT_MCP = "/.well-known/oauth-protected-resource"
_ABOUT_SIGN_IN = "/.well-known/oauth-authorization-server"
APPROVE = "/connect-claude"
MOST = 64 * 1024

_NOT_HERE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Harbour</title><body style="font:17px/1.5 system-ui;max-width:24rem;margin:20vh auto;padding:0 1.5rem">
<h1 style="font-size:1.25rem">Turn on Tailscale first</h1>
<p>Harbour is only open on your own devices. Turn on Tailscale on this one, then load this page again.</p>"""


def _host(value: str) -> str:
    return value.rsplit(":", 1)[0] if not value.endswith("]") else value


def _came_from(headers: Headers) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The address a request passed on by Tailscale came from."""
    try:
        ip = ipaddress.ip_address(",".join(headers.getlist("x-forwarded-for")).rsplit(",", 1)[-1].strip())
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def _within(ip, networks) -> bool:
    return ip is not None and any(ip in n for n in networks if n.version == ip.version)


def from_outside(headers: Headers) -> bool:
    if "tailscale-funnel-request" in headers:
        return True
    if any(name.startswith("x-forwarded-") for name in headers.keys()):
        return not _within(_came_from(headers), _OWN)
    # Passed on by nothing: only this computer itself, asking for itself, is let by.
    return _host(headers.get("host", "")) not in _HERE


class Door:
    """Outside everything else the server does with a request."""

    def __init__(self, app, mcp):
        self.app = app
        self.mcp = mcp

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket") or not claude_link.on():
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        if not from_outside(headers):
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        if scope["path"] == APPROVE and scope["method"] == "GET":
            return await HTMLResponse(_NOT_HERE, 403, {"Cache-Control": "no-store"})(scope, receive, send)
        if not _within(_came_from(headers), [ipaddress.ip_network(n) for n in common.settings.claude_addresses]):
            return await Response(status_code=404)(scope, receive, send)
        if scope["path"] in _MCP:
            return await self._tools(scope, receive, send, headers)
        response = await self._sign_in(Request(scope, receive))
        response.headers["Cache-Control"] = "no-store"
        await response(scope, receive, send)

    async def _tools(self, scope, receive, send, headers: Headers):
        kind, _, key = headers.get("authorization", "").partition(" ")
        good, user = await run_in_threadpool(claude_link.opened_by, key.strip() if kind.lower() == "bearer" else "")
        if not good:
            about = f'Bearer resource_metadata="{claude_link.issuer()}{_ABOUT_MCP}{scope["path"]}"'
            if key:
                about += ', error="invalid_token"'
            refused = JSONResponse({"error": "invalid_token"}, 401, {"WWW-Authenticate": about})
            return await refused(scope, receive, send)
        with tenant.use(user):
            await self.mcp({**scope, "path": "/", "raw_path": b"/", "root_path": ""}, receive, send)

    async def _sign_in(self, request: Request) -> Response:
        path, method = request.url.path, request.method
        if method == "GET" and path in (_ABOUT_MCP, *(_ABOUT_MCP + p for p in _MCP)):
            # Claude checks this against the address the person typed, to the letter.
            return JSONResponse({"resource": claude_link.address() + ("/" if path.endswith("/") else ""),
                                 "authorization_servers": [claude_link.issuer()], "resource_name": "Harbour",
                                 "bearer_methods_supported": ["header"]})
        if method == "GET" and path == _ABOUT_SIGN_IN:
            here = claude_link.issuer()
            return JSONResponse({
                "issuer": here, "authorization_endpoint": here + APPROVE, "token_endpoint": here + "/oauth/token",
                "registration_endpoint": here + "/oauth/register", "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": ["none"],
                "client_id_metadata_document_supported": True, "scopes_supported": ["offline_access"],
            })
        if method == "POST" and path in ("/oauth/token", "/oauth/register"):
            if (body := await self._read(request)) is None:
                return JSONResponse({"error": "invalid_request"}, 413)
            return await self._token(body) if path == "/oauth/token" else self._register(body)
        return Response(status_code=404)

    async def _read(self, request: Request) -> bytes | None:
        body = b""
        async for part in request.stream():
            body += part
            if len(body) > MOST:
                return None
        return body

    async def _token(self, body: bytes) -> Response:
        from urllib.parse import parse_qsl

        try:
            form = dict(parse_qsl(body.decode(), max_num_fields=20))
        except ValueError:
            return JSONResponse({"error": "invalid_request"}, 400)
        given = lambda name: form.get(name, "")  # noqa: E731
        try:
            if given("resource") and given("resource").rstrip("/") != claude_link.address():
                raise claude_link.Refused("invalid_target", "that isn't this Harbour")
            if given("grant_type") == "authorization_code":
                keys = await run_in_threadpool(claude_link.redeem, given("code"), given("code_verifier"),
                                               given("client_id"), given("redirect_uri"))
            elif given("grant_type") == "refresh_token":
                keys = await run_in_threadpool(claude_link.renew, given("refresh_token"), given("client_id"))
            else:
                raise claude_link.Refused("unsupported_grant_type", "only codes and refresh tokens")
        except claude_link.Refused as e:
            log.warning("Claude's sign-in was refused: %s", e)
            return JSONResponse({"error": e.code, "error_description": str(e)}, 400)
        return JSONResponse(keys)

    def _register(self, body: bytes) -> Response:
        """Claude introducing itself. Nothing is kept: whoever asks, a code only ever goes to Claude's own address."""
        import json

        try:
            wanted = json.loads(body)["redirect_uris"]
            ok = isinstance(wanted, list) and wanted and all(u in claude_link.CALLBACKS for u in wanted)
        except (ValueError, KeyError, TypeError, RecursionError):
            ok = False
        if not ok:
            return JSONResponse({"error": "invalid_redirect_uri"}, 400)
        return JSONResponse({"client_id": "claude", "client_name": "Claude", "redirect_uris": wanted,
                             "token_endpoint_auth_method": "none", "response_types": ["code"],
                             "grant_types": ["authorization_code", "refresh_token"]}, 201)
