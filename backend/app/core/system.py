"""Whether the server is up, what it can do, and what its background work is doing."""

from pathlib import Path
from typing import Annotated, Literal

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .. import (
    accounts, ai, ask as ask_module, backup_health, contacts, gcal, gmail_index, items, measures, modules, scan_tasks, tenant, voice,
)
from ..config import get_settings
from ..db import connect, kv_get, kv_set
from ..embeddings import semantic_available
from ..extract import ocr_available, ocrmypdf_available, transcription_available
from ..importers import gdrive
from ..layout import layout_available
from ..modules import Module, Routes
from ..storage import get_storage
from ..worker import worker
from . import common
from .common import check_token

routes = Routes()


@routes.get("/api/health")
def health():
    # Tells the sign-in screen which way in to offer.
    return {"ok": True, "sign_in": "google" if accounts.enabled() else "token" if common.settings.app_token else None}


class TokenIn(BaseModel):
    token: str


@routes.post("/api/auth/check")
def auth_check(body: TokenIn, request: Request):
    if not common.settings.app_token:
        return {"ok": True, "required": False}
    if refused := check_token(request, body.token):
        return refused
    resp = JSONResponse({"ok": True, "required": True})
    resp.set_cookie("recall_token", body.token, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 365,
                    secure=common.settings.public_url.startswith("https://"))
    return resp


@routes.post("/api/demo", status_code=201)
def add_demo_notes():
    from .. import demo

    try:
        added = demo.seed()
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None
    worker.wake()
    return {"added": added}


@routes.get("/api/settings")
def get_capabilities():
    return {
        "storage": get_storage().name,
        "ai": ai.available(),
        "ask": ask_module.mode(),
        "semantic": semantic_available(),
        "mail": _mail_status(),
        "ai_model": ai.model(),
        "ai_provider": ai.provider_id(),
        "ai_name": ai.name(),
        "claude_code": _claude_code(),
        "ocr": ocr_available() and ocrmypdf_available(),
        "transcription": transcription_available(),
        "whisper_model": common.settings.whisper_model,
        "layout": layout_available(),
        "auto_titles": common.settings.auto_titles,
        "voice_commands": common.settings.voice_commands if voice.available() else "off",
        # Who reads a photo of a handwritten list into tasks: Claude, Tesseract, or nobody.
        "scan_tasks": scan_tasks.available(),
        **modules.capabilities(),
        "modules_off": modules.off(),
        "sidebar": _sidebar_layout(),
        "home_buttons": _home_buttons(),
        "shortcuts": _shortcuts(),
        "units": measures.units(),
        "receipts_notebook": kv_get("receipts_notebook"),
        "gdrive_configured": gdrive.configured(),
        # Whether the Google client was pasted in Settings, where it can be changed, rather than set in .env.
        "google_client_saved": gdrive.client_from_settings_page(),
        # Whether any Google account has each ticked; `google_linked` is whether the main account is connected.
        "google_linked": gdrive.linked(),
        "gdrive_connected": bool(gdrive.with_service("drive")),
        "gmail_connected": bool(gmail_index.accounts()),
        "calendar_connected": bool(calendars := gcal.choices()),
        # Where a new event can go, and where it goes unless another is chosen.
        "calendars": calendars,
        "calendar_writer": gcal.writer() if calendars else None,
        "contacts_connected": contacts.connected(),
        # Shown on Home, so a backup that has stopped isn't found out about when it is needed.
        "backup_problems": backup_health.problems(),
        "auth_required": bool(common.settings.app_token) or accounts.enabled(),
        # Who is signed in, when accounts are on.
        "account": accounts.profile(user) if (user := tenant.current()) else None,
        # The first time a library is opened, a short welcome shows. Ones already in use are marked by db.init_db.
        "welcomed": bool(kv_get("welcomed")),
        "mcp_url": common.settings.public_url.rstrip("/") + "/mcp/",
        # Shown in the setup steps for AI agents, which only the owner can follow.
        "backend_dir": str(Path(__file__).resolve().parents[2]) if tenant.is_owner() else "",
    }


@routes.post("/api/settings/welcomed", status_code=204)
def set_welcomed():
    """The welcome has been seen or skipped, on any device, and doesn't show again."""
    kv_set("welcomed", "1")


class ModuleOn(BaseModel):
    on: bool


@routes.put("/api/settings/modules/{name}")
def set_module_on(name: str, body: ModuleOn):
    """Turn an optional module, such as Cooking or Habits, on or off."""
    try:
        return {"modules_off": modules.set_on(name, body.on)}
    except KeyError:
        raise HTTPException(404, f"There is no module called {name!r} that can be turned off") from None


class UnitsIn(BaseModel):
    units: measures.Units


@routes.put("/api/settings/units")
def set_units(body: UnitsIn):
    """Metric or imperial, for recipes and the shopping list. Kept with the library, so every device shows the same."""
    measures.set_units(body.units)
    return {"units": measures.units()}


SIDEBAR_KEY = "sidebar_layout"


class SidebarLayout(BaseModel):
    """How the sidebar is arranged: its entries in order, and where and how each shows. Entries are named by id
    ("home", "library", "link:Recipes", "group:Life"); ones not named keep their usual place and look.
    `group` is where a link was moved to: a group's name, or empty for none."""

    order: list[Annotated[str, Field(max_length=120)]] = Field(default_factory=list, max_length=200)
    show: dict[str, Literal["shown", "more", "hidden"]] = Field(default_factory=dict, max_length=200)
    display: dict[str, Literal["folder", "section"]] = Field(default_factory=dict, max_length=200)
    group: dict[str, Annotated[str, Field(max_length=120)]] = Field(default_factory=dict, max_length=200)


def _sidebar_layout() -> dict | None:
    try:
        return SidebarLayout.model_validate_json(kv_get(SIDEBAR_KEY) or "").model_dump()
    except ValueError:
        return None


@routes.put("/api/settings/sidebar")
def set_sidebar_layout(body: SidebarLayout):
    """Reorder the sidebar, move entries under More or hide them, and choose folders or sections. Kept with the
    library, so every device shows the same sidebar."""
    empty = not body.order and not body.show and not body.display and not body.group
    kv_set(SIDEBAR_KEY, None if empty else body.model_dump_json())
    return {"sidebar": _sidebar_layout()}


HOME_BUTTONS_KEY = "home_buttons"


class HomeButtons(BaseModel):
    """The buttons on Home, by id ("link:Tasks", "notes"): those shown, in order, and those taken off. One in neither,
    such as a module turned on since, is where it usually is."""

    shown: list[Annotated[str, Field(max_length=120)]] = Field(default_factory=list, max_length=200)
    hidden: list[Annotated[str, Field(max_length=120)]] = Field(default_factory=list, max_length=200)


def _home_buttons() -> dict | None:
    try:
        return HomeButtons.model_validate_json(kv_get(HOME_BUTTONS_KEY) or "").model_dump()
    except ValueError:
        return None


@routes.put("/api/settings/home-buttons")
def set_home_buttons(body: HomeButtons):
    """Choose Home's buttons and their order; none named goes back to the usual ones. Kept with the library, so every
    device shows the same ones."""
    kv_set(HOME_BUTTONS_KEY, body.model_dump_json() if body.shown or body.hidden else None)
    return {"home_buttons": _home_buttons()}


SHORTCUTS_KEY = "shortcuts"


class Shortcuts(BaseModel):
    """The keyboard shortcuts that were changed: the keys for each, by its id ("app.note": ["⌘J"]). An empty list
    leaves it without a key, and one not named keeps its usual keys."""

    keys: dict[
        Annotated[str, Field(max_length=80)],
        Annotated[list[Annotated[str, Field(min_length=1, max_length=12)]], Field(max_length=6)],
    ] = Field(default_factory=dict, max_length=300)


def _shortcuts() -> dict | None:
    try:
        return Shortcuts.model_validate_json(kv_get(SHORTCUTS_KEY) or "").keys
    except ValueError:
        return None


@routes.put("/api/settings/shortcuts")
def set_shortcuts(body: Shortcuts):
    """Change keyboard shortcuts. Kept with the library, so they're the same on every computer."""
    kv_set(SHORTCUTS_KEY, body.model_dump_json() if body.keys else None)
    return {"shortcuts": _shortcuts()}


def _claude_code() -> dict:
    from .. import claude_code

    on = claude_code.enabled()
    return {"enabled": on, **(claude_code.status() if on else {"installed": None, "signed_in": None, "plan": None,
                                                                "error": None})}


@routes.put("/api/settings/claude-code")
def set_claude_code(body: ModuleOn):
    """Ask Claude through Claude Code on this computer (a Claude subscription) instead of an API key."""
    from .. import claude_code

    claude_code.set_enabled(body.on)
    worker.wake()
    return _claude_code()


def _ai_settings() -> dict:
    current = ai.provider_id()
    providers = []
    for p in ai.PROVIDERS.values():
        key = ai.api_key(p) if p.kind != "claude_code" else None
        providers.append({
            "id": p.id, "name": p.name, "note": p.note, "keys_url": p.keys_url,
            "needs_key": p.needs_key and p.kind != "claude_code", "takes_key": p.kind != "claude_code",
            "has_key": bool(key), "key_saved": ai.key_saved(p.id),
            # Never the key itself: enough to tell which one it is, for whoever it belongs to.
            "key_hint": f"…{key[-4:]}" if key and len(key) > 8 and (ai.key_saved(p.id) or tenant.is_owner()) else None,
            "key_env": p.key_env[0] if p.key_env else None,
            "model": ai.model(p), "default_model": p.default_model,
            "custom_url": p.custom_url, "base_url": ai.base_url(p) if p.kind == "openai" else None,
            "configured": ai.configured(p) if p.id == current or p.kind != "claude_code" else None,
        })
    return {"provider": current, "available": ai.available(), "providers": providers}


@routes.get("/api/settings/ai")
def get_ai():
    """Which AI Harbour asks, and what each one needs."""
    return _ai_settings()


class AiIn(BaseModel):
    provider: str
    model: str | None = None
    # None leaves a saved key as it is; an empty string removes it.
    api_key: str | None = None
    base_url: str | None = None


@routes.put("/api/settings/ai")
def set_ai(body: AiIn):
    """Choose the AI (Claude, ChatGPT, Gemini...), its model, and its API key."""
    if body.provider not in ai.PROVIDERS:
        raise HTTPException(404, f"Harbour doesn't know an AI called {body.provider!r}")
    if body.base_url is not None:
        try:
            ai.set_base_url(body.provider, body.base_url)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
    if body.api_key is not None:
        ai.set_api_key(body.provider, body.api_key)
        if body.provider == "claude":
            ai.api_client.cache_clear()
    if body.model is not None:
        ai.set_model(body.provider, body.model)
    ai.set_provider(body.provider)
    if body.provider == "claude_code":
        from .. import claude_code

        claude_code.forget_status()
    worker.wake()
    return _ai_settings()


@routes.get("/api/settings/ai/models")
def ai_models(provider: str = Query(...)):
    """The models a provider offers this key, for picking one."""
    p = ai.PROVIDERS.get(provider)
    if not p:
        raise HTTPException(404, "No such AI")
    try:
        if p.kind == "claude_code":
            return {"models": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"]}
        if p.kind == "anthropic":
            from .. import db

            key = db.kv_get("ai_key:claude")
            return {"models": sorted(m.id for m in ai.api_client(key).models.list(limit=100))}
        from .. import openai_compat

        return {"models": openai_compat.Client(p, ai.base_url(p), ai.api_key(p), ai.public_only(p)).models()}
    except Exception as e:  # noqa: BLE001 - the person can still type a model's name
        return {"models": [], "error": ai.explain(e)}


@routes.post("/api/settings/ai/test")
def test_ai():
    """Ask the chosen AI one short question, to check the key and model work."""
    try:
        response = ai.client().messages.create(model=ai.model(), max_tokens=50, system="Answer in one word.",
                                             messages=[{"role": "user", "content": "Say hello."}])
        said = " ".join(b.text for b in response.content if b.type == "text").strip()
        return {"ok": True, "message": f"{ai.name()} ({ai.model()}) answered: {said[:80]}"}
    except Exception as e:  # noqa: BLE001 - shown to the person
        return {"ok": False, "message": ai.explain(e)}


def _mail_status() -> dict | None:
    from .. import mailin

    if not mailin.configured():
        return None
    s = get_settings()
    return {"user": s.imap_user, "folder": s.imap_folder,
            "checked_at": kv_get("mail_checked_at"), "error": kv_get("mailin_error")}


@routes.get("/api/stats")
def get_stats():
    return items.stats()


@routes.get("/api/jobs")
def list_jobs(status: str | None = None, limit: int = Query(50, ge=1, le=500)):
    with connect() as c:
        sql = "SELECT j.*, i.title FROM jobs j LEFT JOIN items i ON i.id = j.item_id"
        params: list = []
        if status:
            sql += " WHERE j.status = ?"
            params.append(status)
        sql += " ORDER BY j.id DESC LIMIT ?"
        rows = [dict(r) for r in c.execute(sql, (*params, limit))]
    for r in rows:
        if r["error"]:
            r["error"] = gdrive.explain(r["error"])["text"]
    return rows


@routes.get("/api/jobs/summary")
def jobs_summary():
    """What the background worker is doing: running jobs, queued counts by type, and recent failures."""
    with connect() as c:
        running = [dict(r) for r in c.execute(
            """SELECT j.id, j.type, j.item_id, i.title FROM jobs j LEFT JOIN items i ON i.id = j.item_id
               WHERE j.status = 'running' ORDER BY j.id""")]
        queued = {r["type"]: r["n"] for r in c.execute(
            "SELECT type, COUNT(*) AS n FROM jobs WHERE status = 'pending' GROUP BY type ORDER BY n DESC")}
        failed = [dict(r) for r in c.execute(
            """SELECT j.id, j.type, j.item_id, j.error, i.title FROM jobs j LEFT JOIN items i ON i.id = j.item_id
               WHERE j.status = 'failed' ORDER BY j.id DESC LIMIT 20""")]
        failed_total = c.execute("SELECT COUNT(*) FROM jobs WHERE status = 'failed'").fetchone()[0]
    for j in failed:
        j["error"] = gdrive.explain(j["error"] or "")["text"]
    return {"running": running, "queued": queued, "failed": failed, "failed_total": failed_total}


@routes.post("/api/jobs/retry-failed")
def retry_failed():
    with connect() as c:
        n = c.execute("UPDATE jobs SET status = 'pending', attempts = 0 WHERE status = 'failed'").rowcount
    worker.wake()
    return {"retried": n}


module = Module(name="system", routes=routes)
