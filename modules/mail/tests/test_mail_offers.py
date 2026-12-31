"""What promotions have on offer, with a pretend AI."""

import json
import re
from datetime import UTC, datetime, timedelta

import pytest
from test_mail_inbox import client, drain, gmail, ids, install  # noqa: F401

IN = lambda days: (datetime.now(UTC) + timedelta(days=days)).date().isoformat()  # noqa: E731


@pytest.fixture
def asked(monkeypatch):
    """The AI answers with whatever follows "Offer:" and "Ends:" in each email; the emails it was shown are kept."""
    from app import ai

    emails = []

    def answer(**kw):
        if "promotional emails" not in kw["system"]:
            return {"points": []}
        out = []
        for n, text in re.findall(r'<email n="(\d+)">\n(.*?)\n</email>', kw["content"], re.DOTALL):
            email = json.loads(text)
            emails.append(email)
            offer, ends = re.search(r"Offer: ([^|]*)", email["text"]), re.search(r"Ends: (\S+)", email["text"])
            out.append({"n": int(n), "offer": offer[1].strip() if offer else "", "ends": ends[1] if ends else "",
                        "saves": "Only news" not in email["text"]})
        return {"emails": out}

    monkeypatch.setattr(ai, "available", lambda: True)
    monkeypatch.setattr(ai, "elsewhere", lambda: True)
    monkeypatch.setattr(ai, "ask_json", answer)
    return emails


def promo(gmail, mid, body, subject="Something for you", labels=("INBOX", "UNREAD", "CATEGORY_PROMOTIONS"), **more):  # noqa: F811
    gmail.add(mid, subject, sender="Argyle Shoes <news@argyle.example>", labels=labels, body=body,
              headers={"List-Unsubscribe": "<https://argyle.example/u>"}, **more)


def refresh(client):  # noqa: F811
    client.post("/api/mail/refresh")
    drain()
    return client.get("/api/mail").json()


def test_promotions_have_their_own_place_and_say_what_is_on_offer(gmail, client, asked):  # noqa: F811
    promo(gmail, "1", f"Offer: 20% off all boots.| Ends: {IN(3)}", days_ago=1)
    promo(gmail, "2", "Offer: Free laces|", days_ago=0.5)
    gmail.add("3", "Weekly news", sender="News <news@letters.io>", headers={"List-Id": "x"})
    v = refresh(client)
    assert ids(v["feed"]) == ["a3"]
    assert [(t["id"], t["offer"], t["ends"]) for t in v["promo"]] == [
        ("a2", "Free laces", None), ("a1", "20% off all boots", IN(3))]
    assert {e["from"] for e in asked} == {"Argyle Shoes"}


def test_savings_come_first_ended_offers_last_and_a_misread_date_is_left_out(gmail, client, asked):  # noqa: F811
    promo(gmail, "3", "Offer: New coats| Only news", days_ago=1)
    promo(gmail, "1", f"Offer: Half price| Ends: {IN(-1)}", days_ago=3)
    promo(gmail, "2", "Offer: Free laces| Ends: 2019-01-01", days_ago=4)
    v = refresh(client)
    assert [(t["id"], t["ends"], t["ended"]) for t in v["promo"]] == [
        ("a2", None, False), ("a3", None, False), ("a1", IN(-1), True)]


def test_offers_in_pictures_are_read(gmail, client, asked):  # noqa: F811
    promo(gmail, "1", '<style>p{}</style><img src="x" alt="Offer: 3 for 2 on socks|"><p>Shop now</p>')
    gmail.messages["1"]["payload"]["mimeType"] = "text/html"
    assert refresh(client)["promo"][0]["offer"] == "3 for 2 on socks"
    assert "p{}" not in asked[0]["text"]


def test_each_email_is_read_once_and_a_few_new_ones_wait_for_more(gmail, client, asked):  # noqa: F811
    promo(gmail, "1", "Offer: One|", days_ago=1)
    refresh(client)
    refresh(client)
    assert len(asked) == 1
    promo(gmail, "2", "Offer: Two|")
    assert {t["id"]: t["offer"] for t in refresh(client)["promo"]} == {"a1": "One", "a2": None} and len(asked) == 1
    for n in "3456":
        promo(gmail, n, "Offer: More|")
    assert all(t["offer"] for t in refresh(client)["promo"]) and len(asked) == 6


def test_private_mail_isnt_sent_to_an_ai_elsewhere(gmail, client, asked):  # noqa: F811
    promo(gmail, "1", "Your password: hunter2-Plum. Offer: 10% off|")
    v = refresh(client)
    assert asked == [] and v["promo"][0]["offer"] is None and v["promo"][0]["subject"] == "Something for you"
