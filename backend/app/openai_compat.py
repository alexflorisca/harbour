"""ChatGPT, Gemini, Grok, Mistral, DeepSeek, Ollama and others, through the OpenAI-compatible chat completions API
that each of them offers.

`Client` answers the calls Harbour makes on the Anthropic SDK (`messages.create`, `beta.messages.create` and
`beta.messages.stream`), translating Claude's request and answer shapes, so callers don't need to know which AI is
in use. Plain httpx: no SDK per provider.
"""

import json
import logging
import re
from types import SimpleNamespace

import httpx

from .public import PublicTransport

log = logging.getLogger(__name__)

TIMEOUT = 120


class Error(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


# Named as the Anthropic SDK names them: the worker retries these later by name.
class AuthenticationError(Error):
    pass


class RateLimitError(Error):
    pass


class InternalServerError(Error):
    pass


class APIConnectionError(Error):
    pass


class NotFoundError(Error):
    pass


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content if b.get("type") == "text")


def _content(content):
    """Claude's content blocks as OpenAI's: text as text, base64 images as data URLs."""
    if isinstance(content, str):
        return content
    if all(b.get("type") == "text" for b in content):
        return _text(content)
    parts = []
    for b in content:
        if b.get("type") == "text":
            parts.append({"type": "text", "text": b["text"]})
        elif b.get("type") == "image" and b.get("source", {}).get("type") == "base64":
            src = b["source"]
            parts.append({"type": "image_url", "image_url": {"url": f"data:{src['media_type']};base64,{src['data']}"}})
    return parts


def request_body(provider, *, model: str, system="", messages: list[dict], max_tokens: int = 4000,
                 output_config: dict | None = None, **_ignored) -> dict:
    """The chat completions request for a call written against the Anthropic SDK. Claude-only options (betas,
    fallbacks) are left out."""
    system = system if isinstance(system, str) else _text(system)
    output_config = output_config or {}
    schema = (output_config.get("format") or {}).get("schema")
    body: dict = {"model": model, provider.max_tokens_field: max_tokens}
    if schema and provider.schema == "strict":
        body["response_format"] = {"type": "json_schema",
                                   "json_schema": {"name": "answer", "schema": schema, "strict": True}}
    elif schema:
        body["response_format"] = {"type": "json_object"}
        system = (f"{system}\n\nReply with only a JSON object, no other text, that follows this JSON Schema:\n"
                  f"{json.dumps(schema)}").strip()
    if provider.effort and output_config.get("effort"):
        body["reasoning_effort"] = output_config["effort"]
    chat = [{"role": "system", "content": system}] if system else []
    chat += [{"role": m["role"], "content": _content(m["content"]) if m["role"] == "user" else _text(m["content"])}
             for m in messages]
    body["messages"] = chat
    return body


FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


def _clean_json(text: str) -> str:
    """Some models wrap JSON in a code fence even when asked not to."""
    found = FENCE.match(text)
    return found.group(1) if found else text


def _message(text: str, finish: str | None, refused: bool, wants_json: bool):
    if wants_json:
        text = _clean_json(text)
    stop = "refusal" if refused or finish == "content_filter" else "max_tokens" if finish == "length" else "end_turn"
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop)


def _raise_for(response: httpx.Response, name: str) -> None:
    if response.status_code < 400:
        return
    try:
        found = response.json()
        error = found[0] if isinstance(found, list) else found
        error = error.get("error", error)
        detail = error.get("message") if isinstance(error, dict) else str(error)
    except ValueError:
        detail = response.text
    detail = (detail or response.reason_phrase or "").strip()[:300]
    status = response.status_code
    kind = (AuthenticationError if status in (401, 403) else RateLimitError if status == 429
            else NotFoundError if status == 404 else InternalServerError if status >= 500 else Error)
    raise kind(f"{name}: {detail}" if detail else name, status)


class _Messages:
    def __init__(self, owner: "Client") -> None:
        self._owner = owner

    def create(self, **kwargs):
        return self._owner.create(**kwargs)

    def stream(self, **kwargs):
        return _Stream(self._owner, kwargs)


class _Stream:
    def __init__(self, owner: "Client", kwargs: dict) -> None:
        self._owner = owner
        self._kwargs = kwargs
        self._parts: list[str] = []
        self._finish = None
        self._refused = False
        self._response = None
        self._context = None

    def __enter__(self):
        body = self._owner.body(self._kwargs)
        body["stream"] = True
        self._context = self._owner.http().stream("POST", self._owner.url, json=body, headers=self._owner.headers())
        try:
            self._response = self._context.__enter__()
        except httpx.TransportError as e:
            raise APIConnectionError(f"Couldn't reach {self._owner.provider.name}: {e}") from e
        if self._response.status_code >= 400:
            self._response.read()
            try:
                _raise_for(self._response, self._owner.provider.name)
            finally:
                self._context.__exit__(None, None, None)
        return self

    def __exit__(self, *exc) -> None:
        if self._context:
            self._context.__exit__(*exc)

    @property
    def text_stream(self):
        try:
            for line in self._response.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except ValueError:
                    continue
                if event.get("error"):
                    raise Error(f"{self._owner.provider.name}: {event['error'].get('message', event['error'])}")
                for choice in event.get("choices") or []:
                    delta = choice.get("delta") or {}
                    if delta.get("refusal"):
                        self._refused = True
                    text = delta.get("content")
                    if text:
                        self._parts.append(text)
                        yield text
                    if choice.get("finish_reason"):
                        self._finish = choice["finish_reason"]
        except httpx.TransportError as e:
            raise APIConnectionError(f"Lost the connection to {self._owner.provider.name}: {e}") from e

    def get_final_message(self):
        if self._finish is None and not self._parts:
            for _ in self.text_stream:
                pass
        return _message("".join(self._parts), self._finish, self._refused, False)


class Client:
    def __init__(self, provider, base_url: str, key: str | None, public_only: bool = False) -> None:
        self.provider = provider
        self.url = f"{base_url.rstrip('/')}/chat/completions"
        self._base = base_url.rstrip("/")
        self._key = key
        self._public_only = public_only
        self.messages = _Messages(self)
        self.beta = SimpleNamespace(messages=_Messages(self))

    def headers(self) -> dict:
        h = {**self.provider.extra_headers}
        if self._key:
            h["Authorization"] = f"Bearer {self._key}"
        return h

    def http(self) -> httpx.Client:
        if self._public_only:
            return httpx.Client(timeout=TIMEOUT, transport=PublicTransport(), trust_env=False)
        return httpx.Client(timeout=TIMEOUT)

    def body(self, kwargs: dict) -> dict:
        return request_body(self.provider, **kwargs)

    def create(self, **kwargs):
        wants_json = bool(((kwargs.get("output_config") or {}).get("format") or {}).get("schema"))
        body = self.body(kwargs)
        try:
            with self.http() as http:
                response = http.post(self.url, json=body, headers=self.headers())
        except httpx.TransportError as e:
            raise APIConnectionError(f"Couldn't reach {self.provider.name}: {e}") from e
        _raise_for(response, self.provider.name)
        found = response.json()
        choice = (found.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        text = message.get("content") or ""
        if isinstance(text, list):  # a few providers answer in parts
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        return _message(text, choice.get("finish_reason"), bool(message.get("refusal")), wants_json)

    def models(self) -> list[str]:
        """The models this key can use, as the provider lists them."""
        try:
            with self.http() as http:
                response = http.get(f"{self._base}/models", headers=self.headers(), timeout=20)
        except httpx.TransportError as e:
            raise APIConnectionError(f"Couldn't reach {self.provider.name}: {e}") from e
        _raise_for(response, self.provider.name)
        found = response.json()
        rows = found.get("data", found.get("models", [])) if isinstance(found, dict) else found
        names = [r.get("id") or r.get("name") for r in rows if isinstance(r, dict)]
        # Gemini names its models "models/gemini-...", and takes them without the prefix.
        return sorted({n.removeprefix("models/") for n in names if n})
