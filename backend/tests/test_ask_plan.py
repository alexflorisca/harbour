"""Ask plans its searches with the AI first: several searches, dates, a calendar period and payments added up."""

import json
from datetime import date
from types import SimpleNamespace

from app import ask, ask_plan, gcal
from test_ask_local import events
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401


class FakeAI:
    """Answers the planning call with `plan` and the answering call with a short streamed answer."""

    def __init__(self, plan):
        self.plan = plan
        self.prompts = []
        self.beta = SimpleNamespace(messages=self)

    def create(self, **kw):
        self.prompts.append(kw["messages"][-1]["content"])
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(self.plan))], stop_reason="end_turn")

    def stream(self, **kw):
        self.prompts.append(kw["messages"][-1]["content"])
        ai = self

        class Stream:
            text_stream = iter(["Done [1]."])

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get_final_message(self):
                return SimpleNamespace(content=[SimpleNamespace(type="text", text="Done [1].")], stop_reason="end_turn")

        ai.streamed = True
        return Stream()


def use(monkeypatch, plan):
    ai = FakeAI(plan)
    monkeypatch.setattr(ask, "mode", lambda: "claude")
    monkeypatch.setattr(ask.ai, "client", lambda: ai)
    monkeypatch.setattr(ask.ai, "model", lambda: "m")
    return ai


def test_a_plan_is_cleaned_up():
    plan = ask_plan.clean({"searches": [{"words": " eczema cream ", "from": "2026-11-01", "to": "nonsense"}, {"words": ""}],
                           "calendar": {"from": "2026-10-01", "to": "2027-06-01"}, "spending": {"words": "", "from": None, "to": None}})
    assert plan["searches"] == [{"words": "eczema cream", "from": date(2026, 11, 1), "to": None}]
    assert plan["calendar"] == {"from": date(2026, 10, 1), "to": date(2027, 1, 1)}
    assert plan["spending"] is None
    assert ask_plan.clean("not a plan") is None
    assert ask_plan.item_query("tesco", date(2026, 11, 1), date(2026, 11, 30)) == "tesco after:2026-10-31 before:2026-12-01"


def test_other_words_from_the_plan_find_what_the_question_misses(client, monkeypatch):
    client.post("/api/items", json={"title": "Hydrocortisone", "body_html": "<p>Use twice a day on the elbows.</p>"})
    ai = use(monkeypatch, {"searches": [{"words": "hydrocortisone", "from": None, "to": None}], "calendar": None, "spending": None})
    got = events(client, "How often does Mia have the steroid cream?")
    kinds = [k for k, _ in got]
    assert kinds[:3] == ["status", "plan", "sources"]
    assert got[1][1] == ["Searched for “hydrocortisone”"]
    assert got[2][1][0]["title"] == "Hydrocortisone"
    assert "twice a day" in ai.prompts[-1]


def test_a_calendar_period_and_payments_added_up(client, monkeypatch):
    monkeypatch.setattr(gcal, "events_between", lambda start, end: [
        {"id": "a", "title": "Zoo with Mia", "all_day": True, "start": "2026-10-27", "end": "2026-10-28", "location": None},
    ])
    monkeypatch.setattr(ask_plan.records, "find", lambda words, **kw: [
        {"kind": "transaction", "id": "t1", "title": "Tesco", "date": "2026-11-03", "amount": -2550, "currency": "GBP", "money": "-£25.50", "score": 1.0},
        {"kind": "transaction", "id": "t2", "title": "Tesco", "date": "2026-11-20", "amount": -1000, "currency": "GBP", "money": "-£10.00", "score": 1.0},
        {"kind": "transaction", "id": "t3", "title": "Tesco", "date": "2026-12-02", "amount": -999, "currency": "GBP", "money": "-£9.99", "score": 1.0},
    ])
    plan = ask_plan.clean({"searches": [], "calendar": {"from": "2026-10-26", "to": "2026-10-30"},
                           "spending": {"words": "tesco", "from": "2026-11-01", "to": "2026-11-30"}})
    sources = ask.gather_sources("what did we do at half term and spend at tesco in november", plan)
    assert sources[0]["kind"] == "calendar" and "2026-10-27: Zoo with Mia" in sources[0]["text"]
    assert sources[1]["kind"] == "spending" and "2 matching transactions" in sources[1]["text"]
    assert "Total: -£35.50" in sources[1]["text"]


def test_without_a_plan_ask_searches_the_question(client, monkeypatch):
    client.post("/api/items", json={"title": "Boiler service", "body_html": "<p>Serviced on 3 March.</p>"})
    ai = use(monkeypatch, None)
    ai.create = lambda **kw: (_ for _ in ()).throw(RuntimeError("down"))
    got = events(client, "When was the boiler serviced?")
    assert [k for k, _ in got][:2] == ["status", "sources"]
    assert got[1][1][0]["title"] == "Boiler service"


def test_planning_is_kept_for_questions_it_helps():
    assert not ask_plan.wanted("When did we stop Mia's steroid cream?", [], 8)
    assert ask_plan.wanted("How much did we spend at Tesco in November?", [], 8)
    assert ask_plan.wanted("What did we do at half term?", [], 8)
    assert ask_plan.wanted("and when is it due?", [{"role": "user", "content": "car insurance"}], 8)
    assert ask_plan.wanted("When did we stop Mia's steroid cream?", [], 1)
