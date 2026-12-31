"""Leaving mailing lists: the pages the common mailing services show, and mail that keeps coming afterwards."""

import http.server
import shutil
import socket
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from test_mail_inbox import client, drain, gmail, ids, install, page  # noqa: F401

ME = "me@example.com"
FOOTER = '<footer><form action="/signup"><input type="email" name="email"><button>Subscribe</button></form></footer>'
DONE = "<h1>Unsubscribe successful</h1><p>You have been unsubscribed.</p>"

# Each kind of page: the page, then the fields its form must arrive with (None: must not be there).
PAGES = {
    # Mailchimp without a personal link: type your address.
    "email and button": (
        """<h2>Unsubscribe</h2><form action="/done" method="post"><input type="hidden" name="u" value="1">
           <label for="e">Email Address</label><input type="text" name="EMAIL" id="e"><input type="submit" name="s" value="Unsubscribe"></form>""",
        {"u": "1", "EMAIL": ME, "s": "Unsubscribe"}),
    # listmonk, Campaign Monitor, Brevo: one button.
    "one button": ("""<h2>Unsubscribe</h2><p>Do you want to unsubscribe from this list?</p>
        <form action="/done" method="post"><button name="go" value="1">Unsubscribe</button></form>""", {"go": "1"}),
    # ActiveCampaign.
    "yes or no buttons": ("""<h1>Do you want to unsubscribe?</h1><form method="post" action="/done"><input type="hidden" name="t" value="9">
        <button name="a" value="keep">No, keep me on this list</button><button name="a" value="leave">Yes, unsubscribe me</button></form>""",
        {"a": "leave", "t": "9"}),
    "confirm button": ("""<title>Unsubscribe</title><p>Click confirm to stop receiving these emails.</p>
        <form method="post" action="/done"><button name="c" value="y">Confirm</button></form>""", {"c": "y"}),
    # HubSpot, Marketo, Salesforce: a tick for each kind of mail, and one for the lot.
    "preference centre with unsubscribe from all": ("""<h1>Email preferences</h1><form method="post" action="/done">
        <label><input type="checkbox" name="news"> Product news</label>
        <label><input type="checkbox" name="offers" checked> Offers</label>
        <label><input type="checkbox" name="all" value="1"> Unsubscribe me from all mailing lists.</label>
        <button>Update email preferences</button></form>""", {"offers": None, "all": None}),
    "preference centre without one": ("""<h1>Manage your subscriptions</h1><form method="post" action="/done">
        <input type="checkbox" id="a" name="news"><label for="a">Product news</label>
        <input type="checkbox" id="b" name="offers" checked><label for="b">Offers</label>
        <input type="hidden" name="k" value="1"><button>Save</button></form>""", {"news": None, "offers": None, "k": "1"}),
    # Klaviyo.
    "address with a box to unsubscribe": ("""<h3>Email preferences</h3><form method="post" action="/done">
        <label>Email <input type="text" name="$email" required value=""></label><label>First name<input name="$first_name"></label>
        <label><input type="radio" name="f" value="All" checked>All emails</label><label><input type="radio" name="f" value="Weekly">Weekly</label>
        <label><input type="checkbox" name="$unsubscribe" value="true"> Unsubscribe</label>
        <input type="submit" value="Update Preferences"></form>""", {"$email": ME, "$unsubscribe": "true"}),
    # Iterable, Constant Contact, many shops.
    "choice of how much to leave": ("""<h2>Update your subscription</h2><form method="post" action="/done">
        <label><input type="radio" name="scope" value="less" checked> Send me fewer emails</label>
        <label><input type="radio" name="scope" value="one"> Unsubscribe from this list</label>
        <label><input type="radio" name="scope" value="all"> Unsubscribe from all emails</label>
        <input type="submit" value="Submit"></form>""", {"scope": "one"}),
    "yes or no question": ("""<h2>Email settings</h2><form method="post" action="/done"><fieldset><legend>Would you like to keep hearing from us?</legend>
        <label><input type="radio" name="o" value="1" checked> Yes</label><label><input type="radio" name="o" value="0"> No</label></fieldset>
        <button>Save</button></form>""", {"o": "0"}),
    # MailerLite groups, Mailman.
    "tick the lists to leave": ("""<h2>Unsubscribe</h2><form method="post" action="/done"><p>Select the newsletters you want to unsubscribe from:</p>
        <label><input type="checkbox" name="l" value="1"> Daily</label>
        <button>Continue</button></form>""", {"l": "1"}),
    "how often": ("""<h2>Email preferences</h2><form method="post" action="/done"><label>How often?
        <select name="freq"><option value="d" selected>Daily</option><option value="w">Weekly</option><option value="n">Never</option></select></label>
        <button>Save changes</button></form>""", {"freq": "n"}),
    "a reason is needed first": ("""<h2>Unsubscribe</h2><form method="post" action="/done"><p>Why are you leaving?</p>
        <label><input type="radio" name="why" value="many" required> Too many emails</label>
        <label><input type="radio" name="why" value="other"> Other</label>
        <textarea name="more" placeholder="Comments"></textarea><button>Unsubscribe</button></form>""", {"why": "many", "more": ""}),
    # Discourse: ticked already, and one for everything.
    "ticked to leave": ("""<h1>Unsubscribe me@example.com</h1><form method="post" action="/done">
        <label><input type="checkbox" name="mute" value="1" checked> Mute this topic</label>
        <label><input type="checkbox" name="unsubscribe_all" value="1"> Don't send me any mail from Forum</label>
        <input type="submit" value="Unsubscribe"></form>""", {"mute": "1", "unsubscribe_all": None}),
    "a link": ("""<h1>Email settings</h1><a href="/how">How to unsubscribe</a> <a href="/keep">Keep me subscribed</a>
        <a href="/done?x=1">Unsubscribe</a> <a href="/done?x=2">Unsubscribe from all</a>""", {"x": "1"}),
    "German": ("""<h1>Newsletter abbestellen</h1><form method="post" action="/done"><input type="email" name="mail" placeholder="E-Mail">
        <button name="b" value="1">Jetzt abmelden</button></form>""", {"mail": ME, "b": "1"}),
}


@pytest.fixture
def lists(monkeypatch):
    """The lists' servers, by path: a page, or a function of the request. Records what arrives."""
    from app.modules.mail.backend import unsubscribe

    class Lists(dict):
        calls: list = []

    pages = Lists({"/done": DONE, "/signup": "<p>Thanks for signing up</p>"})
    pages.calls = []

    def answer(request):
        fields = parse_qs((request.content.decode() if request.method == "POST" else request.url.query.decode()), keep_blank_values=True)
        pages.calls.append((request.method, request.url.path, fields))
        found = pages.get(request.url.path)
        found = found(request) if callable(found) else found
        if isinstance(found, httpx.Response):
            return found
        return httpx.Response(200 if found is not None else 404, html=found or "Not found")

    real = httpx.Client
    monkeypatch.setattr(unsubscribe.httpx, "Client", lambda **kw: real(**{**kw, "transport": httpx.MockTransport(answer)}))
    monkeypatch.setattr(unsubscribe, "_public", lambda url: None)
    monkeypatch.setenv("HARBOUR_BROWSER", "off")
    return pages


def newsletter(gmail, mid, sender="Shop <offers@shop.com>", link="https://shop.com/u", one_click=False, mailto="",  # noqa: F811
               labels=("INBOX", "UNREAD", "CATEGORY_PROMOTIONS"), subject="Big news", **kw):
    ways = [f"<{link}>"] * bool(link) + [f"<{mailto}>"] * bool(mailto)
    headers = {"List-Unsubscribe": ", ".join(ways), "Authentication-Results": "mx.google.com; dkim=pass; spf=pass; dmarc=pass (p=REJECT)"}
    if one_click:
        headers["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    gmail.add(mid, subject, sender=sender, headers=headers, labels=labels, **kw)


def arrived(got: dict, want: dict) -> None:
    for name, value in want.items():
        assert got.get(name) == (None if value is None else value if isinstance(value, list) else [value]), (name, got)


@pytest.mark.parametrize("name", PAGES)
def test_common_pages_are_filled_in(gmail, client, lists, name):  # noqa: F811
    html, want = PAGES[name]
    lists["/u"] = f"<html><body>{html}{FOOTER}</body></html>"
    newsletter(gmail, "p1")
    page(client)
    r = client.post("/api/mail/threads/ap1/unsubscribe").json()
    assert (r["status"], r["archived"]) == ("done", 1), lists.calls
    assert [c[1] for c in lists.calls] == ["/u", "/done"]
    arrived(lists.calls[-1][2], want)


def test_pages_with_nothing_safe_to_press_are_left_to_you(gmail, client, lists):  # noqa: F811
    for i, html in enumerate([
        '<h1>Sign in to unsubscribe</h1><form method="post" action="/done"><input type="email" name="e"><input type="password" name="p"><button>Continue</button></form>',
        f"<h1>Unsubscribe</h1><p>This link has expired. If you unsubscribe you will no longer receive our news.</p>{FOOTER}",
        '<h1>You can unsubscribe</h1><form method="post" action="/done"><label>Customer number <input name="n" required></label><button>Unsubscribe</button></form>',
        '<h1>Unsubscribe</h1><form method="post" action="/done"><button>Keep me subscribed</button></form>',
    ]):
        lists["/u"] = html
        lists.calls.clear()
        newsletter(gmail, f"n{i}", sender=f"Shop <offers@shop{i}.com>")
        client.post("/api/mail/refresh")
        drain()
        r = client.post(f"/api/mail/threads/an{i}/unsubscribe").json()
        assert r["status"] == "check" and r["page"] == "https://shop.com/u" and r["archived"] == 1, html
        assert [c[1] for c in lists.calls] == ["/u"], html


def test_several_pages_in_a_row_and_a_redirect_on_the_way(gmail, client, lists):  # noqa: F811
    lists["/u"] = lambda r: httpx.Response(302, headers={"location": "http://shop.com/first"})
    lists["/first"] = '<meta http-equiv="refresh" content="0; url=/ask">'
    lists["/ask"] = '<h1>Unsubscribe</h1><form method="post" action="/sure"><input type="email" name="email"><button>Next</button></form>'
    lists["/sure"] = '<h1>Are you sure you want to unsubscribe?</h1><form method="post" action="/saved"><button>Yes, unsubscribe</button></form>'
    lists["/saved"] = "<p>Your preferences have been updated.</p>"
    newsletter(gmail, "r1")
    page(client)
    assert client.post("/api/mail/threads/ar1/unsubscribe").json()["status"] == "done"
    assert [c[1] for c in lists.calls] == ["/u", "/first", "/ask", "/sure", "/saved"]


def test_one_click_that_only_answers_with_a_form_is_finished(gmail, client, lists):  # noqa: F811
    # The list says one-click, but its server shows the ordinary page whatever is sent.
    lists["/u"] = PAGES["email and button"][0]
    newsletter(gmail, "o1", one_click=True)
    # And one that sends the POST on elsewhere, which loses it.
    lists["/v"] = lambda r: httpx.Response(302, headers={"location": "/w"}) if r.method == "POST" else PAGES["one button"][0]
    lists["/w"] = "<h1>Welcome to our shop</h1>"
    newsletter(gmail, "o2", sender="Other <hi@other.com>", link="https://other.com/v", one_click=True)
    page(client)
    assert client.post("/api/mail/threads/ao1/unsubscribe").json()["status"] == "done"
    assert lists.calls[-1][1] == "/done" and lists.calls[-1][2]["EMAIL"] == [ME]
    lists.calls.clear()
    assert client.post("/api/mail/threads/ao2/unsubscribe").json()["status"] == "done"
    assert [c[1] for c in lists.calls] == ["/v", "/w", "/v", "/done"]


def test_the_link_in_the_email_when_the_header_fails(gmail, client, lists):  # noqa: F811
    lists["/real"] = PAGES["one button"][0]
    newsletter(gmail, "b1", link="https://shop.com/gone")
    in_its_text(gmail, "b1", '<p>Hi</p><p>Had enough? <a href="https://shop.com/real">Unsubscribe here</a></p>')
    page(client)
    assert client.post("/api/mail/threads/ab1/unsubscribe").json()["status"] == "done"
    assert [c[1] for c in lists.calls] == ["/gone", "/real", "/done"]


def in_its_text(gmail, mid, html):  # noqa: F811
    import base64

    gmail.messages[mid]["payload"]["mimeType"] = "text/html"
    gmail.messages[mid]["payload"]["body"]["data"] = base64.urlsafe_b64encode(html.encode()).decode()


def test_an_open_email_says_how_to_leave_wherever_it_was_found(gmail, client, lists):  # noqa: F811
    lists["/u"] = lists["/text"] = PAGES["one button"][0]
    # Archived, so it isn't on the Email page; its header has a plain http address.
    newsletter(gmail, "o1", link="http://shop.com/u", labels=("CATEGORY_PROMOTIONS",))
    # Nothing in its headers, only a link in its own text.
    gmail.add("o2", "Half price", sender="Boats <news@boats.com>", labels=("INBOX", "CATEGORY_PROMOTIONS"))
    in_its_text(gmail, "o2", '<p><a href="https://boats.com/text">Unsubscribe</a></p>')
    page(client)
    assert client.get("/api/mail/threads/ao1").json()["mailing"] == {
        "sender": "Shop", "address": "offers@shop.com", "list": "offers@shop.com", "left": False}
    for thread, path in (("ao1", "/u"), ("ao2", "/text")):
        lists.calls.clear()
        assert client.post(f"/api/mail/threads/{thread}/unsubscribe").json()["status"] == "done"
        assert [c[1] for c in lists.calls] == [path, "/done"]
        assert client.get(f"/api/mail/threads/{thread}").json()["mailing"]["left"]
    assert "INBOX" not in gmail.messages["o2"]["labelIds"]


def test_no_way_to_leave_is_offered_for_what_a_person_sent(gmail, client, lists):  # noqa: F811
    gmail.add("p1", "Look at this", sender="Sam <sam@work.example>", labels=("INBOX", "CATEGORY_PERSONAL"))
    in_its_text(gmail, "p1", '<p>Forwarded</p><p><a href="https://shop.com/u">Unsubscribe</a></p>')
    page(client)
    assert client.get("/api/mail/threads/ap1").json()["mailing"] is None
    assert client.post("/api/mail/threads/ap1/unsubscribe").status_code == 404
    assert not lists.calls


def test_the_form_gets_the_address_the_list_wrote_to(gmail):  # noqa: F811
    from app.db import kv_set
    from app.modules.mail.backend.unsubscribe import _written_to

    kv_set("gmail_address", "sam.lee@gmail.com")
    assert _written_to({"to": "Sam <samlee+shop@gmail.com>"}) == "samlee+shop@gmail.com"
    assert _written_to({"to": "Members <list@shop.com>"}) == "sam.lee@gmail.com"


def test_only_this_newsletter_where_many_share_a_service(gmail, client, lists):  # noqa: F811
    lists["/u"] = """<h1>Unsubscribe</h1><form method="post" action="/done"><label><input type="radio" name="s" value="one"> Unsubscribe from Jo's letter</label>
        <label><input type="radio" name="s" value="all"> Unsubscribe from all newsletters</label><button>Save</button></form>"""
    newsletter(gmail, "s1", sender="Jo's letter <no-reply@substack.com>")
    newsletter(gmail, "s2", sender="Another letter <no-reply@substack.com>")
    page(client)
    assert client.post("/api/mail/threads/as1/unsubscribe").json()["archived"] == 1
    assert lists.calls[-1][2] == {"s": ["one"]}
    left = client.get("/api/mail").json()["promo"]
    assert ids(left) == ["as2"] and not left[0]["unsubscribed"]


# ---------- mail that comes after leaving ----------


def left_days_ago(address, days):
    from app.db import transaction

    at = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
    with transaction() as c:
        c.execute("UPDATE mail_unsubscribed SET at = ?, tried_at = ? WHERE address = ?", (at, at, address))


def test_mail_after_leaving_is_kept_out_and_the_list_left_again(gmail, client, lists):  # noqa: F811
    lists["/u"] = lambda r: "" if r.method == "POST" else PAGES["one button"][0]
    newsletter(gmail, "k1", one_click=True)
    page(client)
    assert client.post("/api/mail/threads/ak1/unsubscribe").json()["status"] == "done"
    assert [c[:2] for c in lists.calls] == [("POST", "/u")]
    left_days_ago("offers@shop.com", 5)
    lists.calls.clear()

    newsletter(gmail, "k2", one_click=True)
    gmail.add("k3", "Your order has shipped", sender="Shop <offers@shop.com>", headers={"List-Unsubscribe": "<https://shop.com/u>"})
    client.post("/api/mail/refresh")
    drain()
    v = client.get("/api/mail").json()
    assert not v["promo"] and ids(v["paper"]) == ["ak3"]  # an order still gets through
    assert "INBOX" not in gmail.messages["k2"]["labelIds"]
    assert v["left"] == {"lists": 1, "kept": 1}
    # One-click said yes and changed nothing, so this time the page was worked through too.
    assert [c[:2] for c in lists.calls] == [("POST", "/u"), ("GET", "/u"), ("POST", "/done")]

    # Asked a moment ago, so more mail is kept out without asking again.
    lists.calls.clear()
    newsletter(gmail, "k4", one_click=True)
    client.post("/api/mail/refresh")
    drain()
    assert not lists.calls and client.get("/api/mail").json()["left"]["kept"] == 2

    # Changing your mind brings back what was kept out, and it stays.
    r = client.get("/api/mail/left").json()["lists"]
    assert [(x["sender"], x["kept"], x["status"]) for x in r] == [("Shop", 2, "done")]
    assert client.post("/api/mail/left/allow", json={"list": r[0]["list"]}).json() == {"restored": 2}
    drain()
    assert set(ids(client.get("/api/mail").json()["promo"])) == {"ak2", "ak4"}


def test_a_conversation_with_a_star_or_someone_else_in_it_stays(gmail, client, lists):  # noqa: F811
    lists["/u"] = ""
    newsletter(gmail, "t1", one_click=True)
    page(client)
    client.post("/api/mail/threads/at1/unsubscribe")
    left_days_ago("offers@shop.com", 1)
    newsletter(gmail, "t2", thread="talk")
    gmail.add("t3", "Re: Big news", sender="Sam <sam@work.example>", thread="talk")
    newsletter(gmail, "t4", thread="kept")
    newsletter(gmail, "t5", thread="kept", labels=("INBOX", "STARRED", "CATEGORY_PROMOTIONS"))
    newsletter(gmail, "t6")
    client.post("/api/mail/refresh")
    drain()
    assert [m for m in ("t2", "t3", "t4", "t5", "t6") if "INBOX" in gmail.messages[m]["labelIds"]] == ["t2", "t3", "t4", "t5"]


def test_the_companys_other_lists_are_never_touched(gmail, client, lists):  # noqa: F811
    from app.db import connect, transaction

    lists["/u"] = lists["/club"] = ""
    newsletter(gmail, "c1", one_click=True)
    page(client)
    client.post("/api/mail/threads/ac1/unsubscribe")
    left_days_ago("offers@shop.com", 5)
    # Two that Harbour once left by itself, one of them still to be tried.
    with transaction() as c:
        for address, tries, tried in (("club@news.shop.com", 1, "2026-12-22T10:10:00+00:00"), ("vip@shop.com", 0, "")):
            c.execute("""INSERT INTO mail_unsubscribed (address, sender, how, at, status, tries, tried_at, pending, kept, kept_ids)
                         VALUES (?, 'Shop Club', '', '2026-12-22T10:00:00+00:00', 'done', ?, ?, 'c2', 1, '[["", "c0"]]')""",
                      (address, tries, tried))
    gmail.add("c0", "Archived before", sender="Shop Club <club@news.shop.com>", labels=())
    lists.calls.clear()

    newsletter(gmail, "c2", sender="Shop Club <club@news.shop.com>", link="https://shop.com/club", one_click=True)
    client.post("/api/mail/refresh")
    with connect() as c:
        assert not c.execute("SELECT 1 FROM jobs WHERE type = 'mail_unsubscribe' AND status = 'pending'").fetchone()
    from app.modules.mail.backend import left

    assert not left.waiting()
    drain()
    assert ids(client.get("/api/mail").json()["promo"]) == ["ac2"] and not lists.calls
    assert client.get("/api/mail").json()["left"] == {"lists": 1, "kept": 0}
    assert {x["address"]: x["status"] for x in client.get("/api/mail/left").json()["lists"]} == {
        "offers@shop.com": "done", "club@news.shop.com": "other", "vip@shop.com": "other"}
    # What was taken out then can be put back.
    client.post("/api/mail/left/allow", json={"list": "club@news.shop.com"})
    assert "INBOX" in gmail.messages["c0"]["labelIds"]


@pytest.mark.parametrize("html", [
    '<h1>Unsubscribe</h1><form method="post" action="/done"><button>Unsubscribe from all emails</button></form>',
    """<h1>Your subscriptions</h1><form method="post" action="/done"><label><input type="checkbox" name="a" checked> News</label>
       <label><input type="checkbox" name="b" checked> Offers</label><button>Save</button></form>""",
    """<h1>Unsubscribe</h1><form method="post" action="/done"><p>Select the newsletters you want to unsubscribe from:</p>
       <label><input type="checkbox" name="l" value="1"> Daily</label><label><input type="checkbox" name="l" value="2"> Weekly</label>
       <button>Continue</button></form>""",
    '<h1>Email settings</h1><a href="/done?x=1">Unsubscribe from all</a>',
])
def test_pages_that_would_leave_other_lists_too_are_left_to_you(gmail, client, lists, html):  # noqa: F811
    lists["/u"] = html
    newsletter(gmail, "w1")
    page(client)
    r = client.post("/api/mail/threads/aw1/unsubscribe").json()
    assert r["status"] == "check" and r["page"] == "https://shop.com/u"
    assert [c[1] for c in lists.calls] == ["/u"]


def test_which_addresses_belong_together(install):  # noqa: F811
    from app.modules.mail.backend import left

    assert left.domain("a@updates.deliveroo.com") == "deliveroo.com"
    assert left.domain("a@healthy.shop.co.uk") == "shop.co.uk"
    assert left.domain("a@office.school.bristol.sch.uk") == "school.bristol.sch.uk"
    assert left.key("no-reply@substack.com", "Jo's  Letter") == "no-reply@substack.com|jo's letter"
    assert left.key("Offers@Shop.com", "Shop") == "offers@shop.com"


# ---------- pages that need a real browser ----------


def _browser():
    # The Playwright cache's own, where there is no other.
    from app.modules.mail.backend import browser

    return browser.find() or shutil.which("/opt/pw-browsers/chromium") or next(
        (str(p) for p in Path("/opt/pw-browsers").glob("chromium-*/chrome-linux*/chrome")), None)


def _https(handler, folder):
    """A server with a certificate of its own, running until it is shut down."""
    import datetime
    import ssl

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "lists.test")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    pem = folder / "server.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


SCRIPTED = {
    # Drawn by a script, with a switch for each kind of mail and a greyed-out button.
    "switches": """<div id="app"></div><script>
        const app = document.getElementById('app'); const on = { news: false, offers: true }
        const draw = () => { app.innerHTML = '<h1>Email preferences</h1>' + Object.keys(on).map((k) =>
          `<div><span>${k}</span><button role="switch" aria-label="${k}" aria-checked="${on[k]}" data-k="${k}"></button></div>`).join('')
          + '<button id="save">Save preferences</button>'
          app.querySelectorAll('[role=switch]').forEach((b) => b.onclick = () => { on[b.dataset.k] = !on[b.dataset.k]; draw() })
          document.getElementById('save').onclick = () => fetch('/api', { method: 'POST', body: JSON.stringify(on) })
            .then(() => { app.innerHTML = '<p>Your preferences have been saved.</p>' }) }
        setTimeout(draw, 300)</script>""",
    "typed address and a question": """<h1>Unsubscribe</h1><input id="e" type="email" placeholder="Email address"><button id="b" disabled>Unsubscribe</button>
        <p id="ok" style="display:none">You have been unsubscribed.</p><script>
        e.oninput = () => { b.disabled = !e.value.includes('@') }
        b.onclick = () => { if (confirm('Are you sure?')) fetch('/api', { method: 'POST', body: e.value }).then(() => { ok.style.display = 'block'; b.remove() }) }
        </script>""",
}


@pytest.mark.skipif(not _browser(), reason="no Chrome or Chromium here")
@pytest.mark.parametrize("name,sent", [("switches", '{"news":false,"offers":false}'), ("typed address and a question", ME)])
def test_pages_that_need_their_scripts(monkeypatch, tmp_path, name, sent):
    from app.modules.mail.backend import browser

    got = []

    class Server(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = SCRIPTED[name].encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            got.append((self.path, self.rfile.read(int(self.headers["Content-Length"])).decode()))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    server = _https(Server, tmp_path)
    base = f"https://lists.test:{server.server_port}"
    monkeypatch.setenv("HARBOUR_BROWSER", _browser())
    monkeypatch.setattr(browser, "FLAGS", [*browser.FLAGS, "--ignore-certificate-errors"])
    here = lambda host, port: "127.0.0.1"

    def check(url):
        assert urlsplit(url).netloc == urlsplit(base).netloc

    try:
        assert browser.leave(f"{base}/u", ME, check, here)
        assert got == [("/api", sent)]

        def refuse(url):
            if url != f"{base}/u":
                raise AssertionError
            refuse.calls += 1
            if refuse.calls > 1:
                raise AssertionError("inside the network")
        refuse.calls = 0
        got.clear()
        assert not browser.leave(f"{base}/u", ME, refuse, here)
        assert not got
    finally:
        server.shutdown()


@pytest.mark.skipif(not _browser(), reason="no Chrome or Chromium here")
def test_a_pages_scripts_cannot_reach_this_computer(monkeypatch, tmp_path):
    """WebSockets don't show up among the requests Harbour checks, so the way out has to stop them."""
    from app import public
    from app.modules.mail.backend import browser

    reached = []
    inside = socket.create_server(("127.0.0.1", 0))
    inside.settimeout(0.2)
    closing = threading.Event()

    def listen():
        while not closing.is_set():
            try:
                inside.accept()[0].close()
                reached.append(True)
            except OSError:
                pass

    threading.Thread(target=listen, daemon=True).start()
    port = inside.getsockname()[1]
    page = f"""<p>Hello</p><script>
        for (const a of ["ws://127.0.0.1:{port}/", "ws://localhost:{port}/", "wss://127.0.0.1:{port}/"])
          try {{ new WebSocket(a) }} catch {{}}
        fetch("https://localhost:{port}/", {{ mode: "no-cors" }}).catch(() => 0)</script>"""

    class Server(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(page.encode())

        def log_message(self, *a):
            pass

    server = _https(Server, tmp_path)
    asked = []

    def reach(host, port):
        asked.append(host)
        return "127.0.0.1" if host == "lists.test" else public.resolve(host, port)

    monkeypatch.setenv("HARBOUR_BROWSER", _browser())
    monkeypatch.setattr(browser, "FLAGS", [*browser.FLAGS, "--ignore-certificate-errors"])
    try:
        assert not browser.leave(f"https://lists.test:{server.server_port}/u", ME, lambda url: None, reach)
        assert {"lists.test", "127.0.0.1", "localhost"} <= set(asked)
        assert not reached
    finally:
        closing.set()
        server.shutdown()
        inside.close()
