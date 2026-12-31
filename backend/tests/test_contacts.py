"""The address book from mail and Google Contacts, and how it helps tell people apart."""

import pytest
from test_drive_and_trash import connect_google, install  # noqa: F401
from test_gmail import FakeGmail
from test_namesakes import fake_generate

from app.mailboxes import gmail as gmailbox


def header(fake, mid, name, value):
    fake.messages[mid]["payload"]["headers"].append({"name": name, "value": value})


def set_header(fake, mid, name, value):
    for h in fake.messages[mid]["payload"]["headers"]:
        if h["name"] == name:
            h["value"] = value


GOOGLE = [
    {"resourceName": "people/1", "names": [{"displayName": "Dave Smith", "givenName": "Dave", "familyName": "Smith"}],
     "emailAddresses": [{"value": "dave.smith@britishgas.co.uk"}], "organizations": [{"name": "British Gas"}],
     "photos": [{"url": "https://photos.example/dave"}]},
    {"resourceName": "people/2", "names": [{"displayName": "Dave Jones", "givenName": "Dave", "familyName": "Jones"}],
     "emailAddresses": [{"value": "djones@oakfield.sch.uk"}], "organizations": [{"name": "Oakfield School"}],
     "phoneNumbers": [{"value": "07700 900123"}], "photos": [{"url": "https://photos.example/letter-d", "default": True}]},
    {"resourceName": "people/3", "names": [{"displayName": "Priya Shah", "givenName": "Priya", "familyName": "Shah"}],
     "nicknames": [{"value": "Pri"}]},
]


@pytest.fixture
def setup(install, monkeypatch):  # noqa: F811
    from app import gmail_index, titles
    from app.config import get_settings
    from app.importers import gdrive

    monkeypatch.setenv("HARBOUR_AUTO_TITLES", "local")
    monkeypatch.setenv("HARBOUR_SEMANTIC", "off")
    monkeypatch.setenv("HARBOUR_GOOGLE_CLIENT_ID", "id")
    monkeypatch.setenv("HARBOUR_GOOGLE_CLIENT_SECRET", "secret")
    get_settings.cache_clear()
    monkeypatch.setattr(titles, "generate", fake_generate)

    fake = FakeGmail()
    fake.add("m1", "Boiler service", "Engineer booked for Tuesday.", sender="Dave Smith <dave.smith@britishgas.co.uk>")
    fake.add("m2", "Re: Boiler service", "Thanks, Tuesday works.", labels=("SENT",), sender="Me <me@example.com>")
    set_header(fake, "m2", "To", "Dave Smith <dave.smith@britishgas.co.uk>")
    header(fake, "m2", "Cc", "Sam <sam@example.org>")
    fake.add("m3", "Your weekly deals", "Big savings.", sender="Shop <deals@shop.example>")
    header(fake, "m3", "List-Unsubscribe", "<mailto:unsub@shop.example>")
    fake.add("m4", "Sale ends", "Last chance.", sender="Shop <deals@shop.example>")
    header(fake, "m4", "List-Unsubscribe", "<mailto:unsub@shop.example>")
    monkeypatch.setattr(gmailbox, "_get", fake.get)

    real_call = gdrive.call

    class Reply:
        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data

    def call(method, url, **kwargs):
        if url.endswith("/people/me/connections"):
            return Reply({"connections": GOOGLE})
        if url.endswith("/otherContacts"):
            return Reply({"otherContacts": [{"resourceName": "otherContacts/9", "names": [{"displayName": "Sam Lee"}],
                                             "emailAddresses": [{"value": "sam@example.org"}]}]})
        return real_call(method, url, **kwargs)

    monkeypatch.setattr(gdrive, "call", call)
    # Saving people to Google is tried in test_google_people.py.
    connect_google(scopes=[s for s in gdrive.ALL_SCOPES if s != gdrive.CONTACTS_WRITE_SCOPE])
    gmail_index.sync()
    from app import contacts

    contacts.sync()
    yield fake
    # The address book is kept in memory, where the next file's tests would find these people.
    contacts.forget()


@pytest.fixture
def client(setup):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def note(client, text, title=""):
    from app import entities

    item = client.post("/api/items", json={"title": title, "body_html": f"<p>{text}</p>"}).json()
    entities.scan_item(item["id"])
    return item["id"]


def test_contacts_lists_everyone_once(client):
    rows = client.get("/api/contacts").json()
    # Saved contacts and people written to, but not the shop that only sends bulk mail.
    assert [r["name"] for r in rows] == ["Dave Jones", "Dave Smith", "Priya Shah", "Sam Lee"]
    smith = rows[1]
    assert (smith["org"], smith["emails"]) == ("British Gas", ["dave.smith@britishgas.co.uk"])
    assert (smith["given"], smith["sent"], smith["received"], bool(smith["last_at"])) == ("Dave", 1, 1, True)
    assert rows[2]["last_at"] is None
    status = client.get("/api/contacts/status").json()
    assert (status["google"], status["saved"]) == (True, 3)


@pytest.mark.parametrize("q", ["oakfield", "djones@", "Dave J"])
def test_contacts_are_found_by_name_company_or_address(client, q):
    assert [r["name"] for r in client.get("/api/contacts", params={"q": q}).json()] == ["Dave Jones"]


def test_a_letter_google_drew_is_not_a_photo(client):
    from app import contacts

    photos = {r["name"]: r["photo"] for r in client.get("/api/contacts").json()}
    assert photos["Dave Smith"] == "https://photos.example/dave" and photos["Dave Jones"] is None
    assert contacts.photos() == {"dave.smith@britishgas.co.uk": "https://photos.example/dave"}


def test_a_first_name_goes_to_the_contact_whose_world_it_shares_from_the_first_note(client):
    gas = note(client, "Dave from British Gas fixed the boiler.")
    school = note(client, "Dave at Oakfield School sent the term dates.")
    from app.db import connect

    with connect() as c:
        linked = {r["name"]: r["item_id"] for r in c.execute(
            "SELECT e.name, ie.item_id FROM entities e JOIN item_entities ie ON ie.entity_id = e.id "
            "WHERE e.kind = 'person'")}
    assert linked == {"Dave Smith": gas, "Dave Jones": school}


def test_a_person_page_shows_their_contact_card_and_their_own_mail(client):
    note(client, "Dave from British Gas fixed the boiler.")
    note(client, "British Gas: Dave says the boiler warranty is fine.")
    from app.db import connect

    with connect() as c:
        smith = c.execute("SELECT id FROM entities WHERE name = 'Dave Smith'").fetchone()[0]
    page = client.get(f"/api/entities/{smith}").json()
    assert page["contact"]["org"] == "British Gas"
    assert {e["title"] for e in page["emails"]} == {"Boiler service", "Re: Boiler service"}
    assert not [m for m in page["mentions"] if m["source"] == "gmail"]


def test_names_from_the_address_book_are_spotted_when_the_model_misses_them(client):
    from app.db import connect

    note(client, "Lunch with Priya Shah on Friday.")
    note(client, "Pri sent the photos from the trip.")
    with connect() as c:
        names = {r[0] for r in c.execute(
            "SELECT e.name FROM entities e JOIN item_entities ie ON ie.entity_id = e.id WHERE e.kind = 'person'")}
        bare = {r[0] for r in c.execute("SELECT key FROM bare_names")}
    assert "Priya Shah" in names
    assert "pri" in bare


def test_one_google_sign_in_asks_for_everything(client):
    from app.importers import gdrive

    url = client.get("/api/integrations/google/connect").json()["url"]
    for scope in gdrive.ALL_SCOPES:
        assert scope.rsplit("/", 1)[1] in url
    assert client.get("/api/integrations/gmail/connect").json()["url"].count("auth%2Fcontacts.readonly") == 1


def test_signing_in_only_returns_to_pages_on_this_site():
    from app.importers.gdrive import safe_back

    assert safe_back("/contacts") == "/contacts"
    for bad in ("//evil.example", "/\\evil.example", "https://evil.example", "", None):
        assert safe_back(bad) == "/settings"


def test_one_contact_opens_by_its_id_or_by_an_address(client):
    def get(id):
        return client.get("/api/contacts/person", params={"id": id})

    assert get("people/2").json()["phones"] == "07700 900123"
    # Google's own id for someone saved from mail, and an address that is one of a contact's, lead to the same person.
    assert get("otherContacts/9").json()["name"] == "Sam Lee"
    assert get("mail:Dave.Smith@britishgas.co.uk").json()["id"] == "people/1"
    # Someone never written to still opens, by the name on their mail.
    stranger = get("mail:deals@shop.example").json()
    assert (stranger["name"], stranger["emails"], stranger["last_at"]) == ("Shop", ["deals@shop.example"], None)
    assert [get(id).status_code for id in ("people/404", "mail:", "mail:not an address")] == [404] * 3


def test_a_found_contact_links_to_the_contact(client):
    from app import records

    assert records.find("Priya Shah", kinds={"contact"}, meaning=False)[0]["link"] == "/contacts?contact=people%2F3"


def test_the_people_an_answer_names(client):
    from app import contacts

    def named(text):
        return [(p["name"], p["said"], p["reach"]) for p in contacts.named_in(text)]

    # Known by full name, address or phone number however it's spaced; a first name alone could be anyone's.
    assert named("Priya Shah and Dave met. Ask djones@oakfield.sch.uk.") == [
        ("Priya Shah", "Priya Shah", False), ("Dave Jones", None, True)]
    assert named("Call +44 7700 900 123") == [("Dave Jones", None, True)]
    assert named("Priya Shahid called") == []
    # Someone new, named by the words their address is made from, in the order the answer names people.
    assert named("**Ana Reyes-Holt**: Ana.Reyes-Holt@example.net. Dave Smith knows her.") == [
        ("Ana Reyes-Holt", "Ana Reyes-Holt", True), ("Dave Smith", "Dave Smith", False)]
    assert named("Write to kit@example.net") == [("kit@example.net", None, True)]
    # Not the person asking, nor addresses nobody reads.
    assert named("From me@example.com and no-reply@example.net") == []


def test_a_cited_contact_is_a_person_in_the_answer(client):
    import json

    from app import ask

    sources = [{"n": 1, "id": "people/3", "kind": "contact", "record": "contact"},
               {"n": 2, "id": "people/2", "kind": "contact", "record": "contact"}]
    done = json.loads(ask._done("Priya Shah [1].", [1], sources).split("data: ")[1])
    assert [(p["id"], p["n"], p["reach"]) for p in done["people"]] == [("people/3", 1, True)]


def test_someone_added_in_harbour_stays_when_google_is_read_again(client):
    from app import contacts, records

    new = {"name": "Lena Ortiz", "org": "Quay Vets", "phones": ["07700 900456"], "emails": ["Lena@Example.net"]}
    lena = client.post("/api/contacts/own", json=new).json()
    assert (lena["given"], lena["emails"], lena["phones"]) == ("Lena", ["lena@example.net"], "07700 900456")
    contacts.sync()
    assert [r["id"] for r in client.get("/api/contacts", params={"q": "quay"}).json()] == [lena["id"]]
    assert [r["id"] for r in records.find("Lena Ortiz", kinds={"contact"}, meaning=False)] == [lena["id"]]

    url = f"/api/contacts/own/{lena['id']}"
    assert client.put(url, json={**new, "name": "Lena Ortiz-Bell"}).json()["name"] == "Lena Ortiz-Bell"
    assert client.delete(url).status_code == 204
    assert client.put(url, json=new).status_code == 404
    assert client.get("/api/contacts", params={"q": "lena"}).json() == []


def test_adding_someone_names_a_bare_address_but_never_lists_anyone_twice(client):
    r = client.post("/api/contacts/own", json={"name": "Dave", "emails": ["djones@oakfield.sch.uk"]})
    assert r.status_code == 409 and "Dave Jones" in r.json()["detail"]
    sam = client.post("/api/contacts/own", json={"name": "Sam Leigh", "emails": ["sam@example.org"]}).json()
    assert [r["name"] for r in client.get("/api/contacts", params={"q": "sam@example.org"}).json()] == ["Sam Leigh"]
    assert sam["sent"] == 1  # their mail comes with them
    # Google's own contacts can't be changed or deleted through this.
    from app import contacts

    assert contacts.save_own("Nobody", "", [], [], "people/2")["name"] == "Dave Jones"
    contacts.delete_own("people/2")
    assert client.get("/api/contacts", params={"q": "oakfield"}).json()[0]["name"] == "Dave Jones"


@pytest.mark.parametrize("bad", [{"name": " "}, {"name": "A", "emails": ["a@"]}, {"name": "A", "phones": ["ring me"]}])
def test_someone_needs_a_name_and_real_ways_to_reach_them(client, bad):
    assert client.post("/api/contacts/own", json=bad).status_code == 400


def test_birthdays_come_from_google_with_or_without_a_year(client, monkeypatch):
    from app import contacts, records

    monkeypatch.setitem(GOOGLE[0], "birthdays", [{"text": "spring"}, {"date": {"year": 1984, "month": 3, "day": 4}}])
    monkeypatch.setitem(GOOGLE[2], "birthdays", [{"date": {"month": 12, "day": 31}}])
    contacts.sync()
    found = {r["name"]: r["birthday"] for r in client.get("/api/contacts").json()}
    assert (found["Dave Smith"], found["Priya Shah"], found["Dave Jones"]) == ("1984-03-04", "12-31", "")
    assert [p["name"] for p in client.get("/api/contacts/birthdays").json()] == ["Dave Smith", "Priya Shah"]
    assert "Birthday: 31 December" in records.find("Priya Shah", kinds={"contact"}, meaning=False)[0]["text"]


def test_a_first_name_alone_means_whoever_is_written_to_most(client):
    from app import contacts

    def called(text):
        return [p["name"] for p in contacts.called_in(text)]

    # Dave Smith has written and been written to; Dave Jones is only in the address book.
    assert contacts.meant_by("dave")["name"] == "Dave Smith"
    assert called("call dave tomorrow") == ["Dave Smith"]
    assert called("Dave's birthday, with Pri & Sam") == ["Dave Smith", "Priya Shah", "Sam Lee"]
    # Saying more of the name settles it, and a surname nobody has makes it someone else.
    assert called("Lunch with Dave Jones") == ["Dave Jones"]
    assert called("Lunch with Dave Okafor") == []
    assert called("Dave Friday 3pm") == ["Dave Smith"]
    assert called("davenport road") == []


def test_a_first_name_two_people_share_equally_means_neither(client):
    from app import contacts

    for name in ("Will Example", "Ana Example", "Ana Sample"):
        client.post("/api/contacts/own", json={"name": name, "phones": ["07700 900456"]})
    client.post("/api/contacts/own", json={"name": "Mum", "phones": ["07700 900789"]})
    called = lambda text: [p["name"] for p in contacts.called_in(text)]  # noqa: E731
    assert called("Ana") == []
    assert called("ring mum") == ["Mum"]
    # Also a word, so only where it can't be one.
    assert called("Will it rain? will do. Will Example") == ["Will Example"]
    assert called("Will it rain") == [] and called("Lunch with Will") == ["Will Example"]


@pytest.mark.parametrize("address, name", [
    ("dave@britishgas.co.uk", "britishgas"), ("no-reply@mail.northwind.com", "northwind"), ("a@northwind.de", "northwind"),
    ("a@northwind.example", "northwind"), ("a@oakfield.sch.uk", "oakfield"), ("a@gmail.com", None), ("a@yahoo.co.uk", None),
    ("a@me.com", None), ("a@localhost", None)])
def test_the_organisation_in_an_address(address, name):
    from app import contacts

    assert contacts.domain_label(address) == name
