"""Bringing a whole Evernote account in by signing in to it, with no files to export.

Evernote no longer hands out keys for its old API. This uses its MCP server, which any app can ask to read an account
through: Harbour registers itself, the person signs in at Evernote and agrees, and the notes are read one by one. It
needs a paid Evernote plan. Harbour only reads, and forgets the account as soon as the import ends."""

import base64
import hashlib
import hmac
import itertools
import json
import logging
import mimetypes
import re
import secrets
import sqlite3
import time
from collections import Counter
from datetime import UTC, datetime
from urllib.parse import urlencode, urlparse

import httpx

from .. import items
from ..db import connect, kv_get, kv_set, transaction
from ..markdown_io import to_html
from ..public import PublicTransport
from . import run as runs
from .archive import Refused
from .enex import TASK_GROUP, Exported, Files, save
from .run import Run

log = logging.getLogger(__name__)

SERVER = "https://mcp.evernote.com/mcp"
PROTOCOL = "2025-06-18"
# kv keys. Both start with evernote_, which keeps them out of the Drive backup.
SIGN_IN = "evernote_sign_in"
ACCOUNT = "evernote_account"
SIGN_IN_MINUTES = 20
# Evernote limits how fast an account is read, without saying to what.
SECONDS_APART = 0.25
TRIES = 4
PAGE = 100
LARGEST_FILE = 250 * 1024 * 1024
# How long the job waits when Evernote stops answering, and for how long it keeps coming back.
PAUSE = 300
KEEP_TRYING = 24 * 3600

NEEDS_PLAN = "Evernote didn’t allow it. Connecting an account needs a paid Evernote plan; on the free one, export files instead."
SIGNED_OUT = "Evernote signed Harbour out. Connect again to carry on: notes that are already here are skipped."


class Busy(ConnectionError):
    """Evernote is slowing us down or having trouble. It passes by itself."""


class ToolError(Exception):
    """Evernote answered that it couldn't do this one thing."""


def _http() -> httpx.Client:
    # Evernote names the addresses to sign in at and to fetch attachments from, so they're only reached if public.
    return httpx.Client(timeout=60, transport=PublicTransport(), trust_env=False)


# Signing in


def _evernotes(url: object) -> str:
    """An address Evernote gave for signing in, if it's one of its own."""
    parts = urlparse(url if isinstance(url, str) else "")
    host = parts.hostname or ""
    if parts.scheme != "https" or not (host == "evernote.com" or host.endswith(".evernote.com")):
        raise Refused("Evernote’s sign-in has changed, so Harbour can’t use it. Export files instead.")
    return url


def _json(r: httpx.Response) -> dict:
    try:
        got = r.json()
    except ValueError:
        got = None
    return got if isinstance(got, dict) else {}


def _sign_in_server(http: httpx.Client) -> tuple[dict, str]:
    """Where to register, sign in and get tokens, and what Evernote calls the thing being signed in to."""
    root = "https://" + urlparse(SERVER).netloc
    resource = _json(http.get(f"{root}/.well-known/oauth-protected-resource").raise_for_status())
    issuer = _evernotes(next(iter(resource.get("authorization_servers") or []), None)).rstrip("/")
    for kind in ("oauth-authorization-server", "openid-configuration"):
        found = _json(http.get(f"{issuer}/.well-known/{kind}"))
        if found.get("token_endpoint"):
            return found, resource.get("resource") or SERVER
    raise Refused("Evernote’s sign-in has changed, so Harbour can’t use it. Export files instead.")


def begin(origin: str) -> str:
    """Evernote's page for agreeing to this, which sends the person back to Harbour at `origin`."""
    here = urlparse(origin)
    if here.scheme != "https" and here.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise Refused("Evernote only connects to an https address. Open Harbour at its https address, or on the computer it runs on.")
    if _under_way():
        raise Refused("Your Evernote notes are already coming in.")
    back = f"{here.scheme}://{here.netloc}/settings/evernote"
    with _http() as http:
        server, resource = _sign_in_server(http)
        registered = _json(http.post(_evernotes(server.get("registration_endpoint")), json={
            "client_name": "Harbour", "redirect_uris": [back], "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "scope": "read",
        }).raise_for_status())
    if not registered.get("client_id"):
        raise Refused("Evernote didn’t let Harbour connect. Export files instead.")
    verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
    kv_set(SIGN_IN, json.dumps({
        "state": state, "verifier": verifier, "at": time.time(), "client_id": registered["client_id"], "back": back,
        "resource": resource, "token_url": _evernotes(server["token_endpoint"]),
        "revoke_url": server.get("revocation_endpoint"),
    }))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return _evernotes(server.get("authorization_endpoint")) + "?" + urlencode({
        "response_type": "code", "client_id": registered["client_id"], "redirect_uri": back, "scope": "read", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "resource": resource,
    })


def complete(state: str, code: str) -> str:
    """The person agreed: start the import. Returns its id."""
    asked = json.loads(kv_get(SIGN_IN) or "{}")
    if not asked or not hmac.compare_digest(asked["state"].encode(), state.encode()) or time.time() - asked["at"] > SIGN_IN_MINUTES * 60:
        raise Refused("That sign-in has run out. Connect Evernote again.")
    if _under_way():
        raise Refused("Your Evernote notes are already coming in.")
    kv_set(SIGN_IN, None)
    with _http() as http:
        r = http.post(asked["token_url"], data={
            "grant_type": "authorization_code", "code": code, "code_verifier": asked["verifier"],
            "redirect_uri": asked["back"], "client_id": asked["client_id"], "resource": asked["resource"],
        })
    if r.status_code >= 500:
        r.raise_for_status()
    tokens = _json(r)
    if r.is_error or not tokens.get("access_token"):
        raise Refused("Evernote didn’t finish signing you in. Connect it again.")
    kv_set(ACCOUNT, json.dumps({
        **{k: asked[k] for k in ("client_id", "token_url", "revoke_url", "resource")},
        "access": tokens["access_token"], "refresh": tokens.get("refresh_token"),
    }))
    run = runs.start("Evernote account")
    with transaction() as c:
        items.enqueue(c, "import_evernote", None, {"import": run.id, "started": time.time()})
    return run.id


def _under_way() -> bool:
    with connect() as c:
        return c.execute("SELECT 1 FROM jobs WHERE type = 'import_evernote' AND status IN ('pending', 'running')").fetchone() is not None


def forget() -> None:
    """Sign out of the account, here and at Evernote."""
    account = json.loads(kv_get(ACCOUNT) or "{}")
    kv_set(ACCOUNT, None)
    if not account.get("revoke_url"):
        return
    try:
        with _http() as http:
            http.post(_evernotes(account["revoke_url"]),
                      data={"token": account.get("refresh") or account["access"], "client_id": account["client_id"]})
    except (httpx.HTTPError, Refused) as e:
        log.info("couldn't tell Evernote that Harbour is done: %s", e)


# Reading the account


class Account:
    """The connected account, read through Evernote's MCP server."""

    def __init__(self, http: httpx.Client) -> None:
        self.http = http
        self.account = json.loads(kv_get(ACCOUNT) or "null")
        if not self.account:
            raise Refused(SIGNED_OUT)
        self.session: str | None = None
        self.ids = itertools.count(1)
        self.last = 0.0
        self._start()

    def _start(self) -> None:
        self.session = None
        self._ask("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                 "clientInfo": {"name": "Harbour", "version": "1"}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, restart=False)

    def _refresh(self) -> None:
        a = self.account
        if not a["refresh"]:
            raise Refused(SIGNED_OUT)
        r = self.http.post(a["token_url"], data={"grant_type": "refresh_token", "refresh_token": a["refresh"],
                                                 "client_id": a["client_id"], "resource": a["resource"]})
        if r.status_code == 429 or r.status_code >= 500:
            raise Busy(f"Evernote's sign-in answered {r.status_code}")
        tokens = _json(r)
        if r.is_error or not tokens.get("access_token"):
            raise Refused(SIGNED_OUT)
        a.update(access=tokens["access_token"], refresh=tokens.get("refresh_token") or a["refresh"])
        # Kept, as Evernote may take each refresh token only once.
        kv_set(ACCOUNT, json.dumps(a))

    def _post(self, message: dict, restart: bool = True) -> httpx.Response:
        """Send one message, waiting and trying again while Evernote is busy, and signing in again when it asks."""
        refreshed = False
        busy = 0
        while True:
            time.sleep(max(0.0, self.last + SECONDS_APART - time.monotonic()))
            self.last = time.monotonic()
            headers = {"Authorization": f"Bearer {self.account['access']}", "Accept": "application/json, text/event-stream",
                       "MCP-Protocol-Version": PROTOCOL, **({"Mcp-Session-Id": self.session} if self.session else {})}
            r = self.http.post(SERVER, json=message, headers=headers)
            if r.status_code == 401 and not refreshed:
                refreshed = True
                self._refresh()
            elif r.status_code == 401:
                raise Refused(SIGNED_OUT)
            elif r.status_code == 403:
                raise Refused(NEEDS_PLAN)
            elif r.status_code == 404 and self.session and restart:
                # The server has let go of this session.
                restart = False
                self._start()
            elif r.status_code == 429 or r.status_code >= 500:
                busy += 1
                if busy >= TRIES:
                    raise Busy(f"Evernote answered {r.status_code}")
                time.sleep(_wait(r, busy))
            else:
                r.raise_for_status()
                self.session = r.headers.get("mcp-session-id") or self.session
                return r

    def _ask(self, method: str, params: dict) -> dict:
        asked = next(self.ids)
        answer = _answer(self._post({"jsonrpc": "2.0", "id": asked, "method": method, "params": params}), asked)
        if error := answer.get("error"):
            raise ToolError(str(error.get("message") if isinstance(error, dict) else error)[:300])
        result = answer.get("result")
        return result if isinstance(result, dict) else {}

    def tool(self, name: str, **arguments: object) -> object:
        """What one of Evernote's tools answers."""
        for attempt in range(1, TRIES + 1):
            result = self._ask("tools/call", {"name": name, "arguments": arguments})
            texts = [c.get("text") or "" for c in result.get("content") or [] if isinstance(c, dict) and c.get("type") == "text"]
            if not result.get("isError"):
                break
            said = " ".join(texts)[:300]
            if not re.search(r"rate.?limit|too many|timed? ?out|unavailable|try again", said, re.IGNORECASE):
                raise ToolError(said)
            if attempt == TRIES:
                raise Busy(said)
            time.sleep(2 ** attempt)
        if result.get("structuredContent") is not None:
            return result["structuredContent"]
        try:
            return json.loads("".join(texts))
        except ValueError:
            return None

    def notebooks(self) -> list[tuple[str, str]]:
        """The id and name of each notebook."""
        found = {}
        for n in _hits(self.tool("search_notebooks", query="", maxResults=PAGE)):
            if guid := _first(n, "notebookId", "guid", "id"):
                found[str(guid)] = str(_first(n, "label", "name") or "Evernote")
        return list(found.items())

    def notes(self, notebook: str) -> list[str]:
        """The ids of a notebook's notes. Asked a notebook at a time, as Evernote only pages so far through a search."""
        found: dict[str, None] = {}
        start = 0
        while True:
            got = self.tool("search_notes", query=f'nbGuid:"{notebook}"', maxResults=PAGE, startIndex=start)
            hits = _hits(got)
            before = len(found)
            found.update(dict.fromkeys(str(i) for h in hits if (i := _first(h, "noteId", "guid", "id"))))
            start += len(hits)
            total = got.get("totalResultCount") if isinstance(got, dict) else None
            last = got.get("isLastPage") if isinstance(got, dict) else None
            more = start < total if isinstance(total, int) else last is False or (last is None and len(hits) == PAGE)
            # The same page again would go on for ever.
            if not hits or len(found) == before or last is True or not more:
                return list(found)

    def file(self, note_id: str, md5: str) -> bytes | None:
        """An attachment's contents, or None when Evernote doesn't hand it over whole."""
        for _ in range(2):
            try:
                got = self.tool("get_attachment", noteId=note_id, hash=md5)
                raw = self._contents(got if isinstance(got, dict) else {})
            except (ToolError, httpx.HTTPStatusError) as e:
                log.info("Evernote didn't hand over an attachment: %s", type(e).__name__)
                continue
            if raw is not None and hashlib.md5(raw).hexdigest() == md5.lower():
                return raw
        return None

    def _contents(self, got: dict) -> bytes | None:
        if (url := got.get("downloadUrl")) and urlparse(url).scheme == "https":
            raw = bytearray()
            # Without the account's token: the address is enough, and may not be Evernote's own.
            with self.http.stream("GET", url) as r:
                if r.status_code == 429 or r.status_code >= 500:
                    raise Busy(f"an attachment answered {r.status_code}")
                r.raise_for_status()
                for chunk in r.iter_bytes():
                    raw += chunk
                    if len(raw) > LARGEST_FILE:
                        return None
            return bytes(raw)
        if uri := got.get("uri"):
            for part in self._ask("resources/read", {"uri": uri}).get("contents") or []:
                if part.get("blob"):
                    try:
                        return base64.b64decode(part["blob"])
                    except ValueError:
                        return None
        return None


def _wait(r: httpx.Response, attempt: int) -> float:
    asked = r.headers.get("retry-after", "")
    return min(int(asked), 60) if asked.isdigit() else 2 ** attempt


def _answer(r: httpx.Response, asked: int) -> dict:
    """The answer to message `asked`, which comes as JSON or as a stream of events with it among them."""
    if "text/event-stream" not in r.headers.get("content-type", ""):
        return _json(r)
    for event in re.split(r"\r?\n\r?\n", r.text):
        data = "\n".join(line[5:].removeprefix(" ") for line in event.splitlines() if line.startswith("data:"))
        try:
            message = json.loads(data)
        except ValueError:
            continue
        if isinstance(message, dict) and message.get("id") == asked:
            return message
    raise Busy("Evernote's answer was cut off")


def _first(d: dict, *keys: str) -> object:
    return next((d[k] for k in keys if d.get(k)), None)


def _hits(got: object) -> list[dict]:
    hits = got.get("hits") if isinstance(got, dict) else got
    return [h for h in hits or [] if isinstance(h, dict)] if isinstance(hits, list) else []


def _when(value: object) -> str | None:
    """A date as Evernote gives it, in milliseconds or written out, the way an export's are kept."""
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            at = datetime.fromtimestamp(float(value) / (1000 if float(value) > 1e11 else 1), UTC)
        else:
            at = datetime.fromisoformat(str(value))
            at = at.astimezone(UTC) if at.tzinfo else at.replace(tzinfo=UTC)
    except (ValueError, OverflowError, OSError):
        return None
    return at.strftime("%Y-%m-%dT%H:%M:%S+00:00")


# Importing it


def bring_in(run: Run) -> None:
    """Bring in every note of the connected account. Cut off and run again, it goes on from where it was."""
    with _http() as http:
        account = Account(http)
        left_out: Counter[str] = Counter()
        waiting: dict[str, str] = {}
        for notebook, name in account.notebooks():
            notes = account.notes(notebook)
            # Now and then Evernote says there's nothing in a notebook that has notes.
            for wait in (2, 4):
                if notes:
                    break
                time.sleep(wait)
                notes = account.notes(notebook)
            if not notes:
                left_out["notebooks Evernote says are empty"] += 1
            for note_id in notes:
                waiting.setdefault(note_id, name)
        run.expect(len(waiting), left_out)
        for note_id, name in waiting.items():
            item_id = run.id_for(f"evernote {note_id}")
            if run.has(item_id) or _bring_in_note(account, note_id, item_id, name, run, left_out):
                run.created += 1
        run.expect(len(waiting), left_out)


def _bring_in_note(account: Account, note_id: str, item_id: str, notebook: str, run: Run, left_out: Counter[str]) -> bool:
    try:
        got = account.tool("get_note", noteId=note_id)
    except ToolError as e:
        log.info("Evernote couldn't open a note: %s", e)
        got = None
    content = _first(got, "content", "body") if isinstance(got, dict) else None
    if not isinstance(content, str):
        left_out["Evernote couldn’t open"] += 1
        return False
    if got.get("deleted") or got.get("active") is False:
        left_out["in Evernote’s Trash"] += 1
        return False
    created_at = _when(_first(got, "createdAt", "created"))
    attributes = got.get("attributes") if isinstance(got.get("attributes"), dict) else {}
    source_url = _first(got, "sourceUrl", "sourceURL") or _first(attributes, "sourceUrl", "sourceURL")
    note = Exported(
        title=str(got.get("title") or "Untitled").strip(), content=content, created_at=created_at,
        updated_at=_when(_first(got, "updatedAt", "updated")) or created_at, tags=_tags(got.get("tags")),
        source_url=source_url if isinstance(source_url, str) else None,
    )
    try:
        with transaction() as c:
            notebook_id = run.notebook(c, notebook)
        resources = [r for r in got.get("resources") or [] if isinstance(r, dict) and r.get("hash")]
        saved = save(note, _enml(content), _files(account, note_id, resources, note.missing), notebook_id, run, item_id)
    except (sqlite3.OperationalError, OSError, httpx.HTTPError, Refused):
        # Evernote, storage or the database is down: stop here and carry on later, rather than skipping every note.
        raise
    except Exception:
        # One bad note mustn't stop the rest of the account.
        log.exception("skipped a note that could not be imported")
        left_out["Harbour couldn’t read"] += 1
        return False
    if not saved:
        run.skipped += 1
        return False
    if note.missing:
        left_out["attachments Evernote didn’t hand over"] += len(note.missing)
    if TASK_GROUP.search(content):
        left_out["lists of Evernote tasks, which only come across in an export"] += 1
    return True


def _enml(content: str) -> str:
    """The note's text as Evernote's own markup, which it isn't promised to come as."""
    return content if re.search(r"<(en-note|div|p|br|span|ul|ol|table|h\d)\b", content) else to_html(content, line_breaks=True)


def _tags(tags: object) -> list[str]:
    names = (_first(t, "name", "label") if isinstance(t, dict) else t for t in (tags if isinstance(tags, list) else []))
    return [str(n).strip() for n in names if n]


def _files(account: Account, note_id: str, resources: list[dict], missing: list[str]) -> Files:
    for i, r in enumerate(resources):
        name = str(_first(r, "name", "fileName", "filename") or f"attachment-{i + 1}")
        raw = account.file(note_id, str(r["hash"]))
        if raw is None:
            missing.append(name)
            continue
        yield name, str(r.get("mime") or mimetypes.guess_type(name)[0] or _sniffed(raw)), raw


def _sniffed(raw: bytes) -> str:
    """The type of a file whose name doesn't say, for the kinds a note shows in place."""
    starts = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif", b"%PDF": "application/pdf"}
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return next((mime for start, mime in starts.items() if raw.startswith(start)), "application/octet-stream")
