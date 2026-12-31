"""Passwords, keys, bank, card and identity details stay on this computer, whichever way text leaves it."""

import json
import time
from types import SimpleNamespace

import pytest
from app import ai, ask, private, scan_tasks
from test_ask_plan import use
from test_drive_and_trash import install  # noqa: F401
from test_gmail import client  # noqa: F401

# Made of parts, so that scanners don't take this file for a leak.
AWS = "AKIA" + "IOSFODNN7EXAMPLE"
GITHUB = "ghp_" + "a1B2" * 9
JWT = "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0In0." + "c2lnbmF0dXJl"
PEM = "-----BEGIN OPENSSH " + "PRIVATE KEY-----\nb3BlbnNzaC1rZXk\n-----END OPENSSH " + "PRIVATE KEY-----"


@pytest.mark.parametrize("title", [
    "Wifi password", "Bank PIN", "Email logins", "National Insurance number", "Passport details", "Garage door code",
    "Google login backup codes", "Recovery key", "Bank details", "Driving licence", "Alarm code", "SSH keys work",
    "Tax activation code", "Bank account info", "Birth certificate", "Visa application 2017", "Medical record", "Seed phrase",
    "API keys", "ID card scan", "Mot de passe wifi"])
def test_titles_that_name_a_secret(title):
    assert private.withheld(title)


@pytest.mark.parametrize("title", [
    "Spinning class", "How to write code", "Ella to Kandy by train", "Keep account open", "Accessible design", "Keynote ideas",
    "Visa rules for Sri Lanka", "Postcard ideas", "The secret of happiness", "A new login system", "Combination skin", "Passenger list"])
def test_ordinary_titles_are_not_taken_for_secrets(title):
    assert not private.sensitive(title)


@pytest.mark.parametrize(("text", "secret"), [
    ("Username: sam\nPassword: hunter22", "hunter22"),
    ("Password: correct horse battery", "battery"),
    ("**Password:** hunter22", "hunter22"),
    ("The password is hunter22", "hunter22"),
    ("Password\nhunter22", "hunter22"),
    ("Password for sam: hunter22", "hunter22"),
    ("Password" + " " * 60 + ": hunter22", "hunter22"), ("Password:" + " " * 60 + "hunter22", "hunter22"),
    ("Login:   sam" + " " * 60 + "Hunter22x", "Hunter22x"), ("PIN:\t\t\t" + " " * 40 + "4821", "4821"),
    ("Your password is:\nhunter22", "hunter22"),
    ("Passwort: geheim99", "geheim99"),
    ("pwd=hunter22", "hunter22"),
    ("sam@example.com pw hunter22", "hunter22"),
    ("pass: hunter22", "hunter22"),
    ("Login: sam@example.com / Hunter22x", "Hunter22x"),
    ("sam@example.com\nHunter22x", "Hunter22x"),
    ("PIN - 4821", "4821"),
    ("Your PIN code 4821", "4821"),
    ("Door code 4821", "4821"),
    ("Your one-time code is 482193", "482193"),
    ("Your activation code: AB12CD", "AB12CD"),
    ("CVV: 123", "123"),
    ("Memorable word: harbour", "harbour"),
    ("Mother's maiden name: Example", "Example"),
    ("Recovery phrase: apple river stone", "stone"),
    ("[access_token] => EAAB12xyz", "EAAB12xyz"),
    ('"client_secret": "abc123def"', "abc123def"),
    ("Authorization: Bearer abcdef123456", "abcdef123456"),
    ("postgres://app:hunter22@db.example.com/app", "hunter22"),
    (f"deploy with {AWS}", AWS), (f"token {GITHUB}", GITHUB), (JWT, JWT), (PEM, "b3BlbnNzaC1rZXk"),
])
def test_a_secret_keeps_the_whole_note_back_and_is_cut_from_anything_sent(text, secret):
    assert private.withheld("Details", text)
    assert secret not in private.masked(f"Before.\n{text}\nAfter.")


@pytest.mark.parametrize(("text", "detail"), [
    ("Card 4111 1111 1111 1111 exp 12/29", "4111 1111 1111 1111"),
    ("IBAN GB82 WEST 1234 5698 7654 32", "GB82 WEST 1234 5698 7654 32"),
    ("Sort code: 12-34-56", "12-34-56"), ("Sort Code\n123456", "123456"),
    ("12-34-56 12345678", "12345678"), ("Account number\n12345678", "12345678"), ("Account No: 1234 5678", "1234 5678"),
    ("Routing number 021000021", "021000021"), ("Swift: ABCDGB2L", "ABCDGB2L"),
    ("her NI is AB 12 34 56 C", "AB 12 34 56 C"), ("SSN 123-45-6789", "123-45-6789"),
    ("Passport number: 123456789", "123456789"), ("Passport no. AB1234567", "AB1234567"),
    ("Sam Example (M, Passport 123456789)", "123456789"),
    ("Date of birth\nSam Example\n04/03/1988", "04/03/1988"),
    ("Driving licence no: MORGA657054SM9IJ", "MORGA657054SM9IJ"), ("NHS number 943 476 5919", "943 476 5919"),
    ("UTR: 1234567890", "1234567890"),
    ("P<GBREXAMPLE<<SAM<<<<<<<<<<<<<<<<<<<<<<<<<<<<", "SAM"),
    ("https://example.com/file?id=4&token=abc123def456", "abc123def456"),
    *[(f"{label} {day}", day) for label in ("Date of birth:", "DOB", "Born on") for day in ("04/03/1988", "4th March 1988", "March 4, 1988", "1988-03-04")],
])
def test_bank_and_identity_details_are_cut_out_and_the_rest_stays(text, detail):
    sent = private.masked(f"Dear Sam,\n{text}\nSeen on 5 May 2026.")
    assert detail not in sent and private.CUT in sent
    assert sent.startswith("Dear Sam,") and sent.endswith("Seen on 5 May 2026.")
    assert private.sensitive("Letter", text)


@pytest.mark.parametrize("text", [
    "I forgot my password again", "Password: required", "password: string", "Your password has expired", "Password is not needed",
    "We pinned the map to the wall", "A security code review", "The key is patience", "The flat is 200 pw including bills",
    "A mountain pass - lovely views", "Third pass: read it all", "Postcode: SW1A 1AA", "Call me on 07700 900123",
    "Order 1234567812345678 shipped", "Paid £1,250.00 on 12-10-26", "Keep the account open until 2027", "Tax year 2025 2026",
    "ISBN 978-3-16-148410-0", "sam@example.com\nLondon", "Born in 1988 in Leeds", "Meet at 10:30, table 12",
    "https://example.com/recipes?page=12&sort=newest"])
def test_ordinary_text_is_left_alone(text):
    assert not private.sensitive("Notes", text)
    assert private.masked(text) == text


class Recorder:
    """An AI client that keeps what it was sent."""

    def __init__(self):
        self.sent = []
        self.messages = self
        self.beta = SimpleNamespace(messages=self)

    def create(self, *, messages, **_kw):
        self.sent.append(json.dumps(messages))
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="{}")], stop_reason="end_turn")


def test_every_question_is_masked_unless_the_ai_runs_here(client, monkeypatch):  # noqa: F811
    to = Recorder()
    monkeypatch.setattr(ai, "_client", lambda: to)
    ask_it = lambda: ai.ask_json(system="s", content=[{"type": "text", "text": "Password: hunter22"}], schema={}, max_tokens=9)  # noqa: E731
    for provider, address, leaves in [
        ("claude", None, True), ("claude_code", None, True), ("openai", None, True), ("ollama", None, False),
        ("ollama", "http://192.168.1.9:11434/v1", True), ("custom", "http://127.0.0.1:1234/v1", False),
        ("custom", "https://api.example.com/v1", True), ("custom", "https://localhost.example.com/v1", True)]:
        ai.set_provider(provider)
        if address:
            ai.set_base_url(provider, address)
        ask_it()
        assert ("hunter22" not in to.sent[-1]) == leaves == ai.elsewhere(), (provider, address)
    ai.set_provider("ollama")
    ai.set_base_url("ollama", None)
    ai.set_model("ollama", "gpt-oss:120b-cloud")
    ask_it()
    assert "hunter22" not in to.sent[-1]


def note(client, title, text):  # noqa: F811
    return client.post("/api/items", json={"title": title, "body_html": f"<p>{text}</p>"}).json()["id"]


def test_ask_leaves_out_private_notes_and_says_which(client, monkeypatch):  # noqa: F811
    note(client, "Boiler service", "The boiler is serviced in March.")
    kept = note(client, "Boiler app", "The boiler app password: hunter22")
    fake = use(monkeypatch, None)
    events = [json.loads(e.split("data: ")[1]) for e in ask.answer_stream("boiler", []) if e.startswith("event: kept")]
    assert [s["id"] for s in events[0]] == [kept]
    assert "serviced in March" in fake.prompts[-1] and "hunter22" not in fake.prompts[-1] and "Boiler app" not in fake.prompts[-1]


def test_a_number_labelled_once_is_cut_wherever_it_is_repeated(client, monkeypatch):  # noqa: F811
    assert private.masked("Account number 12345678.\nPaid from 12345678.") == "Account number [private].\nPaid from [private]."
    note(client, "Boiler bill", "Account number 12345678. " + "The boiler plan. " * 400 + "Boiler paid from 12345678.")
    monkeypatch.setattr(ask, "_best_text", lambda *_: "Boiler paid from 12345678.")
    fake = use(monkeypatch, None)
    list(ask.answer_stream("boiler", []))
    assert "Boiler paid from [private]." in fake.prompts[-1]


def test_a_private_note_is_not_summarised(client, monkeypatch):  # noqa: F811
    from app import organise

    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(organise, "summarise", lambda *_: pytest.fail("it was sent"))
    answer = client.post(f"/api/items/{note(client, 'Router', 'Password: hunter22')}/summarise")
    assert answer.status_code == 400 and "isn't sent" in answer.json()["detail"]


def test_new_private_items_are_not_organised(client, monkeypatch):  # noqa: F811
    from app.jobs import reading

    sent = []
    monkeypatch.setattr(reading, "suggest", lambda title, *_: sent.append(title))
    for title, text in [("Statement", "Sort code 12-34-56"), ("Trip", "To Leeds")]:
        reading.organise_item(note(client, title, text), {})
    assert sent == ["Trip"]


def test_a_photo_that_shows_a_secret_is_only_read_here(monkeypatch):
    monkeypatch.setattr(scan_tasks, "available", lambda: "claude")
    monkeypatch.setattr(scan_tasks, "ocr_available", lambda: True)
    monkeypatch.setattr(scan_tasks, "pages", lambda *_: [b"jpeg"])
    monkeypatch.setattr(scan_tasks.ai, "elsewhere", lambda: True)
    monkeypatch.setattr(scan_tasks, "_read_with_claude", lambda _: {"text": "from the AI", "actions": []})
    for text, expected in [("Buy milk", "from the AI"), ("Wifi password: hunter22", "Wifi password: hunter22")]:
        monkeypatch.setattr(scan_tasks, "_read_with_tesseract", lambda _, text=text: {"text": text, "actions": []})
        assert scan_tasks.read(b"", "a.jpg", "image/jpeg")["text"] == expected


def test_agents_never_get_private_details(client):  # noqa: F811
    from app import mcp_server

    router = note(client, "Router", "The lighthouse network. Password: hunter22")
    letter = note(client, "Lighthouse letter", "The lighthouse trust. Account number 12345678.")
    plain = note(client, "Lighthouse trip", "The lighthouse at dusk.")
    found = {r["id"]: r for r in mcp_server.search("lighthouse")["results"]}
    assert set(found) == {router, letter, plain}
    assert "hunter22" not in str(found) and "12345678" not in str(found) and "dusk" in found[plain]["snippet"]
    assert mcp_server.get_item(router)["private"] and mcp_server.get_item(router)["body_markdown"] == ""
    assert mcp_server.get_item(letter)["body_markdown"].strip() == "The lighthouse trust. Account number [private]."
    with pytest.raises(ValueError, match="private"):
        mcp_server.update_item(letter, content_markdown="The lighthouse trust. Account number [private].")
    # A title can be what marks an item as private.
    wifi = note(client, "Wifi password", "lighthouse beacon")
    with pytest.raises(ValueError, match="private"):
        mcp_server.update_item(wifi, title="Holiday")
    # One private item, and one with only its summary private.
    for item_id in (letter, plain):
        client.patch(f"/api/items/{item_id}", json={"summary": "Account number 12345678"})
        assert "12345678" not in str(mcp_server._brief(client.get(f"/api/items/{item_id}").json()))
        assert "12345678" not in str(mcp_server.search("lighthouse"))
    mcp_server.append_to_note(letter, "Rang them.")
    assert "12345678" in client.get(f"/api/items/{letter}").json()["body_html"]
    mcp_server.add_task("Set the alarm code 4821")
    assert "4821" not in str(mcp_server.list_tasks())


def test_an_agent_is_not_shown_a_photo_that_has_not_been_read(client, monkeypatch):  # noqa: F811
    from app import mcp_server
    from test_scan_tasks import _png

    client.post("/api/upload", files={"files": ("scan.png", _png((40, 40)), "image/png")})
    [photo] = client.get("/api/items").json()["items"]
    with pytest.raises(ValueError, match="hasn't read"):
        mcp_server.view_item(photo["id"])


@pytest.mark.parametrize("piece", [
    "\n", " ", "password", "password ", "password:", "password: ", "user: ", "pin is: \n", "password\n", "pin code is ", "passport no ", "user: a ", "a@b.c ", "a@b.c\n", "eyJaaaaaaaaa-",
    "WIFI:", "a-", "a://", "date of birth ", "account number ", "1234 ", "AB12", "<<", "?token="])
def test_no_text_takes_long_to_check(piece):
    private.masked("password" + " " * 200_000 + "user:" + " " * 200_000)
    start = time.perf_counter()
    private.masked(piece * (200_000 // len(piece)))
    assert time.perf_counter() - start < 3
