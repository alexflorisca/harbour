"""How fast and how well Claude reads requests to Quick add, for choosing its model and how it is asked.

Asks for made-up things against made-up lists and notes, through Claude Code on this computer, as Quick add does, and marks
each answer against what it should be. Nothing of the library is read or sent, and nothing is saved. From backend/:

    uv run python scripts/quick_add_check.py [MODEL …]

What plain.py reads at once is asked too, as the AI has to agree with it."""

import json
import os
import statistics
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# An empty library, never the real one.
os.environ["HARBOUR_DATA_DIR"] = tempfile.mkdtemp(prefix="harbour-quick-add-")
from app import ai, claude_code, modules, typed
from app.db import init_db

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
    # Harder ones: spelling, several things, corrections, and words that could mislead.
    ("rember to ring the dentst on tusday", [{"kind": "task", "day": day("tue"), "text": "dentist"}]),
    ("add dune, the martian and spirited away to films", [{"kind": "note", "note": 1, "text": w} for w in ("Dune",)]),
    ("lunch with sam friday no wait saturday at half 12", [{"kind": "event", "day": day("sat"), "time": "12:30"}]),
    ("add a note saying call the plumber was a waste of time", [{"kind": "note", "text": "waste of time"}]),
    ("holiday packing: adaptor, swimming things", [{"kind": "note", "note": 7, "text": "adaptor"}]),
    ("the merlot from the corner shop was really good", [{"kind": "note", "text": "merlot"}]),
    ("garden gate is done", [{"kind": "task_done", "task": 3}]),
    ("put the garden gate off until next sunday", [{"kind": "task_move", "task": 3}]),
    ("remind me every weekday at 8 to take my tablets", [{"kind": "task", "repeat": "wd", "time": "08:00", "text": "tablets"}]),
    ("vet for the cat tomorrow at quarter past four", [{"kind": "event", "day": TOMORROW, "time": "16:15"}]),
    ("away in York 12 to 14 feb 2027", [{"kind": "trip", "text": "York", "day": "2027-02-12", "last_day": "2027-02-14"}]),
    ("day off on friday", [{"kind": "event", "day": day("fri"), "text": "off"}]),
    ("guitar yesterday evening", [{"kind": "habit", "name": "Guitar", "day": (TODAY - timedelta(days=1)).isoformat()}]),
    ("lentil soup tomorrow and risotto on sunday", [{"kind": "meal", "name": "Lentil soup", "day": TOMORROW},
                                                     {"kind": "meal", "name": "Mushroom risotto", "day": day("sun")}]),
    ("guests should take their shoes off", [{"kind": "note", "text": "shoes"}]),
    ("work: finish the slides by wednesday, high priority", [{"kind": "task", "list": "Work", "day": day("wed"), "priority": 1}]),
    ("add tomatoes and basil to the garden list", [{"kind": "task", "list": "Garden", "text": w} for w in ("tomato", "basil")]),
    ("how much did the boiler cost", "question"),
    ("what's on this weekend?", "question"),
    ("write to Theo asking if he can send the invoice again", [{"kind": "email", "people": "Theo", "text": "invoice"}]),
    ("Theo's number is 01632 960456", [{"kind": "contact", "phone": "01632 960456"}]),
    ("try the noodle place on Mill Lane", [{"kind": "note", "note": 6, "text": "noodle"}]),
    ("idea: a bench under the apple tree", [{"kind": "note", "text": "bench"}]),
    ("remind me to call the plumber tomorrow at 9 about the tap", [{"kind": "task", "day": TOMORROW, "time": "09:00", "text": "tap"}]),
    ("call mum on friday at 5", [{"kind": "task", "day": day("fri"), "time": "17:00", "text": "mum"}]),
    ("note to self: the bins go out on a wednesday now", [{"kind": "note", "text": "bins"}]),
    ("i need to fix the shelf", [{"kind": "task", "text": "shelf"}]),
    ("schedule a meeting with Sam and Jo tomorrow at 10", [{"kind": "event", "day": TOMORROW, "time": "10:00", "text": "Meeting"}]),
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


def ask(text: str, model: str) -> tuple[dict, float]:
    """The answer, and the seconds from having something to ask, with Claude Code already started as it is while Quick add is open."""
    now = datetime.now()  # noqa: DTZ005
    asking = {**ai._in_words(**typed._asking(kinds())), "model": model}
    content = f"It is {now:%A} {now.date().isoformat()}, {now:%H:%M}.\n\n<theirs>\n{THEIRS}\n</theirs>\n\n<request>\n{text}\n</request>"
    waiting = claude_code._Process(claude_code._command(claude_code.binary(), **asking))
    time.sleep(4)
    start = time.monotonic()
    result, wrong_with_it = waiting.ask(json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": content}]}}))
    took = time.monotonic() - start
    said = str((result or {}).get("result") or wrong_with_it)
    try:
        return json.loads(said[said.index("{"):said.rindex("}") + 1]), took
    except ValueError:
        return {"problem": said[:200]}, took


def main(models: list[str]) -> None:
    init_db()
    for model in models:
        with ThreadPoolExecutor(3) as pool:
            answers = list(pool.map(lambda x, model=model: ask(x[0], model), ASKED))
        problems = [(said, why, answer) for (said, wanted), (answer, _) in zip(ASKED, answers) if (why := wrong(answer, wanted))]
        took = sorted(t for _, t in answers)
        print(f"{model}: {len(ASKED) - len(problems)} of {len(ASKED)} right, median {statistics.median(took):.2f} s, slowest {took[-1]:.2f} s")
        for said, why, answer in problems:
            print("   ", said, "->", why, "| got", json.dumps(answer)[:500])


if __name__ == "__main__":
    main(sys.argv[1:] or [ai.QUICK_CLAUDE])
