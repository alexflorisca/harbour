import io
import json
import os
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import scan_tasks

TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def _png(size=(3000, 2000)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("scan_tasks"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app

    init_db()
    yield TestClient(app)
    get_settings.cache_clear()


def test_lines_read_without_claude_become_tasks():
    page = "Shopping:\n- milk\n[x] eggs\n☐ bread tomorrow\n\nWork:\n1. email Sam !!\n~\n"
    assert scan_tasks.lines_to_actions(page) == [
        {"type": "task", "text": "Milk", "due": None, "time": None, "repeat": None, "list": "Shopping", "priority": 0},
        {"type": "task", "text": "Bread", "due": TOMORROW, "time": None, "repeat": None, "list": "Shopping", "priority": 0},
        {"type": "task", "text": "Email Sam !!", "due": None, "time": None, "repeat": None, "list": "Work", "priority": 0},
    ]


def test_photos_are_scaled_down_before_sending():
    (jpeg,) = scan_tasks.pages(_png(), "IMG_1.png", "image/png")
    assert max(Image.open(io.BytesIO(jpeg)).size) == scan_tasks.MAX_EDGE


def test_pdf_scans_send_each_page():
    import pymupdf

    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page()
    assert len(scan_tasks.pages(doc.tobytes(), "Scan.pdf", "application/pdf")) == 2


def test_something_that_isnt_a_page_is_refused():
    with pytest.raises(scan_tasks.Unreadable):
        scan_tasks.pages(b"not an image", "x.jpg", "image/jpeg")


def test_claude_reads_the_page_and_its_tasks_are_saved(client, monkeypatch):
    captured = []
    reply = {"written": "Fri\n- ring dentist\n- ~~bins~~\nShopping\n- oat milk *", "tasks": [
        {"text": "ring dentist", "due": TOMORROW, "list": None, "priority": 0},
        {"text": "oat milk", "due": "someday", "list": "Shopping", "priority": 1},
        {"text": "  ", "due": None, "list": None, "priority": 0},
    ]}

    def create(**kw):
        captured.append(kw)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(reply))])

    from app import ai

    monkeypatch.setattr(ai, "client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create))))
    monkeypatch.setattr(ai, "available", lambda: True)

    r = client.post("/api/tasks/scan", files={"file": ("photo.png", _png((400, 300)), "image/png")})
    assert r.status_code == 200, r.text
    found = r.json()
    assert found["text"].startswith("Fri")
    assert found["actions"] == [
        {"type": "task", "text": "Ring dentist", "due": TOMORROW, "time": None, "repeat": None, "list": None, "priority": 0},
        {"type": "task", "text": "Oat milk", "due": None, "time": None, "repeat": None, "list": "Shopping", "priority": 1},
    ]
    sent = captured[0]["messages"][0]["content"]
    assert sent[0]["type"] == "image" and sent[0]["source"]["media_type"] == "image/jpeg"
    assert "Today is" in sent[-1]["text"]

    made = client.post("/api/voice/apply", json={"actions": found["actions"]}).json()
    assert [t["text"] for t in made["tasks"]] == ["Ring dentist", "Oat milk"]
    assert made["tasks"][1]["list"] == "Shopping"


def test_scanning_without_a_reader_says_what_is_needed(client, monkeypatch):
    monkeypatch.setattr(scan_tasks, "available", lambda: None)
    r = client.post("/api/tasks/scan", files={"file": ("photo.png", _png((40, 30)), "image/png")})
    assert r.status_code == 400 and "Claude" in r.json()["detail"]


# ---------- deciding whether an uploaded page is a list ----------

TASK = {"text": "ring dentist", "due": None, "list": None, "priority": 0}


@pytest.fixture
def page(monkeypatch):
    """Sets what Tesseract makes of the page and what the AI would say, and keeps count of what's sent to it."""
    sent = []

    def set_up(text="", clear=False, says=None, who="claude", ocr=True):
        monkeypatch.setattr(scan_tasks, "available", lambda: who)
        monkeypatch.setattr(scan_tasks, "ocr_available", lambda: ocr)
        monkeypatch.setattr(scan_tasks, "_read_here", lambda _: (text, clear))
        monkeypatch.setattr(scan_tasks.ai, "elsewhere", lambda: True)
        monkeypatch.setattr(scan_tasks.ai, "ask_json", lambda **kw: sent.append(kw) or says)
        return sent

    return set_up


def look(scanned=True, data=None, name="Scan.png", mime="image/png"):
    return scan_tasks.look(data or _png((400, 300)), name, mime, scanned)


@pytest.mark.parametrize("kind", ["list", "some"])
def test_handwriting_is_sent_to_be_looked_at(client, page, kind):
    sent = page("rnq dentst bvy mlk", says={"kind": kind, "written": "", "tasks": [TASK]})
    found = look()
    assert found["kind"] == kind and [a["text"] for a in found["actions"]] == ["Ring dentist"]
    assert len(sent) == 1


@pytest.mark.parametrize("says", [None, {"kind": "none", "written": "", "tasks": [TASK]},
                                  {"kind": "list", "written": "", "tasks": []}])
def test_a_page_with_nothing_to_do_offers_nothing(client, page, says):
    page("rnq dentst bvy mlk", says=says)
    assert look() == scan_tasks.NOTHING


@pytest.mark.parametrize("case", [
    {"text": "Dear member, your membership runs until 31 January.", "clear": True},
    {"text": "to do\nWifi password: hunter22"},
    {"text": "to do\nAccount number 12345678"},
])
def test_print_and_private_details_are_never_sent(client, page, case):
    sent = page(**case, says={"kind": "list", "written": "", "tasks": [TASK]})
    assert look() == scan_tasks.NOTHING and not sent


def test_only_a_photo_with_writing_in_it_is_sent(client, page):
    says = {"kind": "list", "written": "", "tasks": [TASK]}
    sent = page("~ i", says=says)
    assert look(scanned=False) == scan_tasks.NOTHING and not sent
    # The scanner is only used on pages, so handwriting Tesseract can't make out at all is still looked at.
    assert look(scanned=True)["kind"] == "list"
    # With nothing here to read a photo first, only a scan is sent.
    sent = page(ocr=False, says=says)
    sent.clear()
    assert look(scanned=False) == scan_tasks.NOTHING and not sent


LIST = "House\n- ring the plumber\n- lightbulbs for the hall\n- book boiler service Fri\n- return library books"
LETTER = "Dear customer,\n" + "Thank you for writing to us about the garden wall at the end of the lane.\n" * 5
RECEIPT = "Corner shop\nMilk 1.20\nBread 1.45\nEggs 2.10\nTotal 4.75\nThank you"


@pytest.mark.parametrize("text, words, sureness, is_print", [
    (LIST, 37, 88, False),  # neat handwriting, which Tesseract reads well
    (LIST, 37, 96, True),
    (LETTER, 80, 80, True),  # a poor photo of print
    (LETTER, 80, 60, False),
    (RECEIPT, 40, 85, True),
    (LETTER, 12, 99, False),  # too little to go by
])
def test_neat_handwriting_is_not_taken_for_print(text, words, sureness, is_print):
    assert scan_tasks._is_print(text, words, sureness) is is_print


def test_a_printed_list_is_read_here(client, page):
    sent = page("Shopping list\nmilk\nbread", clear=True)
    assert [a["text"] for a in look()["actions"]] == ["Milk", "Bread"]
    page("☐ ring dentist\n☑ post parcel\n☐ buy milk", clear=True)
    assert [a["text"] for a in look()["actions"]] == ["Ring dentist", "Buy milk"]
    page("Our services\n- boilers\n- drains\n- gutters", clear=True)
    assert look() == scan_tasks.NOTHING
    assert not sent


def test_a_document_made_on_a_computer_is_left_alone(client, page):
    import pymupdf

    sent = page(says={"kind": "list", "written": "", "tasks": [TASK]})
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "To do")
        assert look(data=doc.tobytes(), name="a.pdf", mime="application/pdf") == scan_tasks.NOTHING
    with pymupdf.open() as doc:
        for _ in range(scan_tasks.MAX_PAGES + 1):
            doc.new_page()
        assert look(data=doc.tobytes(), name="a.pdf", mime="application/pdf") == scan_tasks.NOTHING
    assert not sent


def test_an_uploaded_page_is_looked_at_and_failing_to_is_no_error(client, page, monkeypatch):
    page("rnq dentst bvy mlk", says={"kind": "list", "written": "", "tasks": [TASK]})
    [item] = client.post("/api/upload", files={"files": ("list.png", _png((400, 300)), "image/png")}).json()["ids"]
    [text] = client.post("/api/upload", files={"files": ("a.csv", b"a,b", "text/csv")}).json()["ids"]
    assert client.post(f"/api/items/{item}/things-to-do").json()["kind"] == "list"
    assert client.post(f"/api/items/{text}/things-to-do").json() == scan_tasks.NOTHING
    monkeypatch.setattr(scan_tasks, "look", lambda *_: 1 / 0)
    assert client.post(f"/api/items/{item}/things-to-do").json() == scan_tasks.NOTHING
