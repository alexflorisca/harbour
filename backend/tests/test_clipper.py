import http.server
import os
import threading

import pytest
from fastapi.testclient import TestClient

from app import clipper


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("clip"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app
    from app.search.vocabulary import vocabulary

    init_db()
    vocabulary().reset()
    yield TestClient(app)
    get_settings.cache_clear()

PAGE = """<html><head><title>How to descale a kettle</title><script>alert(1)</script></head><body>
<nav>Home | About | Shop</nav>
<article><h1>How to descale a kettle</h1>
<p>Fill the kettle halfway with equal parts white vinegar and water, then bring it to the boil.</p>
<p>Leave it for an hour, empty it and rinse it twice with fresh water before using it again.</p>
<p onclick="steal()">Citric acid works too and doesn't smell. <a href="javascript:steal()">bad</a> <a href="https://example.com/x">good</a></p>
<iframe src="https://evil.example"></iframe>
</article><footer>Copyright</footer></body></html>"""


def test_extract_keeps_article_and_strips_active_content():
    page = clipper.extract(PAGE, "https://example.com/kettle")
    assert page["title"] == "How to descale a kettle"
    assert "white vinegar" in page["html"]
    for bad in ("<script", "onclick", "javascript:", "<iframe", "alert("):
        assert bad not in page["html"]


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000/", "http://localhost/", "http://10.0.0.5/", "http://169.254.169.254/",
                                 "file:///etc/passwd", "ftp://example.com/"])
def test_private_and_odd_addresses_are_refused(url):
    with pytest.raises(clipper.ClipError):
        clipper.fetch(url)


def test_clip_with_html_makes_a_note_once(client):
    r = client.post("/api/clip", json={"url": "https://example.com/kettle", "html": PAGE, "selection": "equal parts"})
    assert r.status_code == 201
    note = r.json()
    assert note["title"] == "How to descale a kettle" and not note["existing"]
    assert "https://example.com/kettle" in note["body_html"] and "<blockquote>" in note["body_html"]
    hits = client.get("/api/items", params={"q": "descale kettle vinegar"}).json()["items"]
    assert hits[0]["id"] == note["id"]
    again = client.post("/api/clip", json={"url": "https://example.com/kettle", "html": PAGE}).json()
    assert again["id"] == note["id"] and again["existing"]


def test_clip_refuses_private_address(client):
    assert client.post("/api/clip", json={"url": "http://127.0.0.1:8000/api/items"}).status_code == 422


def test_layout_tables_become_text_and_data_tables_stay_tables():
    from app.clipper import clean_html

    email = """
    <table role="presentation" width="100%"><tr><td>
      <table><tr><td><img src="logo.png"></td></tr></table>
      <table width="600"><tr><td>Your order has shipped.</td></tr><tr><td><p>Thanks for shopping.</p></td></tr></table>
      <table><tr><th>Item</th><th>Price</th></tr><tr><td>Milk</td><td>£1.20</td></tr></table>
    </td></tr></table>"""
    out = clean_html(email)
    assert out.count("<table>") == 1
    assert "<p>Your order has shipped.</p>" in out
    assert "<p>Thanks for shopping.</p>" in out
    assert "<th>Item</th>" in out and "<td>£1.20</td>" in out


def test_an_evernote_web_clip_drops_its_layout_grid_but_keeps_a_real_table():
    from app.importers.enex import _enml_to_html

    enml = """<en-note><table><tr><td><div>Clipped article text</div></td><td></td></tr></table>
    <table><tr><td>Day</td><td>Miles</td></tr><tr><td>Mon</td><td>3</td></tr></table></en-note>"""
    out = _enml_to_html(enml, {})
    assert out.count("<table>") == 1 and "<div>Clipped article text</div>" in out and "<td>Mon</td>" in out


def test_a_pasted_picture_is_kept_with_the_note(client, monkeypatch):
    note = client.post("/api/items", json={"title": "Moodboard", "body_html": "<p>x</p>"}).json()
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    monkeypatch.setattr(clipper, "fetch", lambda url: ("https://cdn.example.com/a/tile.png?w=400", png, "image/png"))
    r = client.post(f"/api/items/{note['id']}/attachments/from-url", json={"url": "https://cdn.example.com/a/tile.png?w=400"})
    assert r.status_code == 200 and r.json()["url"].startswith("/api/files/")
    assert client.get(r.json()["url"]).content == png
    names = [f["filename"] for f in client.get(f"/api/items/{note['id']}").json()["files"]]
    assert names == ["tile.png"]

    monkeypatch.setattr(clipper, "fetch", lambda url: (url, b"<svg/>", "image/svg+xml"))
    assert client.post(f"/api/items/{note['id']}/attachments/from-url", json={"url": "https://x.example/a.svg"}).status_code == 415
    monkeypatch.undo()
    r = client.post(f"/api/items/{note['id']}/attachments/from-url", json={"url": "http://127.0.0.1:8000/secret.png"})
    assert r.status_code == 422


def test_a_clipped_page_tops_newest_and_last_edited_and_a_second_clip_counts_as_an_edit(client):
    import time

    first = client.post("/api/clip", json={"url": "https://example.com/first", "html": PAGE}).json()
    time.sleep(1.1)
    other = client.post("/api/items", json={"kind": "note", "title": "Written by hand", "body_html": "<p>hi</p>"}).json()
    time.sleep(1.1)
    second = client.post("/api/clip", json={"url": "https://example.com/second", "html": PAGE}).json()
    for sort in ("created", "updated"):
        assert client.get("/api/items", params={"sort": sort}).json()["items"][0]["id"] == second["id"]
    time.sleep(1.1)
    again = client.post("/api/clip", json={"url": "https://example.com/first", "html": PAGE}).json()
    assert again["id"] == first["id"] and again["existing"]
    assert client.get("/api/items", params={"sort": "updated"}).json()["items"][0]["id"] == first["id"]
    assert client.get("/api/items", params={"sort": "created"}).json()["items"][0]["id"] == second["id"]
    assert other["id"]


@pytest.fixture
def site(monkeypatch):
    """A real web server, standing in for one on the internet: set site.pages[path] = (headers, body)."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            headers, body = server.pages[self.path]
            self.send_response(302 if "Location" in headers else 200)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            try:
                self.wfile.write(body)
            except ConnectionError:
                pass  # Harbour stopped reading, as it should with something too big.

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.pages = {}
    server.url = f"http://files.example:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(clipper, "_public_ip", lambda url: "127.0.0.1")
    yield server
    server.shutdown()
    server.server_close()


def pdf(text: str, padding: int = 0) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), text)
    if padding:
        doc.embfile_add("padding", os.urandom(padding))
    return doc.tobytes()


def finish_jobs():
    from app import worker

    while worker.run_once():
        pass


def test_a_link_to_a_big_pdf_is_saved_whole_and_named_from_its_text(client, site, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "auto_titles", "heuristic")
    data = pdf("Looking after old sash windows\n\nPaint them every five years.", clipper.MAX_BYTES + 1000)
    site.pages["/dl?id=7"] = ({"Location": "/papers/2301.04567"}, b"")
    site.pages["/papers/2301.04567"] = ({"Content-Type": "application/pdf", "Content-Length": str(len(data))}, data)
    url = site.url + "/dl?id=7"

    assert client.post("/api/clip/look", json={"url": url}).json() == {
        "title": "", "file": "2301.04567.pdf", "size": len(data)}
    assert client.get("/api/items").json()["items"] == []

    r = client.post("/api/clip", json={"url": url})
    assert r.status_code == 201, r.text
    finish_jobs()
    item = client.get(f"/api/items/{r.json()['id']}").json()
    assert item["title"] == "Looking after old sash windows"
    assert client.get(item["files"][0]["url"]).content == data


def test_a_title_typed_for_a_linked_file_is_kept(client, site, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "auto_titles", "heuristic")
    # Sent without saying it's a PDF, under a name of the site's choosing.
    site.pages["/get"] = ({"Content-Disposition": 'attachment; filename="../sash windows.pdf"'}, pdf("Paint them yearly."))
    r = client.post("/api/clip", json={"url": site.url + "/get", "title": "Window advice"}).json()
    finish_jobs()
    item = client.get(f"/api/items/{r['id']}").json()
    assert item["title"] == "Window advice"
    # Not the searchable copy made of it where OCRmyPDF is installed.
    assert [(f["filename"], f["mime"]) for f in item["files"] if f["role"] == "original"] == [("sash windows.pdf", "application/pdf")]


def test_a_file_over_the_upload_limit_and_a_huge_page_are_refused(client, site, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_file_mb", 1)
    # No length is given, so the size only shows as it arrives.
    site.pages["/big.pdf"] = ({"Content-Type": "application/pdf"}, b"%PDF-1.7" + b"x" * 3_000_000)
    r = client.post("/api/clip", json={"url": site.url + "/big.pdf"})
    assert r.status_code == 422 and r.json()["detail"] == "the file is larger than 1 MB"
    site.pages["/long"] = ({"Content-Type": "text/html"}, b"<p>" + b"x" * clipper.MAX_BYTES)
    r = client.post("/api/clip", json={"url": site.url + "/long"})
    assert r.status_code == 422 and r.json()["detail"] == "the page is too large to clip"
    assert client.get("/api/items").json()["items"] == []


def test_looking_at_a_page_gives_the_title_it_would_be_saved_under(client, site):
    site.pages["/kettle"] = ({"Content-Type": "text/html; charset=utf-8"}, PAGE.encode())
    url = site.url + "/kettle"
    looked = client.post("/api/clip/look", json={"url": url}).json()
    assert looked["title"] == "How to descale a kettle" and looked["file"] is None
    assert client.post("/api/clip", json={"url": url}).json()["title"] == looked["title"]


def test_looking_refuses_a_private_address(client):
    assert client.post("/api/clip/look", json={"url": "http://127.0.0.1:8000/api/items"}).status_code == 422
