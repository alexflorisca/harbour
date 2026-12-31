"""What a list or search is limited to, as SQL conditions on items, and the columns and sorts every list shares."""

import re
from typing import Any

from ..db import day_starts, placeholders
from .fts import clean_term, is_exclusion
from .query import ParsedQuery

LIVE = "i.trashed_at IS NULL"

ITEM_COLUMNS = """i.id, i.kind, i.title, i.icon, i.summary, i.status, i.pinned, i.notebook_id, i.source,
    i.created_at, i.updated_at, n.name AS notebook_name, df.id AS drive_id, df.mime AS drive_mime,
    df.account AS drive_account,
    gm.thread_id AS gmail_thread, gm.sender AS gmail_sender, gm.account AS gmail_account,
    substr(CASE WHEN i.body_text != '' THEN i.body_text ELSE untext(i.extracted_text) END, 1, 600) AS preview"""
ITEM_JOINS = """LEFT JOIN notebooks n ON n.id = i.notebook_id LEFT JOIN drive_files df ON df.item_id = i.id
    LEFT JOIN gmail_messages gm ON gm.item_id = i.id"""

# For each sort: the ORDER BY when browsing, and the key and direction for sorting search matches.
SORTS = {
    "updated": ("i.updated_at DESC", lambda f: f["updated_at"], True),
    "created": ("i.created_at DESC", lambda f: f["created_at"], True),
    "oldest": ("i.created_at", lambda f: f["created_at"], False),
    "title": ("i.title COLLATE NOCASE, i.updated_at DESC", lambda f: (f["title"] or "").lower(), False),
}

TODO_CONDITIONS = {
    "open": "i.body_html LIKE '%data-checked=\"false\"%'",
    "done": "i.body_html LIKE '%data-checked=\"true\"%'",
    "any": "i.body_html LIKE '%data-type=\"taskItem\"%'",
}
HAS_CONDITIONS = {
    "attachment": "EXISTS (SELECT 1 FROM files f3 WHERE f3.item_id = i.id AND f3.role = 'original')",
    "reminder": "EXISTS (SELECT 1 FROM reminders r WHERE r.item_id = i.id)",
    "task": "EXISTS (SELECT 1 FROM tasks t2 WHERE t2.item_id = i.id)",
    "link": "EXISTS (SELECT 1 FROM links l WHERE l.src = i.id)",
}
IN_INDEX = "(SELECT rowid FROM items_fts WHERE items_fts MATCH ?)"


class Filters:
    """Conditions that all have to hold, with their parameters."""

    def __init__(self, trashed: bool = False) -> None:
        self.trashed = trashed
        self.conditions = ["i.trashed_at IS NOT NULL" if trashed else LIVE]
        self.params: list[Any] = []

    def add(self, condition: str, *params: Any) -> None:
        self.conditions.append(condition)
        self.params.extend(params)

    @property
    def sql(self) -> str:
        return " AND ".join(self.conditions)

    @property
    def none(self) -> bool:
        """Whether every item that isn't in the trash passes."""
        return self.conditions == [LIVE]

    def add_kinds(self, kinds: list[str]) -> None:
        self.add(f"i.kind IN ({placeholders(kinds)})", *kinds)

    def add_tag(self, tag: str) -> None:
        # The tag's items, found from the tag: checking each item for it reads through the whole library.
        self.add("i.id IN (SELECT it.item_id FROM item_tags it JOIN tags t ON t.id = it.tag_id WHERE t.name = ? "
                 "UNION ALL SELECT x.item_id FROM item_auto_tags x JOIN auto_tags a ON a.id = x.tag_id "
                 "WHERE a.name = ? AND x.removed = 0)", tag, tag)

    def add_operators(self, parsed: ParsedQuery) -> None:
        """The operators of a search that have no parameter of their own when listing."""
        if parsed.notebook:
            self.add("n.name = ? COLLATE NOCASE", parsed.notebook)
        if parsed.mime:
            self.add("(EXISTS (SELECT 1 FROM files f2 WHERE f2.item_id = i.id AND f2.mime LIKE ?) OR df.mime LIKE ?)",
                     *[parsed.mime + "%"] * 2)
        if parsed.before:
            self.add("i.created_at < ?", day_starts(parsed.before))
        if parsed.after:
            self.add("i.created_at >= ?", day_starts(parsed.after))
        for word in parsed.title_words:
            self._add_title_word(word)
        if parsed.todo:
            self.add(TODO_CONDITIONS[parsed.todo])
        if parsed.updated_after:
            self.add("i.updated_at >= ?", day_starts(parsed.updated_after))
        if parsed.tagged is not None:
            self.add(("" if parsed.tagged else "NOT ") + "EXISTS (SELECT 1 FROM item_tags it WHERE it.item_id = i.id)")
        for what in parsed.has:
            self.add(HAS_CONDITIONS[what])
        for tag in parsed.exclude_tags:
            self.add("NOT EXISTS (SELECT 1 FROM item_tags it JOIN tags t ON t.id = it.tag_id "
                     "WHERE it.item_id = i.id AND t.name = ?)", tag)
            self.add("NOT EXISTS (SELECT 1 FROM item_auto_tags x JOIN auto_tags a ON a.id = x.tag_id "
                     "WHERE x.item_id = i.id AND a.name = ? AND x.removed = 0)", tag)

    def _add_title_word(self, word: str) -> None:
        # Words starting with it, as elsewhere in search: title:ground finds "Ground rent", not "Background".
        # Trashed items aren't in the keyword index, and a word of only symbols has no words to match.
        cleaned = clean_term(word).replace('"', "")
        if not self.trashed and re.search(r"\w", cleaned):
            self.add(f"i.rowid IN {IN_INDEX}", f'title : "{cleaned}"*')
        else:
            self.add("i.title LIKE ? ESCAPE '\\'", "%" + re.sub(r"([%_\\])", r"\\\1", word) + "%")

    def add_required_words(self, terms: list[str], any_terms: bool) -> None:
        """Exclusions and quoted phrases among a search's terms, which hold for every kind of match, meaning
        matches included."""
        excluded = [w for w in (clean_term(t[1:]) for t in terms if is_exclusion(t)) if w]
        if excluded:
            self.add(f"i.rowid NOT IN {IN_INDEX}", " OR ".join(f'"{w}"' if len(w) < 2 else f'"{w}"*' for w in excluded))
        # A phrase of only punctuation or emoji has no words to require.
        quoted = [t for t in terms if len(t) > 2 and t[0] == t[-1] == '"' and re.search(r"\w", t)]
        if quoted:
            self.add(f"i.rowid IN {IN_INDEX}", (" OR " if any_terms else " AND ").join(quoted))
