"""Score search and Ask's retrieval against questions with known right answers.

The set is a JSON list of {"q": query, "want": [...]}, kept with the library (it names real things), by default
data/search-eval.json. A wanted thing is an item id, or a record as "<kind>:<id>" (such as "event:6hgm4p…" or
"task:3821…"). Run from backend/, on a copy of the library when comparing changes:

    HARBOUR_DATA_DIR=/path/to/copy .venv/bin/python scripts/search_eval.py [set.json] [--ask [--plan]]
    HARBOUR_DATA_DIR=/path/to/copy .venv/bin/python scripts/search_eval.py --seed [set.json]

Search mode ranks records ahead of items, as the search page shows them. --ask scores the sources Ask would hand
the AI, in their order. --seed adds the searches whose results were opened (search_opens) to the set, wanting the
item opened, without touching cases already there. --ask --plan has the chosen AI plan the searches first, as Ask
does (one AI call per question).

Reports how often a right answer is first, in the top 5 and in the top 10, the mean reciprocal rank, and each
query that missed the top 5.
"""

import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ask, ask_plan, embeddings, listing, records, rerank  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import connect, init_db  # noqa: E402
from app.search.query import parse  # noqa: E402


def found_by_search(q: str) -> list[str]:
    parsed = parse(q)
    # As the search page lists them: the prominent records first.
    found = [] if parsed.has_filters else [f"{r['kind']}:{r['id']}" for r in records.find(parsed.text, most=24, by_date=True)
                                           if records.prominent(r)][:12]
    return found + [i["id"] for i in listing.list_items(q=q, limit=10, latest_mail=True)["items"]]


def found_by_ask(q: str) -> list[str]:
    sources = ask.gather_sources(q)
    # As Ask does: plan only when it is worth it (--always-plan to plan every question).
    if "--plan" in sys.argv and ("--always-plan" in sys.argv or ask_plan.wanted(q, [], len(sources))):
        plan = ask_plan.make(q, [])
        if plan:
            sources = ask.gather_sources(q, plan)
    return [f"{s['kind']}:{s['id']}" if s.get("record") else s["id"] for s in sources]


def seed(path: Path) -> None:
    cases = json.loads(path.read_text()) if path.exists() else []
    have = {c["q"].strip().lower() for c in cases}
    with connect() as c:
        rows = c.execute("SELECT query, item_id FROM search_opens ORDER BY n DESC, opened_at DESC").fetchall()
    added = 0
    for r in rows:
        q = r["query"].strip()
        if len(q) < 3 or q.lower() in have:
            continue
        have.add(q.lower())
        cases.append({"q": q, "want": [r["item_id"]], "from": "opened"})
        added += 1
    path.write_text(json.dumps(cases, indent=1, ensure_ascii=False))
    print(f"added {added} searches; {len(cases)} cases in {path}")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    path = Path(args[0]) if args else get_settings().data_dir / "search-eval.json"
    init_db()
    if "--seed" in sys.argv:
        seed(path)
        return
    cases = json.loads(path.read_text())
    embeddings.warm()
    if rerank.available():
        rerank.warm()
    run = found_by_ask if "--ask" in sys.argv else found_by_search
    ranks, times, misses = [], [], []
    for case in cases:
        start = time.perf_counter()
        found = run(case["q"])
        times.append((time.perf_counter() - start) * 1000)
        rank = next((n for n, i in enumerate(found, 1) if i in case["want"]), None)
        ranks.append(rank)
        if not rank or rank > 5:
            misses.append((case["q"], rank))
    n = len(ranks)
    within = lambda k: sum(1 for r in ranks if r and r <= k)  # noqa: E731
    print(f"{n} queries: first {within(1)}/{n} ({within(1) / n:.0%}), top 5 {within(5)}/{n} ({within(5) / n:.0%}), "
          f"top 10 {within(10)}/{n}, MRR {sum(1 / r for r in ranks if r) / n:.3f}, "
          f"median {statistics.median(times):.0f} ms")
    for q, rank in misses:
        print(f"  {'not found' if not rank else f'at {rank}'}: {q}")


if __name__ == "__main__":
    main()
