"""Ask without Claude: the local model answers from the same sources."""

import json

from app import ask, titles
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


def events(client, question):
    body = client.post("/api/ask", json={"question": question, "history": []}).text
    out = []
    for block in body.strip().split("\n\n"):
        kind, data = block.split("\n", 1)
        out.append((kind.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


def test_the_local_model_answers_when_claude_is_off(client, monkeypatch):
    seen = []

    def fake_stream(messages, max_new_tokens):
        seen.append(messages)
        yield "The boiler was serviced "
        yield "on 3 March."

    monkeypatch.setattr(ask, "mode", lambda: "local")
    monkeypatch.setattr(titles, "generate_stream", fake_stream)
    client.post("/api/items", json={"title": "Boiler service", "body_html": "<p>Boiler serviced on 3 March by Dave.</p>"})

    got = events(client, "When was the boiler serviced?")
    assert got[0][0] == "sources" and got[0][1][0]["title"] == "Boiler service"
    assert "".join(d for k, d in got if k == "text") == "The boiler was serviced on 3 March."
    assert got[-1] == ("done", {"cited": [1], "people": []})
    assert "Boiler serviced on 3 March" in seen[0][-1]["content"]


def test_it_says_so_when_nothing_matches(client, monkeypatch):
    monkeypatch.setattr(ask, "mode", lambda: "local")
    monkeypatch.setattr(titles, "generate_stream", lambda *a, **k: iter(["should not run"]))
    got = events(client, "zebra migration routes")
    assert [k for k, _ in got] == ["sources", "text", "done"]
    assert got[1][1].startswith("I couldn't find")


def test_words_no_source_mentions_are_flagged():
    sources = [{"title": "Cajun chicken pasta", "text": "Cook the pasta for 12 minutes."}]
    assert ask.missing_words("How long do I cook the carbonara pasta?", sources) == ["carbonara"]
