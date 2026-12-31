"""ChatGPT, Gemini and the other providers, against a stand-in OpenAI-compatible API."""

import json

import httpx
import pytest


@pytest.fixture
def setup(tmp_path, monkeypatch):
    from app.config import get_settings
    from app.db import init_db

    for key, value in {"HARBOUR_DATA_DIR": str(tmp_path / "data"), "HARBOUR_AI": "auto", "HARBOUR_APP_TOKEN": "",
                       "HARBOUR_STORAGE_BACKEND": "local", "HARBOUR_AUTO_TITLES": "off"}.items():
        monkeypatch.setenv(key, value)
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "DEEPSEEK_API_KEY",
                "HARBOUR_AI_PROVIDER"):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    init_db()
    yield
    get_settings.cache_clear()


@pytest.fixture
def api(monkeypatch):
    """Answers chat completions the way OpenAI does, and keeps each request."""
    from app import openai_compat

    seen: list[dict] = []
    reply = {"text": "Hello there", "status": 200, "stream": ["Hel", "lo"]}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "models/gemini-4-hydrogen"}, {"id": "gpt-6.2-sol"}]})
        body = json.loads(request.content)
        seen.append({"url": str(request.url), "auth": request.headers.get("authorization"), "body": body})
        if reply["status"] != 200:
            return httpx.Response(reply["status"], json={"error": {"message": "Incorrect API key provided"}})
        if body.get("stream"):
            chunks = [{"choices": [{"delta": {"content": t}, "finish_reason": None}]} for t in reply["stream"]]
            chunks.append({"choices": [{"delta": {}, "finish_reason": "stop"}]})
            text = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
            return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": reply["text"]},
                                                      "finish_reason": "stop"}]})

    monkeypatch.setattr(openai_compat.Client, "http",
                        lambda self: httpx.Client(transport=httpx.MockTransport(handle), timeout=5))

    class Api:
        requests = seen
        answer = reply

    return Api()


def test_claude_until_another_is_chosen(setup, monkeypatch):
    from app import ai

    ai._has_credentials.cache_clear()
    monkeypatch.setattr(ai, "_has_credentials", lambda: False)
    assert ai.provider_id() == "claude"
    assert not ai.available()
    ai.set_provider("openai")
    assert not ai.available()  # no key yet
    ai.set_api_key("openai", "sk-test-1234567890")
    assert ai.available()
    assert ai.model() == "gpt-6.2-sol"
    ai.set_model("openai", "gpt-6.1-terra")
    assert ai.model() == "gpt-6.1-terra"


def test_key_from_the_environment(setup, monkeypatch):
    from app import ai

    monkeypatch.setenv("HARBOUR_AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    assert ai.provider_id() == "gemini"
    assert ai.available()
    assert ai.name() == "Gemini"


def test_structured_answer_from_chatgpt(setup, api):
    from app import ai, organise

    ai.set_provider("openai")
    ai.set_api_key("openai", "sk-test-1234567890")
    api.answer["text"] = json.dumps({"title": "Gas bill", "summary": "s", "notebook": None,
                                     "dates": []})
    found = organise.suggest("", "Your gas bill is due", ["Home"])
    assert found["title"] == "Gas bill"
    sent = api.requests[-1]
    assert sent["url"] == "https://api.openai.com/v1/chat/completions"
    assert sent["auth"] == "Bearer sk-test-1234567890"
    body = sent["body"]
    assert body["model"] == "gpt-6.2-sol"
    assert body["max_completion_tokens"] == 4000
    assert body["reasoning_effort"] == "low"
    assert body["response_format"]["type"] == "json_schema"
    assert body["messages"][0]["role"] == "system"
    assert "betas" not in body and "fallbacks" not in body


def test_json_without_a_schema_and_fences_removed(setup, api):
    from app import ai, organise

    ai.set_provider("deepseek")
    ai.set_api_key("deepseek", "ds-key-12345678")
    api.answer["text"] = '```json\n{"title": "T", "summary": "", "notebook": null, "dates": []}\n```'
    assert organise.suggest("", "text", [])["title"] == "T"
    body = api.requests[-1]["body"]
    assert body["response_format"] == {"type": "json_object"}
    assert "JSON Schema" in body["messages"][0]["content"]
    assert not ai.sees()  # DeepSeek can't read photos


def test_images_go_as_data_urls(setup, api):
    from app import ai

    ai.set_provider("gemini")
    ai.set_api_key("gemini", "g-key-12345678")
    ai.client().messages.create(model="gemini-4-hydrogen", max_tokens=10, system="s", messages=[
        {"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "AAAA"}},
            {"type": "text", "text": "What is this?"}]}])
    sent = api.requests[-1]
    assert sent["url"].startswith("https://generativelanguage.googleapis.com/v1beta/openai/")
    parts = sent["body"]["messages"][1]["content"]
    assert parts[0] == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AAAA"}}
    assert parts[1] == {"type": "text", "text": "What is this?"}


def test_streaming(setup, api):
    from app import ai

    ai.set_provider("openai")
    ai.set_api_key("openai", "sk-test-1234567890")
    with ai.client().beta.messages.stream(model="m", max_tokens=10, system="s",
                                                 messages=[{"role": "user", "content": "hi"}]) as stream:
        assert list(stream.text_stream) == ["Hel", "lo"]
        final = stream.get_final_message()
    assert final.content[0].text == "Hello"
    assert final.stop_reason == "end_turn"


def test_a_bad_key_says_so(setup, api):
    from app import ai, openai_compat

    ai.set_provider("openai")
    ai.set_api_key("openai", "sk-wrong-12345678")
    api.answer["status"] = 401
    with pytest.raises(openai_compat.AuthenticationError) as e:
        ai.client().messages.create(model="m", max_tokens=10, system="s",
                                           messages=[{"role": "user", "content": "hi"}])
    assert "didn't accept the API key" in ai.explain(e.value)


def test_settings_choose_and_never_show_the_key(setup, api):
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    got = client.put("/api/settings/ai", json={"provider": "openai", "api_key": "sk-secret-abcdef123456"}).json()
    assert got["provider"] == "openai"
    openai = next(p for p in got["providers"] if p["id"] == "openai")
    assert openai["has_key"] and openai["key_hint"] == "…3456"
    assert "sk-secret-abcdef123456" not in json.dumps(got)
    caps = client.get("/api/settings").json()
    assert caps["ai"] and caps["ai_provider"] == "openai" and caps["ai_name"] == "ChatGPT"
    assert client.get("/api/settings/ai/models", params={"provider": "gemini"}).json()["models"] == [
        "gemini-4-hydrogen", "gpt-6.2-sol"]
    assert client.post("/api/settings/ai/test").json()["ok"]
    # Removing the key
    got = client.put("/api/settings/ai", json={"provider": "openai", "api_key": ""}).json()
    assert not next(p for p in got["providers"] if p["id"] == "openai")["has_key"]


def test_claude_code_switch_still_works(setup):
    from app import ai, claude_code

    claude_code.set_enabled(True)
    assert ai.provider_id() == "claude_code"
    claude_code.set_enabled(False)
    assert ai.provider_id() == "claude"


def test_old_claude_code_setting_is_kept(setup):
    from app import ai
    from app.db import kv_set

    kv_set("ai_claude_code", "1")
    assert ai.provider_id() == "claude_code"
