import base64
import importlib.util
import io
import os
import shutil
import sqlite3
import subprocess
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("data"))
    os.environ["HARBOUR_AI"] = "off"
    os.environ["HARBOUR_APP_TOKEN"] = ""
    os.environ["HARBOUR_STORAGE_BACKEND"] = "local"
    os.environ["HARBOUR_WHISPER_MODEL"] = "tiny"
    os.environ["HARBOUR_SEMANTIC"] = "off"
    # The local title model is a 3 GB download; the title rules are the same with the first-sentence fallback.
    os.environ["HARBOUR_AUTO_TITLES"] = "heuristic"
    from app.main import app

    with TestClient(app) as c:
        yield c


def wait_ready(client, item_id, timeout=180):
    deadline = time.time() + timeout
    while time.time() < deadline:
        item = client.get(f"/api/items/{item_id}").json()
        if item["status"] != "processing":
            return item
        time.sleep(0.5)
    raise AssertionError("item never finished processing")


def wait_jobs(timeout=300):
    from app.db import connect

    deadline = time.time() + timeout
    while time.time() < deadline:
        with connect() as c:
            if not c.execute("SELECT 1 FROM jobs WHERE status IN ('pending', 'running')").fetchone():
                return
        time.sleep(0.5)
    raise AssertionError("background jobs never finished")


def search_snapshot(client, queries):
    """Everything search exposes: result ids, order, snippets and the indexed text itself."""
    from app.db import connect

    from app.items import keyword_columns

    with connect() as c:
        index = [(r[0], keyword_columns(c, r[0]), r[1]) for r in c.execute(
            "SELECT f.item_id, w.words FROM items_fts f JOIN item_words w ON w.item_id = f.item_id ORDER BY f.item_id")]
    results = {q: [(i["id"], i["snippet"]) for i in client.get("/api/items", params={"q": q}).json()["items"]] for q in queries}
    return index, results


needs_ocr = pytest.mark.skipif(not shutil.which("tesseract"), reason="needs tesseract")
needs_torch = pytest.mark.skipif(importlib.util.find_spec("torch") is None, reason="needs torch, which Docling runs on")


def scanned_pdf(text: str) -> bytes:
    img = Image.new("RGB", (1240, 1754), "white")
    font = ImageFont.load_default(size=48)
    ImageDraw.Draw(img).multiline_text((100, 200), text, fill="black", font=font, spacing=20)
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=150)
    return buf.getvalue()


def test_note_crud_and_search(client):
    r = client.post("/api/items", json={"title": "Boiler service", "body_html": "<p>Engineer booked for Thursday</p>",
                                        "tags": ["home"]})
    assert r.status_code == 201
    item_id = r.json()["id"]

    hits = client.get("/api/items", params={"q": "engin"}).json()["items"]
    assert [h["id"] for h in hits] == [item_id]
    assert "" in hits[0]["snippet"]

    client.patch(f"/api/items/{item_id}", json={"body_html": "<p>Plumber instead</p>"})
    assert client.get("/api/items", params={"q": "engineer"}).json()["items"] == []
    assert len(client.get("/api/items", params={"q": "plumber"}).json()["items"]) == 1

    client.delete(f"/api/items/{item_id}")
    assert client.get("/api/items", params={"q": "plumber"}).json()["items"] == []
    client.post(f"/api/items/{item_id}/restore")
    assert len(client.get("/api/items", params={"tag": "home"}).json()["items"]) == 1


def test_a_note_keeps_an_emoji_icon(client):
    item_id = client.post("/api/items", json={"title": "Holiday plans"}).json()["id"]
    assert client.get(f"/api/items/{item_id}").json()["icon"] == ""

    assert client.patch(f"/api/items/{item_id}", json={"icon": " 🏝️ ", "pinned": True}).json()["icon"] == "🏝️"
    pinned = client.get("/api/items", params={"pinned": True}).json()["items"]
    assert [(i["id"], i["icon"]) for i in pinned if i["id"] == item_id] == [(item_id, "🏝️")]
    # A family emoji is several code points joined, still one icon.
    assert client.patch(f"/api/items/{item_id}", json={"icon": "👩‍👩‍👧‍👦"}).status_code == 200
    assert client.patch(f"/api/items/{item_id}", json={"icon": "not an emoji at all, a sentence"}).status_code == 422

    client.patch(f"/api/items/{item_id}", json={"icon": ""})
    assert client.get(f"/api/items/{item_id}").json()["icon"] == ""


def test_scanned_pdf_is_ocrd(client):
    if not shutil.which("ocrmypdf"):
        pytest.skip("ocrmypdf not installed")
    pdf = scanned_pdf("COUNCIL TAX BILL\nAccount number 99812\nAmount due 1450 pounds")
    r = client.post("/api/upload", files={"files": ("scan.pdf", pdf, "application/pdf")})
    item = wait_ready(client, r.json()["ids"][0])
    assert item["status"] == "ready", item["error"]
    assert "99812" in item["extracted_text"]
    assert {f["role"] for f in item["files"]} == {"original", "searchable"}
    assert client.get("/api/items", params={"q": "council tax"}).json()["items"][0]["id"] == item["id"]


def test_pdf_pages_render_as_images(client):
    pdf = scanned_pdf("PAGE IMAGE TEST")
    r = client.post("/api/upload", files={"files": ("pages.pdf", pdf, "application/pdf")})
    item = wait_ready(client, r.json()["ids"][0])
    file_id = next(f["id"] for f in item["files"] if f["role"] == "original")

    assert client.get(f"/api/files/{file_id}/pages").json() == {"count": 1}
    page = client.get(f"/api/files/{file_id}/pages/0", params={"width": 600})
    assert page.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(page.content)).width == 600
    assert client.get(f"/api/files/{file_id}/pages/1").status_code == 404


@needs_ocr
def test_image_ocr(client):
    img = Image.new("RGB", (900, 300), "white")
    ImageDraw.Draw(img).text((40, 100), "Parking permit renewal", fill="black", font=ImageFont.load_default(size=56))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    r = client.post("/api/upload", files={"files": ("permit.png", buf.getvalue(), "image/png")})
    item = wait_ready(client, r.json()["ids"][0])
    assert "permit" in item["extracted_text"].lower()


def test_enex_import(client):
    png = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(png, "PNG")
    data = png.getvalue()
    import hashlib

    md5 = hashlib.md5(data).hexdigest()
    enex = f"""<?xml version="1.0" encoding="UTF-8"?>
<en-export><note><title>Recipe: lentil soup</title>
<content><![CDATA[<?xml version="1.0"?><en-note><div>Cumin and <b>red lentils</b></div>
<en-todo checked="true"/>buy carrots<en-media hash="{md5}" type="image/png"/></en-note>]]></content>
<created>20210305T101500Z</created><tag>recipes</tag>
<resource><data encoding="base64">{base64.b64encode(data).decode()}</data><mime>image/png</mime>
<resource-attributes><file-name>soup.png</file-name></resource-attributes></resource>
</note></en-export>"""
    r = client.post("/api/import", files={"file": ("Cooking.enex", enex.encode(), "application/xml")})
    assert r.status_code == 202
    deadline = time.time() + 30
    while time.time() < deadline:
        hits = client.get("/api/items", params={"q": "lentils"}).json()["items"]
        if hits:
            break
        time.sleep(0.3)
    assert hits and hits[0]["title"] == "Recipe: lentil soup"
    item = client.get(f"/api/items/{hits[0]['id']}").json()
    assert item["notebook_name"] == "Cooking"
    assert item["tags"] == ["recipes"]
    assert item["created_at"].startswith("2021-03-05")
    assert f'/api/files/{item["files"][0]["id"]}/content' in item["body_html"]
    assert '<li data-checked="true" data-type="taskItem"><p>buy carrots' in item["body_html"]
    assert client.get(item["files"][0]["url"]).content == data


def test_voice_memo_transcribed(client):
    if not shutil.which("say"):
        pytest.skip("needs macOS say to synthesise speech")
    tmp = os.path.join(os.environ["HARBOUR_DATA_DIR"], "memo.aiff")
    subprocess.run(["say", "-o", tmp, "Remember to renew the car insurance before March"], check=True)
    m4a = tmp.replace(".aiff", ".m4a")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", tmp, m4a], check=True)
    # M4A is what iPhone voice memos produce; its index can sit at the end of the file.
    with open(m4a, "rb") as f:
        r = client.post("/api/upload", files={"files": ("memo.m4a", f.read(), "audio/mp4")})
    item = wait_ready(client, r.json()["ids"][0], timeout=600)
    assert item["kind"] == "audio"
    assert "insurance" in item["extracted_text"].lower()


def test_mcp_tools(client):
    from app import mcp_server

    note = mcp_server.create_note("Agent note", "Wifi password is on the **router**", tags=["home"])
    results = mcp_server.search("router")["results"]
    assert results[0]["id"] == note["id"]
    assert "**router**" in results[0]["snippet"] and results[0]["match"] == "keyword"
    full = mcp_server.get_item(note["id"])
    assert "router" in full["body_markdown"] and full["next_offset"] is None

    long = mcp_server.create_note("Long agent note", "word " * 7000 + "ending")
    first = mcp_server.get_item(long["id"])
    rest = mcp_server.get_item(long["id"], offset=first["next_offset"])
    assert "ending" not in first["body_markdown"] and rest["body_markdown"].endswith("ending")
    assert rest["next_offset"] is None
    mcp_server.append_to_note(note["id"], "Guest network: *Harbour-guest*")
    assert mcp_server.search("guest")["results"][0]["id"] == note["id"]
    assert mcp_server.search("routr")["corrected"] == "router"
    assert mcp_server.search("router tag:home")["results"][0]["id"] == note["id"]

    mcp_server.add_reminder(note["id"], "2099-01-02", "Change wifi password")
    assert mcp_server.get_item(note["id"])["reminders"][0]["text"] == "Change wifi password"
    assert mcp_server.upcoming_reminders(days=10) == []
    assert mcp_server.upcoming_reminders(days=40000)[0]["item_id"] == note["id"]

    moved = mcp_server.update_item(note["id"], title="Home wifi", notebook="House", content_markdown="Router is in the hall")
    assert moved == {"id": note["id"], "title": "Home wifi", "notebook": "House"}
    assert mcp_server.search("hall")["results"][0]["id"] == note["id"]


def test_mcp_says_why_it_refused_but_not_how_it_broke(client, monkeypatch):
    import asyncio

    from app import listing, mcp_server

    def said(name, **arguments):
        with pytest.raises(Exception) as e:
            asyncio.run(mcp_server.mcp.call_tool(name, arguments))
        return str(e.value)

    assert "Nothing in Harbour has the id 'abc'" in said("get_item", item_id="abc")
    assert "only http and https" in said("save_web_page", url="file:///etc/passwd")

    def broken(**_):
        raise RuntimeError("/Users/someone/secret")

    monkeypatch.setattr(listing, "list_items", broken)
    assert "secret" not in said("recent_items")


def test_mcp_view_item_shows_photos_and_pdf_pages(client, monkeypatch):
    import base64
    import io

    import pymupdf
    import pytest
    from PIL import Image

    from app import mcp_server

    photo = io.BytesIO()
    Image.new("RGB", (4000, 3000), "white").save(photo, "PNG")
    pdf = pymupdf.open()
    for _ in range(2):
        pdf.new_page()
    ids = client.post("/api/upload", files=[
        ("files", ("receipt.png", photo.getvalue(), "image/png")),
        ("files", ("letter.pdf", pdf.tobytes(), "application/pdf")),
    ]).json()["ids"]

    for item_id in ids:
        wait_ready(client, item_id)
    # Blank pages read as no text, which only counts as read where OCR is installed.
    monkeypatch.setattr(mcp_server, "ocr_available", lambda: True)
    shot = mcp_server.view_item(ids[0]).to_image_content()
    assert shot.mime_type == "image/jpeg"
    assert max(Image.open(io.BytesIO(base64.b64decode(shot.data))).size) == mcp_server.VIEW_MAX_SIDE
    assert mcp_server.view_item(ids[1], page=2).to_image_content().mime_type == "image/jpeg"
    with pytest.raises(ValueError, match="between 1 and 2"):
        mcp_server.view_item(ids[1], page=3)
    note = mcp_server.create_note("Plain", "text")
    with pytest.raises(ValueError, match="no photo or PDF"):
        mcp_server.view_item(note["id"])


def test_mcp_http_endpoint(client):
    r = client.post(
        "http://localhost:8000/mcp/",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
        headers={"Accept": "application/json, text/event-stream"},
    )
    assert r.status_code == 200, r.text
    assert "harbour" in r.text


def test_organise_applies_suggestions(client, monkeypatch):
    from app.jobs import reading

    calls = {}

    def fake_suggest(title, text, notebooks):
        calls["text"] = text
        return {"title": "Water bill, Feb 2026", "summary": "Quarterly water bill of 82 pounds.", "notebook": "Finance"}

    monkeypatch.setattr(reading, "suggest", fake_suggest)
    r = client.post("/api/upload", files={"files": ("IMG_0001.txt", b"Thames Water quarterly bill 82.00", "text/plain")})
    item_id = r.json()["ids"][0]
    wait_ready(client, item_id)
    reading.organise_item(item_id, {})

    item = client.get(f"/api/items/{item_id}").json()
    assert "Thames Water" in calls["text"]
    assert item["title"] == "Water bill, Feb 2026"
    assert item["notebook_name"] == "Finance"
    assert item["tags"] == [], "tags come only from the person or auto_tags"
    assert client.get("/api/items", params={"q": "quarterly"}).json()["items"][0]["id"] == item_id

    # A title the user typed is never overwritten.
    client.patch(f"/api/items/{item_id}", json={"title": "My water bill"})
    reading.organise_item(item_id, {})
    assert client.get(f"/api/items/{item_id}").json()["title"] == "My water bill"


def test_organise_keeps_a_summary_written_meanwhile(client, monkeypatch):
    from app.jobs import reading

    note = client.post("/api/items", json={"title": "Shed", "body_html": "<p>Paint it green</p>"}).json()["id"]

    def slow_suggest(title, text, notebooks):
        client.patch(f"/api/items/{note}", json={"summary": "Painting the shed."})
        return {"title": "", "summary": "Something else", "notebook": ""}

    monkeypatch.setattr(reading, "suggest", slow_suggest)
    reading.organise_item(note, {})
    assert client.get(f"/api/items/{note}").json()["summary"] == "Painting the shed."


def table_pdf() -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 90), "Household budget 2026", fontsize=24, fontname="hebo")
    page.insert_text((60, 125), "Monthly costs agreed with the landlord.", fontsize=12)
    rows = [("Item", "Monthly", "Annual"), ("Rent", "1200", "14400"), ("Council tax", "178", "2136"), ("Broadband", "32", "384")]
    x0, y0, widths, height = 60, 150, (180, 120, 120), 28
    for r, row in enumerate(rows):
        x = x0
        for w, cell in zip(widths, row):
            page.draw_rect(pymupdf.Rect(x, y0 + r * height, x + w, y0 + (r + 1) * height), color=(0, 0, 0), width=0.8)
            page.insert_text((x + 8, y0 + r * height + 19), cell, fontsize=12, fontname="hebo" if r == 0 else "helv")
            x += w
    page.insert_text((60, 320), "Notes", fontsize=18, fontname="hebo")
    page.insert_text((60, 350), "Broadband contract ends in September.", fontsize=12)
    return doc.tobytes()


@needs_torch
def test_layout_never_changes_search(client):
    from app.jobs import reading

    r = client.post("/api/upload", files={"files": ("budget.pdf", table_pdf(), "application/pdf")})
    item_id = r.json()["ids"][0]
    # Run text extraction alone, before the layout job, and record what search sees.
    with __import__("app.db", fromlist=["connect"]).connect() as c:
        c.execute("UPDATE jobs SET status = 'held' WHERE type = 'layout' AND item_id = ?", (item_id,))
    item = wait_ready(client, item_id)
    wait_jobs()
    queries = ["broadband", "council tax", "household budget", "14400", "landlord", '"contract ends"']
    text_before = item["extracted_text"]
    before = search_snapshot(client, queries)
    assert before[1]["broadband"][0][0] == item_id

    reading.layout_item(item_id, {})
    item = client.get(f"/api/items/{item_id}").json()
    assert "| Broadband" in item["extracted_markdown"], item["extracted_markdown"]
    assert "# Household budget 2026" in item["extracted_markdown"]
    assert item["extracted_text"] == text_before
    assert search_snapshot(client, queries) == before
    # Markdown syntax must never leak into what search returns.
    for hits in before[1].values():
        for _id, snippet in hits:
            assert "|" not in snippet and "##" not in snippet


def test_untitled_voice_memo_gets_title(client):
    if not shutil.which("say"):
        pytest.skip("needs macOS say to synthesise speech")
    tmp = os.path.join(os.environ["HARBOUR_DATA_DIR"], "plumber.aiff")
    subprocess.run(["say", "-o", tmp, "Call the plumber about the leaking kitchen tap on Thursday"], check=True)
    with open(tmp, "rb") as f:
        r = client.post("/api/upload", files={"files": ("Voice memo 2026-12-05 10.30.aiff", f.read(), "audio/aiff")})
    item_id = r.json()["ids"][0]
    wait_ready(client, item_id, timeout=600)
    wait_jobs()
    title = client.get(f"/api/items/{item_id}").json()["title"]
    assert "plumber" in title.lower(), title


def test_a_scan_is_titled_by_the_time_its_text_is_ready(client):
    text = b"Council tax bill for 2027. Band C, payable in ten monthly instalments from April."
    r = client.post("/api/upload", files={"files": ("Scan 2026-12-12 10.30.txt", text, "text/plain")})
    item = wait_ready(client, r.json()["ids"][0])
    assert item["title"].startswith("Council tax bill"), item["title"]


def test_named_file_keeps_its_name(client):
    r = client.post("/api/upload", files={"files": ("library closing list.txt", b"Libraries proposed for closing.", "text/plain")})
    item_id = r.json()["ids"][0]
    wait_ready(client, item_id)
    wait_jobs()
    assert client.get(f"/api/items/{item_id}").json()["title"] == "library closing list"


def test_untitled_note_gets_title_but_typed_title_wins(client):
    note = client.post("/api/items", json={}).json()
    body = "<p>Ideas for Mum's birthday: a pottery class, the new Ishiguro novel, or dinner at the Italian place.</p>"
    client.patch(f"/api/items/{note['id']}", json={"body_html": body})
    wait_jobs()
    titled = client.get(f"/api/items/{note['id']}").json()
    assert titled["title"].startswith("Ideas for Mum's birthday")

    client.patch(f"/api/items/{note['id']}", json={"title": "Birthday"})
    client.patch(f"/api/items/{note['id']}", json={"body_html": body + "<p>Budget about 60 pounds.</p>"})
    wait_jobs()
    assert client.get(f"/api/items/{note['id']}").json()["title"] == "Birthday"


def test_note_created_with_text_gets_title(client):
    body = "<p>Plumber quote for the bathroom: new basin, tap and waste pipe, about two hundred pounds in total.</p>"
    note = client.post("/api/items", json={"body_html": body}).json()
    wait_jobs()
    assert client.get(f"/api/items/{note['id']}").json()["title"].startswith("Plumber quote")


def test_a_note_that_begins_with_a_video_is_named_after_it(client, monkeypatch):
    from app import videos

    names = {"dQw4w9WgXcQ": "Never Gonna Give You Up", "aaaaaaaaaaa": "Another video"}
    monkeypatch.setattr(videos, "_fetch_title", lambda video: names[video])
    video = ('<div data-youtube-video=""><iframe src="https://www.youtube-nocookie.com/embed/{}?start=0" '
             'width="640" height="480"></iframe></div>')
    words = "<p>Some thoughts written after watching it, long enough that a title would be made from them.</p>"
    note = client.post("/api/items", json={}).json()
    client.patch(f"/api/items/{note['id']}", json={"body_html": "<p></p>" + video.format("dQw4w9WgXcQ") + words})
    wait_jobs()
    assert client.get(f"/api/items/{note['id']}").json()["title"] == "Never Gonna Give You Up"
    # Another video in its place renames it; a typed title wins.
    client.patch(f"/api/items/{note['id']}", json={"body_html": video.format("aaaaaaaaaaa") + words})
    wait_jobs()
    assert client.get(f"/api/items/{note['id']}").json()["title"] == "Another video"
    client.patch(f"/api/items/{note['id']}", json={"title": "Music"})
    client.patch(f"/api/items/{note['id']}", json={"body_html": video.format("dQw4w9WgXcQ")})
    wait_jobs()
    assert client.get(f"/api/items/{note['id']}").json()["title"] == "Music"

    # A video after the text leaves the note titled from its text.
    later = client.post("/api/items", json={"body_html": words + video.format("dQw4w9WgXcQ")}).json()
    wait_jobs()
    assert client.get(f"/api/items/{later['id']}").json()["title"].startswith("Some thoughts")


def test_title_rules():
    from app.titles import clean_title, heuristic_title, needs_title

    for generic in ["scan 0042", "IMG_2231", "VID 20240611 093012", "GOPR0042", "Voice memo 2026 12 05 18.26", "New Recording 12", "20240115 093012", "",
                    "Dec 9 at 10:15 AM", "Wednesday, 9 December 2026 10.15am"]:
        assert needs_title(generic, True), generic
    for named in ["library closing list", "memo to staff", "Photo of passport", "Video of first steps", "May 3 plans", "Sunday"]:
        assert not needs_title(named, True), named
    assert not needs_title("IMG_2231", False)
    assert heuristic_title("so um I think we should book Lisbon flights soon. Prices are rising") == "I think we should book Lisbon flights soon"
    assert clean_title('Title: "Garden plans for May."') == "Garden plans for May"


# ---------- Google Drive ----------


class FakeMedia:
    def __init__(self, data: bytes, range_header: str | None):
        total = len(data)
        self.status_code, self.headers = 200, {"Content-Length": str(total)}
        if range_header:
            start, _, end = range_header.removeprefix("bytes=").partition("-")
            start, end = int(start), min(int(end or total - 1), total - 1)
            data = data[start:end + 1]
            self.status_code = 206
            self.headers = {"Content-Length": str(len(data)), "Content-Range": f"bytes {start}-{end}/{total}"}
        self.data = data

    def iter_content(self, size):
        yield self.data

    def close(self):
        pass


class FakeDrive:
    """Just enough of the Drive v3 API for the index and backup code."""

    def __init__(self):
        self.files: dict[str, dict] = {}
        self.content: dict[str, bytes] = {}
        self.changes: list[str] = []
        self.clock = 0

    def _stamp(self):
        self.clock += 1
        return f"2026-01-01T00:00:{self.clock:02d}Z"

    def put(self, file_id, name, mime, parent="root", data=b"", **extra):
        meta = self.files.get(file_id, {"id": file_id, "createdTime": self._stamp(), "ownedByMe": True, "trashed": False})
        meta.update(name=name, mimeType=mime, parents=[parent], modifiedTime=self._stamp(), size=str(len(data)),
                    webViewLink=f"https://drive.google.com/file/d/{file_id}", **extra)
        self.files[file_id] = meta
        self.content[file_id] = data
        self.changes.append(file_id)
        return file_id

    def trash(self, file_id):
        self.files[file_id]["trashed"] = True
        self.changes.append(file_id)

    def _query(self, q):
        out = [f for f in self.files.values() if not f["trashed"]]
        import re

        if m := re.search(r"name = '([^']+)'", q):
            out = [f for f in out if f["name"] == m.group(1)]
        if m := re.search(r"'([^']+)' in parents", q):
            out = [f for f in out if m.group(1) in f["parents"]]
        if "appProperties has" in q:
            out = [f for f in out if (f.get("appProperties") or {}).get("recall") == "backup"]
        if "mimeType = " in q:
            out = [f for f in out if f["mimeType"] == "application/vnd.google-apps.folder"]
        return out

    def get_json(self, path, **params):
        if path == "/changes/startPageToken":
            return {"startPageToken": str(len(self.changes))}
        if path == "/files/root":
            return {"id": "root"}
        if path == "/files":
            found = self._query(params.get("q", ""))
            if params.get("orderBy") == "createdTime desc":
                found.sort(key=lambda f: f["createdTime"], reverse=True)
            return {"files": [dict(f) for f in found]}
        if path == "/changes":
            start = int(params["pageToken"])
            ids = list(dict.fromkeys(self.changes[start:]))
            return {"newStartPageToken": str(len(self.changes)),
                    "changes": [{"fileId": i, "removed": False, "file": dict(self.files[i])} for i in ids]}
        if path.startswith("/files/"):
            return dict(self.files[path.removeprefix("/files/")])
        raise AssertionError(path)

    def paginate(self, path, key, **params):
        yield self.get_json(path, **params)[key]

    def export(self, file_id, mime):
        if mime == "application/pdf":
            return b"%PDF-exported"
        return self.content[file_id]

    def download(self, file_id, max_bytes):
        return self.content[file_id]

    def open_media(self, file_id, range_header=None):
        return FakeMedia(self.content[file_id], range_header)

    def media_source(self, file_id):
        path = os.path.join(os.environ["HARBOUR_DATA_DIR"], f"drive-media-{file_id}")
        with open(path, "wb") as f:
            f.write(self.content[file_id])
        return path, {}

    def create_folder(self, name, parent, app_properties):
        return self.put(f"folder-{len(self.files)}", name, "application/vnd.google-apps.folder", parent or "root",
                        appProperties=app_properties)

    def upload(self, name, data, mime, parent, app_properties):
        data = data.read_bytes() if hasattr(data, "read_bytes") else data
        return self.put(f"upload-{len(self.files)}", name, mime, parent, data, appProperties=app_properties)

    def delete_own(self, file_id):
        self.files.pop(file_id, None)


@pytest.fixture
def drive(client):
    from app.importers import gdrive

    fake = FakeDrive()
    mp = pytest.MonkeyPatch()
    for name in ("get_json", "paginate", "export", "download", "open_media", "media_source", "create_folder", "upload",
                 "delete_own"):
        mp.setattr(gdrive, name, getattr(fake, name))
    mp.setattr(gdrive, "download_to", lambda file_id, dest, max_bytes: dest.write_bytes(fake.download(file_id, max_bytes)))
    mp.setattr(gdrive, "connected", lambda: True)
    mp.setattr(gdrive, "with_service", lambda service: [gdrive.MAIN] if service == "drive" else [])
    mp.setattr(gdrive, "can_backup", lambda: True)
    yield fake
    mp.undo()


def sync(client):
    assert client.post("/api/drive/sync").status_code == 202
    wait_jobs()


def ids_for(client, q):
    return [i["id"] for i in client.get("/api/items", params={"q": q}).json()["items"]]


def fill(drive):
    """A small Drive: a folder with a scan in it, and a document and a video beside it."""
    drive.put("taxes", "Taxes", "application/vnd.google-apps.folder")
    drive.put("bill", "Council bill.pdf", "application/pdf", "taxes", scanned_pdf("Council tax bill\nNorthfield Borough"))
    drive.put("doc", "Holiday plan", "application/vnd.google-apps.document", data=b"Lisbon itinerary, tram 28 at dawn")
    drive.put("video", "Beach day.mp4", "video/mp4", data=b"0123456789")


@needs_ocr
def test_a_scan_in_drive_is_found_by_its_text(client, drive):
    fill(drive)
    sync(client)
    assert len(ids_for(client, "northfield")) == 1


def test_drive_files_become_searchable(client, drive):
    for title in ("Boiler service", "Compost bins", "Call the plumber"):
        client.post("/api/items", json={"title": title, "body_html": "<p>x</p>"})
    before = search_snapshot(client, ["boiler", "compost", "plumber"])
    assert all(before[1].values())
    fill(drive)
    drive.put("theirs", "Shared budget", "application/vnd.google-apps.document", data=b"zanzibar", ownedByMe=False)
    sync(client)

    doc = client.get("/api/items", params={"q": "lisbon"}).json()["items"]
    assert len(doc) == 1 and doc[0]["source"] == "drive" and doc[0]["drive"]["id"] == "doc"
    assert len(ids_for(client, "beach")) == 1, "video is found by name"
    assert ids_for(client, "zanzibar") == [], "files owned by others are not indexed"

    # Drive files stay out of the plain lists and counts, and never change what local items index.
    listed = client.get("/api/items").json()["items"]
    assert not any(i["source"] == "drive" for i in listed)
    assert client.get("/api/stats").json()["drive"] == 3
    after = search_snapshot(client, ["boiler", "compost", "plumber"])
    def local(snap):
        return [r for r in snap[0] if r[0] in {x[0] for x in before[0]}]
    assert local(after) == before[0] and after[1] == before[1]

    item = client.get(f"/api/items/{doc[0]['id']}").json()
    assert item["drive"]["web_link"].endswith("/doc") and item["extracted_text"].startswith("Lisbon")


def test_drive_browse_and_stream(client, drive):
    fill(drive)
    sync(client)
    root = client.get("/api/drive/browse").json()
    assert [f["name"] for f in root["folders"]] == ["Taxes"]
    assert [i["title"] for i in root["items"]] == ["Beach day", "Holiday plan"]
    taxes = client.get("/api/drive/browse", params={"folder": "taxes"}).json()
    assert taxes["path"] == [{"id": "taxes", "name": "Taxes"}] and len(taxes["items"]) == 1

    r = client.get("/api/drive/files/video/content", headers={"Range": "bytes=2-5"})
    assert r.status_code == 206 and r.content == b"2345" and r.headers["content-range"] == "bytes 2-5/10"
    r = client.get("/api/drive/files/doc/content")
    assert r.headers["content-type"] == "application/pdf" and r.content == b"%PDF-exported"


def test_drive_changes_are_applied(client, drive):
    fill(drive)
    sync(client)
    assert len(ids_for(client, "lisbon")) == len(ids_for(client, "beach")) == len(ids_for(client, "council")) == 1
    drive.put("doc", "Porto plan", "application/vnd.google-apps.document", data=b"Porto itinerary, port tasting")
    drive.trash("video")
    sync(client)
    assert ids_for(client, "lisbon") == []
    hits = client.get("/api/items", params={"q": "porto"}).json()["items"]
    assert [h["title"] for h in hits] == ["Porto plan"]
    assert ids_for(client, "beach") == []

    drive.trash("taxes")
    sync(client)
    assert ids_for(client, "council") == [], "children of a trashed folder go too"


def speech_video(text: str) -> bytes:
    tmp = os.environ["HARBOUR_DATA_DIR"]
    aiff, mp4 = os.path.join(tmp, "speech.aiff"), os.path.join(tmp, "speech.mp4")
    subprocess.run(["say", "-o", aiff, text], check=True)
    # Phone videos keep their index at the end of the file by default, as ffmpeg does here.
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x240:r=10", "-i", aiff,
                    "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", mp4], check=True)
    with open(mp4, "rb") as f:
        return f.read()


def test_drive_videos_transcribed_per_folder(client, drive):
    if not shutil.which("say"):
        pytest.skip("needs macOS say to synthesise speech")
    drive.put("hols", "Holiday videos", "application/vnd.google-apps.folder")
    drive.put("hols-2024", "2024", "application/vnd.google-apps.folder", "hols")
    drive.put("v1", "VID_20240611_093012.mp4", "video/mp4", "hols", speech_video("The ferry to the island leaves at nine"))
    drive.put("v2", "Other clip.mp4", "video/mp4", data=speech_video("Remember the sunscreen"))
    sync(client)
    assert ids_for(client, "ferry") == [], "videos aren't transcribed unless their folder opts in"

    folder = client.get("/api/drive/browse", params={"folder": "hols"}).json()
    assert folder["transcribe"] == {"setting": None, "media": 1, "available": True}
    assert client.put("/api/drive/folders/hols/transcribe", json={"enabled": True}).json()["affected"] == 1
    wait_jobs(600)
    hits = client.get("/api/items", params={"q": "ferry island"}).json()["items"]
    assert len(hits) == 1 and hits[0]["drive"]["id"] == "v1"
    assert hits[0]["title"] != "VID 20240611 093012", "a camera file name is replaced by a title from the transcript"
    assert ids_for(client, "sunscreen") == [], "videos outside the folder stay untranscribed"

    # New recordings in sub-folders are picked up by the next sync.
    drive.put("v3", "Boat.mp4", "video/mp4", "hols-2024", speech_video("Dolphins swam beside the boat"))
    sync(client)
    assert len(ids_for(client, "dolphins")) == 1
    assert client.get("/api/drive/browse", params={"folder": "hols-2024"}).json()["transcribe"]["setting"] == "inherited"

    # Turning it off keeps transcripts already made.
    client.put("/api/drive/folders/hols/transcribe", json={"enabled": False})
    assert len(ids_for(client, "ferry")) == 1


def test_backup_to_drive_and_restore(client, drive):
    from app import drive_backup
    from app.db import connect
    from app.storage import get_storage

    client.post("/api/items", json={"title": "Typed note", "body_html": "<p>x</p>"})
    client.post("/api/upload", files={"files": ("lease.txt", b"Twelve month lease", "text/plain")})
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "green").save(out, "PNG")
    client.post("/api/plants", files={"photo": ("f.png", out.getvalue(), "image/png")}, data={"name": "Fern"})
    fern = client.get("/api/plants").json()[0]
    fill(drive)
    sync(client)
    r = client.put("/api/drive/backup", json={"enabled": True})
    assert r.status_code == 200
    wait_jobs()
    status = client.get("/api/drive/status").json()
    assert status["backup"]["files_backed_up"] == status["backup"]["files_total"] == 1
    assert status["backup"]["last_snapshot"]
    snapshots = [f for f in drive.files.values() if f["name"].startswith("recall-") and f["name"].endswith(".db.gz")]
    assert len(snapshots) == 1

    # Backup copies live in Drive but must never be indexed as Drive files.
    indexed = status["index"]["files"]
    sync(client)
    assert client.get("/api/drive/status").json()["index"]["files"] == indexed

    with connect() as c:
        key = c.execute("SELECT storage_key FROM files WHERE role = 'original' LIMIT 1").fetchone()["storage_key"]
        count = c.execute("SELECT COUNT(*) FROM items WHERE source != 'drive'").fetchone()[0]
    assert count == 2
    with connect() as c:
        photo = c.execute("SELECT photo_key FROM plants").fetchone()[0]
    get_storage().delete(key)
    get_storage().delete(photo)
    result = drive_backup.restore(force=True)
    assert result["files_downloaded"] == 2 and client.get(fern["photo"]).status_code == 200
    assert get_storage().read(key) == b"Twelve month lease"
    with connect() as c:
        assert c.execute("SELECT COUNT(*) FROM items WHERE source != 'drive'").fetchone()[0] == count


def test_export_has_every_item_as_markdown_with_its_files(client):
    import io
    import json
    import zipfile

    nb = client.post("/api/notebooks", json={"name": "Export: test"}).json()["id"]
    pancakes = client.post("/api/items", json={"title": "Recipe / pancakes", "body_html": "<h2>Batter</h2><p>Flour, <b>eggs</b>, milk.</p>",
                                    "notebook_id": nb, "tags": ["food"]}).json()["id"]
    client.patch(f"/api/items/{pancakes}", json={"pinned": True})
    up = client.post("/api/upload", files={"files": ("receipt.txt", b"Total 12.50", "text/plain")}).json()

    r = client.get("/api/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    note = z.read("Export test/Recipe pancakes.md").decode()
    assert '\ntitle: "Recipe / pancakes"\n' in note and 'tags: ["food"]' in note
    assert "\npinned: true\n" in note
    assert "## Batter" in note and "**eggs**" in note
    manifest = json.loads(z.read("manifest.json"))
    doc = next(i for i in manifest["items"] if i["id"] == up["ids"][0])
    assert z.read(doc["files"][0]) == b"Total 12.50"


def test_daily_backup_is_a_working_copy_and_old_ones_are_dropped(client, monkeypatch):
    import gzip
    import sqlite3
    from contextlib import closing

    from app import backup
    from app.config import get_settings

    note = client.post("/api/items", json={"title": "Backed up", "body_html": "<p>x</p>"}).json()
    for stale in ("2001-01-01", "2001-01-02"):
        (backup.folder() / f"recall-{stale}.db.gz").parent.mkdir(parents=True, exist_ok=True)
        (backup.folder() / f"recall-{stale}.db.gz").write_bytes(b"")
    monkeypatch.setattr(get_settings(), "local_backups", 2)
    path = backup.snapshot()

    restored = path.with_suffix("")
    restored.write_bytes(gzip.decompress(path.read_bytes()))
    with closing(sqlite3.connect(restored)) as c:
        assert c.execute("SELECT title FROM items WHERE id = ?", (note["id"],)).fetchone() == ("Backed up",)
    restored.unlink()
    assert sorted(p.name for p in backup.folder().glob("recall-*.db.gz")) == ["recall-2001-01-02.db.gz", path.name]


def test_built_assets_are_gzipped_and_cached(client):
    from app.main import FRONTEND_DIST

    assets = sorted((FRONTEND_DIST / "assets").glob("*.js")) if FRONTEND_DIST.exists() else []
    if not assets:
        pytest.skip("needs a frontend build")
    r = client.get(f"/assets/{assets[0].name}", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"
    assert "immutable" in r.headers["cache-control"]
    assert r.content == assets[0].read_bytes()
    assert client.get("/").headers["cache-control"] == "no-cache"


def test_json_responses_are_gzipped(client):
    for i in range(30):
        client.post("/api/items", json={"title": f"Gzip check {i}", "body_html": "<p>" + "padding words " * 20 + "</p>"})
    r = client.get("/api/items", params={"limit": 30}, headers={"Accept-Encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip" and len(r.json()["items"]) == 30
    assert "content-encoding" not in client.get("/api/health", headers={"Accept-Encoding": "gzip"}).headers


def test_pdf_find_says_which_pages_match(client):
    import pymupdf

    doc = pymupdf.open()
    for text in ("Contents and introduction", "Boiler service history", "Warranty terms for the boiler"):
        doc.new_page().insert_text((72, 72), text)
    r = client.post("/api/upload", files={"files": ("manual.pdf", doc.tobytes(), "application/pdf")})
    file_id = client.get(f"/api/items/{r.json()['ids'][0]}").json()["files"][0]["id"]

    def find(q):
        return client.get(f"/api/files/{file_id}/find", params={"q": q}).json()["pages"]

    assert find("boiler") == [2, 3]
    assert find("boiler warranty") == [3]
    assert find("type:pdf") == []


def test_enex_todos_sharing_a_line_become_one_checklist():
    from app.importers.enex import _enml_to_html

    html = _enml_to_html('<en-note><div><en-todo checked="true"/>A<br/><en-todo/>B<br/></div></en-note>', {})
    assert ('<ul data-type="taskList"><li data-checked="true" data-type="taskItem"><p>A</p></li>'
            '<li data-checked="false" data-type="taskItem"><p>B</p></li></ul>') in html


def test_heuristic_title_skips_page_numbers_and_keeps_headings():
    from app.titles import heuristic_title

    scan = "Page 1 \nDear tenant, this letter confirms that the annual gas safety inspection for the\nproperty is booked."
    assert heuristic_title(scan) == "Dear tenant, this letter confirms that the annual…"
    assert heuristic_title("Shopping list\nMilk\nEggs") == "Shopping list"
    assert heuristic_title("Dear tenant, this\nletter confirms the booking.") == "Dear tenant, this letter confirms the booking"
    assert heuristic_title("- 3 -") == ""


def test_date_words():
    from app.search.dates import date_words

    assert date_words("Hsbc statement 17.12.22") == "december 2022"
    assert date_words("Summary 2017 12 01 to 2017 12 31") == "december 2017"
    assert date_words("Invoice 12/25/2023") == "december 2023"
    assert date_words("Version 2.10.5 notes, call 0117 123 4567") == ""


def test_numeric_date_in_title_matches_month_name(client):
    r = client.post("/api/items", json={"title": "Okapi payment 05.12.22", "body_html": "<p>paid</p>"})
    item_id = r.json()["id"]
    hits = client.get("/api/items", params={"q": "okapi december 2022"}).json()["items"]
    assert hits[0]["id"] == item_id


def test_heuristic_title_skips_ocr_noise_and_attachment_lines():
    from app.titles import _wordlist_tokenizer, heuristic_title

    if _wordlist_tokenizer() is None:
        pytest.skip("needs the meaning-search model's word list, from Hugging Face")
    assert heuristic_title("Call Jo re: MOT") == "Call Jo re: MOT"
    assert heuristic_title("📎 doc0420.pdf", "HM Land Registry\nOfficial copy of register") == "HM Land Registry"
    scan = "AYZEO PV IZ JMLEOIPYIZG\n1SP9S20 / 8619900 | aed\nYour Statement\nAccount summary"
    assert heuristic_title("", scan) == "Your Statement"
    assert heuristic_title("", "1 | P a g e\nFoome teow wantin") == ""


def test_cross_site_writes_are_refused(client):
    body = {"title": "csrf", "body_html": "<p>x</p>"}
    assert client.post("/api/items", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/items", json=body, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.post("/api/items", json=body, headers={"Origin": "null"}).status_code == 403
    assert client.post("/api/items", json=body, headers={"Origin": "http://testserver"}).status_code == 201
    assert client.get("/api/items", headers={"Origin": "https://evil.example"}).status_code == 200


def test_only_the_sites_allowed_in_settings_may_write(client, monkeypatch):
    from app.core import common

    monkeypatch.setattr(common.settings, "cors_origins", ["https://friendly.example"])
    body = {"title": "from another site", "body_html": "<p>x</p>"}
    assert client.post("/api/items", json=body, headers={"Origin": "https://friendly.example"}).status_code == 201
    assert client.post("/api/items", json=body, headers={"Origin": "https://evil.example"}).status_code == 403


def test_serve_refuses_public_address_without_token(monkeypatch):
    import sys

    import pytest

    from app import cli

    monkeypatch.setattr(sys, "argv", ["recall", "serve", "--host", "0.0.0.0"])
    monkeypatch.setattr("app.config.get_settings", lambda: type("S", (), {"app_token": ""})())
    with pytest.raises(SystemExit, match="HARBOUR_APP_TOKEN"):
        cli.main()
    assert cli._is_loopback("127.0.0.1") and cli._is_loopback("::1") and not cli._is_loopback("192.168.1.5")


def test_file_size_limit(client, monkeypatch):
    import io
    import zipfile

    from app.config import get_settings
    from app.importers.bulk import import_zip

    from app.core import common

    monkeypatch.setattr(get_settings(), "max_file_mb", 1)
    monkeypatch.setattr(common.settings, "max_file_mb", 1)
    big = b"\0" * (1024 * 1024 + 1)
    r = client.post("/api/upload", files={"files": ("big.bin", big, "application/octet-stream")})
    assert r.status_code == 413
    count = len(client.get("/api/items", params={"limit": 200}).json()["items"])
    r = client.post("/api/upload", files=[("files", ("small.txt", b"hi", "text/plain")),
                                         ("files", ("big.bin", big, "application/octet-stream"))])
    assert r.status_code == 413
    assert len(client.get("/api/items", params={"limit": 200}).json()["items"]) == count
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bomb.txt", big)
    buf.seek(0)
    assert import_zip(buf) == {"created": 0, "skipped": 1}


def test_bug_hunt_fixes(client):
    from datetime import date

    from app import quickadd
    from app.search.query import parse

    assert quickadd.parse("dinner this weekend", date(2026, 12, 6))["due"] == "2026-12-06"
    assert quickadd.parse("dinner this weekend", date(2026, 12, 3))["due"] == "2026-12-05"
    parse("after:2024-02-30 x")
    parse("before:2024-13 x")
    t = client.post("/api/tasks", json={"text": "water plants"}).json()
    r = client.patch(f"/api/tasks/{t['id']}", json={"repeat": "1w"}).json()
    assert r["due"] == date.today().isoformat() and r["repeat"] == "1w"


@pytest.fixture
def no_background_worker(client):
    """Claim tests race the app's own worker threads for the jobs they queue, so pause them."""
    from app import worker

    worker.worker.stop()
    yield
    worker.worker.start()


def test_same_item_job_not_claimed_twice(client, no_background_worker):
    from app import items
    from app.jobs import queue
    from app.db import transaction

    with transaction() as c:
        c.execute("DELETE FROM jobs")
        items.enqueue(c, "process", "item-x", priority=99)
        items.enqueue(c, "process", "item-x", priority=99)
    first = queue.claim(99)
    assert first and queue.claim(99) is None
    queue.finish(first[0], None, "item-x", "process")
    assert queue.claim(99) is not None
    with transaction() as c:
        c.execute("DELETE FROM jobs")


def test_long_syncs_and_item_jobs_are_claimed_by_different_threads(client, no_background_worker):
    from app import items
    from app.jobs import queue
    from app.db import transaction

    with transaction() as c:
        c.execute("DELETE FROM jobs")
        items.enqueue(c, "gmail_sync", None, priority=0)
        items.enqueue(c, "embed", "item-y", priority=-1)
    item_job = queue.claim(long=False)
    long_job = queue.claim(long=True)
    assert item_job and item_job[1] == "embed"
    assert long_job and long_job[1] == "gmail_sync"
    with transaction() as c:
        c.execute("DELETE FROM jobs")


def test_a_rate_limited_job_waits_before_it_is_tried_again(client, no_background_worker):
    from app import items
    from app.jobs import queue
    from app.db import transaction
    from app.importers import gdrive

    assert gdrive.is_transient(gdrive.DriveError("Drive API 403: Quota exceeded for quota metric"))
    assert not gdrive.is_transient(gdrive.DriveError("Drive API 403: The user's storageQuotaExceeded"))
    assert not gdrive.is_transient(ValueError("cannot identify image file"))
    with transaction() as c:
        c.execute("DELETE FROM jobs")
        items.enqueue(c, "gmail_sync", None, priority=99)
    job = queue.claim(99)
    queue.finish(job[0], "DriveError: Drive API 429: slow down", None, "gmail_sync", transient=True)
    assert queue.claim(99) is None
    with transaction() as c:
        c.execute("UPDATE jobs SET run_after = '2000-01-01T00:00:00+00:00'")
    assert queue.claim(99) is not None
    with transaction() as c:
        c.execute("DELETE FROM jobs")


def test_vocab_forgets_fixed_typos(client):
    from app.db import connect

    def n(word):
        with connect() as c:
            row = c.execute("SELECT n FROM vocab WHERE word = ?", (word,)).fetchone()
        return row["n"] if row else 0

    item = client.post("/api/items", json={"title": "Letters", "body_html": "<p>please recieve zorbleflix</p>"}).json()
    assert n("recieve") == 1
    for _ in range(3):
        client.patch(f"/api/items/{item['id']}", json={"body_html": "<p>please recieve zorbleflix</p>"})
    assert n("recieve") == 1
    client.patch(f"/api/items/{item['id']}", json={"body_html": "<p>please receive zorbleflix</p>"})
    assert n("recieve") == 0 and n("receive") >= 1
    client.delete(f"/api/items/{item['id']}")
    assert n("zorbleflix") == 0


def test_round_two_backend_fixes(client):
    import io

    from app import mcp_server
    from app.importers.enex import import_enex

    assert client.get("/api/items", params={"limit": -1}).status_code == 422
    assert client.get("/api/items", params={"offset": -5}).status_code == 422

    enex = b"""<?xml version="1.0"?><en-export>
      <note><title>Bad attachment</title><content><![CDATA[<en-note>body one</en-note>]]></content>
        <resource><data encoding="base64">abc</data><mime>image/png</mime></resource></note>
      <note><title>Fine note</title><content><![CDATA[<en-note>body two</en-note>]]></content></note>
    </en-export>"""
    assert import_enex(io.BytesIO(enex))["created"] == 2

    item = client.post("/api/items", json={"title": "Trashed", "body_html": "<p>x</p>"}).json()
    client.delete(f"/api/items/{item['id']}")
    r = client.post(f"/api/items/{item['id']}/reminders", json={"due": "2027-01-01", "text": "x"})
    assert r.status_code == 404

    before = {n["name"] for n in client.get("/api/notebooks").json()}
    try:
        mcp_server.update_item("0" * 32, notebook="Never Made")
    except Exception:
        pass
    assert "Never Made" not in {n["name"] for n in client.get("/api/notebooks").json()} - before


def test_notebook_rename_delete_and_validation(client):
    nb = client.post("/api/notebooks", json={"name": "Kumquat Files"}).json()
    item = client.post("/api/items", json={"title": "Receipt", "body_html": "<p>x</p>", "notebook_id": nb["id"]}).json()
    assert client.patch(f"/api/notebooks/{nb['id']}", json={"name": "Persimmon Files"}).status_code == 200
    ids = lambda q: [i["id"] for i in client.get("/api/items", params={"q": q}).json()["items"]]
    assert item["id"] in ids("persimmon") and item["id"] not in ids("kumquat")
    client.delete(f"/api/notebooks/{nb['id']}")
    assert item["id"] not in ids("persimmon")

    # An email or Drive file kept in a notebook is in Google, and only leaves the notebook.
    nb = client.post("/api/notebooks", json={"name": "Loquat Files"}).json()
    kept = client.post("/api/items", json={"title": "Loquat plan", "notebook_id": nb["id"]}).json()["id"]
    from app.db import transaction
    with transaction() as c:
        c.execute("UPDATE items SET source = 'drive' WHERE id = ?", (kept,))
    client.delete(f"/api/notebooks/{nb['id']}")
    left = client.get(f"/api/items/{kept}").json()
    assert left["trashed_at"] is None and left["notebook_id"] is None

    assert client.post("/api/notebooks", json={"name": "   "}).status_code == 422
    a = client.post("/api/notebooks", json={"name": "Clash One"}).json()
    client.post("/api/notebooks", json={"name": "Clash Two"})
    assert client.patch(f"/api/notebooks/{a['id']}", json={"name": "clash two"}).status_code == 409

    r = client.patch(f"/api/items/{item['id']}", json={"title": None, "pinned": None, "body_html": None})
    assert r.status_code == 200 and r.json()["title"] == "Receipt"


def test_file_thumbnail_is_small_and_cached(client):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (2000, 1500), "red").save(buf, "JPEG")
    r = client.post("/api/upload", files={"files": ("photo.jpg", buf.getvalue(), "image/jpeg")})
    assert r.status_code in (200, 201), r.text
    item = client.get(f"/api/items/{r.json()['ids'][0]}").json()
    file_id = next(f["id"] for f in item["files"] if f["role"] == "original")
    t = client.get(f"/api/files/{file_id}/thumbnail")
    assert t.status_code == 200 and t.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(t.content)).size == (320, 240)
    from app import items

    assert items.thumb_path(file_id).exists()
    client.delete(f"/api/items/{item['id']}")
    client.delete(f"/api/items/{item['id']}?permanent=true")
    assert not items.thumb_path(file_id).exists()


def test_transparent_png_thumbnail_is_on_white_and_failures_are_remembered(client):
    import io

    from PIL import Image

    from app import items

    buf = io.BytesIO()
    Image.new("RGBA", (400, 400), (0, 0, 0, 0)).save(buf, "PNG")
    r = client.post("/api/upload", files={"files": ("logo.png", buf.getvalue(), "image/png")})
    item = client.get(f"/api/items/{r.json()['ids'][0]}").json()
    file_id = next(f["id"] for f in item["files"] if f["role"] == "original")
    t = client.get(f"/api/files/{file_id}/thumbnail")
    assert Image.open(io.BytesIO(t.content)).getpixel((10, 10))[0] > 240

    r = client.post("/api/upload", files={"files": ("broken.jpg", b"not really a jpeg", "image/jpeg")})
    item = client.get(f"/api/items/{r.json()['ids'][0]}").json()
    file_id = next(f["id"] for f in item["files"] if f["role"] == "original")
    assert client.get(f"/api/files/{file_id}/thumbnail").status_code == 415
    assert items.thumb_path(file_id).stat().st_size == 0
    assert client.get(f"/api/files/{file_id}/thumbnail").status_code == 415


@pytest.mark.skipif(sqlite3.sqlite_version_info < (3, 47, 0), reason="older SQLite keeps a copy of the text and moves it")
def test_keyword_index_realigns_after_rowids_change(client):
    from app.db import connect, init_db

    ids = [client.post("/api/items", json={"title": f"Realign marmalade {n}", "body_html": "<p>x</p>"}).json()["id"]
           for n in range(3)]
    with connect() as c:
        # As after a VACUUM that renumbered rowids, plus a duplicate and an orphan row.
        rows = c.execute("SELECT rowid, item_id FROM items_fts").fetchall()
        c.executemany("DELETE FROM items_fts WHERE rowid = ?", [(r[0],) for r in rows])
        c.executemany("INSERT INTO items_fts (rowid, item_id, title) VALUES (?, ?, 'moved')", [(r[0] + 100000, r[1]) for r in rows])
        c.execute("INSERT INTO items_fts (rowid, item_id, title) SELECT rowid + 50000, item_id, title FROM items_fts WHERE item_id = ?", (ids[0],))
        c.execute("INSERT INTO items_fts (rowid, item_id, title) VALUES (999999, 'gone', 'marmalade orphan')")
    init_db()
    with connect() as c:
        assert not c.execute("SELECT 1 FROM items_fts f LEFT JOIN items i ON i.rowid = f.rowid WHERE i.id IS NOT f.item_id").fetchone()
        assert c.execute("SELECT COUNT(*) FROM items_fts WHERE item_id IN (?, ?, ?)", ids).fetchone()[0] == 3
    found = {i["id"] for i in client.get("/api/items", params={"q": "marmalade", "semantic": "false"}).json()["items"]}
    assert set(ids) <= found
    client.patch(f"/api/items/{ids[1]}", json={"title": "Realign quince"})
    assert ids[1] not in {i["id"] for i in client.get("/api/items", params={"q": "marmalade", "semantic": "false"}).json()["items"]}


def test_thumbnail_read_failure_is_not_remembered(client, monkeypatch):
    import io

    from PIL import Image

    from app import items, storage

    buf = io.BytesIO()
    Image.new("RGB", (100, 100), "blue").save(buf, "JPEG")
    r = client.post("/api/upload", files={"files": ("later.jpg", buf.getvalue(), "image/jpeg")})
    item = client.get(f"/api/items/{r.json()['ids'][0]}").json()
    file_id = next(f["id"] for f in item["files"] if f["role"] == "original")
    real_read = storage.LocalStorage.read
    monkeypatch.setattr(storage.LocalStorage, "read", lambda self, key: (_ for _ in ()).throw(PermissionError("not mounted")))
    assert client.get(f"/api/files/{file_id}/thumbnail").status_code == 503
    assert not items.thumb_path(file_id).exists()
    monkeypatch.setattr(storage.LocalStorage, "read", real_read)
    assert client.get(f"/api/files/{file_id}/thumbnail").status_code == 200


def test_notes_view_holds_notes_documents_and_memos_but_not_emails(client):
    from app import items
    from app.db import transaction

    note = client.post("/api/items", json={"title": "Walrus facts", "body_html": "<p>walrus</p>"}).json()["id"]
    with transaction() as c:
        doc = items.create_item(c, kind="document", title="Walrus scan", source="upload")
        memo = items.create_item(c, kind="audio", title="Walrus memo", source="upload")
        email = items.create_item(c, kind="document", title="Walrus newsletter", source="gmail")
    listed = client.get("/api/items", params={"kind": "note,document,audio", "source": "local", "q": "walrus"}).json()["items"]
    ids = {i["id"] for i in listed}
    assert {note, doc, memo} <= ids and email not in ids
    stats = client.get("/api/stats").json()
    assert "documents" not in stats and "audio" not in stats and stats["notes"] >= 3


def test_recently_edited_lists_edits_not_views(client):
    a = client.post("/api/items", json={"title": "Edited first", "body_html": "<p>one</p>"}).json()
    b = client.post("/api/items", json={"title": "Edited second", "body_html": "<p>two</p>"}).json()
    viewed = client.post("/api/items", json={"title": "Only viewed", "body_html": "<p>three</p>"}).json()
    client.patch(f"/api/items/{b['id']}", json={"body_html": "<p>two, changed</p>"})
    client.patch(f"/api/items/{a['id']}", json={"body_html": "<p>one, changed</p>"})
    client.patch(f"/api/items/{viewed['id']}", json={"pinned": True})
    client.get(f"/api/items/{viewed['id']}")
    edited = [i["id"] for i in client.get("/api/items/edited").json()]
    assert edited[:2] == [a["id"], b["id"]] and viewed["id"] not in edited


def test_an_agent_asking_for_a_missing_id_is_told_what_to_do(client):
    from app import items, mcp_server

    with pytest.raises(items.NotFound, match="Nothing in Harbour has the id 'gone'.*search or list again"):
        mcp_server.get_item("gone")


def test_a_checklist_an_agent_writes_can_be_ticked_and_reads_back_ticked(client):
    from app import mcp_server

    note = mcp_server.create_note("Shopping", "- [ ] milk\n- [x] eggs\n\nOrder from https://shop.example/basket.")
    html = client.get(f"/api/items/{note['id']}").json()["body_html"]
    assert 'data-type="taskList"' in html and 'data-checked="true"' in html and "[x]" not in html
    assert '<a href="https://shop.example/basket">' in html
    # As the editor saves it, with the tick changed in the app.
    client.patch(f"/api/items/{note['id']}", json={"body_html": (
        '<ul data-type="taskList"><li data-type="taskItem" data-checked="true"><label><input type="checkbox" '
        'checked><span></span></label><div><p>milk</p></div></li></ul>')})
    assert mcp_server.get_item(note["id"])["body_markdown"].startswith("* [x] milk")


def test_notes_are_summarised_only_when_asked(client, monkeypatch):
    from app import ai, organise
    from app.jobs import reading

    monkeypatch.setattr(reading, "suggest", lambda title, text, notebooks: {
        "title": "Wish list", "summary": "A wish list with three items.", "notebook": None})
    note = client.post("/api/items", json={"title": "Wish list", "body_html": "<p>Copper lamp, garden bench</p>"}).json()
    reading.organise_item(note["id"], {})
    assert client.get(f"/api/items/{note['id']}").json()["summary"] == ""

    seen = {}

    def fake_summarise(title, text):
        seen["text"] = text
        return "A wish list: a copper lamp, a garden bench and a rowing boat."

    monkeypatch.setattr(organise, "summarise", fake_summarise)
    monkeypatch.setattr(ai, "available", lambda: True)
    client.patch(f"/api/items/{note['id']}", json={"body_html": "<p>Copper lamp, garden bench, rowing boat</p>"})
    r = client.post(f"/api/items/{note['id']}/summarise")
    assert r.status_code == 200, r.text
    assert "rowing boat" in seen["text"]
    assert r.json()["summary"].startswith("A wish list")
    # Removing it leaves none.
    client.patch(f"/api/items/{note['id']}", json={"summary": ""})
    assert client.get(f"/api/items/{note['id']}").json()["summary"] == ""
