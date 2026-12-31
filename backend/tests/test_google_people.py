"""People added in Harbour, kept in step with a pretend Google Contacts."""

import copy
import re
from datetime import UTC, datetime, timedelta

import pytest
import requests
from fastapi.testclient import TestClient
from test_drive_and_trash import connect_google, drain, install, sql  # noqa: F401

KIM = {"name": "Kim Hale", "org": "", "phones": ["07700 900111"], "emails": ["kim@example.org"]}
LENA = {"name": "Lena Ortiz", "org": "Quay Vets", "phones": ["07700 900456"], "emails": ["lena@example.net"]}


class FakeContacts:
    """Google's rules that matter here: a stale etag is refused, each field sent replaces all of it, and only what was
    sent is kept. `behind` holds back what the list shows, as Google's does for some minutes."""

    def __init__(self):
        self.people: dict[str, dict] = {}
        self.made = 0
        self.changes = 0
        self.fail = None
        self.behind = None
        self.before_update = None
        self.asked: list[tuple[str, str]] = []
        self.edit("people/old", names=[{"displayName": "Dave Jones", "givenName": "Dave", "familyName": "Jones"}],
                  emailAddresses=[{"value": "djones@example.edu"}])

    def edit(self, name, **fields):
        self.changes += 1
        at = (datetime.now(UTC) + timedelta(milliseconds=self.changes)).isoformat().replace("+00:00", "Z")
        p = self.people.setdefault(name, {"resourceName": name})
        p.update(copy.deepcopy(fields))
        for n in p.get("names", []):
            n["displayName"] = " ".join(w for w in (n.get("givenName"), n.get("familyName")) if w) or n["displayName"]
        p["etag"] = f"e{self.changes}"
        p["metadata"] = {"sources": [{"type": "CONTACT", "id": name, "etag": p["etag"], "updateTime": at}]}
        return p

    def __call__(self, method, url, params=None, json=None, **_):
        from app.importers import gdrive

        path = url.split("/v1/")[1]
        if path == "people/me/connections":
            return Reply({"connections": list((self.people if self.behind is None else self.behind).values())})
        if path == "otherContacts":
            return Reply({})
        self.asked.append((method, path))
        if self.fail == "refused":
            raise gdrive.DriveError("Drive API 400: Invalid phone number")
        if path == "people:createContact":
            if self.fail == "down":
                raise gdrive.DriveError("Drive API 503: The service is currently unavailable.")
            self.made += 1
            p = self.edit(f"people/new{self.made}", **json)
            if self.fail == "lost answer":
                raise requests.ConnectionError("Connection reset")
            return Reply(p)
        name = path.split(":")[0]
        if name not in self.people:
            raise gdrive.DriveError("Drive API 404: Requested entity was not found.")
        if path.endswith(":deleteContact"):
            del self.people[name]
            return Reply({})
        if path.endswith(":updateContact"):
            if self.before_update:
                self.before_update, change = None, self.before_update
                change()
            if json["metadata"]["sources"][0]["etag"] != self.people[name]["etag"]:
                raise gdrive.DriveError("Drive API 400: Request person.etag is different than the current person.etag. "
                                        "Clear local cache and get the latest person.")
            return Reply(self.edit(name, **{f: json.get(f, []) for f in params["updatePersonFields"].split(",")}))
        return Reply(self.people[name])

    def values(self, name, field):
        return [v["value"] for v in self.people[name].get(field, [])]


class Reply:
    def __init__(self, data):
        self.data = copy.deepcopy(data)

    def json(self):
        return self.data


@pytest.fixture
def client(install):  # noqa: F811
    from app.main import app

    return TestClient(app)


@pytest.fixture
def google(client, monkeypatch):
    from app import contacts
    from app.importers import gdrive

    fake = FakeContacts()
    monkeypatch.setattr(gdrive, "call", fake)
    connect_google(scopes=gdrive.ALL_SCOPES)
    contacts.sync()
    return fake


def add(client, p=KIM):
    return client.post("/api/contacts/own", json=p).json()


def change(client, person, **fields):
    now = {"name": person["name"], "org": person["org"] or "", "phones": person["phones"].split(", "), "emails": person["emails"]}
    return client.put(f"/api/contacts/own/{person['id']}", json={**now, **fields})


def names(client):
    return sorted(p["name"] for p in client.get("/api/contacts").json())


def later(minutes):
    """Move everything Harbour did back in time."""
    from app.db import transaction

    at = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with transaction() as c:
        c.execute("UPDATE contacts SET google_sent = ? WHERE google_sent != ''", (at,))
        c.execute("UPDATE jobs SET run_after = NULL WHERE type = 'contacts_push'")


def test_someone_added_here_is_made_once_in_google_and_listed_once(client, google):
    from app import contacts

    kim = add(client)
    drain()
    made = google.people["people/new1"]
    assert (made["names"][0]["givenName"], made["names"][0]["familyName"]) == ("Kim", "Hale")
    assert google.values("people/new1", "phoneNumbers") == ["07700 900111"]
    contacts.sync()
    contacts.sync()
    assert google.made == 1
    assert names(client) == ["Dave Jones", "Kim Hale"]
    assert client.get("/api/contacts/person", params={"id": kim["id"]}).json()["in_google"]


def test_people_added_before_it_was_allowed_are_saved_once_it_is(client, google):
    from app import contacts
    from app.importers import gdrive

    connect_google(scopes=[s for s in gdrive.ALL_SCOPES if s != gdrive.CONTACTS_WRITE_SCOPE])
    add(client)
    # Someone Google already has under another address, but the same name and number, isn't made again.
    add(client, LENA)
    google.edit("people/lena", names=[{"givenName": "Lena", "familyName": "Ortiz"}], phoneNumbers=[{"value": "07700900456"}])
    drain()
    contacts.sync()
    status = client.get("/api/contacts/status").json()
    assert (status["saves"], status["only_here"], google.asked) == (False, 2, [])

    connect_google(scopes=gdrive.ALL_SCOPES)
    contacts.sync()
    assert google.asked == [("POST", "people:createContact")]
    assert google.values("people/new1", "emailAddresses") == ["kim@example.org"]


@pytest.mark.parametrize("how, made", [("lost answer", True), ("down", False)])
def test_when_googles_answer_never_comes_nobody_is_made_twice(client, google, how, made):
    from app import contacts

    google.fail = how
    add(client)
    drain()
    google.fail = None
    google.behind = {}
    contacts.sync()
    drain()
    # Google's list may not show them yet, so it's too soon to tell.
    assert google.made == int(made)
    google.behind = None
    later(20)
    contacts.sync()
    contacts.sync()
    assert google.made == 1
    assert names(client) == ["Dave Jones", "Kim Hale"]


def test_a_change_here_leaves_the_rest_of_them_in_google_alone(client, google):
    kim = add(client)
    drain()
    # Since then, in Google: a label, another number and a second job.
    google.edit("people/new1", phoneNumbers=[{"value": "07700 900111", "type": "mobile"}, {"value": "020 7946 0000", "type": "work"}],
                organizations=[{"name": "Oak & Co", "title": "Baker"}], biographies=[{"value": "Met at the fair"}])
    google.before_update = lambda: google.edit("people/new1", nicknames=[{"value": "Kimmy"}])

    assert change(client, kim, name="Kim Hale-Reed", phones=["07700 900111", "07700 900222"]).status_code == 200
    drain()
    now = google.people["people/new1"]
    assert now["names"][0]["familyName"] == "Hale-Reed"
    assert [(p["value"], p.get("type")) for p in now["phoneNumbers"]] == [
        ("07700 900111", "mobile"), ("020 7946 0000", "work"), ("07700 900222", None)]
    assert (now["organizations"][0]["title"], now["biographies"][0]["value"]) == ("Baker", "Met at the fair")
    assert now["nicknames"] == [{"value": "Kimmy"}]
    here = client.get("/api/contacts/person", params={"id": kim["id"]}).json()
    assert (here["name"], here["org"]) == ("Kim Hale-Reed", "Oak & Co")
    assert "020 7946 0000" in here["phones"]


def test_a_number_taken_out_or_respaced_here_is_in_google_too(client, google):
    kim = add(client, {**KIM, "phones": ["07700900111", "07700 900222"], "org": "Oak & Co"})
    drain()
    change(client, kim, phones=["07700 900111"], org="")
    drain()
    assert google.values("people/new1", "phoneNumbers") == ["07700 900111"]
    assert google.people["people/new1"]["organizations"] == []


def test_changes_in_google_come_here_but_an_old_list_never_undoes_one_made_here(client, google):
    from app import contacts

    kim = add(client)
    drain()
    google.behind = copy.deepcopy(google.people)
    change(client, kim, name="Kim Reed")
    drain()
    contacts.sync()
    assert names(client) == ["Dave Jones", "Kim Reed"]
    google.behind = None
    google.edit("people/new1", names=[{"givenName": "Kimberley", "familyName": "Reed"}], birthdays=[{"date": {"month": 5, "day": 2}}])
    contacts.sync()
    here = client.get("/api/contacts/person", params={"id": kim["id"]}).json()
    assert (here["name"], here["birthday"]) == ("Kimberley Reed", "05-02")


def test_someone_missing_from_the_list_goes_only_if_google_says_they_are_gone(client, google):
    from app import contacts

    add(client)
    google.behind = copy.deepcopy(google.people)
    drain()
    contacts.sync()
    assert "Kim Hale" in names(client)
    google.behind = None
    del google.people["people/new1"]
    contacts.sync()
    assert names(client) == ["Dave Jones"]
    assert google.made == 1


def test_someone_deleted_in_google_while_being_changed_here_is_kept(client, google):
    from app import contacts

    kim = add(client)
    drain()
    del google.people["people/new1"]
    change(client, kim, org="Oak & Co")
    drain()
    contacts.sync()
    assert names(client) == ["Dave Jones", "Kim Hale"]
    assert google.people["people/new2"]["organizations"] == [{"name": "Oak & Co"}]


def test_deleting_someone_waits_for_an_undo_then_deletes_them_in_google(client, google):
    from app import contacts, records

    kim = add(client)
    drain()
    url = f"/api/contacts/own/{kim['id']}"
    assert client.delete(url).status_code == 204
    drain()
    contacts.sync()
    assert names(client) == ["Dave Jones"]
    assert records.find("Kim Hale", kinds={"contact"}, meaning=False) == []
    assert "people/new1" in google.people

    assert client.post(f"{url}/restore").json()["name"] == "Kim Hale"
    later(5)
    drain()
    assert "people/new1" in google.people

    client.delete(url)
    later(5)
    drain()
    assert list(google.people) == ["people/old"]
    assert client.post(f"{url}/restore").status_code == 404


def test_without_permission_someone_in_google_cannot_be_deleted_but_a_change_waits(client, google):
    from app import contacts
    from app.importers import gdrive

    kim = add(client)
    drain()
    connect_google(scopes=[gdrive.CONTACTS_SCOPE])
    assert client.delete(f"/api/contacts/own/{kim['id']}").status_code == 409
    change(client, kim, name="Kim Reed")
    contacts.sync()
    assert "Kim Reed" in names(client)
    connect_google(scopes=gdrive.ALL_SCOPES)
    contacts.sync()
    assert google.people["people/new1"]["names"][0]["familyName"] == "Reed"


def test_people_already_in_google_are_never_written_to(client, google):
    from app import contacts

    client.put("/api/contacts/own/people/old", json=KIM)
    client.delete("/api/contacts/own/people/old")
    add(client)
    drain()
    contacts.sync()
    assert not [a for a in google.asked if "people/old" in a[1]]


def test_a_refusal_is_told_and_one_person_doesnt_hold_up_the_next(client, google):
    google.fail = "refused"
    add(client)
    add(client, LENA)
    drain()
    error = client.get("/api/contacts/status").json()["error"]
    assert re.search(r"save (Kim Hale|Lena Ortiz) to Google Contacts", error)
    google.fail = None
    from app import contacts

    contacts.sync()
    assert google.made == 2
    assert client.get("/api/contacts/status").json()["error"] is None


def test_another_google_account_doesnt_touch_people_saved_in_the_first(client, google):
    from app import contacts
    from app.db import kv_set

    add(client)
    drain()
    kv_set("google_email", "second@example.com")
    google.people = {}
    google.asked = []
    contacts.sync()
    assert names(client) == ["Kim Hale"]
    assert google.asked == []


def test_a_restored_copy_ties_people_again_and_sends_nothing_that_was_waiting(client, google):
    from app import backup, contacts
    from app.db import connect

    add(client)
    drain()
    lena = add(client, LENA)
    client.delete(f"/api/contacts/own/{lena['id']}")
    add(client, LENA)
    with connect() as c:
        c.execute("UPDATE contacts SET google = '' WHERE name = 'Kim Hale'")  # the copy is from just before Google answered
        backup.forget_unsent(c)
    assert sql("SELECT count(*) AS n FROM jobs WHERE type = 'contacts_push' AND status = 'pending'")[0]["n"] == 0
    contacts.sync()
    assert names(client) == ["Dave Jones", "Kim Hale", "Lena Ortiz"]
    assert google.made == 2
