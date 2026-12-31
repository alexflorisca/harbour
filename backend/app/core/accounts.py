"""Who may use this Harbour, when people sign in with their own accounts."""

from fastapi import HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from .. import accounts, tenant
from ..modules import Module, Routes
from ..web import SESSION_COOKIE

routes = Routes()


@routes.post("/api/auth/signout", status_code=204)
def sign_out(request: Request):
    accounts.end_session(request.cookies.get(SESSION_COOKIE, ""))
    resp = Response(status_code=204)
    resp.delete_cookie(SESSION_COOKIE)
    resp.delete_cookie("recall_token")
    return resp


def _owner_only() -> None:
    user = tenant.current()
    if not (accounts.enabled() and user and user.owner):
        raise HTTPException(403, "only the owner can do this")


@routes.get("/api/accounts")
def list_accounts():
    _owner_only()
    return accounts.people()


class InviteIn(BaseModel):
    email: str


@routes.post("/api/accounts/invites", status_code=204)
def invite_person(body: InviteIn):
    _owner_only()
    try:
        accounts.invite(body.email)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@routes.delete("/api/accounts/invites/{email}", status_code=204)
def cancel_invite(email: str):
    _owner_only()
    accounts.uninvite(email)


@routes.delete("/api/accounts/users/{user_id}", status_code=204)
def remove_person(user_id: str):
    _owner_only()
    if user_id == tenant.current().id:
        raise HTTPException(400, "you can't remove yourself")
    accounts.remove(user_id)


module = Module(name="accounts", routes=routes)
