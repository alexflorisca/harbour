"""Asking Claude through Claude Code on this computer, so a Claude subscription pays rather than an API key.

The person signs in to Claude Code themselves (`claude` in Terminal, through Anthropic's own sign-in). Harbour
never sees or keeps that login: it runs the unmodified `claude -p` with no tools, and its use comes out of the
subscription's monthly credit for this kind of use. Chosen in Settings → Connections → AI. While Claude Code isn't installed or
signed in, Harbour uses its own non-AI versions and says why.

`Client` answers the few calls Harbour makes on the Anthropic SDK (`messages.create`, `beta.messages.create` and
`beta.messages.stream`), so callers don't need to know which is in use.
"""

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace


log = logging.getLogger(__name__)

STATUS_EVERY = 60
TIMEOUT = 300
_status: dict = {"at": 0.0, "value": None}
_lock = threading.Lock()


class Error(RuntimeError):
    pass


class SignedOut(Error):
    """Claude Code isn't signed in, or its sign-in has lapsed."""


def enabled() -> bool:
    """Whether Claude Code is the AI chosen in Settings."""
    from . import ai

    return ai.provider_id() == "claude_code"


def set_enabled(on: bool) -> None:
    """Choose Claude Code, or (turning it off) Claude through an API key."""
    from . import ai

    if on:
        ai.set_provider("claude_code")
    elif enabled():
        ai.set_provider("claude")
    forget_status()


def binary() -> str | None:
    found = os.environ.get("HARBOUR_CLAUDE_CODE") or shutil.which("claude")
    if found:
        return found
    # The server may run with a short PATH (launchd); Claude Code's installer puts it here.
    home = os.path.expanduser("~/.local/bin/claude")
    return home if os.access(home, os.X_OK) else None


def forget_status() -> None:
    with _lock:
        _status["value"] = None


def status() -> dict:
    """Whether Claude Code is installed and signed in, checked at most once a minute."""
    with _lock:
        if _status["value"] is not None and time.monotonic() - _status["at"] < STATUS_EVERY:
            return _status["value"]
    path = binary()
    value = {"installed": bool(path), "signed_in": False, "plan": None, "error": None}
    if path:
        try:
            out = subprocess.run([path, "auth", "status"], capture_output=True, encoding="utf-8", errors="replace",
                                 timeout=20, check=False).stdout
            found = json.loads(out or "{}")
            value["signed_in"] = bool(found.get("loggedIn"))
            value["plan"] = plan_name(found) if value["signed_in"] else None
        except (OSError, subprocess.TimeoutExpired, ValueError) as e:
            value["error"] = f"Couldn't ask Claude Code whether it's signed in: {e}"
    with _lock:
        _status.update(at=time.monotonic(), value=value)
    return value


# Claude Code names plans by their old ids: Max 20x has been sold as Ultra since October 2026.
PLAN_NAMES = {"max_20x": "Ultra", "ultra": "Ultra", "max_5x": "Max", "max": "Max", "pro": "Pro", "free": "Free",
              "team": "Team", "enterprise": "Enterprise"}


def plan_name(found: dict) -> str | None:
    """The plan as Claude sells it now, from `claude auth status`."""
    for key in ("planTier", "subscriptionType"):
        value = str(found.get(key) or "").lower()
        if value in PLAN_NAMES:
            return PLAN_NAMES[value]
    raw = found.get("planTier") or found.get("subscriptionType")
    return str(raw).replace("_", " ").title() if raw else None


def ready() -> bool:
    return status()["signed_in"]


# ---------- the client ----------


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content if b.get("type") == "text")


def _prompt(messages: list[dict]) -> list:
    """One user turn for `claude -p`: earlier turns as a transcript, then the last message's own blocks."""
    *earlier, last = messages
    blocks = [{"type": "text", "text": last["content"]}] if isinstance(last["content"], str) else list(last["content"])
    if earlier:
        transcript = "\n\n".join(f"<{m['role']}>\n{_text(m['content'])}\n</{m['role']}>" for m in earlier)
        blocks.insert(0, {"type": "text", "text": f"<earlier_conversation>\n{transcript}\n</earlier_conversation>"})
    return blocks


def run(*, model: str, system: str | list, messages: list[dict], output_config: dict | None = None, **_ignored):
    """One answer from Claude Code, shaped like the SDK's Message."""
    path = binary()
    if not path:
        raise SignedOut("Claude Code isn't installed on this computer.")
    if not isinstance(system, str):
        system = _text(system)
    command = [path, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
               "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "",
               "--system-prompt", system, "--model", model]
    output_config = output_config or {}
    schema = (output_config.get("format") or {}).get("schema")
    if schema:
        command += ["--json-schema", json.dumps(schema)]
    if output_config.get("effort"):
        command += ["--effort", output_config["effort"]]
    line = json.dumps({"type": "user", "message": {"role": "user", "content": _prompt(messages)}})
    # An empty folder, so no project instructions or settings are picked up.
    with tempfile.TemporaryDirectory(prefix="harbour-claude-") as folder:
        try:
            done = subprocess.run(command, input=line + "\n", capture_output=True, encoding="utf-8",
                                  errors="replace", timeout=TIMEOUT, check=False, cwd=folder)
        except subprocess.TimeoutExpired as e:
            raise Error("Claude Code took too long to answer.") from e
    result = None
    for out in done.stdout.splitlines():
        try:
            event = json.loads(out)
        except ValueError:
            continue
        if event.get("type") == "result":
            result = event
    if result is None:
        raise Error((done.stderr or "Claude Code gave no answer.").strip()[:300])
    if result.get("is_error"):
        message = str(result.get("result") or "Claude Code couldn't answer.")
        # Whether it failed for want of a sign-in is asked of Claude Code itself, not read from the message.
        forget_status()
        if not ready():
            raise SignedOut(message)
        raise Error(message[:300])
    if schema:
        found = result.get("structured_output")
        text = json.dumps(found) if found is not None else str(result.get("result") or "")
    else:
        text = str(result.get("result") or "")
    stop = {"refusal": "refusal", "max_tokens": "max_tokens"}.get(result.get("stop_reason"), "end_turn")
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop)


class _Stream:
    """`messages.stream` for code written against the SDK: the whole answer arrives as one piece."""

    def __init__(self, kwargs: dict) -> None:
        self._kwargs = kwargs
        self._final = None

    def __enter__(self):
        self._final = run(**self._kwargs)
        return self

    def __exit__(self, *_exc) -> None:
        return None

    @property
    def text_stream(self):
        yield from (b.text for b in self._final.content if b.type == "text")

    def get_final_message(self):
        return self._final


class _Messages:
    def create(self, **kwargs):
        return run(**kwargs)

    def stream(self, **kwargs):
        return _Stream(kwargs)


class Client:
    def __init__(self) -> None:
        self.messages = _Messages()
        self.beta = SimpleNamespace(messages=_Messages())
