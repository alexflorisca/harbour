"""Try ranking ideas on the eval set before changing the code: each variant patches the search for this process only,
and the script prints the same scores as search_eval.py for each, with what moved.

    HARBOUR_DATA_DIR=/path/to/copy .venv/bin/python scripts/search_variants.py [set.json] [variant ...]

With no variants named, runs all of them. Add a variant by writing a function that patches and returns an undo.
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import embeddings, rerank  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import init_db  # noqa: E402
from app.search import ranking  # noqa: E402
from search_eval import found_by_search  # noqa: E402


def _set(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    return lambda: setattr(obj, name, old)


def short_items_unpenalised():
    """The long-item penalty only from ten passages up: it is meant for books, and it also pushed a 7-page scan
    out of the meaning results."""
    def penalty(item_ids):
        _, inverse, counts = np.unique(np.array(item_ids), return_inverse=True, return_counts=True)
        return embeddings.LONG_PENALTY * np.log10(np.maximum(counts[inverse] / 10, 1)).astype(np.float32)
    return _set(embeddings, "_length_penalty", penalty)


def meaning_weight_2():
    """Meaning counts double, not triple, against keywords for descriptive searches."""
    return _set(ranking, "DESCRIBED_WEIGHT", 2.0)


def kept_bonus_x3():
    """Three times the nudge for items that aren't email."""
    real = ranking.kept_bonus
    return _set(ranking, "kept_bonus", lambda c: 3 * real(c))


def email_cap_3():
    """At most three emails in the first five while another kind of item ranks in the first thirty."""
    real = ranking.search

    def capped(*a, **k):
        out = real(*a, **k)
        if k.get("sort") or len(out) < 6:
            return out
        head, rest = out[:5], out[5:30]
        emails = [r for r in head if r.get("source") == "gmail"]
        other = next((r for r in rest if r.get("source") != "gmail"), None)
        if len(emails) > 3 and other:
            last = max(i for i, r in enumerate(head) if r.get("source") == "gmail")
            head.insert(last, other)
            rest.remove(other)
            return head[:5] + [head[5]] + rest + out[30:]
        return out
    return _set(ranking, "search", capped)


VARIANTS = {f.__name__: f for f in (short_items_unpenalised, meaning_weight_2, kept_bonus_x3, email_cap_3)}


def score(cases):
    ranks = []
    for case in cases:
        found = found_by_search(case["q"])
        ranks.append(next((n for n, i in enumerate(found, 1) if i in case["want"]), None))
    n = len(ranks)
    top5 = sum(1 for r in ranks if r and r <= 5)
    mrr = sum(1 / r for r in ranks if r) / n
    return ranks, f"top 5 {top5}/{n}, first {sum(1 for r in ranks if r == 1)}, MRR {mrr:.3f}"


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.endswith(".json")]
    sets = [a for a in sys.argv[1:] if a.endswith(".json")]
    path = Path(sets[0]) if sets else get_settings().data_dir / "search-eval.json"
    cases = json.loads(path.read_text())
    init_db()
    embeddings.warm()
    if rerank.available():
        rerank.warm()
    base, line = score(cases)
    print(f"baseline: {line}")
    names = args or list(VARIANTS)
    combos = [[n] for n in names] + ([names] if len(names) > 1 else [])
    for combo in combos:
        undo = [VARIANTS[n]() for n in combo]
        try:
            ranks, line = score(cases)
        finally:
            for u in reversed(undo):
                u()
        print(f"{' + '.join(combo)}: {line}")
        for case, before, after in zip(cases, base, ranks, strict=True):
            if before != after:
                print(f"  {before or '-'} -> {after or '-'}: {case['q']}")


if __name__ == "__main__":
    main()
