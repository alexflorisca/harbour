"""How fast and how well Claude reads requests to Quick add, for choosing its model and how it is asked.

Runs made-up requests against made-up lists and notes, through Claude Code on this computer. Nothing of the library is
read or sent, and nothing is saved. From backend/:

    uv run python scripts/quick_add_check.py time            # where the seconds go, a few requests each way
    uv run python scripts/quick_add_check.py marks MODEL …   # every request, marked against what it should be
"""

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import claude_code, modules, typed

TODAY = date.today()  # noqa: DTZ011


def day(name: str) -> str:
    """The next day of that name after today."""
    n = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].index(name)
    return (TODAY + timedelta(days=(n - TODAY.weekday() - 1) % 7 + 1)).isoformat()


TOMORROW = (TODAY + timedelta(days=1)).isoformat()
THEIRS = """Task lists:
Home
Work
Shopping
Garden

Notes:
1. Films
2. Books to read
3. Gift ideas
4. Garden plans
5. Car
6. Restaurants to try
7. Holiday packing
8. House rules for guests
9. Wine we liked
10. Paint colours

Open tasks:
1. Renew the car insurance (Friday)
2. Book the dentist
3. Fix the garden gate

Names for habit:
Stretching
Read before bed
Guitar

Names for plant:
Boston fern
Peace lily

Names for meal:
Mushroom risotto
Lentil soup"""

# What is typed, and what each action has to have: its kind, and words or values in its fields.
ASKED: list[tuple[str, list[dict]]] = [
    ("add a note to tell me to look after my dog", [{"kind": "note", "text": "dog", "note": 0}]),
    ("add space jam to my list of films to watch", [{"kind": "note", "note": 1, "text": "Space Jam"}]),
    ("lunch with Sam on friday at 1", [{"kind": "event", "day": day("fri"), "time": "13:00", "text": "Lunch"}]),
    ("remind me to call the plumber tomorrow", [{"kind": "task", "day": TOMORROW, "text": "plumber"}]),
    ("add milk, eggs and bread to the shopping list", [{"kind": "task", "list": "Shopping", "text": w} for w in ("milk", "eggs", "bread")]),
    ("email Jo that I'm running ten minutes late", [{"kind": "email", "people": "Jo"}]),
    ("the front door paint is called railings", [{"kind": "note", "text": "railings"}]),
    ("finished booking the dentist", [{"kind": "task_done", "task": 2}]),
    ("move the car insurance to monday", [{"kind": "task_move", "task": 1, "day": day("mon")}]),
    ("did my stretching this morning", [{"kind": "habit", "name": "Stretching"}]),
    ("i watered the peace lily", [{"kind": "plant", "name": "Peace lily"}]),
    ("risotto on wednesday", [{"kind": "meal", "name": "Mushroom risotto", "day": day("wed")}]),
    ("mum would like a new teapot for christmas", [{"kind": "note", "note": 3, "text": "teapot"}]),
    ("dentist tuesday 3.30pm", [{"kind": "event", "day": day("tue"), "time": "15:30"}]),
    ("lisbon from 3 to 7 march 2027", [{"kind": "trip", "text": "Lisbon", "day": "2027-03-03", "last_day": "2027-03-07"}]),
    ("buy a birthday card for Priya by thursday", [{"kind": "task", "day": day("thu"), "text": "card"}]),
    ("new contact Theo Marsh, 01632 960123, works at Orchard Glass", [{"kind": "contact", "company": "Orchard Glass"}]),
    ("start a habit of walking three times a week", [{"kind": "new_habit", "per_week": 3}]),
    ("put the bins out every tuesday evening", [{"kind": "task", "repeat": "1w"}]),
    ("the tyre pressure is 2.4 front and 2.2 back, put it with the car stuff", [{"kind": "note", "note": 5, "text": "2.4"}]),
    ("book club at Ana's on saturday from 7 to 9pm", [{"kind": "event", "day": day("sat"), "time": "19:00", "minutes": 120}]),
    ("add the left hand of darkness to books", [{"kind": "note", "note": 2, "text": "Left Hand of Darkness"}]),
    ("call the bank and pay the window cleaner", [{"kind": "task", "text": "bank"}, {"kind": "task", "text": "window cleaner"}]),
    ("remind me to ask Jo whether friday works for dinner", [{"kind": "task", "text": "Jo"}]),
    ("we need compost for the garden", [{"kind": "task", "text": "compost"}]),
    ("note that the spare key is under the blue pot and remind me to get another cut on monday",
     [{"kind": "note", "text": "blue pot"}, {"kind": "task", "day": day("mon")}]),
    ("i've got a peace lily and a new monstera", [{"kind": "new_plant", "text": "monstera"}]),
    ("urgent: renew my passport", [{"kind": "task", "priority": 1, "text": "passport"}]),
    ("when did we last have the boiler serviced", "question"),
    ("tell Dana the parcel arrived and thank her for the plums", [{"kind": "email", "people": "Dana", "text": "plums"}]),
]


def kinds() -> list:
    return [*typed.KINDS, *(t for m in modules.load() for t in m.typed)]


def wrong(answer: dict, wanted) -> str:
    """What is wrong with an answer, or ""."""
    if wanted == "question":
        return "" if answer.get("question") and not answer.get("actions") else "not taken as a question"
    got = list(answer.get("actions") or [])
    for want in wanted:
        def fits(a: dict, want: dict = want) -> bool:
            for field, value in want.items():
                had = a.get(field, 0 if isinstance(value, int) else "")
                if field in ("text", "name", "people", "list", "company"):
                    if str(value).lower() not in f"{had} {a.get('title', '') if field == 'text' else ''}".lower():
                        return False
                elif (had or type(value)()) != value:
                    return False
            return True
        if (found := next((a for a in got if fits(a)), None)) is None:
            return f"wanted {want}"
        got.remove(found)
    return f"extra {got}" if got else ""


def request(text: str) -> tuple[str, str]:
    now = datetime.now()  # noqa: DTZ005
    about = [f"- task: {typed._TASK}.", f"- note: {typed._NOTE}.", *(f"- {t.kind}: {t.what}." for t in kinds())]
    return (typed.SYSTEM.format(kinds="\n".join(about)),
            f"It is {now:%A} {now.date().isoformat()}, {now:%H:%M}.\n\n<theirs>\n{THEIRS}\n</theirs>\n\n<request>\n{text}\n</request>")


def ask(text: str, *, model: str, effort: str = "low", short: bool = False, schema: bool = True, ready: float = 0, thinking: bool = True) -> dict:
    """Asks once. `short` lets it leave out fields that don't apply; without `schema` it is asked for JSON in words;
    `ready` starts Claude Code that many seconds before there is anything to ask."""
    system, content = request(text)
    wanted = typed._schema(["task", "note", *(t.kind for t in kinds())])
    if short:
        wanted["properties"]["actions"]["items"]["required"] = ["kind"]
        system = system.replace('Every action has every field. Leave the ones that don\'t apply empty: "" for words, 0 for numbers, [] for lists.',
                                "Give an action only the fields that apply, and leave out the rest.")
    if not schema:
        system += f"\n\nAnswer with JSON alone, with nothing before or after it, that follows this schema:\n{json.dumps(wanted)}"
    command = [claude_code.binary(), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--tools", "",
               "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "", "--system-prompt", system, "--model", model]
    if effort:
        command += ["--effort", effort]
    if schema:
        command += ["--json-schema", json.dumps(wanted)]
    env = {**os.environ, **({} if thinking else {"MAX_THINKING_TOKENS": "0"})}
    with tempfile.TemporaryDirectory() as folder:
        p = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", cwd=folder, env=env)
        time.sleep(ready)
        start = time.monotonic()
        p.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": content}]}}) + "\n")
        p.stdin.flush()
        out = {"said": text, "answer": {}, "marks": []}
        for line in p.stdout:
            event = json.loads(line)
            at = round(time.monotonic() - start, 2)
            out["marks"].append(f"{event['type']}@{at}")
            if event["type"] == "result":
                out.update(took=at, turns=event.get("num_turns"), api=round(event.get("duration_api_ms", 0) / 1000, 2),
                           words=event.get("usage", {}).get("output_tokens"), read=event.get("usage", {}).get("input_tokens"))
                found = event.get("structured_output")
                if found is None:
                    raw = str(event.get("result") or "")
                    try:
                        found = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
                    except ValueError:
                        found = {"problem": raw[:200]}
                out["answer"] = found
                break
        p.stdin.close()
        out["closed"] = round(time.monotonic() - start, 2)
        p.kill()
        p.wait()
    return out


NOW = "claude-opus-5-5"
WAYS = {
    "as it is now": {"model": NOW},
    "Claude Code started early": {"model": NOW, "ready": 4},
    "early, short answers": {"model": NOW, "ready": 4, "short": True},
    "early, short, JSON in words": {"model": NOW, "ready": 4, "short": True, "schema": False},
    "early, short, JSON in words, no thinking": {"model": NOW, "ready": 4, "short": True, "schema": False, "thinking": False},
    "the same, Opus 5.6": {"model": "claude-opus-5-6", "ready": 4, "short": True, "schema": False},
    "the same, Sonnet 5.6": {"model": "claude-sonnet-5-6", "ready": 4, "short": True, "schema": False},
    "the same, Haiku 5.5": {"model": "claude-haiku-5-5", "effort": "", "ready": 4, "short": True, "schema": False},
}


def timing() -> None:
    for way, how in WAYS.items():
        rows = [ask(text, **how) for text, _ in ASKED[:4]]
        print(f"{way}: {statistics.median(r.get('took', 99) for r in rows)} s", [r.get("took") for r in rows])
        for r in rows[:2]:
            print("   ", {k: r.get(k) for k in ("turns", "api", "words", "read", "closed", "marks")})


def marks(models: list[str]) -> None:
    ways = {way: how for way, how in WAYS.items() if way in models} or {m: {"model": m, "ready": 4, "short": True, "schema": False} for m in models}
    for way, how in ways.items():
        with ThreadPoolExecutor(3) as pool:
            rows = list(pool.map(lambda x, how=how: ask(x[0], **how), ASKED))
        problems = [(r["said"], w, r["answer"]) for r, (_, wanted) in zip(rows, ASKED) if (w := wrong(r["answer"], wanted))]
        took = sorted(r.get("took", 99) for r in rows)
        print(f"{way}: {len(ASKED) - len(problems)} of {len(ASKED)} right, median {statistics.median(took)} s, slowest {took[-1]} s")
        for said, why, answer in problems:
            print("   ", said, "->", why, "| got", json.dumps(answer)[:400])


if __name__ == "__main__":
    timing() if sys.argv[1:2] == ["time"] else marks(sys.argv[2:])
