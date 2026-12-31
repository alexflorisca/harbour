"""The people, places and things items are about, and the address book."""

from typing import Annotated

from fastapi import HTTPException, Path, Query
from pydantic import BaseModel, Field

from .. import contacts, entities, google_people, mentions, phone_contacts, related
from ..db import kv_get
from ..modules import Module, Routes
from ..scheduler import queue_once
from ..worker import worker

routes = Routes()


@routes.get("/api/mentions")
def things_to_mention(q: str = Query("", max_length=200), emails: bool = False):
    """Notes and files to pick from while writing, by the start of the words in their names. The people to pick from
    are those of /api/contacts."""
    return mentions.things(q, emails)


@routes.get("/api/entities")
def list_entities(q: str = "", limit: int = Query(500, le=2000)):
    return entities.listed(q, limit)


@routes.get("/api/entities/{entity_id}")
def get_entity(entity_id: str):
    return entities.get(entity_id)


class EntityPatch(BaseModel):
    hidden: bool


@routes.patch("/api/entities/{entity_id}", status_code=204)
def update_entity(entity_id: str, body: EntityPatch):
    entities.set_hidden(entity_id, body.hidden)


@routes.get("/api/contacts/status")
def contacts_status():
    return {**contacts.status(), "error": kv_get("contacts_error")}


@routes.get("/api/contacts")
def list_contacts(q: str = "", limit: int = Query(5000, le=5000)):
    """Everyone in Google Contacts, on the user's phones and everyone the user has sent mail to, one entry a person."""
    return contacts.everyone(q, limit)


@routes.get("/api/contacts/birthdays")
def list_birthdays():
    """Only those whose birthday is known, so Home needn't load everyone to mention one."""
    return [p for p in contacts.everyone() if p["birthday"]]


@routes.get("/api/contacts/person")
def get_person(id: str = Query(max_length=400)):
    """One person: a contact by id, or "mail:" and an address."""
    found = contacts.person(id)
    if not found:
        raise HTTPException(404, "They are no longer in your address book")
    return found


@routes.get("/api/contacts/related")
def get_related(id: str = Query(max_length=400)):
    """What goes with someone: the next events with them, tasks that name them and notes about them."""
    found = related.with_person(id)
    if not found:
        raise HTTPException(404, "They are no longer in your address book")
    return found


class PhoneContact(BaseModel):
    id: str
    name: str = ""
    given: str = ""
    family: str = ""
    nickname: str = ""
    org: str = ""
    title: str = ""
    phones: list[str] = []
    emails: list[str] = []


class PhoneBook(BaseModel):
    name: str = Field(max_length=200)
    version: str = Field(max_length=100)
    people: list[PhoneContact] = Field(max_length=20000)
    # True when the person has just asked for this phone's contacts, rather than the app keeping them up to date.
    asked: bool = False


Device = Annotated[str, Path(pattern=r"^[A-Za-z0-9-]{8,64}$")]


@routes.put("/api/contacts/phones/{device}")
def put_phone(device: Device, body: PhoneBook):
    """The contacts on one phone, replacing what it sent before."""
    if not phone_contacts.save(device, body.name, body.version, [p.model_dump() for p in body.people], body.asked):
        raise HTTPException(409, "This phone's contacts aren't shown in Harbour any more")
    return {"phones": phone_contacts.phones()}


@routes.delete("/api/contacts/phones/{device}", status_code=204)
def remove_phone(device: Device):
    """Harbour's copy goes. The phone's own contacts are out of its reach."""
    phone_contacts.remove(device)


@routes.post("/api/contacts/sync", status_code=202)
def sync_contacts():
    queue_once("contacts_sync", priority=-1)
    worker.wake()
    return {"queued": True}


class OwnPerson(BaseModel):
    name: str = Field(max_length=200)
    org: str = Field("", max_length=200)
    phones: list[str] = Field([], max_length=20)
    emails: list[str] = Field([], max_length=20)


def _save(body: OwnPerson, own_id: str | None = None) -> dict:
    name = " ".join(body.name.split())
    # Kept as one line with commas between, so there can be none within.
    phones = [p for p in (" ".join(p.replace(",", " ").split()) for p in body.phones) if p]
    emails = [e.strip() for e in body.emails if e.strip()]
    if not name:
        raise HTTPException(400, "Give them a name")
    if any(len(p) > 60 or not any(ch.isdigit() for ch in p) for p in phones):
        raise HTTPException(400, "That doesn’t look like a phone number")
    if any(len(e) > 320 or not contacts.ADDRESS.fullmatch(e) for e in emails):
        raise HTTPException(400, "That doesn’t look like an email address")
    try:
        found = contacts.save_own(name, " ".join(body.org.split()), phones, emails, own_id)
    except contacts.Taken as e:
        raise HTTPException(409, f"{e} already has this email address") from None
    if not found:
        raise HTTPException(404, "They are no longer in your address book")
    return found


@routes.post("/api/contacts/own", status_code=201)
def add_person(body: OwnPerson):
    """Add someone, in Google Contacts too where that's allowed."""
    return _save(body)


@routes.put("/api/contacts/own/{own_id}")
def change_person(own_id: str, body: OwnPerson):
    return _save(body, own_id)


@routes.delete("/api/contacts/own/{own_id}", status_code=204)
def delete_person(own_id: str):
    """From Google Contacts too, after time for an undo, when that is where they are."""
    try:
        contacts.delete_own(own_id)
    except google_people.CannotDelete:
        raise HTTPException(409, "They’re in Google Contacts too, where Harbour can’t delete them until you reconnect Google") from None


@routes.post("/api/contacts/own/{own_id}/restore")
def restore_person(own_id: str):
    """Undo deleting someone who is in Google Contacts too."""
    found = contacts.restore_own(own_id)
    if not found:
        raise HTTPException(404, "They are no longer in your address book")
    return found


module = Module(name="people", routes=routes)
