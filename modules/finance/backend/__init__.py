"""Money: bank accounts read from the banks' own APIs (Starling, Monzo) or through open banking (or statement files), sorted into categories on their own, and a
plan for the month worked out from them: what's left to spend, bills coming up, and goals."""

from app.modules import Module

from . import exported, ledger, receipts, records, sync
from .banks import enablebanking
from .routes import routes

SCHEMA = """
CREATE TABLE IF NOT EXISTS fin_links (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL DEFAULT 'enablebanking',
    aspsp TEXT NOT NULL,
    country TEXT NOT NULL,
    session_id TEXT NOT NULL DEFAULT '',
    valid_until TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    last_synced_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fin_accounts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'current',
    currency TEXT NOT NULL DEFAULT 'GBP',
    balance INTEGER,
    balance_at TEXT,
    link_id TEXT REFERENCES fin_links(id),
    external_uid TEXT UNIQUE,
    bank_uid TEXT,
    iban_tail TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    archived_at TEXT
);

CREATE TABLE IF NOT EXISTS fin_transactions (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES fin_accounts(id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    day TEXT NOT NULL,
    amount INTEGER NOT NULL,
    currency TEXT NOT NULL,
    description TEXT NOT NULL,
    payee TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL,
    category_by TEXT NOT NULL DEFAULT 'guess',
    pending INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (account_id, external_id)
);
CREATE INDEX IF NOT EXISTS fin_transactions_day ON fin_transactions (day);

CREATE TABLE IF NOT EXISTS fin_rules (
    merchant TEXT PRIMARY KEY,
    category TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS fin_goals (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    target INTEGER NOT NULL,
    saved INTEGER NOT NULL DEFAULT 0,
    by_day TEXT,
    created_at TEXT NOT NULL,
    archived_at TEXT
);
"""

module = Module(
    name="finance",
    optional=True,
    routes=routes,
    schema=SCHEMA,
    columns={"fin_links": {"provider": "TEXT NOT NULL DEFAULT 'enablebanking'"},
             "fin_accounts": {"sort_code": "TEXT NOT NULL DEFAULT ''", "account_number": "TEXT NOT NULL DEFAULT ''",
                              "iban": "TEXT NOT NULL DEFAULT ''"},
             # The receipt chosen by hand: an item's id, '' for none, NULL to work it out (receipts.py).
             "fin_transactions": {"receipt_id": "TEXT",
                                  # The receipt found in an email with this payment's amount.
                                  "receipt_found": "TEXT"}},
    jobs={"finance_sync": sync.sync_all, "finance_receipts": receipts.find_in_emails},
    tick=sync.tick,
    start_library=ledger.reguess,
    forget_secrets=sync.forget_credentials,
    records=records.records,
    exports=exported.part,
    goes_with=receipts.paid_by,
    capabilities=lambda: {"bank_sync": enablebanking.configured()},
)
