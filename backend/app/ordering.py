"""Orders names the way a person reads them."""

import re
import unicodedata

_NUMBER = re.compile(r"(\d+)")


def by_name(name: str | None) -> tuple:
    """A sort key that ignores case and accents and puts numbers in order: "Notebook 2" before "Notebook 10",
    "apple" beside "Apple", "Ärzte" among the A's. SQLite's ORDER BY compares bytes, so lists are sorted here."""
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", (name or "").casefold()) if not unicodedata.combining(ch))
    return tuple((0, int(p), "") if i % 2 else (1, 0, p) for i, p in enumerate(_NUMBER.split(plain)))
