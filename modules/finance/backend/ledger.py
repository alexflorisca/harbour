"""Accounts, their transactions, the rules learned from corrections, and savings goals.

Amounts are whole pence (or cents): negative is money out, positive is money in.
"""

import hashlib
import json
from datetime import date, timedelta

from app.db import connect, kv_get, kv_set, new_id, now, transaction

from . import categories

ACCOUNT_KINDS = ("current", "savings", "credit", "cash", "investment", "loan")
PLAN_KEY = "finance_plan"
TRANSFER_DAYS = 3


# ---- Accounts ----------------------------------------------------------------------------------------------------

def accounts() -> list[dict]:
    with connect() as c:
        rows = c.execute(
            """SELECT a.id, a.name, a.kind, a.currency, a.balance, a.balance_at, a.link_id, a.iban_tail, a.created_at,
                      a.sort_code, a.account_number, a.iban, a.bank_uid LIKE 'space:%' AS is_space,
                      l.aspsp AS bank, l.status AS link_status, l.valid_until, l.last_synced_at, l.last_error,
                      (SELECT count(*) FROM fin_transactions t WHERE t.account_id = a.id) AS transactions
               FROM fin_accounts a LEFT JOIN fin_links l ON l.id = a.link_id
               WHERE a.archived_at IS NULL ORDER BY a.position, a.created_at""").fetchall()
    return [dict(r) for r in rows]


def account(account_id: str) -> dict | None:
    return next((a for a in accounts() if a["id"] == account_id), None)


def add_account(name: str, kind: str = "current", currency: str = "GBP", balance: int | None = None,
                link_id: str | None = None, external_uid: str | None = None, iban_tail: str = "") -> str:
    """A new account, or for a bank account seen before (by `external_uid`), that one, brought back if hidden."""
    with transaction() as c:
        if external_uid:
            row = c.execute("SELECT id FROM fin_accounts WHERE external_uid = ?", (external_uid,)).fetchone()
            if row:
                c.execute("UPDATE fin_accounts SET link_id = ?, archived_at = NULL WHERE id = ?", (link_id, row["id"]))
                return row["id"]
        aid = new_id()
        position = c.execute("SELECT coalesce(max(position), -1) + 1 FROM fin_accounts").fetchone()[0]
        c.execute(
            """INSERT INTO fin_accounts (id, name, kind, currency, balance, balance_at, link_id, external_uid, iban_tail,
                                         position, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (aid, name, kind, currency.upper(), balance, now() if balance is not None else None, link_id, external_uid,
             iban_tail, position, now()))
    return aid


def update_account(account_id: str, changes: dict) -> bool:
    fields = {k: v for k, v in changes.items() if k in ("name", "kind", "balance", "sort_code", "account_number", "iban")}
    if "balance" in fields:
        fields["balance_at"] = now()
    if changes.get("hidden") is not None:
        fields["archived_at"] = now() if changes["hidden"] else None
    if not fields:
        return account(account_id) is not None
    with transaction() as c:
        cur = c.execute(f"UPDATE fin_accounts SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                        [*fields.values(), account_id])
    return cur.rowcount > 0


def set_balance(account_id: str, balance: int, at: str | None = None) -> None:
    """`at` is when the account held it, if not now, such as a statement's last day."""
    with transaction() as c:
        c.execute("UPDATE fin_accounts SET balance = ?, balance_at = ? WHERE id = ?", (balance, at or now(), account_id))


# ---- Transactions ------------------------------------------------------------------------------------------------

def _rules(c) -> dict[str, str]:
    return {r["merchant"]: r["category"] for r in c.execute("SELECT merchant, category FROM fin_rules")}


def _categorise(rules: dict[str, str], description: str, payee: str, amount: int, hint: str | None = None,
                fixed: bool = False) -> tuple[str, str]:
    """A learned rule wins, then words Harbour knows, then the bank's own category when the words say nothing."""
    if fixed and hint in categories.KEYS:
        return hint, "bank"
    text = f"{payee} {description}".strip()
    key = categories.merchant_key(payee or description)
    if key in rules:
        return rules[key], "rule"
    guessed = categories.guess(text, amount)
    if guessed in ("other", "income") and hint in categories.KEYS and (hint == "income") == (amount > 0):
        return hint, "guess"
    return guessed, "guess"


def external_id(day: str, amount: int, description: str, n: int = 0) -> str:
    """An id for a transaction the bank or file gave none: the same line imported twice gets the same id."""
    return "h:" + hashlib.sha1(f"{day}|{amount}|{description.strip().lower()}|{n}".encode()).hexdigest()[:20]


def add_transactions(account_id: str, rows: list[dict]) -> int:
    """Adds transactions not already kept (by `external_id`), categorised, and returns how many were new. Each row has
    day, amount, description and optionally payee, currency, external_id and pending. A pending transaction seen
    again once booked is updated in place."""
    added = 0
    with transaction() as c:
        rules = _rules(c)
        currency = c.execute("SELECT currency FROM fin_accounts WHERE id = ?", (account_id,)).fetchone()["currency"]
        for r in rows:
            ext = r.get("external_id") or external_id(r["day"], r["amount"], r["description"])
            category, by = _categorise(rules, r["description"], r.get("payee") or "", r["amount"], r.get("hint"),
                                       bool(r.get("fixed")))
            old = c.execute("SELECT id, pending FROM fin_transactions WHERE account_id = ? AND external_id = ?",
                            (account_id, ext)).fetchone()
            if old:
                if old["pending"] and not r.get("pending"):
                    c.execute("UPDATE fin_transactions SET pending = 0, day = ?, amount = ? WHERE id = ?",
                              (r["day"], r["amount"], old["id"]))
                continue
            c.execute(
                """INSERT INTO fin_transactions (id, account_id, external_id, day, amount, currency, description, payee,
                                                 category, category_by, pending, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (new_id(), account_id, ext, r["day"], r["amount"], (r.get("currency") or currency).upper(),
                 r["description"].strip()[:300], (r.get("payee") or "").strip()[:120], category, by,
                 1 if r.get("pending") else 0, now()))
            added += 1
        if added:
            _match_transfers(c)
    return added


def carry_over(account_id: str, pending: list) -> None:
    """Give a payment that was booked under a new id the note, category and receipt its pending one was given by hand."""
    with transaction() as c:
        for p in pending:
            by_hand = p["category_by"] == "me"
            if not by_hand and not p["note"] and p["receipt_id"] is None:
                continue
            booked = c.execute(
                """SELECT id FROM fin_transactions WHERE account_id = ? AND amount = ? AND pending = 0 AND note = ''
                     AND category_by != 'me' AND receipt_id IS NULL AND julianday(day) - julianday(?) BETWEEN -1 AND ?
                   ORDER BY day LIMIT 1""", (account_id, p["amount"], p["day"], TRANSFER_DAYS)).fetchone()
            if booked:
                c.execute("UPDATE fin_transactions SET note = ?, receipt_id = ? WHERE id = ?",
                          (p["note"], p["receipt_id"], booked["id"]))
                if by_hand:
                    c.execute("UPDATE fin_transactions SET category = ?, category_by = 'me' WHERE id = ?",
                              (p["category"], booked["id"]))


def _match_transfers(c) -> None:
    """Money out of one of your accounts and the same amount into another within a few days is a transfer, not
    spending or income. Categories set by hand are left alone."""
    rows = c.execute(
        """SELECT o.id AS out_id, i.id AS in_id FROM fin_transactions o
           JOIN fin_transactions i ON i.amount = -o.amount AND i.account_id != o.account_id
             AND abs(julianday(i.day) - julianday(o.day)) <= ?
           WHERE o.amount < 0 AND o.category != 'transfer' AND o.category_by NOT IN ('me', 'bank')
             AND i.category != 'transfer' AND i.category_by NOT IN ('me', 'bank')""", (TRANSFER_DAYS,)).fetchall()
    used: set[str] = set()
    for r in rows:
        if r["out_id"] in used or r["in_id"] in used:
            continue
        used |= {r["out_id"], r["in_id"]}
        c.execute("UPDATE fin_transactions SET category = 'transfer', category_by = 'pair' WHERE id IN (?, ?)",
                  (r["out_id"], r["in_id"]))


def transactions(since: str | None = None, until: str | None = None, account_id: str | None = None,
                 category: str | None = None, q: str | None = None, limit: int = 200, before: str | None = None,
                 only: str | None = None) -> list[dict]:
    where, args = ["a.archived_at IS NULL"], []
    for clause, value in (("t.day >= ?", since), ("t.day <= ?", until), ("t.account_id = ?", account_id),
                          ("t.category = ?", category), ("t.id = ?", only)):
        if value:
            where.append(clause)
            args.append(value)
    if before:
        where.append("(t.day || t.id) < ?")
        args.append(before)
    if q:
        where.append("(t.description LIKE ? OR t.payee LIKE ? OR t.note LIKE ?)")
        args += [f"%{q}%"] * 3
    with connect() as c:
        rows = c.execute(
            f"""SELECT t.id, t.account_id, a.name AS account, t.day, t.amount, t.currency, t.description, t.payee,
                       t.category, t.category_by, t.pending, t.note, t.receipt_id
                FROM fin_transactions t JOIN fin_accounts a ON a.id = t.account_id
                WHERE {' AND '.join(where)} ORDER BY t.day DESC, t.id DESC LIMIT ?""", [*args, limit]).fetchall()
    return [dict(r) for r in rows]


def set_category(transaction_id: str, category: str, everywhere: bool = True) -> dict:
    """Sets one transaction's category and, with `everywhere`, learns it for its merchant: every other transaction
    from there that wasn't set by hand moves too, and new ones arrive in it. Returns the merchant, how many moved and
    `was`, which `undo_category` puts back."""
    with transaction() as c:
        t = c.execute("SELECT description, payee, category, category_by FROM fin_transactions WHERE id = ?",
                      (transaction_id,)).fetchone()
        if not t:
            raise KeyError(transaction_id)
        was = {transaction_id: [t["category"], t["category_by"]]}
        c.execute("UPDATE fin_transactions SET category = ?, category_by = 'me' WHERE id = ?", (category, transaction_id))
        key = categories.merchant_key(t["payee"] or t["description"])
        rule = c.execute("SELECT category FROM fin_rules WHERE merchant = ?", (key,)).fetchone()
        learned = bool(everywhere and key)
        if learned:
            c.execute("INSERT INTO fin_rules (merchant, category) VALUES (?, ?) "
                      "ON CONFLICT (merchant) DO UPDATE SET category = excluded.category", (key, category))
            for r in c.execute("SELECT id, description, payee, category, category_by FROM fin_transactions WHERE category_by IN ('guess', 'rule') "
                               "AND id != ?", (transaction_id,)).fetchall():
                if categories.merchant_key(r["payee"] or r["description"]) == key:
                    c.execute("UPDATE fin_transactions SET category = ?, category_by = 'rule' WHERE id = ?", (category, r["id"]))
                    was[r["id"]] = [r["category"], r["category_by"]]
    return {"merchant": key, "moved": len(was) - 1,
            "was": {"merchant": key if learned else None, "rule": rule["category"] if rule else None, "transactions": was}}


def undo_category(merchant: str | None, rule: str | None, transactions: dict[str, tuple[str, str]]) -> None:
    """Puts back what `set_category` changed: each transaction's own category, and what was learned for the merchant."""
    with transaction() as c:
        c.executemany("UPDATE fin_transactions SET category = ?, category_by = ? WHERE id = ?",
                      [(category, by, tid) for tid, (category, by) in transactions.items()])
        if merchant and rule:
            c.execute("UPDATE fin_rules SET category = ? WHERE merchant = ?", (rule, merchant))
        elif merchant:
            c.execute("DELETE FROM fin_rules WHERE merchant = ?", (merchant,))


GUESS_VERSION = "2"


def reguess() -> int:
    """Brings categories guessed by an older word list up to date. Only a confident new guess replaces an old one, and
    nothing set by hand, by a rule or by the bank moves. Returns how many changed."""
    if kv_get("finance_guess_version") == GUESS_VERSION:
        return 0
    changed = 0
    with transaction() as c:
        for r in c.execute("SELECT id, description, payee, amount, category FROM fin_transactions "
                           "WHERE category_by = 'guess'").fetchall():
            new = categories.guess(f"{r['payee']} {r['description']}".strip(), r["amount"])
            if new not in ("other", "income") and new != r["category"]:
                c.execute("UPDATE fin_transactions SET category = ? WHERE id = ?", (new, r["id"]))
                changed += 1
    kv_set("finance_guess_version", GUESS_VERSION)
    return changed


def reviewed() -> list[str]:
    try:
        return json.loads(kv_get("finance_reviewed") or "[]")
    except ValueError:
        return []


def mark_reviewed(merchant: str) -> None:
    kv_set("finance_reviewed", json.dumps(sorted(set(reviewed()) | {merchant})))


def unsure(since: str, limit: int = 3) -> list[dict]:
    """Where the most money went that Harbour couldn't place: the places in Other, biggest first, not yet asked
    about. Answering one sorts every payment from there."""
    with connect() as c:
        rows = c.execute(
            """SELECT t.id, t.description, t.payee, t.amount FROM fin_transactions t
               JOIN fin_accounts a ON a.id = t.account_id
               WHERE a.archived_at IS NULL AND t.category = 'other' AND t.category_by != 'me' AND t.day >= ?
                 AND t.amount < 0""", (since,)).fetchall()
    skip = set(reviewed())
    places: dict[str, dict] = {}
    for r in rows:
        key = categories.merchant_key(r["payee"] or r["description"])
        if not key or key in skip:
            continue
        p = places.setdefault(key, {"merchant": key, "name": categories.tidy(r["payee"] or r["description"]),
                                    "count": 0, "total": 0, "transaction_id": r["id"]})
        p["count"] += 1
        p["total"] -= r["amount"]
    found = sorted(places.values(), key=lambda p: -p["total"])[:limit]
    for p in found:
        p["suggest"] = _suggestions(p["name"])
    return found


def _suggestions(name: str) -> list[str]:
    """Likely answers for a place in Other. Two people's names together is usually a joint account."""
    if "&" in name or " and " in name.lower():
        return ["transfer", "bills", "other"]
    words = name.split()
    business = {"shop", "store", "stores", "ltd", "limited", "cafe", "bar", "kitchen", "co", "company", "services",
                "studio", "market", "hotel", "restaurant", "club", "centre", "center", "group", "uk", "online", "grill",
                "bistro", "brasserie", "diner", "pizzeria", "trattoria", "canteen", "deli", "bakery", "pub",
                "inn", "tavern", "arms", "lounge", "house", "street", "road", "london", "bristol", "manchester"}
    if 2 <= len(words) <= 3 and all(w[:1].isupper() for w in words) and not business & {w.lower() for w in words}:
        # A person's name: paying someone back, a gift, or a service such as a cleaner or a tutor.
        return ["transfer", "gifts", "home"]
    return ["eating_out", "shopping", "fun"]


def set_note(transaction_id: str, note: str) -> bool:
    with transaction() as c:
        return c.execute("UPDATE fin_transactions SET note = ? WHERE id = ?", (note, transaction_id)).rowcount > 0


# ---- Goals -------------------------------------------------------------------------------------------------------

def goals() -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT id, name, target, saved, by_day, created_at FROM fin_goals WHERE archived_at IS NULL ORDER BY created_at")]


def add_goal(name: str, target: int, saved: int = 0, by_day: str | None = None) -> str:
    gid = new_id()
    with transaction() as c:
        c.execute("INSERT INTO fin_goals (id, name, target, saved, by_day, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                  (gid, name, target, saved, by_day, now()))
    return gid


def update_goal(goal_id: str, changes: dict) -> bool:
    fields = {k: v for k, v in changes.items() if k in ("name", "target", "saved", "by_day")}
    if changes.get("archived") is not None:
        fields["archived_at"] = now() if changes["archived"] else None
    if not fields:
        return True
    with transaction() as c:
        return c.execute(f"UPDATE fin_goals SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                         [*fields.values(), goal_id]).rowcount > 0


def monthly_for(goal: dict, today: date) -> int:
    """What to put aside each month to reach a goal by its date. A goal without a date asks for nothing fixed."""
    left = max(goal["target"] - goal["saved"], 0)
    if not left or not goal["by_day"]:
        return 0
    by = date.fromisoformat(goal["by_day"])
    months = max((by.year - today.year) * 12 + by.month - today.month, 1)
    return -(-left // months)


# ---- Plan settings -----------------------------------------------------------------------------------------------

def plan_settings() -> dict:
    """What has been said about the plan; anything unset is worked out from the transactions."""
    try:
        saved = json.loads(kv_get(PLAN_KEY) or "{}")
    except ValueError:
        saved = {}
    return {"payday": saved.get("payday"), "income": saved.get("income"), "not_bills": saved.get("not_bills", [])}


SKIP_KEY = "finance_skipped"


def skipped() -> dict[str, list[str]]:
    """Days a regular payment won't happen, said by hand: {regular id: [day]}."""
    return json.loads(kv_get(SKIP_KEY) or "{}")


def skip(regular_id: str, day: str, skipping: bool = True) -> dict[str, list[str]]:
    """Say a regular payment won't happen on `day` (or will after all). Days more than a month gone are let go."""
    keep_from = (date.today() - timedelta(days=31)).isoformat()
    current = {k: [d for d in v if d >= keep_from] for k, v in skipped().items()}
    days = set(current.get(regular_id, []))
    days = days | {day} if skipping else days - {day}
    current[regular_id] = sorted(days)
    current = {k: v for k, v in current.items() if v}
    kv_set(SKIP_KEY, json.dumps(current))
    return current


def update_plan_settings(changes: dict) -> dict:
    current = plan_settings()
    current.update({k: v for k, v in changes.items() if k in ("payday", "income", "not_bills")})
    kv_set(PLAN_KEY, json.dumps(current))
    return current
