"""Which place a conversation goes to: important, new, feed, promo or paper (see inbox.py)."""

import json
import re

from app import contacts
from app.mailboxes import PROMOTIONS
from app.receipt_text import SELLING

BOXES = ("important", "new", "feed", "promo", "paper")
# Mail nobody waits for an answer to, folded at the end of the page and dealt with once read.
FOLDED = ("feed", "promo", "paper")
# What a mailing list sends.
MAILINGS = ("feed", "promo")
FEED_LABELS = {PROMOTIONS, "CATEGORY_SOCIAL", "CATEGORY_FORUMS"}
# What a mailing says it is, in its subject or its sender's name. A school newsletter carries no list headers and
# Gmail files it under Updates, so these words count for more than either.
NEWSLETTER = re.compile(
    r"\b(news-?letters?|digest|bulletin|round-?up|weekly|monthly|this week(?:'s)?|week in review|issue\s*(?:no\.?|#)?\s*\d+"
    r"|edition|dispatch(?!ed)|briefing|magazine|blog|new post|podcast|episode)\b",
    re.IGNORECASE)
# A record of something you did: bought, booked, paid, signed in. Strong enough to beat a mailing list's headers,
# since shops send their order mail through the same systems as their offers.
PAPER_STRONG = re.compile(
    r"\b(receipts?|invoices?|your order|order (?:update|confirm\w*|number|no\.?|#|placed|received|status)|ordered"
    r"|dispatched|shipped|out for delivery|delivered|has your order|(?:is|are) on (?:its|the|their) way|parcel|tracking"
    r"|(?:your|upcoming) (?:session|class|appointment|booking|stay|trip|flight|visit)s?|session is coming up"
    r"|booking|booked|reservation|appointment|e-?tickets?|tickets? for|boarding pass|itinerary|check-?in"
    r"|statements?|payments?|paid|refund(?:ed)?|direct debit|bills?|renew(?:al|s|ed)|subscription (?:confirm\w*|renew\w*|cancel\w*)"
    r"|verification|verify|(?:security|sign-?in|log-?in|one-?time|access|confirmation) code|password|passcode|2fa"
    r"|new (?:sign-?in|login|device)|security alert|confirm (?:your|my) (?:email|account)|welcome to|account (?:created|update\w*)"
    r"|has been (?:accepted|confirmed|cancel\w*|approved|declined|sent|received)|time to ship|ship your)\b",
    re.IGNORECASE)
# Selling or nudging: an offer, an event to join, a feature to try.
PROMO = re.compile(
    r"(\d\s?% off|\bsale\b|\boffers?\b|\bdeals?\b|\bdiscount|\bfree\b|\blast chance\b|\bdon't miss\b|\bhurry\b"
    r"|\blimited time\b|\bjoin (?:us|me|our)\b|\bwebinar\b|\bintroducing\b|\bnew:|\bwhat's new\b|\btry\b|\bdiscover\b"
    r"|\bget started\b|\btips?\b|\bwhere will you\b|\bsecond chance\b|\bq&a\b|\bworkshop\b|\bclinic\b|\bwith you\b"
    r"|\bblack friday\b|\bcyber monday\b|\bgift\b|\bsave\b|\bexclusive\b|\bmembers?\b)",
    re.IGNORECASE)
# Weaker hints that a message is a notice rather than a mailing.
PAPER_WEAK = re.compile(
    r"\b(order|delivery|confirm(?:ed|ation)?|ticket|account|alert|security|notice|notification|important)\b",
    re.IGNORECASE)
# Weaker still, and only for a sender who isn't a mailing list: a mailing's "December update" is news.
NOTICE_WEAK = re.compile(r"\b(reminder|update[sd]?|changes? to|information)\b", re.IGNORECASE)
# Addresses that send notices, which mailings rarely come from without list headers.
NOTICE_SENDER = re.compile(
    r"^(?:no-?reply|do-?not-?reply|donotreply|notifications?|notify|alerts?|receipts?|orders?|billing|accounts?"
    r"|payments?|invoices?|bookings?|reservations?|security|verify|support|service|mailer(?:-daemon)?|bounces?)\b",
    re.IGNORECASE)


def kind_of(m: dict) -> str | None:
    """Whether an automated message is a mailing to read when there's time ("feed"), one that's selling something
    ("promo") or a record to keep ("paper"), or None when nothing says it's automated at all. Reads what the message says about itself before the headers
    and Gmail's tabs, which are easily wrong: shops send order mail as lists, and Gmail calls newsletters Updates."""
    subject = m.get("subject") or ""
    about = f"{subject} {m.get('sender') or ''}"
    snippet = m.get("snippet") or ""
    labels = set(json.loads(m.get("labels") or "[]"))
    local = (m.get("address") or "").partition("@")[0]
    automated = bool(contacts.AUTOMATED.match(local) or NOTICE_SENDER.match(local))
    # A person writing to you is never a mailing, whatever their subject says ("Free for lunch?").
    if not (m.get("bulk") or automated or labels & (FEED_LABELS | {"CATEGORY_UPDATES"})):
        return None
    # Gmail's Promotions tab holds newsletters and receipts too, which say so.
    promo = PROMOTIONS in labels
    if promo and SELLING.search(subject):
        return "promo"
    if NEWSLETTER.search(about):
        return "feed"
    if PAPER_STRONG.search(subject):
        return "paper"
    if promo:
        return "promo"
    if PROMO.search(subject) or labels & FEED_LABELS:
        return "feed"
    if NEWSLETTER.search(snippet):
        return "feed"
    notices = bool(NOTICE_SENDER.match(local))
    # A mailing's opening lines mention orders and payments too freely to go on; a notifications address's don't.
    if notices and not m.get("bulk") and (PAPER_STRONG.search(snippet) or NOTICE_WEAK.search(subject)):
        return "paper"
    if PAPER_WEAK.search(subject):
        return "paper"
    # Nothing says it's a record of something: a no-reply address sends notices, anyone else sends news.
    return "paper" if notices and not m.get("bulk") else "feed"


def box_for(m: dict, rules: dict[str, str], people: set[str], answered: bool) -> str:
    """Where a conversation goes, from its latest incoming message."""
    address = m["address"]
    if address in rules:
        return rules[address]
    domain = address.rpartition("@")[2]
    if f"@{domain}" in rules:
        return rules[f"@{domain}"]
    labels = set(json.loads(m["labels"] or "[]"))
    if m["starred"]:
        return "important"
    if address in people or answered:
        return "important"
    kind = kind_of(m)
    if kind:
        return kind
    # Gmail's own guess, for a person writing directly rather than a mailing.
    if "IMPORTANT" in labels:
        return "important"
    return "new"
