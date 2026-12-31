"""Reading Starling Bank accounts with a personal access token, straight from Starling's own API.

The token is made in Starling's developer portal with read-only scopes (account, balance and transactions, and
account identifiers for the sort code and account number), so it can't move money. It doesn't expire; revoking it in the portal ends access.
"""

from datetime import UTC, date, datetime, time, timedelta

import httpx

from .base import SERVICE_DOWN, BankError, Provider, error_text, local_day

API = "https://api.starlingbank.com/api/v2"
TIMEOUT = 30
# Asked for in steps, so a first sync of a long history stays within what one request returns comfortably.
WINDOW_DAYS = 90
SKIPPED = {"DECLINED", "REVERSED", "UPCOMING", "ACCOUNT_CHECK", "RETRYING", "UPCOMING_CANCELLED"}

# Starling's own spending categories, used when the merchant's name alone says nothing.
CATEGORY_HINTS = {
    "GROCERIES": "groceries", "EATING_OUT": "eating_out", "TRANSPORT": "transport", "BILLS_AND_SERVICES": "bills",
    "ENTERTAINMENT": "fun", "SHOPPING": "shopping", "HOLIDAYS": "travel", "HOME": "home", "LIFESTYLE": "fun",
    "CHARITY": "gifts", "GIFTS": "gifts", "PETS": "shopping", "FAMILY": "other", "INCOME": "income",
    "SAVING": "savings", "INVESTMENTS": "savings", "CASH": "cash", "TRANSFERS": "transfer", "PAYMENTS": "other",
    "GENERAL": "other", "MEDICAL": "health", "PERSONAL_CARE": "health", "FITNESS": "health", "COFFEE": "eating_out",
    "BUSINESS_ENTERTAINMENT": "eating_out", "DIY": "home", "GARDEN": "home", "GAMBLING": "fun",
}


def _call(token: str, path: str, params: dict | None = None) -> dict:
    try:
        res = httpx.request("GET", API + path, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                            params=params, timeout=TIMEOUT)
    except httpx.HTTPError as e:
        raise BankError("Couldn't reach Starling. Try again later.") from e
    if res.status_code in (401, 403):
        raise BankError("Starling didn't accept the token. Make a new one with the read scopes and paste it again.",
                        res.status_code)
    if res.status_code == 429:
        raise BankError("Starling asked Harbour to slow down. It will try again later.", 429, rate_limited=True)
    if res.status_code >= 500:
        raise BankError(SERVICE_DOWN, res.status_code)
    if res.status_code >= 400:
        raise BankError(error_text(res), res.status_code)
    return res.json() if res.content else {}


def _pence(money: dict | None) -> int | None:
    if not money or money.get("minorUnits") is None:
        return None
    return int(money["minorUnits"])


def accounts(token: str) -> list[dict]:
    """The accounts the token can read, each with its Spaces (savings goals) as accounts of their own."""
    found = []
    for a in _call(token, "/accounts").get("accounts", []):
        kind = {"SAVINGS": "savings", "FIXED_TERM_DEPOSIT": "savings", "LOAN": "loan"}.get(a.get("accountType", ""), "current")
        name = a.get("name") or ("Starling" if kind == "current" else kind.capitalize())
        found.append({"uid": f"{a['accountUid']}:{a['defaultCategory']}", "identity": a["accountUid"], "name": name,
                      "currency": a.get("currency") or "GBP", "kind": kind, "tail": ""})
        for space in spaces(token, a["accountUid"]):
            found.append({"uid": f"space:{a['accountUid']}:{space['uid']}", "identity": space["uid"],
                          "name": space["name"], "currency": space["currency"] or a.get("currency") or "GBP",
                          "kind": "savings", "tail": ""})
    return found


def identifiers(token: str, account_uid: str) -> dict | None:
    """The account's sort code, account number and IBAN, or None when the token wasn't given the
    account-identifier:read scope."""
    try:
        got = _call(token, f"/accounts/{account_uid}/identifiers")
    except BankError as e:
        if e.status in (401, 403):
            return None
        raise
    return {"sort_code": got.get("bankIdentifier") or "", "account_number": got.get("accountIdentifier") or "",
            "iban": got.get("iban") or ""}


def spaces(token: str, account_uid: str) -> list[dict]:
    try:
        got = _call(token, f"/account/{account_uid}/spaces")
        goals = got.get("savingsGoals", [])
    except BankError as e:
        if e.status not in (403, 404):
            raise
        try:
            goals = _call(token, f"/account/{account_uid}/savings-goals").get("savingsGoalList", [])
        except BankError:
            return []
    return [{"uid": g["savingsGoalUid"], "name": g.get("name") or "Space",
             "currency": (g.get("totalSaved") or {}).get("currency"), "saved": _pence(g.get("totalSaved"))}
            for g in goals if g.get("state", "ACTIVE") == "ACTIVE"]


def balance(token: str, uid: str) -> int | None:
    if uid.startswith("space:"):
        _, account_uid, goal_uid = uid.split(":", 2)
        return next((s["saved"] for s in spaces(token, account_uid) if s["uid"] == goal_uid), None)
    account_uid = uid.split(":", 1)[0]
    got = _call(token, f"/accounts/{account_uid}/balance")
    return _pence(got.get("effectiveBalance")) if got.get("effectiveBalance") else _pence(got.get("clearedBalance"))


def transactions(token: str, uid: str, since: date) -> list[dict]:
    """Settled and pending transactions since a day, as rows for `ledger.add_transactions`. Spaces have none of their
    own: money moving in and out of them shows on the main account."""
    if uid.startswith("space:"):
        return []
    account_uid, category_uid = uid.split(":", 1)
    rows, start, end = [], since, datetime.now(UTC).date() + timedelta(days=1)
    while start < end:
        stop = min(start + timedelta(days=WINDOW_DAYS), end)
        got = _call(token, f"/feed/account/{account_uid}/category/{category_uid}/transactions-between", {
            "minTransactionTimestamp": _stamp(start), "maxTransactionTimestamp": _stamp(stop)})
        rows += [r for item in got.get("feedItems", []) if (r := to_row(item))]
        start = stop
    return rows


def _stamp(d: date) -> str:
    return datetime.combine(d, time(), UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def to_row(item: dict) -> dict | None:
    status = item.get("status", "")
    pence = _pence(item.get("amount"))
    when = item.get("transactionTime") or item.get("settlementTime")
    if status in SKIPPED or pence is None or not when:
        return None
    amount = abs(pence) if item.get("direction") == "IN" else -abs(pence)
    payee = (item.get("counterPartyName") or "").strip()
    reference = (item.get("reference") or "").strip()
    description = reference if reference and reference.lower() != payee.lower() else payee or reference or "Transaction"
    # Money into or out of a Space is set aside or taken back, not spending.
    space = item.get("source") == "INTERNAL_TRANSFER" or item.get("counterPartyType") == "CATEGORY"
    hint = "savings" if space else CATEGORY_HINTS.get(item.get("spendingCategory") or "")
    day = local_day(when)
    return {"day": day, "amount": amount, "currency": (item.get("amount") or {}).get("currency"),
            "description": description, "payee": payee, "pending": status == "PENDING", "hint": hint,
            "fixed": space, "external_id": f"st:{item['feedItemUid']}"}


class StarlingSession:
    def __init__(self, token: str, _save=None):
        self.token = token

    def accounts(self) -> list[dict]:
        return accounts(self.token)

    def balance(self, uid: str) -> int | None:
        return balance(self.token, uid)

    def transactions(self, uid: str, since: date) -> list[dict]:
        return transactions(self.token, uid, since)

    def identifiers(self, uid: str) -> dict | None:
        return identifiers(self.token, uid.split(":")[0])


PROVIDER = Provider(key="starling", name="Starling Bank", connect="token", every=timedelta(hours=1),
                    open=StarlingSession)
