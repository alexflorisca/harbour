"""Claude through Claude Code, against a stand-in `claude` that answers the way the real one does."""

import json
import os
import stat
import sys

import pytest

FAKE = r'''#!{python}
import json, os, sys
args = sys.argv[1:]
state = json.load(open(os.environ["FAKE_CLAUDE_STATE"]))
if args[:2] == ["auth", "status"]:
    print(json.dumps({{"loggedIn": state["signed_in"], "authMethod": "claude.ai", "subscriptionType": "max", "planTier": "max_20x"}}))
    sys.exit(0 if state["signed_in"] else 1)
with open(os.environ["FAKE_CLAUDE_LOG"] + ".started", "a") as started:
    started.write("x")
line = json.loads(sys.stdin.readline())
with open(os.environ["FAKE_CLAUDE_LOG"], "a") as log:
    log.write(json.dumps({{"args": args, "message": line, "cwd": os.getcwd()}}) + "\n")
if not state["signed_in"]:
    print(json.dumps({{"type": "result", "is_error": True, "result": "Not logged in · Please run /login"}}))
    sys.exit(1)
print(json.dumps({{"type": "system", "subtype": "init"}}))
result = {{"type": "result", "is_error": False, "result": state.get("says", "Hello there"), "stop_reason": "end_turn"}}
if "--json-schema" in args:
    result["structured_output"] = {{"headline": "All quiet", "points": []}}
print(json.dumps(result))
'''


@pytest.fixture
def claude(tmp_path, monkeypatch):
    from app import claude_code
    from app.config import get_settings
    from app.db import init_db

    for key, value in {"HARBOUR_DATA_DIR": str(tmp_path / "data"), "HARBOUR_AI": "auto", "HARBOUR_APP_TOKEN": "",
                       "HARBOUR_STORAGE_BACKEND": "local", "HARBOUR_AUTO_TITLES": "off"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    get_settings.cache_clear()
    init_db()
    path = tmp_path / "claude"
    path.write_text(FAKE.format(python=sys.executable), encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    if os.name == "nt":  # Which doesn't run a script by its first line.
        script, path = path, tmp_path / "claude.cmd"
        path.write_text(f'@"{sys.executable}" "{script}" %*')
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"signed_in": True}))
    log = tmp_path / "log.jsonl"
    monkeypatch.setenv("HARBOUR_CLAUDE_CODE", str(path))
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(state))
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    claude_code.forget_status()

    class Fake:
        def sign(self, signed_in):
            state.write_text(json.dumps({"signed_in": signed_in}))
            claude_code.forget_status()

        def says(self, words):
            state.write_text(json.dumps({"signed_in": True, "says": words}))

        def calls(self):
            return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []

        def starts(self):
            started = tmp_path / "log.jsonl.started"
            return len(started.read_text()) if started.exists() else 0

    yield Fake()
    claude_code.forget_ready()
    claude_code.forget_status()
    get_settings.cache_clear()


def test_off_until_turned_on_and_signed_in(claude):
    from app import ai, claude_code

    ai._has_credentials.cache_clear()
    assert not claude_code.enabled()
    claude_code.set_enabled(True)
    assert ai.available()
    claude.sign(False)
    # Signed out means Harbour's own versions, not an API key.
    assert not ai.available()


def test_answers_like_the_sdk(claude):
    from app import ai, claude_code

    claude_code.set_enabled(True)
    client = ai.client()
    reply = client.messages.create(model="claude-opus-5-5", max_tokens=100, system="Be brief.",
                                   messages=[{"role": "user", "content": "Hi"}])
    assert reply.content[0].text == "Hello there" and reply.stop_reason == "end_turn"

    schema = {"type": "object", "properties": {"headline": {"type": "string"}}}
    reply = client.beta.messages.create(
        model="claude-opus-5-5", max_tokens=100, system="Summarise.", betas=["x"], fallbacks="default",
        messages=[{"role": "user", "content": "one"}, {"role": "assistant", "content": "two"},
                  {"role": "user", "content": [{"type": "text", "text": "three"}]}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}})
    assert json.loads(reply.content[0].text) == {"headline": "All quiet", "points": []}

    with client.beta.messages.stream(model="claude-opus-5-5", max_tokens=10, system="s",
                                     messages=[{"role": "user", "content": "Hi"}]) as stream:
        assert "".join(stream.text_stream) == "Hello there"

    calls = claude.calls()
    args = calls[1]["args"]
    assert args[:2] == ["-p", "--input-format"] and "--bare" not in args
    assert args[args.index("--tools") + 1] == "" and json.loads(args[args.index("--json-schema") + 1]) == schema
    assert args[args.index("--effort") + 1] == "low"
    blocks = calls[1]["message"]["message"]["content"]
    assert "<earlier_conversation>" in blocks[0]["text"] and blocks[-1]["text"] == "three"
    assert os.path.basename(calls[0]["cwd"]).startswith("harbour-claude-")


def test_signed_out_says_how_to_sign_in(claude):
    from app import ai, claude_code

    claude_code.set_enabled(True)
    claude.sign(False)
    with pytest.raises(claude_code.SignedOut) as e:
        ai.client().messages.create(model="m", max_tokens=1, system="s",
                                           messages=[{"role": "user", "content": "x"}])
    assert "Run claude in Terminal" in ai.explain(e.value)


def test_settings_show_and_change_it(claude):
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    assert client.get("/api/settings").json()["claude_code"]["enabled"] is False
    on = client.put("/api/settings/claude-code", json={"on": True}).json()
    assert on == {"enabled": True, "installed": True, "signed_in": True, "plan": "Ultra", "error": None}
    assert client.get("/api/settings").json()["ai"] is True
    claude.sign(False)
    assert client.get("/api/settings").json()["claude_code"]["signed_in"] is False


def test_plans_go_by_their_current_names():
    from app.claude_code import plan_name

    assert plan_name({"subscriptionType": "max", "planTier": "max_20x"}) == "Ultra"
    assert plan_name({"subscriptionType": "max", "planTier": "max_5x"}) == "Max"
    assert plan_name({"subscriptionType": "pro"}) == "Pro"
    assert plan_name({"subscriptionType": "something_new"}) == "Something New"
    assert plan_name({}) is None


def test_one_started_ahead_answers_the_question_it_was_started_for(claude):
    from app import ai, claude_code

    claude_code.set_enabled(True)
    asked = {"system": "Be brief", "schema": {"type": "object", "properties": {"headline": {"type": "string"}}, "required": ["headline"]}}
    ai.expect_quick(**asked)
    ai.expect_quick(**asked)
    waiting = claude_code._ready
    claude.says('Here it is: {"headline": "Short"}')
    assert ai.ask_quick(**asked, content="Hello", max_tokens=100) == {"headline": "Short"}
    assert "claude-sonnet-5-6" in claude.calls()[-1]["args"]
    assert claude.starts() == 1
    assert claude_code._ready is None
    assert not waiting.waiting()
    # Anything else starts its own, and leaves the one waiting alone.
    ai.expect_quick(**asked)
    ai.ask_quick(system="Be long", schema=asked["schema"], content="Hello", max_tokens=100)
    assert claude_code._ready.waiting()
    assert claude.calls()[-1]["args"][claude.calls()[-1]["args"].index("--system-prompt") + 1].startswith("Be long")


def test_one_that_stopped_while_waiting_is_replaced(claude):
    from app import ai, claude_code

    claude_code.set_enabled(True)
    asked = {"system": "Be brief", "schema": {"type": "object", "properties": {"headline": {"type": "string"}}, "required": ["headline"]}}
    ai.expect_quick(**asked)
    claude_code._ready._process.kill()
    claude_code._ready._process.wait()
    assert ai.ask_quick(**asked, content="Hello", max_tokens=100)
    ai.expect_quick(**asked)
    claude_code._let_go(claude_code._ready)
    assert claude_code._ready is None


def test_a_quick_answer_that_makes_no_sense_is_asked_for_again_with_a_schema(claude):
    from app import ai, claude_code

    claude_code.set_enabled(True)
    asked = {"system": "Be brief", "schema": {"type": "object", "properties": {"headline": {"type": "string"}}, "required": ["headline"]}, "content": "Hello", "max_tokens": 100}
    for odd in ("I can't say", '{"points": 1}', '{"headline": ""}', "{not json}"):
        claude.says(odd)
        assert ai.ask_quick(**asked)["headline"] == "All quiet"
        assert "--json-schema" in claude.calls()[-1]["args"]
    # A model they chose is used for this too.
    ai.set_model("claude_code", "claude-opus-5-6")
    claude.says('{"headline": "Hi"}')
    ai.ask_quick(**asked)
    assert "claude-opus-5-6" in claude.calls()[-1]["args"]


def test_quick_add_takes_an_answer_with_only_the_fields_that_apply(claude):
    from app import claude_code, typed

    claude_code.set_enabled(True)
    for said, kinds, question in (('{"actions": [{"kind": "note", "text": "Look after the ferns"}]}', ["note"], False),
                                  ('{"question": true}', [], True)):
        typed.expect()
        claude.says(said)
        found = typed.plan("the ferns want looking after")
        assert ([a["type"] for a in found["actions"]], found["question"]) == (kinds, question)
        assert "--json-schema" not in claude.calls()[-1]["args"]


def test_an_answer_that_never_comes_is_given_up_on(claude, monkeypatch, tmp_path):
    from app import claude_code

    slow = tmp_path / "slow"
    slow.write_text(f"#!{sys.executable}\nimport time; time.sleep(60)")
    slow.chmod(0o755)
    if os.name == "nt":
        pytest.skip("a script isn't run by its first line there")
    monkeypatch.setenv("HARBOUR_CLAUDE_CODE", str(slow))
    monkeypatch.setattr(claude_code, "TIMEOUT", 0.3)
    with pytest.raises(claude_code.Error, match="too long"):
        claude_code.run(model="m", system="s", messages=[{"role": "user", "content": "Hello"}])
