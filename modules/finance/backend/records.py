"""Bank transactions, accounts and savings goals, for search and Ask ("how much was the boiler service?")."""

from app.db import connect
from app.records import like

from .categories import CATEGORIES

LABEL = {k: label for k, label, _ in CATEGORIES}


def money(pence: int, currency: str) -> str:
    sign = "-" if pence < 0 else ""
    symbol = {"GBP": "£", "EUR": "€", "USD": "$"}.get(currency, currency + " ")
    return f"{sign}{symbol}{abs(pence) / 100:,.2f}"


def records(words: list[str]) -> list[dict]:
    where, params = like(["t.description", "t.payee", "t.note"], words)
    with connect() as c:
        rows = c.execute(f"""SELECT t.id, t.day, t.amount, t.currency, t.description, t.payee, t.category, t.note,
                                    t.pending, a.name AS account FROM fin_transactions t
                             JOIN fin_accounts a ON a.id = t.account_id AND a.archived_at IS NULL
                             WHERE {where} ORDER BY t.day DESC LIMIT {300 if words else 100000}""", params).fetchall()
        goals = c.execute(f"SELECT id, name, target, saved, by_day, created_at FROM fin_goals WHERE archived_at IS NULL "
                          f"AND {like(['name'], words)[0]}", like(["name"], words)[1]).fetchall()
    found = []
    for r in rows:
        title = r["payee"] or r["description"]
        detail = [f"Bank transaction on {r['day']}", f"Amount: {money(r['amount'], r['currency'])}"
                  + (" (money in)" if r["amount"] > 0 else " (money out)"),
                  f"Description: {r['description']}", f"Category: {LABEL.get(r['category'], r['category'])}",
                  f"Account: {r['account']}"]
        if r["note"]:
            detail.append(f"Note: {r['note']}")
        if r["pending"]:
            detail.append("Still pending")
        found.append({"kind": "transaction", "id": r["id"], "title": title, "date": r["day"],
                      "text": "\n".join(detail), "link": "/money?tab=transactions",
                      "amount": r["amount"], "currency": r["currency"], "money": money(r["amount"], r["currency"])})
    for g in goals:
        detail = [f"Savings goal: {money(g['saved'], 'GBP')} saved of {money(g['target'], 'GBP')}"]
        if g["by_day"]:
            detail.append(f"Aiming for: {g['by_day']}")
        found.append({"kind": "goal", "id": g["id"], "title": g["name"], "date": g["created_at"],
                      "text": "\n".join(detail), "link": "/money?tab=plan"})
    return found
