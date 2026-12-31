"""The words a library's items use and how many items have each, for correcting misspelt searches to words the user
actually has."""

import bisect
import heapq
import itertools
import sqlite3
import threading
import time

from .. import tenant
from ..db import after_commit, connect, transaction
from .words import unpack_words, words_of

VOCAB_TTL = 60


class Vocabulary:
    def __init__(self) -> None:
        self.words: list[str] = []
        self.freq: dict[str, int] = {}
        self.loaded = 0.0
        self.pending: list[tuple[set[str], set[str]]] = []
        self.lock = threading.Lock()

    def _load(self) -> None:
        with connect() as c:
            rows = c.execute("SELECT word, n FROM vocab ORDER BY word").fetchall()
        self.words = [r["word"] for r in rows]
        self.freq = {r["word"]: r["n"] for r in rows}
        self.loaded = time.monotonic()
        self.pending = []

    def apply(self, added: set[str], removed: set[str]) -> None:
        """Queues the change update_words made to the table, for the next search to take in one pass."""
        with self.lock:
            if self.loaded:
                self.pending.append((added, removed))

    def _catch_up(self) -> None:
        """Takes in queued changes. New lists, so a search still reading the old ones isn't disturbed. Reloading
        every VOCAB_TTL corrects any drift."""
        pending, self.pending = self.pending, []
        freq = dict(self.freq)
        new: set[str] = set()
        gone: set[str] = set()
        for added, removed in pending:
            for w in added:
                if w not in freq:
                    new.add(w)
                    gone.discard(w)
                freq[w] = freq.get(w, 0) + 1
            for w in removed:
                if w in freq:
                    freq[w] -= 1
                    if freq[w] <= 0:
                        del freq[w]
                        gone.add(w)
                        new.discard(w)
        words = [w for w in self.words if w not in gone] if gone else self.words
        self.words = list(heapq.merge(words, sorted(new - set(self.words)))) if new else list(words)
        self.freq = freq

    def reset(self) -> None:
        with self.lock:
            self.loaded = 0.0

    def get(self) -> tuple[list[str], dict[str, int]]:
        with self.lock:
            # The clock starts when the computer does, so just after a restart "never loaded" isn't old by itself.
            if not self.loaded or time.monotonic() - self.loaded > VOCAB_TTL:
                self._load()
            elif self.pending:
                self._catch_up()
            return self.words, self.freq

    def refresh_if_grown(self) -> tuple[list[str], dict[str, int]]:
        """Takes in queued changes, then reloads if the word count still differs from the table's. Counting is
        cheap, and catches a change the queue missed, so a typo of something just written still gets corrected."""
        with self.lock:
            if self.pending:
                self._catch_up()
            with connect() as c:
                count = c.execute("SELECT COUNT(*) FROM vocab").fetchone()[0]
            if not self.loaded or count != len(self.words):
                self._load()
            return self.words, self.freq


def vocabulary() -> Vocabulary:
    return tenant.state("vocab", Vocabulary)


def add_words(c: sqlite3.Connection, text: str, live: bool = True) -> None:
    """Record the words in an item so misspelt queries can be corrected to words the user actually has."""
    update_words(c, "", text, live)


def update_words(c: sqlite3.Connection, old: str, new: str, live: bool = True) -> None:
    """Move the vocabulary from an item's old text to its new text, so `n` stays the number of items with each
    word and a typo fixed or deleted stops counting as a real word. With `live`, the loaded copy takes the same
    change once it's committed, rather than being reloaded whole (a tenth of a second on a large library, and
    repeated on every search while a sync is adding mail)."""
    before, after = words_of(old), words_of(new)
    if added := after - before:
        c.executemany(
            "INSERT INTO vocab (word, n) VALUES (?, 1) ON CONFLICT(word) DO UPDATE SET n = n + 1",
            [(w,) for w in added],
        )
    if removed := before - after:
        c.executemany("UPDATE vocab SET n = n - 1 WHERE word = ?", [(w,) for w in removed])
        # By key, not a scan of the whole vocabulary on every edit.
        c.executemany("DELETE FROM vocab WHERE word = ? AND n <= 0", [(w,) for w in removed])
    if (added or removed) and live:
        vocab = vocabulary()
        after_commit(c, lambda: vocab.apply(added, removed))


def rebuild_vocab() -> int:
    """Rebuild the vocabulary from every item's text."""
    with transaction() as c:
        c.execute("DELETE FROM vocab")
        # From the words recorded at indexing, so the counts match what reindexing later adds and removes.
        rows = c.execute("SELECT words FROM item_words").fetchall()
        for r in rows:
            add_words(c, unpack_words(r[0]), live=False)
    vocabulary().reset()
    return len(rows)


def common_word() -> str:
    """A word several items use, or "" when there is none. Reloads the word list if it has aged out."""
    words, freq = vocabulary().get()
    middle = len(words) // 2
    return next((w for w in words[middle:] + words[:middle] if freq[w] >= 3), "")


def unfinished(term: str) -> bool:
    """True when the term looks like the start of a word, as when search runs mid-word: either no item has it as a
    whole word, or only one or two do (often OCR noise) while a word five times as common starts with it."""
    term = term.lower()
    words, freq = vocabulary().get()
    if not known(term, words):
        return False
    if term not in freq:
        return True
    if freq[term] > 2:
        return False
    i = bisect.bisect_right(words, term)
    longer = itertools.takewhile(lambda w: w.startswith(term), words[i:i + 500])
    return max((freq[w] for w in longer), default=0) >= max(5, 5 * freq[term])


def known(term: str, words: list[str]) -> bool:
    """True when some word in the vocabulary starts with this term (search uses prefix matching)."""
    i = bisect.bisect_left(words, term)
    return i < len(words) and words[i].startswith(term)


def prefix_count(term: str, words: list[str], freq: dict[str, int]) -> int:
    """How often the vocabulary has words starting with the term, stopping early once that is clearly common."""
    i = bisect.bisect_left(words, term)
    total = 0
    for w in itertools.islice(words, i, i + 200):
        if not w.startswith(term):
            break
        total += freq.get(w, 0)
        if total > 2:
            break
    return total
