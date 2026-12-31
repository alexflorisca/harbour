"""Whether two names are the same shop, clinic or company.

Everyone writes a name their own way: the bank has JOHNLEWIS.COM LEEDS, the receipt John Lewis, the calendar "John Lewis
delivery". There are two questions, and they need different care. `same` holds two names against each other, for when
something else (the amount, the day) says they are about one thing already. `about` looks for a name in a sentence, where
a word in common can be there for any reason, so it asks for more."""

import re
import unicodedata
from functools import lru_cache

# Words that don't say which shop it is.
_COMMON = {"the", "and", "of", "for", "at", "on", "in", "by", "my", "to", "from", "ltd", "limited", "plc", "inc", "llc",
           "co", "com", "uk", "gb", "org", "net", "www", "shop", "store", "stores", "online", "company", "group",
           "services", "card", "payment", "purchase", "cafe", "restaurant", "london", "mail", "email", "info",
           "noreply", "reply", "no", "orders", "order", "receipts", "receipt", "hello", "support", "account", "team",
           # Words and towns that many places share, so on their own they name none of them.
           "coffee", "street", "st", "road", "air", "green", "express", "care", "city", "council", "house", "market", "park",
           "parking", "bar", "pub", "kitchen", "food", "foods", "bristol", "leeds", "manchester", "birmingham", "liverpool",
           "glasgow", "edinburgh", "cardiff", "bath", "york", "sheffield", "newcastle", "nottingham", "oxford", "cambridge",
           "brighton"}
_SHORT_FORMS = {"amzn": "amazon", "amznmktplace": "amazon"}
# Words too common in a sentence to say it is about a place.
_GENERIC = {
    "the", "and", "ltd", "limited", "plc", "llp", "inc", "co", "com", "uk", "www", "services", "service", "group",
    "company", "online", "payment", "payments", "direct", "debit", "card", "booking", "bookings", "appointment",
    "appointments", "your", "with", "for", "from", "receipt", "confirmation", "reminder", "session", "clinic",
    "centre", "center", "studio", "london", "bristol", "manchester", "team", "noreply", "info", "hello", "mail",
}
_LONGEST = 4


@lru_cache(maxsize=20_000)
def _words(text: str) -> tuple[str, ...]:
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch))
    return tuple(_SHORT_FORMS.get(w, w) for w in re.findall(r"[a-z0-9&]+", re.sub(r"['’]", "", plain)))


@lru_cache(maxsize=100_000)
def same(shop: str, payee: str) -> bool:
    """Whether a receipt's shop and a bank's name for who was paid are the same place: "John Lewis" is "JOHNLEWIS.COM
    LEEDS" and "Not On The High Street" is "NOTONTHEHIGHST"."""
    a, b = _naming(shop), _naming(payee)
    if set(a) & set(b):
        return True
    shop, payee = run_together(shop), run_together(payee)
    # Whole names run together, or one word of a name: "RINGO ANYTOWN" is "myringgo.com".
    return any(len(name) >= 5 and name in place
               for names, place in (((shop, _run("".join(a)), *map(_run, a)), payee), ((payee, _run("".join(b)), *map(_run, b)), shop))
               for name in names)


def about(name: str, text: str) -> bool:
    """Whether `text` (an event title, a reminder, a sender) is about the place called `name`: it has two of its words, or
    its only one, or all of it however it is spaced ("BritishGas")."""
    mine = _telling(name)
    if not mine:
        return False
    if len(mine & _telling(text)) >= min(2, len(mine)):
        return True
    whole, there = "".join(_words(name)), _words(text)
    return len(whole) >= 5 and any(whole == "".join(there[i:i + n]) for n in range(1, _LONGEST + 1) for i in range(len(there)))


def whole(name: str) -> str:
    """All of a name that says which shop it is, however it's written, without the numbers a bank adds."""
    return _run("".join(_naming(name)))


def run_together(text: str) -> str:
    return _run("".join(_words(text)))


def _telling(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in _GENERIC}


def _naming(text: str) -> list[str]:
    """The words of a name that say which shop it is."""
    return [w for w in _words(text) if len(w) > 1 and not w.isdigit() and w not in _COMMON]


def _run(text: str) -> str:
    """Doubled letters as one, since banks and shops don't always agree on them."""
    return re.sub(r"(.)\1+", r"\1", text)
