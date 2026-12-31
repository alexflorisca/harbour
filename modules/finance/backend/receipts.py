"""Which receipt belongs to which payment.

A receipt is put with a payment on its own only when the amount is exactly the same (or about the same, in another
currency), the shop is the same place and the days are close. Anything less sure is offered to choose from. What
someone chose (or said isn't right) is kept on the payment and always wins. Everything else is worked out each time, so
a receipt that arrives after the payment, or is corrected later, still finds it.

A payment also says which emails are receipts: one from the shop, that day, with the exact amount in it is about that
payment however it is worded. `find_in_emails` looks for those, for payments still without a receipt.
"""

import json
import logging
import math
import re
import sqlite3
from datetime import date, timedelta
from functools import lru_cache
from urllib.parse import urlencode

from app import place_names
from app.db import connect, kv_get, kv_set, placeholders, transaction
from app.receipt_text import EMAIL_SUBJECT, NOT_PAID_SUBJECT, NOT_RECEIPT_SUBJECT, amounts_in
from app.receipts import for_payment, purchases

from .records import money

log = logging.getLogger(__name__)

# A shop often charges when it sends the order, and banks date a payment a few days late. Always under a week, so one
# weekly class's receipt isn't put with the next week's payment.
DAYS_BEFORE = 2
DAYS_AFTER = 6
# How far apart they can be and still be offered as "Is it one of these?".
LIKELY_DAYS = 14

# Roughly what one of each is worth in pounds, to tell that $26.00 is the £19.45 the bank took. Rates move and cards add
# a fee, so anything within a fifth either way counts; the shop and the days must fit as well.
_WORTH = {"GBP": 1.0, "USD": 0.77, "EUR": 0.86}
_RATE_ROOM = 1.2


def _paid_at(t, shop: str, learned: frozenset[tuple[str, str]] = frozenset()) -> bool:
    """Whether a payment was to this shop, by either of the names the bank gives. `learned` are names of one place that
    look nothing alike: see `_learned`."""
    paid = {t["payee"], t["description"]} - {"", None}
    return any(place_names.same(shop, name) or (place_names.whole(name), place_names.whole(shop)) in learned for name in paid)


def _learned(chosen: list[tuple[sqlite3.Row, dict]]) -> frozenset[tuple[str, str]]:
    """What the person's own choices say about shops the bank calls something else: having given one payment to "K ROE"
    the receipt from "Kim's Pottery", the next ones are put together too, when the amount and the days fit. Taking the
    receipt off again forgets it."""
    pairs = ((place_names.whole(t["payee"] or t["description"]), place_names.whole(r["shop"]))
             for t, r in chosen if not _paid_at(t, r["shop"]))
    return frozenset((payee, shop) for payee, shop in pairs if payee and shop)


def _days_after(t, receipt: dict) -> int | None:
    """How many days after the receipt the payment was; None when the receipt has no date."""
    return (date.fromisoformat(t["day"]) - date.fromisoformat(receipt["day"])).days if receipt["day"] else None


def _same_amount(t, receipt: dict) -> bool:
    return receipt["amount"] == -t["amount"] and receipt["currency"] in ("", t["currency"])


def _off_by(t, receipt: dict) -> float | None:
    """How far a receipt in another currency is from what was paid (0 is spot on), or None if it isn't about that."""
    a, b = _WORTH.get(t["currency"]), _WORTH.get(receipt["currency"])
    if not a or not b or not receipt["amount"] or t["currency"] == receipt["currency"]:
        return None
    off = abs(math.log(receipt["amount"] * b / (abs(t["amount"]) * a)))
    return off if off <= math.log(_RATE_ROOM) else None


def _chosen(c: sqlite3.Connection) -> list[sqlite3.Row]:
    return c.execute("SELECT id, payee, description, receipt_id FROM fin_transactions WHERE receipt_id IS NOT NULL").fetchall()


def _learned_from(c: sqlite3.Connection, receipts: dict[str, dict]) -> frozenset[tuple[str, str]]:
    return _learned([(t, receipts[t["receipt_id"]]) for t in _chosen(c) if t["receipt_id"] in receipts])


def _matches(c: sqlite3.Connection, receipts: list[dict]) -> dict[str, dict]:
    """Every payment that has a receipt, by its id: those chosen by hand, those found in an email with the payment's
    amount, then the closest in days first, and last those in another currency. Each receipt is put with one payment,
    though more can be given it by hand or by an email (an order charged in parts)."""
    by_id = {r["id"]: r for r in receipts}
    chosen = {t["id"]: t["receipt_id"] for t in _chosen(c)}
    learned = _learned_from(c, by_id)
    found = {t: by_id[r] for t, r in chosen.items() if r in by_id}
    refused = {t for t, r in chosen.items() if not r}
    for t in c.execute("SELECT id, receipt_found FROM fin_transactions WHERE receipt_found IS NOT NULL").fetchall():
        if t["id"] not in found and t["id"] not in refused and t["receipt_found"] in by_id:
            found[t["id"]] = by_id[t["receipt_found"]]
    used = {r["id"] for r in found.values()}

    by_amount: dict[int, list[dict]] = {}
    for r in receipts:
        if r["amount"] and r["day"] and r["id"] not in used:
            by_amount.setdefault(-r["amount"], []).append(r)
    rows = c.execute(
        """SELECT t.id, t.day, t.amount, t.currency, t.payee, t.description FROM fin_transactions t
           JOIN fin_accounts a ON a.id = t.account_id
           WHERE a.archived_at IS NULL AND t.amount IN (SELECT value FROM json_each(?))""", (json.dumps([*by_amount]),))
    pairs = []
    for t in rows:
        if t["id"] in found or t["id"] in refused:
            continue
        for r in by_amount[t["amount"]]:
            days = _days_after(t, r)
            if -DAYS_BEFORE <= days <= DAYS_AFTER and _same_amount(t, r) and _paid_at(t, r["shop"], learned):
                pairs.append((0, abs(days), 0, t["day"], t["id"], r["id"]))
    for r in receipts:
        # Payments are nearly all in one currency, so only receipts in another are looked at this way.
        if not r["day"] or not r["amount"] or not r["currency"] or r["id"] in used:
            continue
        day = date.fromisoformat(r["day"])
        for t in c.execute(
                """SELECT t.id, t.day, t.amount, t.currency, t.payee, t.description FROM fin_transactions t
                   JOIN fin_accounts a ON a.id = t.account_id
                   WHERE a.archived_at IS NULL AND t.amount < 0 AND t.day BETWEEN ? AND ? AND t.currency != ?""",
                ((day - timedelta(days=DAYS_BEFORE)).isoformat(), (day + timedelta(days=DAYS_AFTER)).isoformat(),
                 r["currency"])):
            off = _off_by(t, r)
            if t["id"] not in found and t["id"] not in refused and off is not None and _paid_at(t, r["shop"], learned):
                pairs.append((1, abs(_days_after(t, r)), off, t["day"], t["id"], r["id"]))
    for *_, transaction_id, receipt_id in sorted(pairs):
        if transaction_id not in found and receipt_id not in used:
            found[transaction_id] = by_id[receipt_id]
            used.add(receipt_id)
    return found


def attach(transactions: list[dict]) -> list[dict]:
    """The same transactions, each with its `receipt`, or None."""
    if transactions:
        with connect() as c:
            found = _matches(c, purchases(c))
        for t in transactions:
            t["receipt"] = found.get(t["id"])
    return transactions


def paid_by(receipt_id: str) -> list[dict]:
    """The payments a receipt is with, oldest first, for showing on it. Without the amounts, which can be hidden in Money
    and are nearly always the receipt's own."""
    with connect() as c:
        ids = [t for t, r in _matches(c, purchases(c)).items() if r["id"] == receipt_id]
        rows = c.execute(f"""SELECT t.id, t.day, t.payee, t.description, a.name AS account FROM fin_transactions t
                             JOIN fin_accounts a ON a.id = t.account_id
                             WHERE t.id IN ({placeholders(ids)}) AND a.archived_at IS NULL ORDER BY t.day, t.id""", ids).fetchall()
    return [{"text": f"Paid from {r['account']}", "day": r["day"],
             "link": "/money?" + urlencode({"tab": "transactions", "payment": r["id"]})} for r in rows]


def choices(transaction_id: str, q: str = "", limit: int = 20) -> list[dict]:
    """Receipts a payment could be given, the likeliest first. `likely` marks ones worth asking about: around the same
    day, for the same amount or from the same shop, and not already with another payment."""
    with connect() as c:
        t = c.execute("SELECT id, day, amount, currency, payee, description FROM fin_transactions WHERE id = ?",
                      (transaction_id,)).fetchone()
        if not t:
            raise KeyError(transaction_id)
        receipts = purchases(c)
        taken = {r["id"] for r in _matches(c, receipts).values()}
        learned = _learned_from(c, {r["id"]: r for r in receipts})
    words = q.lower().split()
    ranked = []
    for r in receipts:
        text = " ".join([r["title"], r["shop"], r["total"], *r["what"]]).lower()
        if not all(w in text for w in words):
            continue
        days = _days_after(t, r)
        apart = abs(days) if days is not None else 10_000
        place = _paid_at(t, r["shop"], learned)
        amount = _same_amount(t, r) or (place and _off_by(t, r) is not None)
        likely = apart <= LIKELY_DAYS and (amount or place) and r["id"] not in taken
        ranked.append(((not likely, not (amount and place), not amount, apart, r["id"]), {**r, "likely": likely}))
    return [r for _, r in sorted(ranked, key=lambda x: x[0])[:limit]]


def choose(transaction_id: str, receipt_id: str | None) -> None:
    """Say which receipt a payment has: an id, "" for none, or None to have it worked out again."""
    with transaction() as c:
        if receipt_id and receipt_id not in {r["id"] for r in purchases(c)}:
            raise KeyError(receipt_id)
        if not c.execute("UPDATE fin_transactions SET receipt_id = ? WHERE id = ?",
                         (receipt_id, transaction_id)).rowcount:
            raise KeyError(transaction_id)


# ---- Receipts found by what was paid -------------------------------------------------------------------------------

# Money moved, drawn or paid off a card isn't a purchase.
_NOT_PURCHASES = ("transfer", "savings", "cash", "cards", "fees", "income")
# Under a week either way, so a weekly payment isn't given the next week's email.
_EMAIL_DAYS = 6
_LOOK_BACK_DAYS = 60
# Bump when the rules here change, so every payment is looked at again once rather than the recent ones.
VERSION = "1"


def find_in_emails(_item_id: str | None = None, payload: dict | None = None) -> int:
    """Look through the emails around each payment that has no receipt for the one it is about, and make its receipt.
    Returns how many were found."""
    everything = bool((payload or {}).get("full")) or kv_get("finance_receipts_version") != VERSION
    since = "" if everything else (date.today() - timedelta(days=_LOOK_BACK_DAYS)).isoformat()
    with connect() as c:
        receipts = purchases(c)
        matched = _matches(c, receipts)
        learned = _learned_from(c, {r["id"]: r for r in receipts})
        payments = [t for t in c.execute(
            f"""SELECT t.id, t.day, t.amount, t.currency, t.payee, t.description FROM fin_transactions t
                JOIN fin_accounts a ON a.id = t.account_id
                WHERE a.archived_at IS NULL AND t.amount < 0 AND t.receipt_id IS NULL AND t.day >= ?
                  AND t.category NOT IN ({', '.join('?' * len(_NOT_PURCHASES))}) ORDER BY t.day, t.id""",
            (since, *_NOT_PURCHASES)) if t["id"] not in matched]
        # How much of each receipt already given to a payment is still to be paid, for an order charged in parts.
        left = {r["id"]: r["amount"] or 0 for r in matched.values()}
        for t in c.execute("SELECT id, amount FROM fin_transactions").fetchall():
            if t["id"] in matched:
                left[matched[t["id"]]["id"]] += t["amount"]
    found = 0
    # What each email says it is for, read once however many payments are near it.
    amounts: dict[str, set[tuple[int, str]]] = {}
    for t in payments:
        if receipt_id := _find_in_email(t, left, amounts, learned):
            with transaction() as c:
                c.execute("UPDATE fin_transactions SET receipt_found = ? WHERE id = ?", (receipt_id, t["id"]))
                if receipt_id not in left:
                    left[receipt_id] = next((r["amount"] or 0 for r in purchases(c) if r["id"] == receipt_id), 0)
            left[receipt_id] += t["amount"]
            found += 1
    kv_set("finance_receipts_version", VERSION)
    if found:
        log.info("found receipts for %d payments in emails", found)
    return found


def _find_in_email(t: sqlite3.Row, left: dict[str, int], amounts: dict[str, set[tuple[int, str]]],
                   learned: frozenset[tuple[str, str]]) -> str | None:
    for email_id in _emails_about(t, amounts, learned):
        receipt_id = for_payment(email_id, money(-t["amount"], t["currency"]), left.keys())
        if receipt_id and (receipt_id not in left or left[receipt_id] >= -t["amount"]):
            return receipt_id
    return None


@lru_cache(maxsize=50_000)
def _judge(subject: str) -> tuple[bool, bool]:
    """Whether an email's subject says nothing was paid (or it's someone's reply), and whether it says it's a receipt."""
    return (bool(NOT_PAID_SUBJECT.search(subject) or re.match(r"\s*re:", subject, re.I)),
            bool(EMAIL_SUBJECT.search(subject) and not NOT_RECEIPT_SUBJECT.search(subject)))


def _text(c: sqlite3.Connection, item_id: str) -> str:
    return c.execute("SELECT untext(extracted_text) FROM items WHERE id = ?", (item_id,)).fetchone()[0] or ""


def _emails_about(t: sqlite3.Row, amounts: dict[str, set[tuple[int, str]]], learned: frozenset[tuple[str, str]]) -> list[str]:
    """Emails from around the day of a payment, from the same place and with its exact amount in them, best first."""
    day = date.fromisoformat(t["day"])
    ranked = []
    with connect() as c:
        rows = c.execute(
            """SELECT i.id, i.title, g.sender, date(g.sent_at, 'localtime') AS day,
                      (SELECT a.address FROM gmail_addresses a WHERE a.message_id = g.id AND a.role = 'from') AS address
               FROM gmail_messages g JOIN items i ON i.id = g.item_id
               WHERE +i.trashed_at IS NULL AND g.sent_at >= ? AND g.sent_at < ?""",  # + so SQLite goes by the date
            ((day - timedelta(days=_EMAIL_DAYS)).isoformat(), (day + timedelta(days=_EMAIL_DAYS + 1)).isoformat())).fetchall()
        for e in rows:
            not_paid, receipt_like = _judge(e["title"])
            if not_paid:
                continue
            sent_by_shop = _paid_at(t, e["sender"], learned) or _paid_at(t, _domain(e["address"] or ""))
            if not sent_by_shop and not receipt_like:
                continue
            if e["id"] not in amounts:
                amounts[e["id"]] = amounts_in(_text(c, e["id"]))
            if not {(-t["amount"], t["currency"]), (-t["amount"], "")} & amounts[e["id"]]:
                continue
            # Whoever took the payment can send the receipt for the shop, which is then named in it.
            if not sent_by_shop and not _named_in(t, _text(c, e["id"])):
                continue
            apart = abs((date.fromisoformat(e["day"]) - day).days)
            ranked.append((not sent_by_shop, not receipt_like, apart, e["day"], e["id"]))
    return [email_id for *_, email_id in sorted(ranked)]


_ANYONES = re.compile(r"^(?:gmail|googlemail|outlook|hotmail|live|yahoo|icloud|me|aol|btinternet|paypal)\.")


def _domain(address: str) -> str:
    """Where an email came from, without the parts that don't name a shop, or "" for a personal address."""
    host = address.rpartition("@")[2]
    return "" if _ANYONES.match(host) else re.sub(r"\.(?:com|co|uk|org|net|io|gov|ac)\b", " ", host).replace(".", " ")


def _named_in(t: sqlite3.Row, text: str) -> bool:
    """Whether an email gives the payment's shop by its whole name, not just a word of it."""
    said = place_names.run_together(text)
    return any(len(name) >= 6 and name in said for name in (place_names.whole(n) for n in (t["payee"], t["description"])))
