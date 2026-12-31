"""Harbour in Claude's own apps: saying yes to Claude, ending a connection, and the plugin to add there."""

import io
import json
import zipfile
from pathlib import Path

from fastapi import HTTPException, Response
from pydantic import BaseModel, Field

from .. import claude_link, tenant
from ..modules import Module, Routes

routes = Routes()

PLUGIN = Path(__file__).resolve().parents[3] / "extension" / "claude"


@routes.get("/api/claude")
def claude_status():
    return {"on": claude_link.on(), "address": claude_link.address(), "links": claude_link.links(tenant.current())}


class Asked(BaseModel):
    """What Claude put in the address of the page, and whether the person said yes."""

    allow: bool
    response_type: str = Field("", max_length=100)
    client_id: str = Field("", max_length=500)
    redirect_uri: str = Field("", max_length=500)
    code_challenge: str = Field("", max_length=200)
    code_challenge_method: str = Field("", max_length=20)
    state: str = Field("", max_length=4000)
    resource: str = Field("", max_length=500)


@routes.post("/api/claude/answer")
def claude_answer(body: Asked):
    if not claude_link.on():
        raise HTTPException(409, "This Harbour isn't open to Claude.")
    try:
        claude_link.check_request(**body.model_dump(exclude={"allow", "state"}))
    except claude_link.Refused as e:
        raise HTTPException(400, str(e)) from None
    if not body.allow:
        return {"go": claude_link.deny(body.redirect_uri, body.state)}
    return {"go": claude_link.allow(tenant.current(), client_id=body.client_id, redirect_uri=body.redirect_uri,
                                    code_challenge=body.code_challenge, state=body.state)}


@routes.delete("/api/claude/links/{link_id}", status_code=204)
def claude_disconnect(link_id: str):
    claude_link.end(tenant.current(), link_id)


@routes.get("/api/claude/plugin")
def claude_plugin():
    """The plugin in extension/claude, with this Harbour's own address in it."""
    if not claude_link.on():
        raise HTTPException(409, "This Harbour isn't open to Claude.")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(PLUGIN.rglob("*")):
            if path.is_file() and path.name != ".DS_Store":
                z.write(path, path.relative_to(PLUGIN).as_posix())
        z.writestr(".mcp.json", json.dumps({"mcpServers": {"harbour": {"type": "http", "url": claude_link.address()}}}, indent=2))
    return Response(out.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="harbour-for-claude.zip"'})


module = Module(name="claude_app", routes=routes)
