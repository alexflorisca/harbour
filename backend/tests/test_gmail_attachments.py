"""Email attachments: their text is searchable and read for receipts, but the files stay in Gmail."""

import base64

import pytest

from test_drive_and_trash import drain, install  # noqa: F401
from test_gmail import FakeGmail, client, gmail  # noqa: F401

from app.mailboxes import gmail as gmailbox


def pdf(text: str) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), text)
    return doc.tobytes()


def raw64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


@pytest.fixture
def files(gmail, monkeypatch):
    """Attachments the fake Gmail can serve, by attachment id."""

    stored: dict[str, bytes] = {}
    plain_get = gmail.get

    def get(path, **params):
        if "/attachments/" in path:
            return {"data": raw64(stored[path.rsplit("/", 1)[1]])}
        return plain_get(path, **params)

    monkeypatch.setattr(gmailbox, "_get", get)
    return stored


def attach(gmail: FakeGmail, files: dict, mid: str, filename: str, mime: str, data: bytes, inline: bool = False):
    aid = f"{mid}-{len(files)}"
    files[aid] = data
    headers = [{"name": "Content-ID", "value": f"<{aid}>"}] if inline else []
    gmail.messages[mid]["payload"]["parts"].append({
        "partId": str(len(gmail.messages[mid]["payload"]["parts"])), "filename": filename, "mimeType": mime,
        "headers": headers, "body": {"attachmentId": aid, "size": len(data)}})


def test_attachment_text_is_searchable_and_makes_a_receipt(gmail, files, client):
    from app.db import connect

    gmail.add("m1", "Your invoice from JetBrains", "Hello, please find your invoice attached.",
              sender="JetBrains <invoices@jetbrains.com>")
    attach(gmail, files, "m1", "invoice.pdf", "application/pdf", pdf("IntelliJ IDEA licence  Total £120.00"))
    attach(gmail, files, "m1", "logo.png", "image/png", b"\x89PNG" + b"0" * 2000, inline=True)
    attach(gmail, files, "m1", "source.zip", "application/zip", b"PK" + b"0" * 5000)
    client.post("/api/gmail/sync")
    drain()

    hits = client.get("/api/items", params={"q": "intellij licence"}).json()["items"]
    assert [h["title"] for h in hits] == ["Your invoice from JetBrains"]
    email = client.get(f"/api/items/{hits[0]['id']}").json()["email"]
    assert [(a["filename"], a["status"]) for a in email["attachments"]] == [
        ("invoice.pdf", "done"), ("logo.png", "skipped"), ("source.zip", "skipped")]

    found = client.get("/api/items", params={"tag": "receipt"}).json()["items"]
    assert [i["title"] for i in found] == ["JetBrains · £120.00"]

    # Only the text is kept; the file is fetched from Gmail when opened.
    with connect() as c:
        assert c.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 0
    opened = client.get(f"/api/gmail/messages/m1/attachments/{email['attachments'][0]['part_id']}")
    assert opened.status_code == 200 and opened.content.startswith(b"%PDF")
    assert opened.headers["content-type"] == "application/pdf"
    assert client.get("/api/gmail/messages/m1/attachments/99").status_code == 404


def test_photos_arent_read_but_a_photographed_receipt_is(gmail, files, monkeypatch, client):
    from app import gmail_attachments

    read = []
    monkeypatch.setattr(gmail_attachments, "extract", lambda data, name, mime, ocr=True: read.append(data[2:3]) or
                        type("E", (), {"text": "SAINSBURYS TOTAL £4.20"})())
    gmail.add("p1", "Holiday", "Look at this view!")
    attach(gmail, files, "p1", "IMG_2041.jpg", "image/jpeg", b"\xff\xd8A" + b"0" * 900_000)
    gmail.add("p2", "Receipt for the shopping", "See attached.")
    attach(gmail, files, "p2", "IMG_2042.jpg", "image/jpeg", b"\xff\xd8B" + b"0" * 900_000)
    client.post("/api/gmail/sync")
    drain()
    assert read == [b"B"]


def test_older_mail_is_read_once(gmail, files, client):
    from app import items
    from app.db import connect, kv_set, transaction
    from app.gmail_attachments import backfill

    gmail.add("o1", "Lease agreement", "Signed copy attached.")
    attach(gmail, files, "o1", "lease.pdf", "application/pdf", pdf("Tenancy at 12 Mulberry Lane"))
    client.post("/api/gmail/sync")
    drain()
    # As if indexed before attachments were read.
    with transaction() as c:
        c.execute("DELETE FROM gmail_attachments")
        c.execute("UPDATE items SET extracted_text = 'Signed copy attached.' WHERE source = 'gmail'")
        c.execute("UPDATE gmail_messages SET body_chars = NULL")
        items.reindex(c, c.execute("SELECT id FROM items WHERE source = 'gmail'").fetchone()[0])
    kv_set("gmail_attachments_backfill", None)
    assert not client.get("/api/items", params={"q": "mulberry"}).json()["items"]

    assert backfill() == 1
    drain()
    assert [h["title"] for h in client.get("/api/items", params={"q": "mulberry"}).json()["items"]] == ["Lease agreement"]
    assert backfill() == 0
    with connect() as c:
        text = c.execute("SELECT extracted_text FROM items WHERE source = 'gmail'").fetchone()[0]
    assert text.startswith("Signed copy attached.\n\nAttachment: lease.pdf\n")
    assert client.get("/api/gmail/status").json()["attachments"] == {"read": 1, "waiting": 0}


def test_attachments_wait_while_gmail_is_read_from_scratch(gmail, files, client):
    from app import worker
    from app.db import connect, kv_set, transaction

    gmail.add("w1", "Lease agreement", "Signed copy attached.")
    attach(gmail, files, "w1", "lease.pdf", "application/pdf", pdf("Tenancy at 12 Mulberry Lane"))
    client.post("/api/gmail/sync")
    drain()
    with transaction() as c:
        c.execute("DELETE FROM gmail_attachments")
        item_id = c.execute("SELECT item_id FROM gmail_messages").fetchone()[0]
        c.execute("INSERT INTO jobs (type, status, payload, created_at, updated_at) "
                  "VALUES ('gmail_sync', 'running', '{}', '', '')")
        c.execute("INSERT INTO jobs (type, item_id, payload, created_at, updated_at) "
                  "VALUES ('gmail_attachments', ?, '{\"message_id\": \"w1\"}', '', '')", (item_id,))
    kv_set("gmail_history_id", None)
    worker.run_once()
    with connect() as c:
        job = c.execute("SELECT status, attempts, run_after FROM jobs WHERE type = 'gmail_attachments' "
                        "ORDER BY id DESC").fetchone()
        assert (job["status"], job["attempts"]) == ("pending", 0) and job["run_after"]
        assert not c.execute("SELECT 1 FROM gmail_attachments").fetchone()


def locked_pdf(text: str, user_pw: str) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), text)
    return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw=user_pw,
                       permissions=pymupdf.PDF_PERM_PRINT)


def test_copy_protected_pdfs_are_read_and_password_ones_say_so(gmail, files, client):
    gmail.add("e1", "Your policy schedule", "Documents attached.")
    attach(gmail, files, "e1", "schedule.pdf", "application/octet-stream", locked_pdf("Policy number ZX99812", ""))
    attach(gmail, files, "e1", "results.pdf", "application/pdf", locked_pdf("Blood results", "secret"))
    client.post("/api/gmail/sync")
    drain()
    hits = client.get("/api/items", params={"q": "ZX99812"}).json()["items"]
    assert [h["title"] for h in hits] == ["Your policy schedule"]
    found = client.get(f"/api/items/{hits[0]['id']}").json()["email"]["attachments"]
    assert [(a["status"], a["reason"]) for a in found] == [("done", None), ("failed", "needs a password")]


def test_an_uploaded_password_pdf_is_kept_without_text(client):
    r = client.post("/api/upload", files={"files": ("results.pdf", locked_pdf("Blood results", "secret"),
                                                    "application/pdf")})
    drain()
    item = client.get(f"/api/items/{r.json()['ids'][0]}").json()
    assert item["status"] == "ready" and item["files"]
