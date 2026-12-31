import html
import logging
from datetime import date
from typing import Annotated, Literal

from fastapi import File, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import AfterValidator, BaseModel, Field

from app.modules import Routes
from app.web import DAY

from . import banks, categories, ledger, plan, receipts, statements, sync
from .banks import enablebanking as eb

routes = Routes()
log = logging.getLogger(__name__)
MAX_STATEMENT = 20 * 1024 * 1024


@routes.get("/api/finance")
def overview(today: str | None = Query(default=None, pattern=DAY)):
    """This month's plan, accounts, bills coming up and goals, for the client's date (its time zone)."""
    o = plan.overview(date.fromisoformat(today) if today else None)
    return {**o, "links": sync.links(), "bank_sync": eb.configured(), "banks": banks.listed(),
            "category_list": [{"key": k, "label": label, "kind": kind} for k, label, kind in categories.CATEGORIES]}


@routes.get("/api/finance/transactions")
def list_transactions(since: str | None = Query(default=None, pattern=DAY), until: str | None = Query(default=None, pattern=DAY),
                      account: str | None = None, category: str | None = None, q: str | None = None,
                      before: str | None = None, limit: int = Query(default=100, ge=1, le=500)):
    return receipts.attach(ledger.transactions(since, until, account, category, q, limit, before))


@routes.get("/api/finance/transactions/{transaction_id}")
def one_transaction(transaction_id: str):
    found = receipts.attach(ledger.transactions(only=transaction_id))
    if not found:
        raise HTTPException(404, "No such transaction")
    return found[0]


@routes.get("/api/finance/transactions/{transaction_id}/receipts")
def receipt_choices(transaction_id: str, q: str = Query(default="", max_length=200)):
    """Receipts this payment could be given, the likeliest first."""
    try:
        return receipts.choices(transaction_id, q)
    except KeyError:
        raise HTTPException(404, "No such transaction") from None


class ReceiptIn(BaseModel):
    # A receipt's id, "" for none, or null to have it worked out again.
    receipt_id: str | None = Field(max_length=64)


@routes.put("/api/finance/transactions/{transaction_id}/receipt", status_code=204)
def choose_receipt(transaction_id: str, body: ReceiptIn):
    try:
        receipts.choose(transaction_id, body.receipt_id)
    except KeyError:
        raise HTTPException(404, "No such transaction or receipt") from None


def _known(category: str) -> str:
    if category not in categories.KEYS:
        raise ValueError("No such category")
    return category


Category = Annotated[str, AfterValidator(_known)]


class CategoryIn(BaseModel):
    category: str
    everywhere: bool = True


@routes.put("/api/finance/transactions/{transaction_id}/category")
def set_category(transaction_id: str, body: CategoryIn):
    if body.category not in categories.KEYS:
        raise HTTPException(422, "No such category")
    try:
        return ledger.set_category(transaction_id, body.category, body.everywhere)
    except KeyError:
        raise HTTPException(404, "No such transaction") from None


class CategoryUndo(BaseModel):
    merchant: str | None = Field(max_length=120)
    rule: Category | None
    transactions: dict[str, tuple[Category, Literal["guess", "rule", "bank", "pair", "me"]]]


@routes.post("/api/finance/transactions/category/undo", status_code=204)
def undo_category(body: CategoryUndo):
    ledger.undo_category(body.merchant, body.rule, body.transactions)


class PlaceIn(BaseModel):
    merchant: str = Field(min_length=1, max_length=120)
    transaction_id: str
    category: str


@routes.post("/api/finance/places")
def sort_place(body: PlaceIn):
    """Answers "what is this?" for a place in Other: every payment from there moves, and it isn't asked again."""
    if body.category not in categories.KEYS:
        raise HTTPException(422, "No such category")
    ledger.mark_reviewed(body.merchant)
    if body.category == "other":
        return {"merchant": body.merchant, "moved": 0}
    try:
        return ledger.set_category(body.transaction_id, body.category)
    except KeyError:
        raise HTTPException(404, "No such transaction") from None


class NoteIn(BaseModel):
    note: str = Field(max_length=500)


@routes.put("/api/finance/transactions/{transaction_id}/note", status_code=204)
def set_note(transaction_id: str, body: NoteIn):
    if not ledger.set_note(transaction_id, body.note.strip()):
        raise HTTPException(404, "No such transaction")


# ---- Accounts ------------------------------------------------------------------------------------------------------

class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: str = Field(default="current", pattern="^(" + "|".join(ledger.ACCOUNT_KINDS) + ")$")
    currency: str = Field(default="GBP", pattern="^[A-Za-z]{3}$")
    balance: int | None = None


class AccountPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    kind: str | None = Field(default=None, pattern="^(" + "|".join(ledger.ACCOUNT_KINDS) + ")$")
    balance: int | None = None
    hidden: bool | None = None
    sort_code: str | None = Field(default=None, pattern=r"^(\d{2}-?\d{2}-?\d{2})?$")
    account_number: str | None = Field(default=None, pattern=r"^\d{0,10}$")


@routes.post("/api/finance/accounts", status_code=201)
def add_account(body: AccountIn):
    return ledger.account(ledger.add_account(body.name.strip(), body.kind, body.currency, body.balance))


@routes.patch("/api/finance/accounts/{account_id}")
def update_account(account_id: str, body: AccountPatch):
    changes = body.model_dump(exclude_none=True)
    if "sort_code" in changes:
        changes["sort_code"] = changes["sort_code"].replace("-", "")
    if not ledger.update_account(account_id, changes):
        raise HTTPException(404, "No such account")
    return ledger.account(account_id) or {}


@routes.post("/api/finance/accounts/{account_id}/statement")
async def import_statement(account_id: str, file: UploadFile = File(...)):
    """Adds the transactions in a CSV or OFX statement to an account, skipping any already there."""
    if not ledger.account(account_id):
        raise HTTPException(404, "No such account")
    data = await file.read(MAX_STATEMENT + 1)
    if len(data) > MAX_STATEMENT:
        raise HTTPException(413, "That file is too big for a statement.")
    try:
        rows = statements.read(file.filename or "", data)
    except statements.StatementError as e:
        raise HTTPException(422, str(e)) from None
    added = ledger.add_transactions(account_id, rows)
    if added:
        from app.scheduler import queue_once

        queue_once("finance_receipts", {"full": True}, priority=-1)
    # A statement with a balance column says what the account held after its last transaction: an account kept by
    # hand then needs no balance typed in. One the bank keeps up to date is left to the bank.
    account = ledger.account(account_id) or {}
    closing = statements.closing_balance(rows)
    balance = None
    if closing and not account.get("link_id") and closing[0] >= (account.get("balance_at") or "")[:10]:
        day, balance = closing
        ledger.set_balance(account_id, balance, day)
    return {"found": len(rows), "added": added, "balance": balance}


# ---- Plan ----------------------------------------------------------------------------------------------------------

class PlanIn(BaseModel):
    payday: int | None = Field(default=None, ge=1, le=31)
    income: int | None = Field(default=None, ge=0)
    clear: list[str] = []


@routes.patch("/api/finance/plan")
def update_plan(body: PlanIn):
    changes = body.model_dump(exclude_none=True, exclude={"clear"})
    for k in body.clear:
        if k in ("payday", "income"):
            changes[k] = None
    return ledger.update_plan_settings(changes)


class MerchantIn(BaseModel):
    merchant: str = Field(min_length=1, max_length=120)
    regular: bool


class SkipIn(BaseModel):
    id: str = Field(min_length=1, max_length=140)
    day: str = Field(pattern=DAY)
    skip: bool = True


@routes.put("/api/finance/skip")
def skip_payment(body: SkipIn):
    """Says an expected payment won't happen this time (a cancelled appointment, a month off), or will after all."""
    return ledger.skip(body.id, body.day, body.skip)


@routes.put("/api/finance/regular")
def set_regular(body: MerchantIn):
    """Says whether something found to come round regularly really is a bill."""
    skip = [m for m in ledger.plan_settings()["not_bills"] if m != body.merchant]
    return ledger.update_plan_settings({"not_bills": skip if body.regular else [*skip, body.merchant]})


class GoalIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    target: int = Field(gt=0)
    saved: int = Field(default=0, ge=0)
    by_day: str | None = Field(default=None, pattern=DAY)


class GoalPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    target: int | None = Field(default=None, gt=0)
    saved: int | None = Field(default=None, ge=0)
    by_day: str | None = Field(default=None, pattern=DAY)
    archived: bool | None = None


@routes.post("/api/finance/goals", status_code=201)
def add_goal(body: GoalIn):
    return {"id": ledger.add_goal(body.name.strip(), body.target, body.saved, body.by_day)}


@routes.patch("/api/finance/goals/{goal_id}", status_code=204)
def update_goal(goal_id: str, body: GoalPatch):
    if not ledger.update_goal(goal_id, body.model_dump(exclude_unset=True)):
        raise HTTPException(404, "No such goal")


# ---- Bank connections ----------------------------------------------------------------------------------------------

def _bank_error(e: banks.BankError) -> HTTPException:
    return HTTPException(502 if e.status >= 500 or not e.status else 400, str(e))


@routes.get("/api/finance/banks")
def bank_list(country: str = Query(default="GB", pattern="^[A-Za-z]{2}$")):
    try:
        return eb.banks(country)
    except banks.BankError as e:
        raise _bank_error(e) from None


class ConnectIn(BaseModel):
    bank: str = Field(min_length=1, max_length=200)
    country: str = Field(default="GB", pattern="^[A-Za-z]{2}$")
    max_seconds: int | None = None
    link_id: str | None = None


@routes.post("/api/finance/connect")
def connect(body: ConnectIn):
    """Starts connecting a bank, or renewing a connection: the browser goes to the returned page at the bank."""
    try:
        return {"url": sync.begin(body.bank, body.country, body.max_seconds, body.link_id)}
    except banks.BankError as e:
        raise _bank_error(e) from None


def _page(text: str, status: int) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><meta name=viewport content='width=device-width'><title>Harbour</title>"
        "<body style='font:16px system-ui;max-width:28rem;margin:4rem auto;padding:0 1rem;color:#333'>"
        f"<p>{html.escape(text)}</p><p><a href='/money'>Back to Money</a></p>", status_code=status)


@routes.get(eb.CALLBACK, include_in_schema=False)
def bank_callback(state: str = "", code: str | None = None, error: str | None = None,
                  error_description: str | None = None):
    """Where the bank sends the browser back once access is approved (or refused)."""
    if error or not code:
        return _page(f"The bank didn't connect{': ' + error_description if error_description else '.'}", 400)
    try:
        link_id = sync.complete(state, code)
    except banks.BankError as e:
        return _page(str(e), 400)
    try:
        sync.sync_link(link_id)
    except Exception:
        log.exception("first sync of a new bank connection didn't finish")
    return RedirectResponse("/money?bank=connected", status_code=303)


def _first_sync(link_id: str) -> dict:
    try:
        added = sync.sync_link(link_id)
    except banks.BankError as e:
        raise _bank_error(e) from None
    return {"id": link_id, "added": added, "waiting": sync.waiting(link_id)}


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=2000)


@routes.post("/api/finance/banks/{provider}/token")
def connect_with_token(provider: str, body: TokenIn):
    """Connects a bank with a read-only token made at the bank (Starling), and brings in its history."""
    try:
        link_id = sync.connect_token(provider, body.token.strip())
    except banks.BankError as e:
        raise _bank_error(e) from None
    return _first_sync(link_id)


class OAuthStartIn(BaseModel):
    client_id: str = Field(min_length=8, max_length=200)
    client_secret: str = Field(min_length=8, max_length=400)
    # Where the bank sends the browser back: this page's own address, as registered with the bank.
    redirect: str = Field(pattern=r"^https?://[^/?#]+/money/back/[a-z]+$", max_length=300)
    link_id: str | None = None


@routes.post("/api/finance/banks/{provider}/start")
def start_oauth(provider: str, body: OAuthStartIn):
    """Starts connecting a bank that signs in on its own page (Monzo): the browser goes to the returned page."""
    if body.client_secret.strip().startswith("mnzpub"):
        raise HTTPException(400, "That's a public client. Make a Confidential one at developers.monzo.com, so Harbour "
                                 "can stay signed in.")
    if not body.redirect.endswith(f"/money/back/{provider}"):
        raise HTTPException(422, "That isn't this bank's return address.")
    try:
        url = sync.begin_oauth(provider, {"client_id": body.client_id.strip(),
                                          "client_secret": body.client_secret.strip()}, body.redirect, body.link_id)
    except banks.BankError as e:
        raise _bank_error(e) from None
    return {"url": url}


class OAuthFinishIn(BaseModel):
    state: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=4000)


@routes.post("/api/finance/banks/{provider}/finish")
def finish_oauth(provider: str, body: OAuthFinishIn):
    """Finishes signing in once the bank sends the browser back, and tries the first sync (which waits, for Monzo,
    until it's approved in the app)."""
    try:
        link_id = sync.finish_oauth(provider, body.state, body.code)
    except banks.BankError as e:
        raise _bank_error(e) from None
    return _first_sync(link_id)


@routes.post("/api/finance/links/{link_id}/sync")
def sync_now(link_id: str):
    try:
        return {"added": sync.sync_link(link_id), "waiting": sync.waiting(link_id)}
    except banks.BankError as e:
        raise _bank_error(e) from None


@routes.delete("/api/finance/links/{link_id}", status_code=204)
def disconnect(link_id: str):
    if not sync.disconnect(link_id):
        raise HTTPException(404, "No such connection")
