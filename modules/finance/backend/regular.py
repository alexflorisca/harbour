"""Payments that come regularly, found from what the bank shows: bills, subscriptions, pay and savings."""

import calendar
import statistics
from collections import defaultdict
from datetime import date, timedelta

from . import categories, ledger

EVERY = {"week": (6, 8, 7), "fortnight": (13, 15, 14), "month": (26, 35, 0), "year": (350, 380, 365)}
AMOUNT_TOLERANCE = 0.25


def shift_month(d: date, months: int, day: int | None = None) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(day or d.day, calendar.monthrange(year, month)[1]))


def _name(rows: list[dict]) -> str:
    last = rows[-1]
    if last["payee"]:
        return categories.tidy(last["payee"])
    return categories.tidy(categories.merchant_key(last["description"])) or last["description"]


def _tolerance(category: str) -> float:
    """How much a regular payment's amount may move. Pay and bills vary a little; a shop that comes round weekly is
    only regular if it costs the same each time."""
    kind = categories.KIND.get(category)
    return {"income": 0.35, "bills": AMOUNT_TOLERANCE, "savings": AMOUNT_TOLERANCE}.get(kind, 0.05)


def _steady(amounts: list[int], tolerance: float, latest: bool = False) -> int | None:
    """The usual amount, or None if it moves too much to call regular. With `latest`, the most recent amount: a bill
    that went up costs its new price from now on."""
    usual = int(statistics.median(amounts[-4:]))
    if any(abs(a - usual) > abs(usual) * tolerance for a in amounts[-3:]):
        return None
    return amounts[-1] if latest else usual


def _by_interval(by_day: dict[str, int], category: str, today: date) -> dict | None:
    """Weekly, fortnightly or yearly: the same gap between payments each time."""
    days = sorted(by_day)
    if len(days) < 2:
        return None
    gaps = [(date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(days, days[1:])]
    gap = statistics.median(gaps)
    every = next((name for name, (lo, hi, _) in EVERY.items() if name != "month" and lo <= gap <= hi), None)
    if not every or (every != "year" and len(days) < 3):
        return None
    if sum(1 for g in gaps if not EVERY[every][0] <= g <= EVERY[every][1]) > len(gaps) // 3:
        return None
    usual = _steady([by_day[d] for d in days], _tolerance(category), categories.KIND.get(category) == "bills")
    if usual is None:
        return None
    last = date.fromisoformat(days[-1])
    nxt = shift_month(last, 12) if every == "year" else last + timedelta(days=EVERY[every][2])
    if (today - nxt).days > 7:
        return None
    return {"every": every, "amount": usual, "last": days[-1], "next": nxt.isoformat(), "times": len(days),
            "amounts": [by_day[d] for d in days]}


def _ring(a: int, b: int) -> int:
    """Days apart in the month, going round: the 30th and the 2nd are three days apart."""
    d = abs(a - b) % 31
    return min(d, 31 - d)


def _by_month(by_day: dict[str, int], category: str, today: date) -> list[dict]:
    """Monthly payments, found as the days of the month they cluster around. Pay that lands between the 27th and the
    31st is one payment a month, a bill paid twice a month (around the 4th and the 20th) is two, and an odd one-off
    from the same place leaves the pattern alone."""
    found = []
    left = sorted(by_day)
    while len(left) >= 3:
        doms = [date.fromisoformat(d).day for d in left]
        centre = max(doms, key=lambda c: (sum(1 for x in doms if _ring(x, c) <= 5), -c))
        members = [d for d, x in zip(left, doms) if _ring(x, centre) <= 5]
        left = [d for d in left if d not in members]
        if len(members) < 3:
            continue
        # Each payment's month, counted so that the cluster sits mid-month: pay on the 31st and on the 1st is the
        # same month's pay. Where a month has more than one, the one nearest the usual day counts: an expense paid
        # a few days after payday isn't more pay.
        months: dict[str, int] = {}
        latest: dict[str, str] = {}
        for d in sorted(members, key=lambda d: _ring(date.fromisoformat(d).day, centre)):
            key = (date.fromisoformat(d) + timedelta(days=15 - centre)).strftime("%Y-%m")
            if key not in months:
                months[key] = by_day[d]
                latest[key] = d
        keys = sorted(months)
        # A place visited every few days (the corner shop) has payments near every day of the month: that's not
        # one regular payment.
        if len(keys) < 3 or len(members) > 1.5 * len(keys):
            continue
        first, last_key = date.fromisoformat(keys[0] + "-01"), date.fromisoformat(keys[-1] + "-01")
        span = (last_key.year - first.year) * 12 + last_key.month - first.month + 1
        if len(keys) < 0.7 * span:
            continue
        usual = _steady([months[k] for k in keys], _tolerance(category), categories.KIND.get(category) == "bills")
        if usual is None:
            continue
        recent = sorted(latest[k] for k in keys[-4:])
        day = round(statistics.median(((date.fromisoformat(d).day - centre + 15) % 31) for d in recent)) + centre - 15
        day = (day - 1) % 31 + 1
        last = date.fromisoformat(recent[-1])
        # The next one on its usual day, more than a fortnight after the last (which may have come a few days early).
        nxt = next(d for m in range(-1, 3) if (d := shift_month(last.replace(day=1), m, day)) > last + timedelta(days=15))
        if (today - nxt).days > 9:
            continue
        found.append({"every": "month", "amount": usual, "last": recent[-1], "next": nxt.isoformat(),
                      "times": len(keys), "day": day, "amounts": [months[k] for k in keys]})
    return found


def recurring(today: date, rows: list[dict]) -> list[dict]:
    """Payments among these transactions, in or out, that come round regularly, each with its usual amount and when it's next due."""
    skip = set(ledger.plan_settings()["not_bills"])
    groups: dict[tuple[str, bool], list[dict]] = defaultdict(list)
    for r in rows:
        if r["category"] == "transfer" or r["pending"]:
            continue
        key = merchant_of(r)
        if key and key not in skip:
            groups[(key, r["amount"] > 0)].append(r)
    found = []
    for (key, incoming), group in groups.items():
        # Two payments the same day (a split bill) count once.
        by_day: dict[str, int] = defaultdict(int)
        for r in group:
            by_day[r["day"]] += r["amount"]
        category = statistics.mode(r["category"] for r in group)
        days = sorted(by_day)
        months_seen = max((date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days / 30.4, 1)
        # A shop visited every week or more isn't a monthly payment, though one visit a month near the same day
        # could look like one. Pay and bills can still come more often (a phone bill paid twice a month).
        often = len(days) / months_seen > 2.5 and categories.KIND.get(category) not in ("income", "bills")
        patterns = [p] if (p := _by_interval(by_day, category, today)) else [] if often else \
            _by_month(by_day, category, today)
        for n, p in enumerate(sorted(patterns, key=lambda p: p.get("day", 0))):
            amounts = p.pop("amounts")
            p.pop("day", None)
            changed = amounts[-2] if len(amounts) >= 2 and abs(amounts[-1] - amounts[-2]) > max(abs(amounts[-2]) * 0.02, 50) \
                and categories.KIND.get(category) == "bills" else None
            found.append({"merchant": key, "id": key if n == 0 else f"{key}#{n}", "name": _name(group), **p,
                          "seen": days[-3:],
                          "category": category, "kind": categories.KIND.get(category, "spending"),
                          "incoming": incoming, "was": changed})
    return sorted(found, key=lambda r: r["next"])


def occurrences(r: dict, start: date, end: date) -> list[date]:
    """When a regular payment falls between start and end."""
    nxt = date.fromisoformat(r["next"])
    if r["every"] in ("month", "year"):
        step = 1 if r["every"] == "month" else 12
        d = nxt
        while d > start:
            d = shift_month(d, -step, nxt.day)
        out = []
        while d <= end:
            if d >= start:
                out.append(d)
            d = shift_month(d, step, nxt.day)
        return out
    days = EVERY[r["every"]][2]
    d = nxt - timedelta(days=days * max((nxt - start).days // days + 1, 0))
    out = []
    while d <= end:
        if d >= start:
            out.append(d)
        d += timedelta(days=days)
    return out


def merchant_of(r: dict) -> str:
    return categories.merchant_key(r["payee"] or r["description"])
