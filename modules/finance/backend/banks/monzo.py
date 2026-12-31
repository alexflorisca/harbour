"""Reading Monzo accounts straight from Monzo's own developer API.

Monzo's API is free for your own accounts, but differs from Starling's in a few ways this module smooths over:

- No personal token to paste: you make an OAuth client at developers.monzo.com (confidential, so it gets refresh
  tokens), and Harbour signs in through Monzo's page, which emails you a link.
- A new sign-in can read nothing until you approve it in the Monzo app. Until then calls fail with
  `forbidden.insufficient_permissions`, which reads as "waiting", not as an error.
- Full history can only be read in the first 5 minutes after approving; after that, only the last 90 days. So the
  first sync runs as soon as the app approves, and later ones never ask further back than that.
- Access tokens last about 6 hours. Each refresh token works once, so the new pair is saved before it's used.
- Pots are Monzo's Spaces: savings accounts of their own, and money moved to or from them is set aside, not spent.
- Amounts are signed minor units already; pending means `settled` is empty; declined ones carry a `decline_reason`.

Credentials are kept on the connection as JSON: client id and secret, access and refresh tokens, and when the access
token runs out.
"""

import json
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import httpx

from .base import SERVICE_DOWN, BankError, Provider, error_text, local_day

API = "https://api.monzo.com"
AUTH = "https://auth.monzo.com/"
TIMEOUT = 30
PAGE = 100
# Monzo allows 90 days once the first 5 minutes are up; a day spare for time zones.
RECENT_DAYS = 89
# Refreshes a little early, so a token doesn't run out halfway through a sync.
EARLY = 300

KINDS = {"uk_retail": ("Monzo", "current"), "uk_retail_joint": ("Joint account", "current"),
         "uk_monzo_flex": ("Monzo Flex", "credit"), "uk_business": ("Monzo Business", "current"),
         "uk_loan": ("Monzo Loan", "loan")}
SKIPPED_KINDS = {"uk_prepaid", "uk_rewards"}

# Monzo's own spending categories, used when the merchant's name alone says nothing.
CATEGORY_HINTS = {
    "groceries": "groceries", "eating_out": "eating_out", "transport": "transport", "bills": "bills",
    "entertainment": "fun", "shopping": "shopping", "holidays": "travel", "personal_care": "health",
    "charity": "gifts", "gifts": "gifts", "cash": "cash", "income": "income", "savings": "savings",
    "transfers": "transfer", "family": "other",
}


def authorize_url(client: dict, redirect: str, state: str) -> str:
    return str(httpx.URL(AUTH, params={"client_id": client["client_id"], "redirect_uri": redirect,
                                       "response_type": "code", "state": state}))


def _token(form: dict) -> dict:
    try:
        res = httpx.request("POST", API + "/oauth2/token", data=form, timeout=TIMEOUT)
    except httpx.HTTPError as e:
        raise BankError("Couldn't reach Monzo. Try again later.") from e
    if res.status_code >= 500:
        raise BankError(SERVICE_DOWN, res.status_code)
    if res.status_code >= 400:
        raise BankError("Monzo signed Harbour out. Connect Monzo again to keep it up to date.", 401)
    got = res.json()
    if not got.get("refresh_token"):
        raise BankError("Monzo didn't give Harbour a way to stay signed in. Make the client Confidential at "
                        "developers.monzo.com and connect again.", 400)
    return {"access_token": got["access_token"], "refresh_token": got["refresh_token"],
            "expires_at": int(time.time()) + int(got.get("expires_in") or 21600)}


def finish(client: dict, redirect: str, code: str) -> str:
    """Swaps the code Monzo sent back for tokens, and returns the credentials to keep."""
    got = _token({"grant_type": "authorization_code", "client_id": client["client_id"],
                  "client_secret": client["client_secret"], "redirect_uri": redirect, "code": code})
    return json.dumps({"client_id": client["client_id"], "client_secret": client["client_secret"], **got})


def revoke(credentials: str) -> None:
    try:
        token = json.loads(credentials)["access_token"]
        httpx.request("POST", API + "/oauth2/logout", headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)
    except (ValueError, KeyError, httpx.HTTPError):
        pass


class MonzoSession:
    def __init__(self, credentials: str, save: Callable[[str], None] | None = None):
        self.cred = json.loads(credentials)
        self.save = save or (lambda _: None)
        self._pots: dict[str, str] = {}

    # ---- Calls -------------------------------------------------------------------------------------------------

    def _refresh(self) -> None:
        got = _token({"grant_type": "refresh_token", "client_id": self.cred["client_id"],
                      "client_secret": self.cred["client_secret"], "refresh_token": self.cred["refresh_token"]})
        self.cred.update(got)
        self.save(json.dumps(self.cred))

    def _call(self, path: str, params: dict | list | None = None, retried: bool = False) -> dict:
        if self.cred.get("expires_at", 0) - EARLY < time.time() and not retried:
            self._refresh()
        try:
            res = httpx.request("GET", API + path, headers={"Authorization": f"Bearer {self.cred['access_token']}"},
                                params=params, timeout=TIMEOUT)
        except httpx.HTTPError as e:
            raise BankError("Couldn't reach Monzo. Try again later.") from e
        if res.status_code == 401 and not retried:
            self._refresh()
            return self._call(path, params, retried=True)
        if res.status_code == 401:
            raise BankError("Monzo signed Harbour out. Connect Monzo again to keep it up to date.", 401)
        if res.status_code == 403:
            code = _code(res)
            if code == "forbidden.insufficient_permissions":
                raise BankError("Open the Monzo app and approve Harbour to finish connecting.", 403, waiting=True)
            if code == "forbidden.verification_required":
                raise TooFarBack()
            raise BankError(error_text(res), 403)
        if res.status_code == 429:
            raise BankError("Monzo asked Harbour to slow down. It will try again later.", 429, rate_limited=True)
        if res.status_code >= 500:
            raise BankError(SERVICE_DOWN, res.status_code)
        if res.status_code >= 400:
            raise BankError(error_text(res), res.status_code)
        return res.json() if res.content else {}

    # ---- Session -----------------------------------------------------------------------------------------------

    def accounts(self) -> list[dict]:
        """Open accounts, each with its pots as savings accounts of their own. Monzo lists sort codes and account
        numbers with the accounts."""
        found = []
        for a in self._call("/accounts").get("accounts", []):
            if a.get("closed") or a.get("type") in SKIPPED_KINDS:
                continue
            name, kind = KINDS.get(a.get("type", ""), ("Monzo", "current"))
            found.append({"uid": a["id"], "identity": a["id"], "name": name, "currency": a.get("currency") or "GBP",
                          "kind": kind, "tail": "", "sort_code": a.get("sort_code") or "",
                          "account_number": a.get("account_number") or ""})
            for pot in self._pot_list(a["id"]):
                found.append({"uid": f"space:{a['id']}:{pot['id']}", "identity": pot["id"],
                              "name": pot.get("name") or "Pot", "currency": pot.get("currency") or "GBP",
                              "kind": "savings", "tail": ""})
        return found

    def _pot_list(self, account_id: str) -> list[dict]:
        try:
            pots = self._call("/pots", {"current_account_id": account_id}).get("pots", [])
        except BankError as e:
            if e.status not in (400, 403, 404) or e.waiting:
                raise
            return []
        live = [p for p in pots if not p.get("deleted")]
        self._pots.update({p["id"]: p.get("name") or "Pot" for p in live})
        return live

    def balance(self, uid: str) -> int | None:
        if uid.startswith("space:"):
            _, account_id, pot_id = uid.split(":", 2)
            pot = next((p for p in self._pot_list(account_id) if p["id"] == pot_id), None)
            return int(pot["balance"]) if pot and pot.get("balance") is not None else None
        got = self._call("/balance", {"account_id": uid})
        return int(got["balance"]) if got.get("balance") is not None else None

    def transactions(self, uid: str, since: date) -> list[dict]:
        """Pots have none of their own: money moving in and out of them shows on the main account. Asking further
        back than Monzo allows (after the first 5 minutes) asks again for the last 90 days."""
        if uid.startswith("space:"):
            return []
        if not self._pots:
            self._pot_list(uid)
        try:
            return self._since(uid, since)
        except TooFarBack:
            recent = date.today() - timedelta(days=RECENT_DAYS)
            if since >= recent:
                raise BankError("Monzo wants Harbour approved again. Connect Monzo again.", 403) from None
            return self._since(uid, recent)

    def _since(self, uid: str, since: date) -> list[dict]:
        rows, cursor = [], datetime.combine(since, datetime.min.time(), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        for _ in range(500):
            page = self._call("/transactions", [("account_id", uid), ("since", cursor), ("limit", PAGE),
                                                ("expand[]", "merchant")]).get("transactions", [])
            rows += [r for t in page if (r := to_row(t, self._pots))]
            if len(page) < PAGE:
                break
            cursor = page[-1]["id"]
        return rows

    def identifiers(self, uid: str) -> dict | None:
        return None


class TooFarBack(BankError):
    def __init__(self):
        super().__init__("Monzo only lets Harbour read the last 90 days now.", 403)


def _code(res) -> str:
    try:
        return str(res.json().get("code") or "")
    except (ValueError, AttributeError):
        return ""


def to_row(t: dict, pots: dict[str, str] | None = None) -> dict | None:
    amount = t.get("amount")
    if t.get("decline_reason") or not amount or not t.get("created"):
        return None
    metadata = t.get("metadata") or {}
    merchant = t.get("merchant") if isinstance(t.get("merchant"), dict) else {}
    counterparty = t.get("counterparty") or {}
    pot_id = metadata.get("pot_id") or (t["description"] if str(t.get("description", "")).startswith("pot_") else "")
    # Money into or out of a pot is set aside or taken back, not spending.
    pot = bool(pot_id)
    raw = (t.get("description") or "").strip()
    if pot:
        payee = (pots or {}).get(pot_id) or "Pot"
        raw = ""
    else:
        payee = (merchant.get("name") or counterparty.get("name") or "").strip()
    reference = (t.get("notes") or "").strip() or raw
    description = reference if reference and reference.lower() != payee.lower() else payee or reference or "Transaction"
    hint = "savings" if pot else CATEGORY_HINTS.get(t.get("category") or "")
    return {"day": local_day(t["created"]), "amount": int(amount), "currency": t.get("currency"),
            "description": description, "payee": payee, "pending": not t.get("settled"), "hint": hint,
            "fixed": pot, "external_id": f"mz:{t['id']}"}


PROVIDER = Provider(key="monzo", name="Monzo", connect="oauth", every=timedelta(hours=1), open=MonzoSession,
                    recent_days=RECENT_DAYS, revoke=revoke, authorize=authorize_url, exchange=finish)
