"""Which AI Harbour asks: Claude (API key or a Claude subscription through Claude Code), ChatGPT, Gemini, Grok and
other providers with an OpenAI-compatible API, including a model running locally in Ollama.

Every caller asks through `client()`, which answers the few calls Harbour makes on the Anthropic SDK whichever
provider is chosen, and passes `model()` as the model. The choice is made in Settings → AI and kept per library;
`HARBOUR_AI_PROVIDER` sets the default. API keys come from Settings or each provider's usual environment variable.
"""

import base64
import json
import logging
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from . import private, tenant
from .config import get_settings
from .db import kv_get, kv_set

# The SDK takes over a second to import, so it's loaded on first use, not at every start (or with AI off).
if TYPE_CHECKING:
    import anthropic

log = logging.getLogger(__name__)

PROVIDER_KEY = "ai_provider"
OLD_CLAUDE_CODE_KEY = "ai_claude_code"


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    # "anthropic" (the Anthropic SDK), "claude_code" (the claude command) or "openai" (an OpenAI-compatible API).
    kind: str = "openai"
    base_url: str = ""
    default_model: str = ""
    key_env: tuple[str, ...] = ()
    needs_key: bool = True
    # Where to get a key, shown in Settings.
    keys_url: str = ""
    # "strict" sends the JSON schema for the model to follow exactly; "object" asks for JSON and puts the schema in
    # the instructions, for providers that don't take a schema.
    schema: str = "strict"
    # How the API names the answer's length limit; OpenAI's newer models only take max_completion_tokens.
    max_tokens_field: str = "max_tokens"
    # Whether the API takes reasoning_effort ("low" keeps titles and tags quick).
    effort: bool = False
    # The person types the address (another OpenAI-compatible service, LM Studio, a server of their own).
    custom_url: bool = False
    # Whether its models can read photos (scanned lists, plants).
    vision: bool = True
    note: str = ""
    extra_headers: dict = field(default_factory=dict)


PROVIDERS: dict[str, Provider] = {p.id: p for p in [
    Provider("claude", "Claude", kind="anthropic", default_model="claude-opus-5-5",
             key_env=("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"), keys_url="https://console.anthropic.com/settings/keys"),
    Provider("claude_code", "Claude subscription", kind="claude_code", default_model="claude-opus-5-5", needs_key=False,
             keys_url="https://claude.com/claude-code",
             note="Uses your Claude plan through Claude Code on the computer Harbour runs on. No API key needed."),
    Provider("openai", "ChatGPT (OpenAI)", base_url="https://api.openai.com/v1", default_model="gpt-6.2-sol",
             key_env=("OPENAI_API_KEY",), keys_url="https://platform.openai.com/api-keys",
             max_tokens_field="max_completion_tokens", effort=True),
    Provider("gemini", "Gemini (Google)", base_url="https://generativelanguage.googleapis.com/v1beta/openai",
             default_model="gemini-4-hydrogen", key_env=("GEMINI_API_KEY", "GOOGLE_API_KEY"),
             keys_url="https://aistudio.google.com/apikey", effort=True),
    Provider("xai", "Grok (xAI)", base_url="https://api.x.ai/v1", default_model="grok-4.7", key_env=("XAI_API_KEY",),
             keys_url="https://console.x.ai"),
    Provider("mistral", "Mistral", base_url="https://api.mistral.ai/v1", default_model="mistral-large-latest",
             key_env=("MISTRAL_API_KEY",), keys_url="https://console.mistral.ai/api-keys"),
    Provider("deepseek", "DeepSeek", base_url="https://api.deepseek.com/v1", default_model="deepseek-v4-pro",
             key_env=("DEEPSEEK_API_KEY",), keys_url="https://platform.deepseek.com/api_keys", schema="object", vision=False,
             note="Can't read photos, so scanned lists and plant photos use Harbour's other ways."),
    Provider("groq", "Groq", base_url="https://api.groq.com/openai/v1", default_model="llama-3.3-70b-versatile",
             key_env=("GROQ_API_KEY",), keys_url="https://console.groq.com/keys", schema="object"),
    Provider("openrouter", "OpenRouter (hundreds of models)", base_url="https://openrouter.ai/api/v1",
             default_model="openrouter/auto", key_env=("OPENROUTER_API_KEY",), keys_url="https://openrouter.ai/keys",
             schema="object", extra_headers={"X-Title": "Harbour"}),
    Provider("ollama", "Ollama (on this computer)", base_url="http://localhost:11434/v1", default_model="llama3.2",
             key_env=("OLLAMA_API_KEY",), needs_key=False, keys_url="https://ollama.com/download",
             note="Runs a model on the computer Harbour runs on: private and free, but slower and less capable."),
    Provider("custom", "Other (OpenAI-compatible)", needs_key=False, custom_url=True, schema="object",
             note="Any service with an OpenAI-compatible API, such as Together, Fireworks, Perplexity or LM Studio."),
]}


def provider_id() -> str:
    chosen = kv_get(PROVIDER_KEY)
    if chosen in PROVIDERS:
        return chosen
    # Before there was a choice, Claude Code was a switch of its own.
    if kv_get(OLD_CLAUDE_CODE_KEY) == "1":
        return "claude_code"
    configured = (os.environ.get("HARBOUR_AI_PROVIDER") or "").strip().lower()
    return configured if configured in PROVIDERS else "claude"


def provider() -> Provider:
    return PROVIDERS[provider_id()]


def set_provider(pid: str) -> None:
    if pid not in PROVIDERS:
        raise KeyError(pid)
    kv_set(PROVIDER_KEY, pid)
    kv_set(OLD_CLAUDE_CODE_KEY, None)


def model(p: Provider | None = None) -> str:
    p = p or provider()
    chosen = kv_get(f"ai_model:{p.id}")
    if chosen:
        return chosen
    if p.kind in ("anthropic", "claude_code"):
        return get_settings().ai_model
    return os.environ.get(f"HARBOUR_AI_MODEL_{p.id.upper()}") or p.default_model


# Reads a short request as well as the default does, in a third of the time (scripts/quick_add_check.py).
QUICK_CLAUDE = "claude-sonnet-5-6"


def quick_model() -> str:
    """The model for something short that someone is waiting for. One they chose themselves is used for that too."""
    p = provider()
    if p.kind not in ("anthropic", "claude_code") or kv_get(f"ai_model:{p.id}") or "ai_model" in get_settings().model_fields_set:
        return model(p)
    return QUICK_CLAUDE


def set_model(pid: str, name: str | None) -> None:
    kv_set(f"ai_model:{pid}", (name or "").strip() or None)


def api_key(p: Provider | None = None) -> str | None:
    p = p or provider()
    saved = kv_get(f"ai_key:{p.id}")
    if saved:
        return saved
    if own_url(p):
        # The server's own key is for the provider it names, never for an address someone typed.
        return None
    return next((os.environ[k] for k in p.key_env if os.environ.get(k)), None)


def set_api_key(pid: str, key: str | None) -> None:
    kv_set(f"ai_key:{pid}", (key or "").strip() or None)


def key_saved(pid: str) -> bool:
    """Set in Settings, so it can be removed there (one from the environment can't)."""
    return bool(kv_get(f"ai_key:{pid}"))


def takes_url(p: Provider) -> bool:
    """Whether the person chooses this provider's address. The others are always asked at their own."""
    return p.custom_url or p.id == "ollama"


def own_url(p: Provider) -> str | None:
    """The address typed in Settings, if there is one."""
    saved = kv_get(f"ai_url:{p.id}") if takes_url(p) else None
    return saved.rstrip("/") if saved else None


def public_only(p: Provider) -> bool:
    """Whether to refuse addresses inside the server's network. The owner may run a model on their own computer or
    network; someone they invited must not be able to reach into it."""
    return bool(own_url(p)) and not tenant.is_owner()


def base_url(p: Provider | None = None) -> str:
    p = p or provider()
    if saved := own_url(p):
        return saved
    if p.id == "ollama" and os.environ.get("OLLAMA_HOST"):
        host = os.environ["OLLAMA_HOST"]
        host = host if host.startswith("http") else f"http://{host}"
        return host.rstrip("/") + "/v1"
    return p.base_url


def set_base_url(pid: str, url: str | None) -> None:
    url = (url or "").strip().rstrip("/")
    if url and not takes_url(PROVIDERS[pid]):
        raise ValueError(f"{PROVIDERS[pid].name} doesn't take an address of its own")
    if url and not url.lower().startswith(("https://", "http://")):
        raise ValueError("The address must start with https:// or http://")
    kv_set(f"ai_url:{pid}", url or None)


@lru_cache
def _has_credentials() -> bool:
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    if not shutil.which("ant"):
        return False
    try:
        out = subprocess.run(["ant", "auth", "status"], capture_output=True, encoding="utf-8", errors="replace", timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "(active)" in out


def configured(p: Provider | None = None) -> bool:
    """Whether this provider has what it needs to be asked (not whether the key works)."""
    p = p or provider()
    if p.kind == "claude_code":
        from . import claude_code

        return claude_code.ready()
    if p.kind == "anthropic":
        return bool(kv_get("ai_key:claude")) or _has_credentials()
    if p.custom_url and not base_url(p):
        return False
    return bool(api_key(p)) or not p.needs_key


def available() -> bool:
    mode = get_settings().ai
    if mode == "off":
        return False
    p = provider()
    # Claude through the API can be turned on without a key being found, for sign-ins Harbour doesn't know of.
    # With Claude Code chosen, it is Claude Code or nothing: no API key behind it.
    return (p.kind == "anthropic" and mode == "on") or configured(p)


def sees() -> bool:
    """Whether the chosen AI is set up and can read photos."""
    return available() and provider().vision


def name() -> str:
    """The AI's name as the person knows it: "Claude", "ChatGPT", "Gemini"..."""
    p = provider()
    if p.id == "custom":
        return model(p) or "AI"
    return p.name.split(" (")[0].replace("Claude subscription", "Claude")


@lru_cache
def api_client(key: str | None = None) -> "anthropic.Anthropic":
    import anthropic

    # The default waits ten minutes on a stalled call, holding a worker thread or the person asking.
    return anthropic.Anthropic(api_key=key, timeout=120, max_retries=2) if key else anthropic.Anthropic(timeout=120,
                                                                                                         max_retries=2)


def elsewhere() -> bool:
    """Whether what the chosen AI is asked leaves this computer. If so, `private` says what may be sent."""
    p = provider()
    if p.kind != "openai":
        return True
    # Ollama passes its cloud models' questions on to its own servers.
    host = (urlsplit(base_url(p)).hostname or "").lower()
    return host not in ("localhost", "127.0.0.1", "::1") or model(p).endswith(("-cloud", ":cloud"))


def client():
    """The chosen AI, answering the Anthropic SDK's calls: Claude through the API or Claude Code, or another
    provider through its OpenAI-compatible API. Private details are cut from what it's sent, unless it runs here."""
    return private.Guard(_client()) if elsewhere() else _client()


def _client():
    p = provider()
    if p.kind == "claude_code":
        from . import claude_code

        return claude_code.Client()
    if p.kind == "anthropic":
        return api_client(kv_get("ai_key:claude"))
    from . import openai_compat

    return openai_compat.Client(p, base_url(p), api_key(p), public_only(p))


# Lets the API answer with another model when the chosen one can't take the request.
FALLBACK = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}


def _around(system: str, schema: dict) -> dict:
    return {"model": model(), "system": system, "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": schema}}}


def _in_words(system: str, schema: dict) -> dict:
    """The same with the schema in the instructions. Claude Code follows a schema by taking a second turn, which is slower,
    and may leave out fields that don't apply here, which there would be no telling a provider with a schema of its own."""
    def loose(part):
        if isinstance(part, list):
            return [loose(x) for x in part]
        return {k: loose(v) for k, v in part.items() if k != "required"} if isinstance(part, dict) else part

    return {"model": quick_model(), "output_config": {"effort": "low"}, "system": (
        f"{system}\n\nAnswer with JSON alone, with nothing before or after it, that follows this schema. Leave out every field "
        f"that doesn't apply.\n{json.dumps(loose(schema))}")}


def expect_quick(*, system: str, schema: dict) -> None:
    """Gets the AI ready for an `ask_quick` with the same system and schema, where that saves time: only Claude Code has to start."""
    if provider().kind == "claude_code" and available():
        from . import claude_code

        claude_code.prepare(**_in_words(system, schema))


def ask_quick(*, system: str, content: str, schema: dict, max_tokens: int) -> Any:
    """`ask_json` for something short that someone is waiting for. Fields that don't apply may be left out of the answer."""
    if provider().kind != "claude_code":
        return ask_json(system=system, content=content, schema=schema, max_tokens=max_tokens, quick=True)
    said = text_of(client().messages.create(**_in_words(system, schema), max_tokens=max_tokens, messages=[{"role": "user", "content": content}]))
    try:
        found = json.loads(said[said.index("{"):said.rindex("}") + 1])
        # Required fields can be missing too, as those that don't apply are left out.
        if any(found.get(field) for field in schema["properties"]):
            return found
    except ValueError:
        pass
    log.warning("the AI's quick answer wasn't what was asked for, so it is asked again with a schema")
    return ask_json(system=system, content=content, schema=schema, max_tokens=max_tokens)


def ask_json(*, system: str, content: str | list[dict], schema: dict, max_tokens: int, fallback: bool = True,
             read_cut_off: bool = False, quick: bool = False) -> Any:
    """The AI's answer as JSON that follows a schema. None when it declined or ran out of room, unless
    `read_cut_off`: then whatever it said is read, which raises ValueError when that isn't whole. `quick` uses `quick_model`."""
    request = {**_around(system, schema), "max_tokens": max_tokens, "messages": [{"role": "user", "content": content}]}
    if quick:
        request["model"] = quick_model()
    response = (client().beta.messages.create(**request, **FALLBACK) if fallback else client().messages.create(**request))
    if not read_cut_off and response.stop_reason in ("refusal", "max_tokens"):
        log.warning("the AI stopped early: %s", response.stop_reason)
        return None
    raw = next((b.text for b in response.content if b.type == "text"), None)
    return json.loads(raw) if raw else None


def text_of(response) -> str:
    return "".join(b.text for b in response.content if b.type == "text").strip()


def jpeg_block(jpeg: bytes) -> dict:
    """A photo, as part of a question's content."""
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.b64encode(jpeg).decode()}}


def explain(e: Exception) -> str:
    """A failed AI call, in words the person can act on."""
    from . import claude_code, openai_compat

    if isinstance(e, claude_code.SignedOut):
        return "Claude Code isn't signed in on this computer. Run claude in Terminal to sign in."
    if isinstance(e, claude_code.Error):
        return f"Claude Code couldn't answer: {e}"
    if isinstance(e, openai_compat.Error):
        who = provider().name
        if isinstance(e, openai_compat.AuthenticationError):
            return f"{who} didn't accept the API key. Check it in Settings → Connections."
        if isinstance(e, openai_compat.RateLimitError):
            return f"{who} is busy or out of credit. Try again in a minute."
        if isinstance(e, openai_compat.InternalServerError):
            return f"{who} had a problem. Try again in a minute."
        if isinstance(e, openai_compat.APIConnectionError):
            return f"Couldn't reach {who}. Check the connection and try again."
        if isinstance(e, openai_compat.NotFoundError):
            return f"{who} doesn't have the model {model()}. Pick another in Settings → Connections."
        return f"{who} couldn't answer: {e}"
    import anthropic

    if isinstance(e, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return "Claude didn't accept the API key. Check it in Settings → Connections, or ANTHROPIC_API_KEY."
    if isinstance(e, anthropic.RateLimitError | anthropic.InternalServerError):
        return "Claude is busy. Try again in a minute."
    if isinstance(e, anthropic.APIConnectionError):
        return "Couldn't reach Claude. Check the connection and try again."
    return "Couldn't get an answer. Try again."
