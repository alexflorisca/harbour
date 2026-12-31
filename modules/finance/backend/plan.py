"""The plan, worked out from the transactions so there is little to fill in.

Regular payments (bills, subscriptions, rent, pay) are found by looking for the same merchant at a steady interval
and a steady amount. Payday is the day the largest regular income usually lands. A month runs from one payday to
the next (or the calendar month without one), and what is left to spend in it is

    income − bills for the month − what goals need this month − flexible spending so far.

With a bank account that reports its balance (Starling, open banking), it is worked out from that balance instead:
what is in the everyday (current) accounts now − bills still to come before payday − what goals still need. Spaces
and savings accounts are reserved, so their money never counts as spendable.
"""

from collections import defaultdict
from datetime import date, timedelta

from app import changes
from app.db import connect

from . import categories, ledger
from .regular import merchant_of, occurrences, recurring, shift_month

HISTORY_DAYS = 400
UPCOMING_DAYS = 14
# How many times a month each interval comes round, on average.
PER_MONTH = {"week": 52 / 12, "fortnight": 26 / 12, "month": 1, "year": 1 / 12}


def _rows(since: date) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            """SELECT t.id, t.day, t.amount, t.currency, t.description, t.payee, t.category, t.account_id, t.pending
               FROM fin_transactions t JOIN fin_accounts a ON a.id = t.account_id
               WHERE a.archived_at IS NULL AND t.day >= ? ORDER BY t.day""", (since.isoformat(),)).fetchall()
    return [dict(r) for r in rows]


def main_currency() -> str:
    with connect() as c:
        row = c.execute("SELECT currency, count(*) n FROM fin_accounts WHERE archived_at IS NULL "
                        "GROUP BY currency ORDER BY n DESC LIMIT 1").fetchone()
    return row["currency"] if row else "GBP"


def payday(today: date, regular: list[dict]) -> int | None:
    said = ledger.plan_settings()["payday"]
    if said:
        return int(said)
    pay = [r for r in regular if r["incoming"] and r["every"] == "month" and r["kind"] == "income"]
    if not pay:
        return None
    return date.fromisoformat(max(pay, key=lambda r: r["amount"])["next"]).day


def period(today: date, pay_day: int | None) -> tuple[date, date]:
    """The month the plan covers: from the last payday to the day before the next one."""
    if not pay_day:
        start = today.replace(day=1)
        return start, shift_month(start, 1) - timedelta(days=1)

    def landed(months: int) -> date:
        d = shift_month(today.replace(day=1), months, pay_day)
        # Pay due at a weekend usually lands the Friday before.
        return d - timedelta(days=max(d.weekday() - 4, 0))

    # Pay due on the 1st can land in the last days of the month before, so next month's may already be in.
    this = next(m for m in (1, 0, -1) if landed(m) <= today)
    return landed(this), landed(this + 1) - timedelta(days=1)


def overview(today: date | None = None) -> dict:
    today = today or date.today()
    rows = _rows(today - timedelta(days=HISTORY_DAYS))
    regular = recurring(today, rows)
    settings = ledger.plan_settings()
    pay_day = payday(today, regular)
    start, end = period(today, pay_day)
    currency = main_currency()
    rows = [r for r in rows if r["currency"] == currency]
    in_period = [r for r in rows if start.isoformat() <= r["day"] <= today.isoformat()]

    received = sum(r["amount"] for r in in_period if categories.KIND.get(r["category"]) == "income")
    expected_income = sum(r["amount"] * len(occurrences(r, start, end))
                          for r in regular if r["incoming"] and r["kind"] == "income")
    income = settings["income"] if settings["income"] is not None else max(received, expected_income)

    bills = [r for r in regular if not r["incoming"] and r["kind"] not in ("savings", "transfer")]
    bill_keys = {r["merchant"] for r in bills}
    paid_bills = -sum(r["amount"] for r in in_period if r["amount"] < 0 and merchant_of(r) in bill_keys)
    skipped = ledger.skipped()
    to_come = _to_come(bills, in_period, start, end, today, skipped)
    due_later = -sum(u["amount"] for u in to_come)
    soon = _soon(bills, to_come, end, today, skipped)
    _set_next(bills, today, skipped)

    goals = [{**g, "monthly": ledger.monthly_for(g, today)} for g in ledger.goals()]
    set_aside = sum(g["monthly"] for g in goals)
    spending = [r for r in in_period if _flexible(r, bill_keys)]
    spent = -sum(r["amount"] for r in spending)

    accts = ledger.accounts()
    ours = [a for a in accts if a["currency"] == currency]
    everyday = _everyday(ours)
    in_hand = sum(a["balance"] for a in everyday)
    if everyday:
        still_to_set_aside = max(set_aside - max(_moved_to_savings(in_period, everyday), 0), 0)
        left = in_hand - due_later - still_to_set_aside
    else:
        still_to_set_aside = set_aside
        left = income - paid_bills - due_later - set_aside - spent
    days_left = (end - today).days + 1

    typical = _typical(rows, start, pay_day, bill_keys)
    # How spending so far compares with a usual month by the same day.
    elapsed = ((today - start).days + 1) / ((end - start).days + 1)
    usual_by_now = int(sum(typical.values()) * elapsed)

    return {
        "currency": currency,
        "today": today.isoformat(),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "payday": pay_day,
        "payday_said": bool(settings["payday"]),
        "days_left": days_left,
        "income": income,
        "income_received": received,
        "income_expected": expected_income,
        "income_said": settings["income"] is not None,
        "bills": paid_bills + due_later,
        "bills_paid": paid_bills,
        "set_aside": set_aside,
        "spent": spent,
        "left": left,
        "basis": "balance" if everyday else "income",
        "in_hand": in_hand,
        "in_hand_from": [a["name"] for a in everyday],
        "reserved": sum(a["balance"] or 0 for a in ours if a["kind"] == "savings"),
        "bills_to_come": due_later,
        "still_to_set_aside": still_to_set_aside,
        "per_day": left // days_left if left > 0 else 0,
        "categories": _by_category(spending, typical),
        "pace": _pace(spent, usual_by_now),
        "usual_by_now": usual_by_now,
        "subscriptions_monthly": int(-sum(r["amount"] * PER_MONTH[r["every"]]
                                          for r in bills if r["category"] == "subscriptions")),
        "unsure": ledger.unsure((today - timedelta(days=90)).isoformat()),
        "upcoming": soon,
        "regular": regular,
        "goals": goals,
        "accounts": accts,
        "net_worth": sum(a["balance"] or 0 for a in ours),
        "has_data": bool(rows) or bool(accts),
    }


def _everyday(accounts: list[dict]) -> list[dict]:
    """The everyday accounts whose balance comes from the bank. Spaces and savings are reserved, and a balance typed
    in by hand may be out of date, so neither counts."""
    return [a for a in accounts if a["kind"] == "current" and not a["is_space"] and a["link_id"]
            and a["balance"] is not None]


def _moved_to_savings(in_period: list[dict], everyday: list[dict]) -> int:
    """Money already moved out of the everyday accounts into Spaces this month: it has gone towards the goals."""
    ids = {a["id"] for a in everyday}
    return -sum(r["amount"] for r in in_period
                if r["account_id"] in ids and categories.KIND.get(r["category"]) == "savings")


def _flexible(r: dict, bill_keys: set[str]) -> bool:
    """Whether a transaction is day-to-day spending rather than a regular bill, pay or savings."""
    return categories.KIND.get(r["category"], "spending") in ("spending", "bills") and merchant_of(r) not in bill_keys


def _planned(b: dict, first: date, last: date, today: date, skipped: dict[str, list[str]]) -> list[date]:
    """The days from `first` to `last` a bill is expected. For a place booked in the calendar (an osteopath, a
    class), only its appointments there; otherwise by how often it comes. Days skipped by hand, or that an
    email cancelled, are left out, and one an email moved is on its new day."""
    days = changes.booked(b["name"], b["seen"], first, last, today)
    if days is None:
        days = occurrences(b, first, last)
    out = []
    for d in days:
        if d.isoformat() in skipped.get(b["id"], []):
            continue
        if d >= today - timedelta(days=4):
            said, new = changes.check(b["name"], b["seen"], d)
            if said == "gone":
                continue
            d = new or d
        out.append(d)
    return out


def _to_come(bills: list[dict], in_period: list[dict], start: date, end: date, today: date,
             skipped: dict[str, list[str]]) -> list[dict]:
    """The bills of this period that haven't been paid yet, soonest first. One not seen by its day is probably late
    rather than gone, so it still counts."""
    def paid(b: dict, d: date) -> bool:
        return any(merchant_of(r) == b["merchant"] and abs((date.fromisoformat(r["day"]) - d).days) <= 4
                   for r in in_period)

    return sorted(({**b, "day": d.isoformat(), "late": d < today}
                   for b in bills for d in _planned(b, start, end, today, skipped) if not paid(b, d)),
                  key=lambda u: u["day"])


def _soon(bills: list[dict], to_come: list[dict], end: date, today: date, skipped: dict[str, list[str]]) -> list[dict]:
    """What to expect in the next fortnight, even when that goes past the end of the period."""
    last = today + timedelta(days=UPCOMING_DAYS)
    soon = [u for u in to_come if (today - timedelta(days=3)).isoformat() <= u["day"] <= last.isoformat()]
    if end < last:
        soon += [{**b, "day": d.isoformat(), "late": False}
                 for b in bills for d in _planned(b, end + timedelta(days=1), last, today, skipped)]
    return sorted(soon, key=lambda u: u["day"])


def _set_next(bills: list[dict], today: date, skipped: dict[str, list[str]]) -> None:
    """Correct when each bill is next due for what is booked, moved or skipped."""
    for b in bills:
        ahead = _planned(b, today, today + timedelta(days=120), today, skipped)
        b["booked"] = changes.booked(b["name"], b["seen"], today, today, today) is not None
        # A place booked in the calendar with nothing booked has no next payment yet.
        b["next"] = ahead[0].isoformat() if ahead else None if b["booked"] else b["next"]


def _by_category(spending: list[dict], typical: dict[str, int]) -> list[dict]:
    """What was spent on each kind of thing beside what usually is, largest first."""
    spent: dict[str, int] = defaultdict(int)
    for r in spending:
        spent[r["category"]] -= r["amount"]
    found = [{"category": c, "spent": spent.get(c, 0), "typical": typical.get(c, 0)} for c in sorted({*spent, *typical})]
    # Other goes last: it says least about where money went.
    return sorted((f for f in found if f["spent"] > 0 or f["typical"] > 0),
                  key=lambda f: (f["category"] == "other", -max(f["spent"], f["typical"])))


def _pace(spent: int, usual_by_now: int) -> str | None:
    if usual_by_now < 1000:
        return None
    if spent < usual_by_now * 0.85:
        return "lower"
    return "higher" if spent > usual_by_now * 1.15 else "usual"


def _typical(rows: list[dict], start: date, pay_day: int | None, bill_keys: set[str]) -> dict[str, int]:
    """Average flexible spending by category over the three months before this one."""
    totals: dict[str, int] = defaultdict(int)
    months = 0
    for _ in range(3):
        start, end = period(start - timedelta(days=1), pay_day)
        span = [r for r in rows if start.isoformat() <= r["day"] <= end.isoformat()]
        if not span:
            break
        months += 1
        for r in span:
            if _flexible(r, bill_keys):
                totals[r["category"]] -= r["amount"]
    return {c: v // months for c, v in totals.items() if v > 0} if months else {}
