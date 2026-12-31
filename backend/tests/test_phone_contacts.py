"""Contacts copied from the user's phone, and how they're joined with the people already known."""

import pytest
from test_contacts import setup  # noqa: F401
from test_drive_and_trash import install  # noqa: F401

PHONE = "a1b2c3d4e5f6a7b8"


@pytest.fixture
def client(setup):  # noqa: F811
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def someone(id, name, phones=(), emails=(), **more):
    given, _, family = name.partition(" ")
    return {"id": id, "name": name, "given": given, "family": family, "phones": list(phones), "emails": list(emails),
            **more}


def send(client, *people, asked=True, device=PHONE, version="1"):
    return client.put(f"/api/contacts/phones/{device}",
                      json={"name": "Pixel", "version": version, "people": people, "asked": asked})


def people(client, q=""):
    return {r["name"]: r for r in client.get("/api/contacts", params={"q": q}).json()}


def names(client):
    return [r["name"] for r in client.get("/api/contacts").json()]


def test_someone_only_on_the_phone_is_listed_found_and_opened(client):
    assert send(client, someone("1", "Olu Plumber", ["+447400123456"], org="Pipes Ltd")).status_code == 200
    row = people(client)["Olu Plumber"]
    assert (row["phones"], row["emails"], row["org"]) == ("+447400123456", [], "Pipes Ltd")
    assert client.get("/api/contacts/person", params={"id": row["id"]}).json()["name"] == "Olu Plumber"
    from app import records

    found = [r for r in records._contacts(["plumber"])]
    assert [r["title"] for r in found] == ["Olu Plumber"] and "+447400123456" in found[0]["text"]


def test_someone_in_google_and_on_the_phone_is_one_person(client):
    send(client, someone("7", "Dave Jones", ["+44 7700 900123", "+442079460000"], ["home@jones.example"]),
         someone("8", "Priya Shah", ["07400 123456"]))
    assert names(client) == ["Dave Jones", "Dave Smith", "Priya Shah", "Sam Lee"]
    dave = people(client)["Dave Jones"]
    # The same number written two ways is there once, as Google has it.
    assert dave["phones"] == "07700 900123, +442079460000"
    assert dave["emails"] == ["djones@oakfield.sch.uk", "home@jones.example"]
    assert people(client)["Priya Shah"]["phones"] == "07400 123456"
    # Search and Ask have them once too, whichever copy matched, and a link to the phone's copy still opens.
    from app import records

    assert [(r["id"], r["title"]) for r in records._contacts(["jones"])] == [("people/2", "Dave Jones")]
    opened = client.get("/api/contacts/person", params={"id": f"phone:{PHONE}:7"}).json()
    assert opened["id"] == "people/2"


def test_two_people_are_never_made_one(client):
    # A couple with one landline, and a second Dave Jones with a number of his own.
    send(client, someone("1", "Ann Reed", ["020 7946 0001"], ["reeds@example.org"]),
         someone("2", "Bob Reed", ["020 7946 0001"], ["reeds@example.org"]), someone("3", "Dave Jones", ["07400 999999"]))
    assert names(client) == ["Ann Reed", "Bob Reed", "Dave Jones", "Dave Jones", "Dave Smith", "Priya Shah", "Sam Lee"]


def test_someone_known_from_mail_gets_their_number(client):
    send(client, someone("1", "Sam Lee", ["07400 123456"]))
    sam = people(client)["Sam Lee"]
    assert (sam["phones"], sam["emails"], sam["sent"]) == ("07400 123456", ["sam@example.org"], 1)
    assert names(client).count("Sam Lee") == 1


def test_sending_again_replaces_and_a_google_refresh_keeps_them(client):
    from app import contacts

    send(client, someone("1", "Olu Plumber", ["07400123456"]), someone("2", "Kit Marsh", ["07400123457"]))
    send(client, someone("1", "Olu Baker", ["07400123456"]), asked=False, version="2")
    contacts.sync()
    assert {"Olu Baker", "Dave Smith"} <= set(names(client))
    assert not {"Olu Plumber", "Kit Marsh"} & set(names(client))
    phone = client.get("/api/contacts/status").json()["phones"][0]
    assert (phone["device"], phone["name"], phone["version"], phone["count"]) == (PHONE, "Pixel", "2", 1)


def test_nothing_is_kept_unless_asked_for(client):
    assert send(client, someone("1", "Olu Plumber"), asked=False).status_code == 409
    send(client, someone("1", "Olu Plumber"))
    send(client, someone("1", "Kit Marsh"), device="f" * 16)
    assert client.delete(f"/api/contacts/phones/{PHONE}").status_code == 204
    # The phone was sending when it was turned off from elsewhere.
    assert send(client, someone("1", "Olu Plumber"), asked=False).status_code == 409
    assert "Olu Plumber" not in names(client) and "Kit Marsh" in names(client)


def test_odd_entries(client):
    send(client, someone("1", "", ["07400123456,,1#"]), someone("2", "", [], ["Only@Example.com"]), someone("3", ""),
         someone("4", "Voicemail", ["121"]), someone("5", "Balance", ["121"]))
    rows = people(client)
    assert rows["07400123456"]["phones"] == "07400123456"
    assert rows["only@example.com"]["emails"] == ["only@example.com"]
    assert {"Voicemail", "Balance"} <= set(rows)
