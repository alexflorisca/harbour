"""Reading bank accounts through Enable Banking, a regulated open banking provider.

Harbour only asks for read access (balances and transactions): it can't move money, and your bank login is typed on
your bank's own site, never here. Each request is signed with a private key that stays on the server, in a file;
without it the session ids kept in the database are no use to anyone.

Set up once:
  1. Sign up at enablebanking.com, add a Production application with the redirect URL
     <public_url>/api/finance/bank/callback, and keep the private key file it downloads.
  2. In its control panel, "Link accounts" with your own banks (the free, restricted mode only reads those).
  3. Set HARBOUR_ENABLEBANKING_APP_ID and HARBOUR_ENABLEBANKING_KEY (the key file's path) in backend/.env.
"""

import os
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import jwt

from app.config import ENV_FILE, get_settings

from .base import SERVICE_DOWN, BankError, Provider

API = "https://api.enablebanking.com"
CALLBACK = "/api/finance/bank/callback"
# Most banks allow 180 days of access before asking again.
CONSENT_DAYS = 180
TIMEOUT = 30


def _app_id() -> str | None:
    return os.environ.get("HARBOUR_ENABLEBANKING_APP_ID") or None


def _key_path() -> Path | None:
    raw = os.environ.get("HARBOUR_ENABLEBANKING_KEY")
    if not raw:
        return None
    path = Path(raw).expanduser()
    return path if path.is_absolute() else ENV_FILE.parent / path


def configured() -> bool:
    path = _key_path()
    return bool(_app_id() and path and path.is_file())


def redirect_url() -> str:
    return get_settings().public_url.rstrip("/") + CALLBACK


def _token() -> str:
    key = _key_path().read_text()
    issued = int(time.time())
    return jwt.encode({"iss": "enablebanking.com", "aud": "api.enablebanking.com", "iat": issued, "exp": issued + 3600},
                      key, algorithm="RS256", headers={"kid": _app_id()})


def _call(method: str, path: str, **kwargs) -> dict:
    if not configured():
        raise BankError("Bank connections aren't set up on this server.")
    try:
        res = httpx.request(method, API + path, headers={"Authorization": f"Bearer {_token()}"}, timeout=TIMEOUT, **kwargs)
    except httpx.HTTPError as e:
        raise BankError("Couldn't reach the bank. Try again later.") from e
    if res.status_code >= 400:
        try:
            body = res.json()
        except ValueError:
            body = {}
        code = str(body.get("error") or body.get("code") or "")
        message = (SERVICE_DOWN if res.status_code >= 500
                   else body.get("message") or body.get("detail") or res.reason_phrase)
        raise BankError(str(message), res.status_code, rate_limited=res.status_code == 429 or "RATE_LIMIT" in code)
    return res.json() if res.content else {}


def banks(country: str) -> list[dict]:
    """Banks that can be connected in a country, by name."""
    found = _call("GET", "/aspsps", params={"country": country.upper(), "psu_type": "personal", "service": "AIS"})
    return sorted(({"name": a["name"], "country": a["country"], "logo": a.get("logo"),
                    "max_seconds": a.get("maximum_consent_validity")} for a in found.get("aspsps", [])),
                  key=lambda a: a["name"].lower())


def start(bank: str, country: str, state: str, max_seconds: int | None = None) -> dict:
    """Asks the bank for read access. Returns the bank's page to send the browser to, and when access ends."""
    days = min(CONSENT_DAYS, max_seconds // 86400) if max_seconds else CONSENT_DAYS
    until = datetime.now(UTC) + timedelta(days=max(days, 1))
    got = _call("POST", "/auth", json={
        "access": {"valid_until": until.isoformat(timespec="seconds")},
        "aspsp": {"name": bank, "country": country.upper()},
        "state": state,
        "redirect_url": redirect_url(),
        "psu_type": "personal",
    })
    return {"url": got["url"], "valid_until": until.isoformat(timespec="seconds")}


def finish(code: str) -> dict:
    """Swaps the code the bank sent back for a session and the accounts it covers."""
    got = _call("POST", "/sessions", json={"code": code})
    accounts = []
    for a in got.get("accounts", []):
        iban = (a.get("account_id") or {}).get("iban") or ""
        other = ((a.get("account_id") or {}).get("other") or {}).get("identification") or ""
        accounts.append({
            "uid": a["uid"],
            "name": a.get("name") or a.get("product") or "Account",
            "currency": a.get("currency") or "GBP",
            "kind": _kind(a),
            "tail": (iban or other)[-4:],
            "identity": a.get("identification_hash") or a["uid"],
        })
    access = got.get("access") or {}
    return {"session_id": got["session_id"], "accounts": accounts, "valid_until": access.get("valid_until"),
            "bank": (got.get("aspsp") or {}).get("name")}


def _kind(a: dict) -> str:
    t = (a.get("cash_account_type") or "").upper()
    return {"CARD": "credit", "SVGS": "savings", "LOAN": "loan", "MOMA": "savings"}.get(t, "current")


def end(session_id: str) -> None:
    try:
        _call("DELETE", f"/sessions/{session_id}")
    except BankError:
        pass


def balance(uid: str) -> int | None:
    """The account's balance in pence: what's booked, or else what's available."""
    got = _call("GET", f"/accounts/{uid}/balances").get("balances", [])
    order = ["CLBD", "ITBD", "XPCD", "ITAV", "CLAV", "OPBD"]
    got.sort(key=lambda b: order.index(b.get("balance_type")) if b.get("balance_type") in order else len(order))
    for b in got:
        amount = (b.get("balance_amount") or {}).get("amount")
        if amount is not None:
            return to_pence(amount)
    return None


def transactions(uid: str, since: date) -> list[dict]:
    """Booked and pending transactions since a day, as rows for `ledger.add_transactions`."""
    rows, key = [], None
    for _ in range(50):
        params = {"date_from": since.isoformat()}
        if key:
            params["continuation_key"] = key
        got = _call("GET", f"/accounts/{uid}/transactions", params=params)
        for n, t in enumerate(got.get("transactions", [])):
            if row := to_row(t, n):
                rows.append(row)
        key = got.get("continuation_key")
        if not key:
            break
    return rows


def to_pence(amount: str | float) -> int:
    return int(round(float(amount) * 100))


def to_row(t: dict, n: int = 0) -> dict | None:
    money = t.get("transaction_amount") or {}
    if money.get("amount") is None:
        return None
    amount = abs(to_pence(money["amount"]))
    if t.get("credit_debit_indicator") == "DBIT":
        amount = -amount
    day = t.get("booking_date") or t.get("value_date") or t.get("transaction_date")
    if not day:
        return None
    other = t.get("creditor") if amount < 0 else t.get("debtor")
    payee = (other or {}).get("name") or ""
    info = t.get("remittance_information") or []
    description = " ".join(info) if isinstance(info, list) else str(info)
    description = description.strip() or payee or t.get("bank_transaction_code", {}).get("description") or "Transaction"
    ref = t.get("entry_reference") or t.get("transaction_id")
    from ..ledger import external_id

    return {"day": day[:10], "amount": amount, "currency": money.get("currency"), "description": description,
            "payee": payee, "pending": t.get("status") == "PDNG",
            "external_id": f"eb:{ref}" if ref and t.get("status") != "PDNG" else external_id(day[:10], amount, description, n)}


class EnableBankingSession:
    """The session id is in each account's uid already, so the connection's own one is only needed to end it."""

    def __init__(self, _session_id: str, _save=None):
        pass

    def accounts(self) -> None:
        return None

    def balance(self, uid: str) -> int | None:
        return balance(uid)

    def transactions(self, uid: str, since: date) -> list[dict]:
        return transactions(uid, since)


PROVIDER = Provider(key="enablebanking", name="Another bank", connect="aggregator", every=timedelta(hours=6),
                    open=EnableBankingSession, revoke=end, says_why=False)
