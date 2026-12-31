"""Emails begun by typing what to say: "email Sam that I'll be ten minutes late". Only ever a draft, which the person reads
and sends."""

import html

from app import contacts
from app.importers import gdrive
from app.spoken import Typed

from . import drafts, inbox


def _offered() -> bool:
    """Whether an email can be sent from here, by the account a draft starts on."""
    if not (accounts := inbox.accounts()):
        return False
    with gdrive.using(accounts[0]):
        return inbox.can_act()


def _person(said: str) -> dict | None:
    """Who a name or an address is, with the address to write to."""
    said = " ".join(said.split())
    if contacts.ADDRESS.fullmatch(said):
        return {"name": "", "address": said}
    found = contacts.by_whole_name().get(said.lower()) or contacts.meant_by(said)
    return {"name": found["name"], "address": found["emails"][0]} if found and found["emails"] else None


def _read(f: dict) -> dict | None:
    if not f["text"] and not f["title"]:
        return None
    to, unknown = [], []
    for said in f["people"]:
        if person := _person(said):
            to.append(person)
        else:
            unknown.append(said)
    parts = [f"Draft to {', '.join(p['name'] or p['address'] for p in to)}" if to else "Draft"]
    if unknown:
        parts.append(f"no address for {' or '.join(unknown)}")
    if f["title"]:
        parts.append(f["title"])
    return {"text": f["text"] or f["title"], "detail": " · ".join(parts), "to": to, "subject": f["title"][:300]}


def _save(action: dict) -> str:
    body = "".join(f"<p>{html.escape(line)}</p>" if line.strip() else "<p></p>" for line in action["text"].split("\n"))
    draft = drafts.create({"to": action.get("to"), "subject": action.get("subject"), "html": body})
    return f"/mail?compose={draft['id']}"


typed = (
    Typed(kind="email", label="Email draft", read=_read, save=_save, offered=_offered, what=(
        "an email to write to someone. It becomes a draft to check, and is never sent by itself. people are who it is to, by "
        "the name or address they gave; title is a short subject; text is the whole email in their voice, saying only what "
        "they asked it to, with a greeting, and no sign-off or gaps to fill in")),
)
