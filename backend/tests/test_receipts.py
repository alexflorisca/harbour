"""Receipts from scans and emails, laid out the same way, with return and warranty reminders."""

from datetime import date, timedelta

from app import receipt_text, receipts
from test_drive_and_trash import drain, install  # noqa: F401
from test_gmail import FakeGmail, client, gmail  # noqa: F401

TODAY = date.today()
SCAN = f"""TESCO EXPRESS
12 High Street, Leeds
{TODAY:%d/%m/%Y} 14:02
Semi Skimmed Milk 2L      £1.65
Sourdough Loaf            £2.10
2 x Free Range Eggs 6     £4.00
SUBTOTAL                  £6.75
Clubcard savings         -£0.50
TOTAL                     £6.25
VISA CONTACTLESS          £6.25
VAT NUMBER GB 220 4302 31
Return within 30 days with your receipt.
"""

EMAIL = """Thanks for your order, Sam!
Order number: AB-1234567
Bosch 1.7L Kettle    £39.99
Delivery    £3.95
Order total: £43.94
Paid with Visa
Comes with a 2 year manufacturer's warranty.
You can return items within 30 days."""


def test_a_scanned_receipt_is_read_into_the_layout():
    r = receipt_text.read(SCAN)
    assert (r.shop, r.day, r.total) == ("Tesco Express", TODAY.isoformat(), "£6.25")
    assert r.lines == [("Semi Skimmed Milk 2L", "£1.65"), ("Sourdough Loaf", "£2.10"), ("2 × Free Range Eggs 6", "£4.00")]
    assert r.paid_with == "VISA" and r.return_by == (TODAY + timedelta(days=30)).isoformat()
    html = receipts.to_html(r)
    assert "<strong>Shop</strong> Tesco Express · <strong>Date</strong>" in html and "<strong>Total</strong> £6.25" in html
    assert receipts.from_html(html) == r


def test_receipts_are_told_apart_from_other_text():
    assert receipt_text.looks_like_receipt(SCAN)
    assert not receipt_text.looks_like_receipt("Meeting notes. The total budget is £5,000.00 for next year.")
    assert not receipt_text.looks_like_receipt("ACME Ltd payslip\nTotal pay £2,100.00\nTax £300.00\nPayment date 28 Nov")
    assert not receipt_text.looks_like_receipt("Electricity bill\nTotal £84.20 inc VAT\nPayment by direct debit")
    assert receipt_text.looks_like_receipt(EMAIL, "Your order AB-1234567 is confirmed")
    assert not receipt_text.looks_like_receipt(EMAIL, "Your order has shipped")
    assert not receipt_text.looks_like_receipt("Sofas from £499.00", "Big winter sale")


def test_a_scan_becomes_a_receipt_with_a_return_reminder(client):
    from app import items, worker
    from app.db import transaction

    with transaction() as c:
        item_id = items.create_item(c, kind="document", title="scan0042", title_is_auto=True)
        c.execute("UPDATE items SET extracted_text = ? WHERE id = ?", (SCAN, item_id))
    assert receipts.detect(item_id)
    item = client.get(f"/api/items/{item_id}").json()
    assert item["title"] == "Tesco Express · £6.25" and "receipt" in item["tags"] and item["notebook_name"] == "Receipts"
    due = (TODAY + timedelta(days=30 - receipts.RETURN_WARNING_DAYS)).isoformat()
    assert [(r["due"], r["text"]) for r in item["reminders"]] == [(due, "Last days to return Tesco Express")]
    assert not receipts.detect(item_id)

    # A warranty added later gets a reminder a month before it ends.
    item = client.put(f"/api/items/{item_id}/receipt/warranty", json={"years": 2}).json()
    until = TODAY.replace(year=TODAY.year + 2)
    assert f"<strong>Warranty until</strong> {until.isoformat()}" in item["body_html"]
    assert (until - timedelta(days=30)).isoformat() in [r["due"] for r in item["reminders"]]

    # Dates edited by hand move the reminders with them.
    body = item["body_html"].replace(f"<strong>Warranty until</strong> {until.isoformat()}", "<strong>Warranty until</strong> –")
    item = client.patch(f"/api/items/{item_id}", json={"body_html": body}).json()
    assert [r["text"] for r in client.get(f"/api/items/{item_id}").json()["reminders"]] == ["Last days to return Tesco Express"]
    assert worker  # imported for its job handlers



def test_a_detected_receipt_moves_to_receipts_from_another_notebook(client):
    from app import items
    from app.db import transaction

    with transaction() as c:
        home = items.ensure_notebook(c, "Home")
        item_id = items.create_item(c, kind="document", title="scan0043", title_is_auto=True, notebook_id=home)
        c.execute("UPDATE items SET extracted_text = ? WHERE id = ?", (SCAN, item_id))
    assert receipts.detect(item_id)
    assert client.get(f"/api/items/{item_id}").json()["notebook_name"] == "Receipts"



def test_a_file_added_as_a_receipt_is_one_whatever_it_says(client):
    import pymupdf

    def pdf(text: str) -> bytes:
        doc = pymupdf.open()
        doc.new_page().insert_text((40, 60), text)
        return doc.tobytes()

    def add(text: str, tags: str) -> dict:
        r = client.post("/api/upload", files={"files": ("scan.pdf", pdf(text), "application/pdf")}, data={"tags": tags})
        drain()
        return client.get(f"/api/items/{r.json()['ids'][0]}").json()

    # Too little on it to be told from any other page.
    unclear = "Harbour Hardware\nBrass hooks and picture wire\nThank you, see you again soon"
    assert not receipt_text.looks_like_receipt(unclear)
    assert not add(unclear, "")["body_html"]
    item = add(unclear, "receipt")
    assert "<h2>Items</h2>" in item["body_html"] and item["notebook_name"] == "Receipts" and item["files"]

    # One that can be read is filled in, and stays as it is when its file is read again.
    item = add(SCAN, "receipt")
    assert item["title"] == "Tesco Express · £6.25" and "Sourdough Loaf — £2.10" in item["body_html"]
    client.patch(f"/api/items/{item['id']}", json={"body_html": item["body_html"].replace("Tesco Express", "Corner Shop")})
    client.post(f"/api/items/{item['id']}/reprocess")
    drain()
    assert "Corner Shop" in client.get(f"/api/items/{item['id']}").json()["body_html"]


def test_a_list_gives_what_a_receipt_shows(client):
    def listed(**facts) -> dict:
        r = client.post("/api/receipts").json()
        client.put(f"/api/items/{r['id']}/receipt", json={"shop": "Corner Shop", "date": "2026-03-04", "total": "£8.10", **facts})
        rows = client.get("/api/items", params={"tag": "receipt"}).json()["items"]
        slip = next(i["receipt"] for i in rows if i["id"] == r["id"])
        assert client.get(f"/api/items/{r['id']}").json()["receipt"] == slip
        return slip

    def lines(n: int) -> list[dict]:
        return [{"what": f"Thing {i}", "price": "£1.00"} for i in range(n)]

    slip = listed(lines=lines(2), return_by="2026-04-01")
    assert slip == {"shop": "Corner Shop", "day": "2026-03-04", "total": "£8.10", "return_by": "2026-04-01",
                    "warranty_until": "", "lines": lines(2), "more": 0}
    assert (listed(lines=lines(4))["lines"], listed(lines=lines(4))["more"]) == (lines(4), 0)
    assert (listed(lines=lines(9))["lines"], listed(lines=lines(9))["more"]) == (lines(3), 6)
    # The total under another name isn't something bought.
    assert listed(lines=[{"what": "Cost", "price": "£ 8.10"}])["lines"] == []
    assert listed(lines=[{"what": "Cost", "price": "£5.00"}])["lines"] != []

    note = client.post("/api/items", json={"title": "Lunch", "body_html": "<p>Soup</p>", "tags": ["receipt"]}).json()
    assert note["receipt"] is None


def test_an_emailed_receipt_becomes_its_own_receipt_note(gmail, client):
    gmail.add("r1", "Your order AB-1234567 is confirmed", EMAIL, sender="Argos <noreply@argos.co.uk>")
    gmail.add("r2", "Your order has shipped", EMAIL, sender="Argos <noreply@argos.co.uk>")
    gmail.add("n1", "Lunch?", "Shall we get lunch on Friday?")
    client.post("/api/gmail/sync")
    drain()

    found = client.get("/api/items", params={"tag": "receipt"}).json()["items"]
    assert [i["title"] for i in found] == ["Argos · £43.94"]
    item = client.get(f"/api/items/{found[0]['id']}").json()
    body = item["body_html"]
    assert "<strong>Order</strong> AB-1234567" in body and "Bosch 1.7L Kettle — £39.99" in body
    assert 'From <a href="https://mail.google.com/mail/?authuser=me%40example.com#all/t-r1">Gmail</a>' in body
    assert "<strong>Warranty until</strong> " in body and "Warranty until</strong> –" not in body
    # The email is from November 2025: its return window has passed, so only the warranty gets a reminder.
    assert [r["text"] for r in item["reminders"]] == ["Warranty ends soon: Argos"]

    # Syncing again doesn't make a second copy.
    client.post("/api/gmail/sync", params={"full": True})
    drain()
    assert len(client.get("/api/items", params={"tag": "receipt"}).json()["items"]) == 1


def test_new_receipt_is_an_empty_layout(client):
    note = client.post("/api/receipts").json()
    assert note["notebook_name"] == "Receipts" and note["tags"] == ["receipt"]
    for section in ("Items", "Details", "Notes"):
        assert f"<h2>{section}</h2>" in note["body_html"]
    # Most things have no warranty, so there's no empty line for one.
    assert "Warranty" not in note["body_html"]


def test_notes_and_the_source_link_survive_reading_the_layout_back():
    from bs4 import BeautifulSoup

    from app.receipts import Receipt, from_html, source_link, to_html

    body = to_html(Receipt(shop="Argos", notes=["Gift for mum", "See https://example.com/manual"]),
                   link="https://shop.example/order/1", link_label="the order")
    body = body.replace("<p>See https://example.com/manual</p>",
                        '<p>See <a href="https://example.com/manual">the manual</a></p>')
    r = from_html(body)
    assert r.notes == ["Gift for mum", "See the manual"]
    assert source_link(BeautifulSoup(body, "html.parser"))["href"] == "https://shop.example/order/1"


def test_saving_a_receipt_keeps_its_unchanged_reminders(client):
    from datetime import date, timedelta

    from app import receipts
    from app.db import connect, transaction

    later = (date.today() + timedelta(days=200)).isoformat()
    r = receipts.Receipt(shop="Kettle shop", return_by=later)
    note = client.post("/api/items", json={"title": "Kettle"}).json()
    with transaction() as c:
        receipts.set_reminders(c, note["id"], r)
    with connect() as c:
        first = c.execute("SELECT id FROM reminders WHERE item_id = ?", (note["id"],)).fetchall()
    with transaction() as c:
        receipts.set_reminders(c, note["id"], r)
    with connect() as c:
        again = c.execute("SELECT id FROM reminders WHERE item_id = ?", (note["id"],)).fetchall()
    assert len(first) == 1 and [x["id"] for x in again] == [x["id"] for x in first]


FORWARD = """Hi, here's the laptop order.

---------- Forwarded message ---------
From: Apple Store <your_order_GB@orders.apple.com>
Date: Thu, 3 Dec 2026 at 18:45
Subject: We're processing your order W1000200030
To: <me@example.com>

Order Number: W1000200030
14-inch MacBook Pro
£2,150.00
Total £2,150.00"""


def test_a_forwarded_receipt_is_from_the_shop_and_isnt_made_twice(gmail, client):
    gmail.add("o1", "We're processing your order W1000200030", "Order Number: W1000200030\nTotal £2,150.00",
              sender="Apple Store <your_order_GB@orders.apple.com>")
    gmail.add("f1", "Fwd: We're processing your order W1000200030", FORWARD, sender="Me <me@example.com>")
    client.post("/api/gmail/sync")
    drain()
    found = client.get("/api/items", params={"tag": "receipt"}).json()["items"]
    assert [i["title"] for i in found] == ["Apple · £2,150.00"]


def test_an_invoice_forwarded_to_someone_else_isnt_a_purchase():
    text = ("From: Me <me@example.com>\nTo: Sam <sam@client.com>\n\n---------- Forwarded message ---------\n"
            "From: Billing <noreply@accounts.example>\nSubject: Invoice 10203 from My Company Ltd\n"
            "To: Sam <sam@client.com>\n\nPlease find your invoice for £120.50 attached.")
    assert receipt_text.read_email(text, "Fwd: Invoice 10203 from My Company Ltd", "Me", "2021-02-09",
                               "me@example.com") is None


def test_whole_pounds_count_after_a_label_that_means_the_total():
    from app.receipt_text import find_total

    assert find_total("Order total: £120") == "£120"
    assert find_total("Grand total – £1,200") == "£1,200"
    # A bare "total" or "price" still needs pence, so "Total 3 items" or "Price £5 each" isn't taken as the total.
    assert find_total("Total 120") == "" and find_total("Price £5") == ""


def test_a_total_laid_out_as_a_table_is_found():
    # Zero-width spaces sit between the cells, as in FastFibre's invoices.
    text = "Subtotal\n​\n£24.99\n​\nDiscount\n​\n-£5.00\n​\nTotal Due\n​\n£19.99\n"
    r = receipt_text.read_email(text, "FastFibre December Invoice - INV10020030", "FastFibre <hello@fastfibre.example>",
                            "2026-12-07")
    assert (r.shop, r.total, r.order) == ("FastFibre", "£19.99", "INV10020030")


def test_totals_ids_and_shops_from_awkward_emails():
    r = receipt_text.read_email("Order details\nSub Total £66.00 Delivery £0.00 Total £66.00", "Thanks for your order!",
                            "Virgin Experience Days <noreply@send.example.co.uk>", "2021-06-30")
    assert (r.total, r.order) == ("£66.00", "")
    r = receipt_text.read_email("You sent a payment of £4.00 GBP to Harbour Film Club.", "Receipt for Your Payment "
                            "to Harbour Film Club", '"service@paypal.co.uk" <service@paypal.co.uk>', "2019-05-14")
    assert (r.shop, r.total) == ("Harbour Film Club", "£4.00")
    r = receipt_text.read_email("Order: 10203040.1234567890 / March 3, 2023\nDomain renewal / £10.00\nTax £0.00 / £10.00",
                            "Your Google Domains Purchase Receipt", "Google Domains <domains-noreply@google.com>",
                            "2023-03-03")
    assert r.total == "£10.00"
    assert receipt_text.read_email("Total: £0.00", "Your Google Play Order Receipt", "Google Play", "2022-06-07") is None
    assert receipt_text.read_email("Total £12.00", "Re: your order", "Ann <ann@example.com>", "2022-06-07") is None


def test_rebuilding_keeps_receipts_someone_touched(gmail, client):
    from app.db import connect, transaction

    for mid, shop in (("k1", "Argos"), ("k2", "Boots"), ("k3", "Currys"), ("k4", "Dunelm"),
                      ("k5", "Etsy"), ("k6", "Fenwick")):
        gmail.add(mid, f"Your order {mid.upper()}-1234567 is confirmed", EMAIL, sender=f"{shop} <orders@{shop.lower()}.com>")
    client.post("/api/gmail/sync")
    drain()
    with connect() as c:
        ids = {r["source_ref"]: r["id"] for r in c.execute("SELECT id, source_ref FROM items WHERE source = 'receipt'")}
    client.delete(f"/api/items/{ids['k1']}")  # to the trash
    client.patch(f"/api/items/{ids['k2']}", json={"tags": ["receipt", "tax"]})
    with transaction() as c:
        c.execute("DELETE FROM gmail_messages WHERE id = 'k3'")  # the email left Gmail
    client.post("/api/tasks", json={"text": "Send it back", "item_id": ids["k5"]})
    client.post("/api/items", json={"body_html": f'<p><a href="/?item={ids["k6"]}">the lamp</a></p>'})
    with transaction() as c:
        c.execute("UPDATE items SET title = 'Read by old rules' WHERE id = ?", (ids["k4"],))

    receipts.rebuild_from_emails()
    with connect() as c:
        now_ids = {r["source_ref"]: (r["id"], r["trashed_at"]) for r in c.execute(
            "SELECT id, source_ref, trashed_at FROM items WHERE source = 'receipt'")}
    assert now_ids["k1"][0] == ids["k1"] and now_ids["k1"][1]
    assert now_ids["k2"][0] == ids["k2"] and now_ids["k3"][0] == ids["k3"]
    assert now_ids["k5"][0] == ids["k5"] and now_ids["k6"][0] == ids["k6"]
    # Untouched, so remade, as the same note: a payment may point at it.
    assert now_ids["k4"][0] == ids["k4"]
    assert client.get(f"/api/items/{ids['k4']}").json()["title"] == "Dunelm · £43.94"


def test_a_receipt_can_come_from_attachment_text_read_later(gmail, client):
    from app.db import connect, transaction

    gmail.add("t1", "Your invoice from JetBrains", "Thanks for your order. Order number: JB-88812345",
              sender="JetBrains <invoices@jetbrains.com>")
    client.post("/api/gmail/sync")
    drain()
    with transaction() as c:
        c.execute("UPDATE items SET extracted_text = extracted_text || ? WHERE source = 'gmail'",
                  ("\n\nAttachment: invoice.pdf\nTotal £120.00",))
        item_id = c.execute("SELECT id FROM items WHERE source = 'gmail'").fetchone()[0]
    receipts.from_email(item_id)
    with connect() as c:
        assert [r[0] for r in c.execute("SELECT title FROM items WHERE source = 'receipt'")] == ["JetBrains · £120.00"]


def test_a_receipt_previews_its_contents_not_its_empty_layout(client):
    from app.receipts import Receipt

    blank = client.post("/api/items", json={"title": "New receipt", "body_html": receipts.blank(), "tags": ["receipt"]}).json()["id"]
    filled = client.post("/api/items", json={
        "title": "Tesco", "tags": ["receipt"],
        "body_html": receipts.to_html(Receipt(shop="Tesco", day="2026-03-03", total="£12.40", lines=[("Milk", "£1.20")])),
    }).json()["id"]

    rows = {i["id"]: i for i in client.get("/api/items", params={"tag": "receipt"}).json()["items"]}
    assert rows[blank]["preview"] == ""
    assert rows[filled]["preview"] == "Tesco · 3 Mar 2026 · £12.40\nMilk — £1.20"


def test_a_save_returns_the_preview_the_list_shows(client):
    """The note list patches its row from a save's response, so the two previews must match."""
    from app.receipts import Receipt

    note = client.post("/api/items", json={"title": "Plain", "body_html": "<p>First line</p>"}).json()["id"]
    saved = client.patch(f"/api/items/{note}", json={"body_html": "<p>Typed just now</p><p>📎 scan.pdf</p>"}).json()
    receipt = client.post("/api/items", json={"title": "Tesco", "tags": ["receipt"], "body_html": receipts.blank()}).json()["id"]
    saved_receipt = client.patch(f"/api/items/{receipt}", json={
        "body_html": receipts.to_html(Receipt(shop="Tesco", day="2026-03-03", total="£12.40", lines=[("Milk", "£1.20")])),
    }).json()

    rows = {i["id"]: i for i in client.get("/api/items").json()["items"]}
    assert saved["preview"] == rows[note]["preview"] == "Typed just now"
    assert saved_receipt["preview"] == rows[receipt]["preview"] == "Tesco · 3 Mar 2026 · £12.40\nMilk — £1.20"


def test_a_receipt_edited_in_place_is_saved_with_its_reminders(client):
    item = client.post("/api/receipts").json()
    until = TODAY + timedelta(days=20)
    item = client.put(f"/api/items/{item['id']}/receipt", json={
        "shop": "Argos", "date": TODAY.isoformat(), "total": "£25.00",
        "lines": [{"what": "Toaster", "price": "£25.00"}, {"what": " ", "price": ""}],
        "return_by": until.isoformat(), "notes": ["Gift for Sam", ""],
    }).json()
    # A new receipt takes its title from what was typed; empty lines and notes are dropped.
    assert item["title"] == "Argos · £25.00"
    r = receipts.from_html(item["body_html"])
    assert (r.shop, r.day, r.total, r.lines, r.notes) == ("Argos", TODAY.isoformat(), "£25.00", [("Toaster", "£25.00")],
                                                         ["Gift for Sam"])
    assert r.return_by == until.isoformat()
    assert [x["text"] for x in item["reminders"]] == ["Last days to return Argos"]

    # A title chosen by hand is kept when the receipt changes again.
    client.patch(f"/api/items/{item['id']}", json={"title": "New toaster"})
    item = client.put(f"/api/items/{item['id']}/receipt", json={"shop": "Argos", "total": "£20.00"}).json()
    assert item["title"] == "New toaster" and "£20.00" in item["body_html"] and not item["reminders"]


def test_a_note_of_your_own_is_not_made_a_receipt(client):
    from app.db import transaction

    note = client.post("/api/items", json={"title": "Trip", "body_html": "<p>What we spent and why</p>"}).json()["id"]
    with transaction() as c:
        c.execute("UPDATE items SET extracted_text = packtext(?) WHERE id = ?", (EMAIL, note))
    assert receipts.looks_like_receipt(EMAIL) and not receipts.detect(note)
    assert "What we spent" in client.get(f"/api/items/{note}").json()["body_html"]


def test_receipts_go_by_many_names():
    for subject in ("Ordered: ‘Tin opener’ and 2 more items", "Harbour Parking Summary", "Lampworks - Proof of payment",
                    "Your Lampworks Nutrition Order S123456 is confirmed", "Your Rope Yard order is now complete",
                    "Sam, thank you for your donation", "Your Wednesday evening trip with Taxico",
                    "Receipt of payment from Quay Dental", "Payment complete to Rope Yard", "We got your final Rope Yard payment", "Tide Tour - E-Ticket Order 1234567"):
        assert receipt_text.looks_like_receipt("Total\n£12.50", subject), subject
    for subject in ("Your Rope Yard order has shipped", "Upcoming scheduled payment for Rope Yard",
                    "Item cancelled successfully: “Tin opener”", "Your next order ships free", "10% off your first order",
                    "Reminder: your order is ready", "Your weekly summary",
                    "ETicket sale confirmation"):
        assert not receipt_text.looks_like_receipt("Total\n£12.50", subject), subject


def test_amounts_are_read_however_they_are_written():
    from app.receipt_text import amounts_in, find_total, read

    assert read("Tin opener\n  6.40 GBP\n\nTotal\n47.4 GBP").total == "£47.40"
    assert read("Total\n29 GBP").total == "£29"
    assert read("Order total: £1234.50").total == "£1234.50"
    assert find_total("Total\n35.989999999999995 GBP") == ""
    assert find_total("*Total Paid* £18.00   *Balance Due* £0.00") == "£18.00"
    assert find_total("Total: £0.00\nWas £9.99") == "£0.00"
    assert amounts_in("Paid £1,234.50, then 47.4 GBP and 12.30") == {(123450, "GBP"), (4740, "GBP"), (1230, "")}
    # What was paid this time, not what the whole order comes to.
    r = receipt_text.read_email("Final payment of £150.00 received!\n\nTotal\n\n£450.00", "3rd payment received for Rope Yard",
                                "Paylater", "2026-12-07")
    assert r.total == "£150.00"


def test_an_emails_day_is_near_when_it_was_sent():
    read = lambda text, subject="Your invoice": receipt_text.read_email(text, subject, "Net Co", "2026-12-08").day  # noqa: E731
    assert read("{{ date('2026-01-14') }}\nInvoice date: 07-12-2026\nTotal £20.00") == "2026-12-07"
    assert read("Est. 01/02/2003\nTotal £20.00") == "2026-12-08"
    assert read("From: Me <me@example.com>\n\n---------- Forwarded message ---------\nFrom: Net Co <a@net.example>\nDate: 3 March 2026\n"
                "Subject: Your invoice\n\nTotal £20.00", "Fwd: Your invoice") == "2026-03-03"


def test_two_emails_with_the_same_words_are_two_purchases(gmail, client):
    for mid in ("p1", "p2"):
        gmail.add(mid, "Parking Summary", "Cost: £ 2.30", sender="Quay Parking <noreply@quay.example>")
    client.post("/api/gmail/sync")
    drain()
    assert len(client.get("/api/items", params={"tag": "receipt"}).json()["items"]) == 2


def test_amounts_only_in_the_html_half_are_read():
    from app.gmail_index import body_text
    from test_gmail import b64

    def text(subject, plain):
        return body_text({"headers": [{"name": "Subject", "value": subject}], "parts": [
            {"mimeType": "text/plain", "body": {"data": b64(plain)}},
            {"mimeType": "text/html", "body": {"data": b64("<p>Total</p><p>£35.00</p>")}}]})

    assert text("Your order is confirmed (#12345)", "Order Summary") == "Total\n£35.00"
    assert text("Your order is confirmed (#12345)", "Total: £30.00") == "Total: £30.00"
    assert text("Hello", "Order Summary") == "Order Summary"


def test_prices_and_small_print_arent_what_was_paid():
    from app.receipt_text import amounts_in, find_total, read_email

    assert amounts_in("Pears £4.00/kg, £50 per session, £6.00 each. Paid £1.00") == {(100, "GBP")}
    assert find_total("Total £12.00\nPrice: £9.99 per month") == "£12.00"
    assert find_total("Total: £9.99 per month") == "£9.99"
    assert find_total("Card\n£69.60\nVAT\nTotal\n58.00\nNet") == ""
    assert read_email("Your trip\nRailco SAS with a registered capital of 118 513.94 Euros", "Your e-tickets to Anytown",
                      "Railco", "2026-12-07") is None
    r = read_email("Transfers cost from £4.00 per person\n£150.00 has been charged to your card", "Your booking confirmation", "Airco", "2026-12-07")
    assert r.total == "£150.00"


def test_next_months_instalment_is_its_own_receipt(gmail, client):
    from app.db import transaction

    gmail.add("k1", "1st payment received for Rope Yard", "Payment of £150.00 received!\nOrder number: RY-12345", sender="Paylater <a@paylater.example>")
    client.post("/api/gmail/sync")
    drain()
    with transaction() as c:
        c.execute("UPDATE items SET created_at = '2025-10-24T12:00:00+00:00', updated_at = '2025-10-24T12:00:00+00:00' WHERE source = 'receipt'")
    gmail.add("k2", "2nd payment received for Rope Yard", "Payment of £150.00 received!\nOrder number: RY-12345\nOrder date 24/10/2025", sender="Paylater <a@paylater.example>")
    client.post("/api/gmail/sync")
    drain()
    assert len(client.get("/api/items", params={"tag": "receipt"}).json()["items"]) == 2


def test_a_dash_in_an_items_name_is_not_its_price():
    from app.receipts import from_html, to_html

    lines = [("Desk lamp — brass", ""), ("Desk lamp — brass", "£24.50"), ("Kettle", ""), ("Mug", "£3")]
    assert from_html(to_html(receipt_text.Receipt(lines=lines))).lines == lines
