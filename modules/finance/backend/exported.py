"""Accounts, payments and goals as tables, for the export."""

import sqlite3

from app.db import connect
from app.export import Files, Part, table
from app.portable import Kept, settings

from .ledger import PLAN_KEY, SKIP_KEY
from .records import LABEL


def _amount(pence: int | None) -> str:
    return "" if pence is None else f"{pence / 100:.2f}"


def _write() -> Files:
    with connect() as c:
        accounts = c.execute("""SELECT a.name, l.aspsp, a.kind, a.currency, a.balance, a.balance_at, a.sort_code, a.account_number,
                                       a.iban, a.archived_at FROM fin_accounts a LEFT JOIN fin_links l ON l.id = a.link_id
                                ORDER BY a.archived_at IS NOT NULL, a.position""").fetchall()
        payments = c.execute("""SELECT t.day, a.name, t.payee, t.description, t.amount, t.currency, t.category, t.note, t.pending
                                FROM fin_transactions t JOIN fin_accounts a ON a.id = t.account_id
                                ORDER BY t.day DESC, t.created_at DESC""").fetchall()
        goals = c.execute("SELECT name, target, saved, by_day, archived_at FROM fin_goals ORDER BY created_at").fetchall()
    yield "Money/Accounts.csv", table(
        ("Account", "Bank", "Kind", "Currency", "Balance", "Balance at", "Sort code", "Account number", "IBAN", "Hidden"),
        ([*r[:4], _amount(r["balance"]), *r[5:9], "yes" if r["archived_at"] else "no"] for r in accounts))
    if payments:
        yield "Money/Payments.csv", table(
            ("Day", "Account", "Who", "Description", "Amount", "Currency", "Category", "Note", "Pending"),
            ([*r[:4], _amount(r["amount"]), r["currency"], LABEL.get(r["category"], r["category"]), r["note"],
              "yes" if r["pending"] else "no"] for r in payments))
    if goals:
        yield "Money/Goals.csv", table(("Goal", "Target", "Saved", "By", "Removed"), (
            [r["name"], _amount(r["target"]), _amount(r["saved"]), r["by_day"], "yes" if r["archived_at"] else "no"] for r in goals))


def _check_link(c: sqlite3.Connection, row: dict) -> bool:
    """What signs in to the bank isn't in an export, so it has to be connected again. It then finds its own accounts."""
    row["status"], row["last_error"] = "expired", "Connect this bank again to keep it up to date."
    return True


part = Part("finance", "Money", "Accounts, payments and goals", ("fin_accounts", "fin_goals"), _write, (
    Kept("fin_links", "status != 'removed'", same=("provider", "aspsp", "country"), leave=("session_id", "valid_until"), check=_check_link),
    Kept("fin_accounts", order="position", refs={"link_id": "fin_links"}, same=("external_uid",), called="Accounts"),
    Kept("fin_transactions", order="day, created_at", refs={"account_id": "fin_accounts", "receipt_id": "items", "receipt_found": "items"},
         called="Payments"),
    Kept("fin_rules"),
    Kept("fin_goals", called="Goals"),
    settings(PLAN_KEY, SKIP_KEY, "finance_reviewed"),
))
