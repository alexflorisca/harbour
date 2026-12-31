"""Items saved more than once: the same file uploaded twice, identical notes, or near-identical text."""

import hashlib

from rapidfuzz import fuzz, utils

from . import embeddings, listing
from .config import get_settings
from .db import connect, placeholders, transaction

# Receipts from one shop share a layout and often the same total, so their text alone says nothing about whether
# two are the same purchase. Only the same file saved twice counts for them.
RECEIPT = """(items.source = 'receipt' OR EXISTS (SELECT 1 FROM item_tags it JOIN tags t ON t.id = it.tag_id
              WHERE it.item_id = items.id AND t.name = 'receipt'))"""


def _receipts(ids: list[str]) -> set[str]:
    with connect() as c:
        return {r["id"] for r in c.execute(
            f"SELECT id FROM items WHERE id IN ({placeholders(ids)}) AND {RECEIPT}", ids)}


# Letters and statements from one sender share a template, so they sit close in meaning; only near-identical
# wording (the same page scanned twice, a note pasted twice) counts as a duplicate.
NEAR_TEXT_RATIO = 92
# Web clips and emails from one site share long cookie banners, menus and footers, so two different recipes can be
# 98% the same text. Text that differs at all only counts when the titles agree too.
ALIKE_TITLE_RATIO = 75


def _norm(text: str) -> str:
    return " ".join((text or "").split())


def _alike(a: dict, b: dict) -> str | None:
    """"same" when two items hold the same text, "similar" when it differs by a few words, else None."""
    if a["text"] == b["text"]:
        return "same"
    if fuzz.token_set_ratio(a["title"], b["title"], processor=utils.default_process) < ALIKE_TITLE_RATIO:
        return None
    return "similar" if fuzz.ratio(a["text"][:6000], b["text"][:6000]) >= NEAR_TEXT_RATIO else None


def _exact_pairs() -> list[tuple[str, str, str]]:
    """Items with exactly the same attachments, or notes with the same text. Sharing one file is not enough: emails
    and web clips reuse spacer pixels and logos, so unrelated messages often hold the same tiny image."""
    with connect() as c:
        files = c.execute(
            """SELECT f.sha256 AS h, f.item_id, i.title, i.body_text FROM files f JOIN items i ON i.id = f.item_id
               WHERE f.role = 'original' AND i.trashed_at IS NULL AND i.source NOT IN ('drive', 'gmail')
               ORDER BY i.created_at, f.sha256""").fetchall()
        notes = c.execute(
            f"""SELECT id, title, body_text FROM items WHERE kind = 'note' AND trashed_at IS NULL
               AND source NOT IN ('drive', 'gmail') AND length(trim(body_text)) > 0
               AND NOT EXISTS (SELECT 1 FROM files WHERE item_id = items.id) AND NOT {RECEIPT}
               ORDER BY created_at""").fetchall()
    attached: dict[str, dict] = {}
    for r in files:
        a = attached.setdefault(r["item_id"], {"id": r["item_id"], "hashes": set(), "title": r["title"],
                                               "text": _norm(r["body_text"])})
        a["hashes"].add(r["h"])
    keyed = [("f:" + ",".join(sorted(a.pop("hashes"))), a) for a in attached.values()]
    for r in notes:
        # Normalised once: on a large library this is most of the work.
        text = _norm(r["body_text"])
        keyed.append(("t:" + hashlib.sha256(text.encode()).hexdigest(), {"id": r["id"], "title": r["title"], "text": text}))

    seen: dict[str, list[dict]] = {}
    pairs = []
    for key, item in keyed:
        earlier = seen.setdefault(key, [])
        for first in earlier:
            if how := _alike(first, item):
                pairs.append((first["id"], item["id"], how))
                break
        else:
            earlier.append(item)
    return pairs


def _similar_pairs() -> list[tuple[str, str, str]]:
    candidates = embeddings.similar_pairs(get_settings().duplicate_threshold)
    if not candidates:
        return []
    receipts = _receipts(list({i for a, b, _ in candidates for i in (a, b)}))
    candidates = [p for p in candidates if not receipts & set(p[:2])]
    if not candidates:
        return []
    ids = list({i for a, b, _ in candidates for i in (a, b)})
    with connect() as c:
        found = {r["id"]: {"title": r["title"], "text": _norm(r["x"][:6000])} for r in c.execute(
            f"""SELECT id, title, CASE WHEN body_text != '' THEN body_text ELSE untext(extracted_text) END AS x
                FROM items WHERE id IN ({placeholders(ids)})""", ids)}
    # Same meaning and only a few words apart is near-identical, never the same: the text may differ.
    return [(a, b, "similar") for a, b, _ in candidates
            if a in found and b in found and _alike(found[a], found[b])]


def _dismissed() -> set[tuple[str, str]]:
    with connect() as c:
        return {(r["a"], r["b"]) for r in c.execute("SELECT a, b FROM dup_dismissed")}


def find() -> list[dict]:
    """Groups of likely duplicates, oldest item first in each. Each group says whether its items are identical
    ("same") or only nearly so ("similar")."""
    pairs = _exact_pairs()
    exact = {frozenset(p[:2]) for p in pairs}
    if embeddings.semantic_available():
        pairs += [p for p in _similar_pairs() if frozenset(p[:2]) not in exact]
    dismissed = _dismissed()
    pairs = [p for p in pairs if tuple(sorted(p[:2])) not in dismissed]

    parent: dict[str, str] = {}

    def root(x: str) -> str:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b, _ in pairs:
        parent[root(a)] = root(b)
    groups: dict[str, dict] = {}
    for a, b, how in pairs:
        g = groups.setdefault(root(a), {"ids": set(), "match": "same"})
        g["ids"] |= {a, b}
        if how == "similar":
            g["match"] = "similar"

    out = []
    for g in groups.values():
        rows = sorted(listing.list_by_ids(list(g["ids"])), key=lambda r: r["created_at"])
        if len(rows) > 1:
            out.append({"match": g["match"], "items": rows})
    out.sort(key=lambda g: g["items"][-1]["created_at"], reverse=True)
    return out


def dismiss(ids: list[str]) -> None:
    """Mark every pair among these items as not duplicates, so the group stops showing."""
    ids = sorted(set(ids))
    with transaction() as c:
        c.executemany(
            "INSERT OR IGNORE INTO dup_dismissed (a, b) VALUES (?, ?)",
            [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:]],
        )
