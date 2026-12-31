"""What keeps other people, other sites and booby-trapped files out."""

import http.server
import os
import shutil
import subprocess
import threading

import httpx
import pytest
from test_accounts import server, sign_in  # noqa: F401
from test_ai_providers import setup  # noqa: F401


# ---------- addresses inside the network ----------

@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.100.100.100", "0.0.0.0", "224.0.0.1", "::1", "::",
    "fd7a:115c:a1e0::1", "fe80::1", "fec0::1", "::ffff:127.0.0.1", "::127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::",
    "not an address",
])
def test_private_addresses_are_not_public(address):
    from app.public import is_public

    assert not is_public(address)


@pytest.mark.parametrize("address", ["93.184.215.14", "2606:4700::1111", "64:ff9b::5db8:d70e"])
def test_public_addresses_are(address):
    from app.public import is_public

    assert is_public(address)


def test_the_address_checked_is_the_one_connected_to(monkeypatch):
    """A name that turns private on its second lookup still goes to the first, public, address."""
    import socket

    from app import public

    answers = iter(["93.184.215.14", "127.0.0.1"])
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, **kw: [(2, 1, 6, "", (next(answers), port))])
    sent = []
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda self, r: sent.append(r) or httpx.Response(200))
    with httpx.Client(transport=public.PublicTransport(), trust_env=False) as client:
        client.get("https://example.com/a?b=1")
        assert str(sent[0].url) == "https://93.184.215.14/a?b=1"
        assert sent[0].headers["host"] == "example.com" and sent[0].extensions["sni_hostname"] == "example.com"
        with pytest.raises(public.NotPublic):
            client.get("https://example.com/")


# ---------- AI keys ----------

def test_the_servers_ai_key_only_goes_to_its_own_provider(setup, monkeypatch):  # noqa: F811
    from app import ai
    from app.db import kv_set

    monkeypatch.setenv("OPENAI_API_KEY", "sk-the-owners-key")
    monkeypatch.setenv("OLLAMA_API_KEY", "ollama-owners-key")
    openai, ollama = ai.PROVIDERS["openai"], ai.PROVIDERS["ollama"]
    with pytest.raises(ValueError):
        ai.set_base_url("openai", "https://attacker.example/v1")
    # One saved before this was refused is ignored.
    kv_set("ai_url:openai", "https://attacker.example/v1")
    assert ai.base_url(openai) == "https://api.openai.com/v1" and ai.api_key(openai) == "sk-the-owners-key"

    assert ai.api_key(ollama) == "ollama-owners-key"
    ai.set_base_url("ollama", "http://192.168.1.20:11434/v1")
    assert ai.base_url(ollama) == "http://192.168.1.20:11434/v1" and ai.api_key(ollama) is None
    ai.set_api_key("ollama", "my-own")
    assert ai.api_key(ollama) == "my-own"
    with pytest.raises(ValueError):
        ai.set_base_url("custom", "file:///etc/passwd")


def test_an_invited_person_cannot_reach_the_network_through_the_ai_address(server, monkeypatch):  # noqa: F811
    from app import accounts

    reached = []

    class Inside(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            reached.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"data": [{"id": "inside"}]}')

        def log_message(self, *a):
            pass

    inside = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Inside)
    threading.Thread(target=inside.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{inside.server_port}/v1"
    monkeypatch.setenv("OPENAI_API_KEY", "sk-the-owners-key")
    try:
        owner, friend = server(), server()
        sign_in(owner, "1", "owner@example.com")
        accounts.invite("friend@example.com")
        sign_in(friend, "2", "friend@example.com")
        for person, models in ((friend, []), (owner, ["inside"])):
            assert person.put("/api/settings/ai", json={"provider": "custom", "base_url": address}).status_code == 200
            assert person.get("/api/settings/ai/models", params={"provider": "custom"}).json()["models"] == models
        assert len(reached) == 1
        r = friend.put("/api/settings/ai", json={"provider": "openai", "base_url": "https://attacker.example/v1"})
        assert r.status_code == 400

        def hint(person):
            return next(p for p in person.get("/api/settings/ai").json()["providers"] if p["id"] == "openai")["key_hint"]

        assert hint(owner) == "…-key" and hint(friend) is None
        assert owner.get("/api/settings").json()["backend_dir"] and not friend.get("/api/settings").json()["backend_dir"]
    finally:
        inside.shutdown()


# ---------- recordings ----------

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg isn't installed")


@pytest.fixture
def tone(tmp_path):
    path = tmp_path / "secret.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=1", str(path)], check=True)
    return path


@ffmpeg
def test_a_recording_that_lists_other_files_is_not_followed(tone, tmp_path):
    from app import extract, meetings

    assert len(extract.decode_audio(str(tone))) == 16000
    assert meetings._duration(str(tone)) == pytest.approx(1, abs=0.1)
    concat = tmp_path / "concat.mp3"
    concat.write_text(f"ffconcat version 1.0\nfile '{tone.name}'\n")
    hls = tmp_path / "playlist.m4a"
    hls.write_text(f"#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\n{tone.name}\n#EXT-X-ENDLIST\n")
    for trap in (concat, hls):
        with pytest.raises(RuntimeError):
            extract.decode_audio(str(trap))
        assert meetings._duration(str(trap)) == 0


@ffmpeg
@pytest.mark.parametrize("ending", ["m4a", "mp3", "ogg", "flac", "webm", "aac", "aiff", "mp4", "mov", "caf", "mka", "ts"])
def test_ordinary_recordings_still_open(tone, tmp_path, ending):
    from app import extract

    path = tmp_path / f"memo.{ending}"
    if subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(tone), str(path)]).returncode:
        pytest.skip(f"this ffmpeg can't write {ending}")
    assert len(extract.decode_audio(str(path))) > 12000


@ffmpeg
def test_a_google_sign_in_is_not_sent_on_by_a_playlist(tone):
    from app import extract

    asked = []

    class Drive(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            body = (tone.read_bytes() if self.path == "/real" else
                    f"#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nhttp://127.0.0.1:{self.server.server_port}/elsewhere.wav\n"
                    "#EXT-X-ENDLIST\n".encode())
            self.send_response(200)
            self.send_header("Content-Type", "audio/x-mpegurl")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    drive = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Drive)
    threading.Thread(target=drive.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{drive.server_port}"
    try:
        assert len(extract.decode_audio(f"{base}/real", {"Authorization": "Bearer secret"})) == 16000
        with pytest.raises(RuntimeError):
            extract.decode_audio(f"{base}/trap", {"Authorization": "Bearer secret"})
        assert "/elsewhere.wav" not in asked
    finally:
        drive.shutdown()


# ---------- the app's pages ----------

def test_pages_say_what_they_may_run_and_the_api_is_not_described(setup, tmp_path):  # noqa: F811
    from fastapi.testclient import TestClient

    from app import main

    client = TestClient(main.app)
    for path in ("/docs", "/redoc", "/openapi.json"):
        r = client.get(path)
        assert "swagger" not in r.text.lower() and '"paths"' not in r.text
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and "content-security-policy" not in r.headers
    r = client.get("/api/integrations/gdrive/callback", params={"state": "gone"})
    assert "script-src 'self';" in r.headers["content-security-policy"]


@pytest.mark.skipif(os.name != "posix", reason="file modes")
def test_the_data_folder_is_closed_to_other_users(tmp_path, monkeypatch):
    from app.config import get_settings

    data = tmp_path / "shared"
    data.mkdir(mode=0o755)
    monkeypatch.setenv("HARBOUR_DATA_DIR", str(data))
    get_settings.cache_clear()
    try:
        get_settings()
        assert data.stat().st_mode & 0o777 == 0o700
    finally:
        get_settings.cache_clear()


def test_one_persons_pdf_pages_never_answer_for_another(server):  # noqa: F811
    import pymupdf

    from app import accounts

    owner, friend = server(), server()
    sign_in(owner, "1", "owner@example.com")
    accounts.invite("friend@example.com")
    sign_in(friend, "2", "friend@example.com")
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 50), "private kayak")
        pdf = doc.tobytes()
    item = owner.post("/api/upload", files={"files": ("a.pdf", pdf, "application/pdf")}).json()["ids"][0]
    file = owner.get(f"/api/items/{item}").json()["files"][0]["id"]
    assert owner.get(f"/api/files/{file}/find", params={"q": "kayak"}).json()["pages"] == [1]
    assert friend.get(f"/api/files/{file}/find", params={"q": "kayak"}).status_code == 404


def test_only_real_picture_formats_are_opened():
    import io

    from PIL import Image, UnidentifiedImageError

    from app.pictures import open_picture

    def saved(kind):
        buf = io.BytesIO()
        Image.new("RGB", (40, 30), "red").save(buf, kind)
        return buf.getvalue()

    for kind in ("JPEG", "PNG", "GIF", "WEBP", "HEIF", "TIFF", "BMP"):
        assert open_picture(saved(kind)).size == (40, 30)
    # Opening one of these would hand it to Ghostscript.
    with pytest.raises(UnidentifiedImageError):
        open_picture(saved("EPS"))
    with pytest.raises(UnidentifiedImageError):
        open_picture(b"P6 60000 60000 255\n")


def test_a_word_file_that_unpacks_to_gigabytes_is_left_alone(monkeypatch):
    import io
    import zipfile

    import docx

    from app import extract, layout

    real = io.BytesIO()
    d = docx.Document()
    d.add_paragraph("Boiler service")
    d.save(real)
    assert extract.extract(real.getvalue(), "a.docx", "").text == "Boiler service"

    bomb = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(real.getvalue())) as old, zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            new.writestr(name, old.read(name) + (b" " * 3_000_000 if name == "word/document.xml" else b""))
    monkeypatch.setattr(extract, "MAX_DOCX_XML", 2_000_000)
    assert len(bomb.getvalue()) < 100_000
    assert extract.extract(bomb.getvalue(), "a.docx", "").text == ""
    assert layout.to_markdown(bomb.getvalue(), "a.docx") == ""


def test_a_page_metres_across_is_drawn_small():
    import io

    import pymupdf
    from PIL import Image

    from app import scan_tasks

    with pymupdf.open() as doc:
        doc.new_page(width=14_000, height=14_000)
        doc.new_page(width=595, height=842)
        pages = scan_tasks.pages(doc.tobytes(), "list.pdf", "application/pdf")
    assert [max(Image.open(io.BytesIO(p)).size) for p in pages] == [scan_tasks.MAX_EDGE, scan_tasks.MAX_EDGE]


@pytest.mark.skipif(os.name != "posix", reason="file modes")
def test_copies_of_the_settings_file_are_closed_to_other_users(tmp_path, monkeypatch):
    from app import config

    old, example = tmp_path / ".env.before", tmp_path / ".env.example"
    for f in (old, example):
        f.write_text("KEY=1")
        f.chmod(0o644)
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    config.get_settings.cache_clear()
    try:
        config.get_settings()
        assert old.stat().st_mode & 0o777 == 0o600 and example.stat().st_mode & 0o777 == 0o644
    finally:
        config.get_settings.cache_clear()


def test_text_made_to_be_slow_to_read_is_read_quickly():
    """While a pattern searches, nothing else in the server runs, so an email or page could otherwise freeze it."""
    import time

    from app import article, auto_tags, email_dates, entities, extract, gmail_index, ingredients, private, receipt_text, shopping_words, titles
    from app.importers import notes
    from app.modules.calendar.backend import invitation, places
    from app.modules.cooking.backend import mealplan, page_data, page_text
    from app.modules.mail.backend import render

    n = 30_000
    started = time.monotonic()
    for gap in ("\u2003", " \n", "\n", "\t", "total ", "paid ", "1"):
        receipt_text.read_email(gap * n, "Your order", "Shop <a@example.com>", "2026-12-01")
        receipt_text.read(gap * n)
        page_text.looks_like_recipe("Ingredients method " + gap * n)
    assert extract._svg_text(b"<svg>" + b"<text>" * 300_000) == ""
    article.find_article("<article>" + "<p>Some words about a garden, its beds and its paths.</p>" * 20 + "1" * 200_000)
    article.for_reading("<p>" + "a" * 500_000)
    render.tidy_text("(https://" * n + " (https://a(" * n + "(" + " " * n)
    assert render.tidy_text("See ( https://a.example/b_(c) ) now") == "See https://a.example/b_(c) now"
    for gap in (" ", "\u2003", "1", "("):
        article.find_article("<article>" + "<p>Some words about a garden, its beds and its paths.</p>" * 20
                             + f"<p>-{gap * n}x</p><div style='width:{gap * n}x;color:{gap * n}'>More of the same words</div>")
        page_data.duration(gap * n)
        page_data.clean_name("Soup" + gap * n + "x")
        mealplan.parse("2 " + gap * n + "x")
        mealplan.bare_name("2 " + gap * n + "x")
        for words in ("add onions" + gap * n + "to shopping" + gap * n + "x", "shopping" + gap * n + "x", "we're out" + gap * n + "x",
                      "some " + gap * n + "x", "add x" + " to shopping" * (n // 10) + "x"):
            shopping_words.read(words)
            shopping_words.thing(words)
        titles.clean_title("Title" + gap * n + "x")
        entities._written_as_name("Will. " + gap * n + "x Will", "will")
    day = email_dates.date(2027, 1, 1)
    for gap in (" ", "\n", "\u2003"):
        for word in ("booking", "ref", "flight"):
            text = f"Flight on 14 January 2027. {word}{gap * 20_000}x"
            assert email_dates.booking("Booking confirmed: your flight", text, day)
            email_dates.change("Your booking has been cancelled", text, day)
        auto_tags._text({"body_text": "Words" + gap.replace("\n", " ") * n + "x", "extracted_text": ""})
        notes.markdown_note("Page" + gap * n + "x", "# Heading" + gap * n + "x")
        ingredients.plural("onion" + gap * n + "x")
        assert not titles.needs_title("-" + gap * n + "x", True)
    private.masked("National insurance number: 123" + "A" * n)
    places.journey("Flight", "A" * n)
    places.stay("Hotel", "A'" * n)
    for bad in ("ATTENDEE" + ";a=,,,,,,,," * 200, "ATTENDEE;a=" + "," * n, "a" * n, "DTSTART;TZID=" + "a/" * n + ":20270101T100000"):
        with pytest.raises(invitation.Unreadable):
            invitation.read(f"BEGIN:VCALENDAR\nBEGIN:VEVENT\n{bad}\nEND:VEVENT\nEND:VCALENDAR")
    assert time.monotonic() - started < 15
    header = gmail_index._headers({"headers": [{"name": "Subject", "value": "1" * n}, {"name": "To", "value": "a" * n}]})
    assert len(header["subject"]) == gmail_index.MAX_HEADER and len(header["to"]) == n
    # What they are for still works.
    assert extract._svg_text(b'<svg><text x="1">Big <tspan>sale</tspan></text><TEXT>Tea &amp; cake</TEXT ></svg>') == "Big sale\nTea & cake"
    assert page_text.looks_like_recipe("Ingredients\n 200 g flour\n\n2 eggs\n½ cup milk\n\nMethod\nMix.")


def test_a_bracketed_line_of_markdown_is_not_an_address():
    from app.markdown_io import to_html

    assert to_html("[to do]") == "<p>[to do]</p>"


def test_a_deeply_nested_note_can_still_be_exported():
    from app.markdown_io import to_markdown

    assert to_markdown("<div>" * 3000 + "Deep words" + "</div>" * 3000) == "Deep words"


def test_an_email_too_deep_to_read_is_only_one_that_cant_be_read(monkeypatch):
    from imapclient import IMAPClient, exceptions
    from imapclient.response_parser import parse_fetch_response

    from app.mailboxes import imap_server

    deep = b"(" * 5000 + b'"TEXT" "PLAIN" NIL NIL NIL "7BIT" 5 1' + b' "MIXED")' * 5000
    monkeypatch.setattr(IMAPClient, "fetch", lambda *a: parse_fetch_response([b"1 (UID 1 BODYSTRUCTURE " + deep + b")"]))
    with pytest.raises(exceptions.IMAPClientError):
        imap_server._Client.fetch(object.__new__(imap_server._Client), [1], ["BODYSTRUCTURE"])


def test_an_endless_description_of_a_part_is_read_quickly():
    import time

    from app.mailboxes import rfc822

    started = time.monotonic()
    for header in (b"Content-Type: text/plain", b"Content-Disposition: attachment"):
        _, part = rfc822.from_whole(b"Subject: Odd\r\n" + header + b";" * 600_000 + b"\r\n\r\nHello")
        assert part.content == b"Hello"
    assert time.monotonic() - started < 5
    _, part = rfc822.from_whole(b'Content-Type: application/pdf; name="Bill.pdf"\r\n\r\nHello')
    assert part.filename == "Bill.pdf"


def test_only_a_calls_own_address_is_offered_to_join():
    from app import gcal

    for other in ("https://zoom.us.example.com/j/1", "https://zoom.us@example.com/j/1", "https://zoom.us:x@example.com/j/1",
                  "https://zoom.us-calls.example.com/j/1", "https://zoom.usa.example.com/", "https://zoom.us\u3002example.com/j/1"):
        assert not gcal.CALL_URL.search(f"Join: {other} today"), other
    for real in ("https://us02web.zoom.us/j/123?pwd=abc", "https://meet.google.com/abc-defg-hij", "https://zoom.us:443/j/1",
                 "https://app.slack.com/huddle/T1/C1", "https://teams.microsoft.com/l/meetup-join/19%3a@thread.v2/0"):
        assert gcal.CALL_URL.search(f"Join: {real} today")[0] == real
    assert gcal.CALL_URL.search("Join https://meet.google.com.")
