"""What becomes of an AI answer that stops early."""

from types import SimpleNamespace

import pytest

from app import ai


@pytest.fixture
def answer(monkeypatch):
    def set_answer(text: str, stop_reason: str) -> None:
        response = SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop_reason)
        messages = SimpleNamespace(create=lambda **kw: response)
        monkeypatch.setattr(ai, "client", lambda: SimpleNamespace(messages=messages, beta=SimpleNamespace(messages=messages)))

    monkeypatch.setattr(ai, "model", lambda: "test-model")
    return set_answer


def ask(**kw):
    return ai.ask_json(system="s", content="c", schema={}, max_tokens=10, **kw)


def test_an_answer_cut_off_is_no_answer(answer):
    answer('{"a": 1}', "max_tokens")
    assert ask() is None
    answer('{"a": 1}', "end_turn")
    assert ask() == {"a": 1}


def test_a_caller_can_read_what_there_is_of_it(answer):
    answer('{"a": 1}', "max_tokens")
    assert ask(read_cut_off=True) == {"a": 1}
    answer('{"a": ', "max_tokens")
    with pytest.raises(ValueError):
        ask(read_cut_off=True)
