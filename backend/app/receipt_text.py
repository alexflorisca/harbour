"""Reading a receipt's text, scanned or emailed: its shop, date, total, lines and terms."""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta

from .months import MONTHS


@dataclass
class Receipt:
    shop: str = ""
    day: str = ""  # ISO date
    total: str = ""  # as written, with its currency: "£42.10"
    lines: list[tuple[str, str]] = field(default_factory=list)  # (what, price)
    order: str = ""
    paid_with: str = ""
    return_by: str = ""  # ISO date
    warranty_until: str = ""  # ISO date
    notes: list[str] = field(default_factory=list)


CURRENCY = r"(?:[£$€]|GBP|USD|EUR)"
# Not part of a longer number, so "10203040.1234" and the date "08.12.2023" aren't read as money.
# Amazon writes "47.4 GBP" and "29 GBP", so pence may be short or missing when a currency's letters follow.
WHOLE = r"(?:\d{1,3}(?:,\d{3})+|\d{1,6})"
MONEY = re.compile(rf"(?:{CURRENCY}[ \t]?-?{WHOLE}\.\d{{2}}|(?<![\d.,]){WHOLE}\.\d{{2}}(?:[ \t]?(?:GBP|USD|EUR))?|"
                   rf"(?<![\d.,]){WHOLE}(?:\.\d)?[ \t]?(?:GBP|USD|EUR)\b)(?![.,]?\d)")
# "£60" with no pence, only where a phrase says it is what was paid.
WHOLE_MONEY = re.compile(rf"{CURRENCY}[ \t]?{WHOLE}(?:\.\d{{2}})?(?![\d.,]*\d)")
TOTAL_LINE = re.compile(
    r"\b(?:grand total|order total|total paid|total charged|amount paid|amount charged|total due|balance due|"
    r"total to pay|total amount|you paid|paid|total|amount|cost|price)\b", re.IGNORECASE)
WEAK_TOTAL = {"total", "paid", "amount", "cost", "price"}
NOT_TOTAL_BEFORE = re.compile(r"(?:sub[\s-]?|vat |items? |tax )$", re.IGNORECASE)
NOT_TOTAL_AFTER = re.compile(r"^\s*(?:savings|discount|items|vat|tax|excl|before)", re.IGNORECASE)
PAID_PHRASE = re.compile(r"\b(?:payment of|you paid|you sent|we(?:'ve| have) charged|charged|purchase for|"
                         r"your|amount of|total of)\s+", re.IGNORECASE)
DATE_PATTERNS = [
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})\b"), "dmy"),
    (re.compile(r"(?<![\d-])(\d{1,2})-(\d{1,2})-(\d{4})(?![\d-])"), "dmy"),
    (re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b"), "d_mon_y"),
    (re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b"), "mon_d_y"),
]
# An id has a digit in it, so "Order details" and "Order number" aren't read as ids.
ORDER = re.compile(r"\b(?:order|invoice|receipt|transaction|booking|confirmation|reference|ref)\b\.?"
                   r"(?:\s*(?:number|no\.?|#|id|ref|reference|code))?\s*[:#]?\s*#?"
                   r"(?=[A-Z0-9./-]*\d)([A-Z0-9][A-Z0-9./-]{3,40}[A-Z0-9])\b", re.IGNORECASE)
RETURN_DAYS = re.compile(r"\breturns?\b[^.\n]{0,40}?\b(?:within|in|up to)\s+(\d{1,3})\s+days", re.IGNORECASE)
RETURN_BY = re.compile(r"\breturn(?:s| it)?\s+(?:by|until|before)\s+([^.\n]{6,30})", re.IGNORECASE)
WARRANTY = re.compile(r"\b(\d{1,2})[- ]years?\s+(?:manufacturer'?s?\s+)?(?:warranty|guarantee)|"
                      r"\b(?:warranty|guarantee)\b[^.\n]{0,25}?\b(\d{1,2})\s+years?", re.IGNORECASE)
PAID_WITH = re.compile(r"\b(visa|mastercard|amex|american express|apple pay|google pay|paypal|maestro|"
                       r"debit card|credit card|cash|contactless|klarna)\b", re.IGNORECASE)
ITEM_LINE = re.compile(rf"^\s*(?:(\d{{1,3}})\s*[x×]\s+)?(.{{2,70}}?)\s+(?:[x×]\s?\d{{1,3}}\s+)?({MONEY.pattern})\s*[A-Z*]?\s*$")
NOT_ITEM = re.compile(r"total|vat|tax|change|cash|card|visa|mastercard|balance|tender|paid|amount|savings|"
                      r"discount|refund|points|due|subtotal|sub-total|payment|tip|gratuity", re.IGNORECASE)
RECEIPT_WORDS = re.compile(r"\b(?:receipt|invoice|vat|subtotal|sub-total|order (?:number|confirmation)|"
                           r"paid|payment|card|cash|change due|tax)\b", re.IGNORECASE)
EMAIL_SUBJECT = re.compile(
    r"\b(?:receipts?|your order|order (?:confirm\w*|#|no\b|number)|invoice|payment (?:received|confirm\w*|receipt)|"
    r"thanks for (?:your )?(?:order|purchase|booking|payment)|thank you for (?:your )?(?:order|purchase|booking|payment)|"
    r"purchase confirm\w*|booking (?:confirm\w*|reference)|you(?:'ve| have)? (?:paid|sent a payment)|"
    r"your purchase|subscription payment|ordered:|your .{1,60}? order (?:of\b|is (?:now )?(?:confirmed|complete)|"
    r"has been received|[(#A-Z-]*\d)|order\b.{0,20}? confirmation|proof of payment|payment complete|"
    r"(?:thanks|thank you) for your (?:\w+ )?donation|parking (?:summary|session)|trip with|e-?tickets?|"
    r"travel itinerary|confirmed booking|we (?:got|received) your .{0,40}?payment)", re.IGNORECASE)
# Payslips, bills and statements have totals and words like "tax" and "payment" too.
NOT_RECEIPT_TEXT = re.compile(r"\b(?:payslip|pay slip|salary|net pay|gross pay|national insurance|tax code|p60|"
                              r"statement|balance brought forward|opening balance|direct debit|meter reading|"
                              r"billing period|bill period|amount due|payment due|account number)\b", re.IGNORECASE)
NOT_RECEIPT_SUBJECT = re.compile(r"\b(?:shipped|dispatched|on its way|out for delivery|delivered|review|"
                                 r"rate your|feedback|refund|cancell?ed|cancell?ation|receipt of (?!payment)|submission|upcoming|reminder|sale confirmation|despatched|last chance|"
                                 r"upgrade your order|complete your order|gift aid|election|benefit|problem|failed|declined|"
                                 r"unsuccessful|couldn't|could not)\b|"
                                 r"^\s*re:", re.IGNORECASE)
# Every word that a receipt's subject has one of (EMAIL_SUBJECT), and what the text of one says whatever its
# subject. A mailbox can list the emails with any of them.
SUBJECT_WORDS = ("receipt", "receipts", "order", "ordered", "invoice", "payment", "purchase", "booking", "paid", "donation",
                 "parking", "trip", "ticket", "tickets", "eticket", "etickets", "itinerary")
RECEIPT_PHRASES = ("order number", "order total", "total paid", "amount paid", "total charged", "invoice number",
                   "booking reference", "payment method", "order summary")
RECEIPT_PHRASE = re.compile(rf"\b(?:{'|'.join(RECEIPT_PHRASES)})\b".replace(" ", r"\s+"), re.IGNORECASE)
# Plainly selling, whatever else the subject says: "20% off your order" is no record of one.
SELLING = re.compile(
    r"(\d\s?% off|[£$€]\s?\d+(?:\.\d\d)? off|\bup to \d+\s?%|\bsale\b(?! confirm)|\bspecial offers?\b|\boffers? (?:end|inside|on)\w*|\bdeals?\b"
    r"|\bdiscount|\blast chance\b|\bhurry\b|\blimited time\b|\bblack friday\b|\bcyber monday\b|\bpromo(?:tion)?\b|\bvouchers?\b"
    r"|\bfree (?:delivery|shipping|gift)\b|\bsave (?:up to |over )?[£$€\d])",
    re.IGNORECASE)
# An email that says no money was taken, or not yet, even when it is from the right shop for the right amount.
NOT_PAID_SUBJECT = re.compile(r"\b(?:refund\w*|return\w*|cancell?\w*|problem|failed|declined|unsuccessful|couldn't|could not|"
                              r"upcoming|scheduled|reminder|we['\u2019]ll|we will|due|quote|estimate|statement|basket|"
                              r"complete your|last chance|upgrade|offer|sale)\b", re.IGNORECASE)
# "Final payment of £150.00 received!": what was paid, whatever the whole order came to.
PAYMENT_RECEIVED = re.compile(rf"\bpayment of ({WHOLE_MONEY.pattern}) (?:has been |was )?received\b|"
                              rf"({WHOLE_MONEY.pattern}) (?:has been|was) (?:charged|taken)\b", re.IGNORECASE)
# "£3.00/kg", "£50 per month", "£6 each": a price, not what this purchase came to.
PER_UNIT = re.compile(rf"(?:{MONEY.pattern}|{WHOLE_MONEY.pattern})(?:[ \t]*/[ \t]*[a-z\d]|\s+(?:per|each|a (?:month|year|week|night))\b)",
                      re.IGNORECASE)
# A company's own capital, in the small print of some European ones' emails.
CAPITAL = re.compile(r"\bcapital (?:of|de) [\d., ]{3,20}(?:euros?|eur|€|£|gbp)?", re.IGNORECASE)
URL = re.compile(r"\(?\s*<?https?://[^\s>)]+>?\s*\)?")
INVISIBLE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
FORWARDED = re.compile(r"^\s*(?:-{3,}\s*Forwarded message\s*-{3,}|Begin forwarded message:)\s*$",
                       re.IGNORECASE | re.MULTILINE)
SUBJECT_ID = re.compile(r"[#(\[]\s*#?([A-Z0-9][A-Z0-9-]{3,30}\d)\b|\b([A-Z]{0,4}\d{6,})\b()", re.IGNORECASE)
PAYMENT_TO = re.compile(r"\b(?:payment|donation) to\s+(.+?)(?:\s+for\b.*)?\s*$", re.IGNORECASE)
SENT_TO = re.compile(rf"\byou sent a payment of {WHOLE_MONEY.pattern}(?:\s*[A-Z]{{3}})? to ([^.\n]{{2,60}}?)\s*(?:\.|\n|$)",
                     re.IGNORECASE)
SUBJECT_FROM = re.compile(r"\b(?:invoice|receipt|order)\b.*?\bfrom\s+(.+?)\s*(?:[-#(\[|:].*)?$", re.IGNORECASE)


def dates_in(text: str, today: date | None = None) -> Iterator[date]:
    today = today or date.today()
    for pattern, kind in DATE_PATTERNS:
        for m in pattern.finditer(text):
            try:
                if kind == "ymd":
                    d = date(int(m[1]), int(m[2]), int(m[3]))
                elif kind == "dmy":
                    year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
                    d = date(year, int(m[2]), int(m[1]))
                elif kind == "d_mon_y":
                    d = date(int(m[3]), MONTHS[m[2][:3].lower()], int(m[1]))
                else:
                    d = date(int(m[3]), MONTHS[m[1][:3].lower()], int(m[2]))
            except (ValueError, KeyError):
                continue
            if date(2000, 1, 1) <= d <= today + timedelta(days=400):
                yield d


def parse_date(text: str, today: date | None = None) -> str | None:
    d = next(dates_in(text, today), None)
    return d.isoformat() if d else None


# How long before its email a purchase can have been made. A date older than this is about something else.
EMAILED_WITHIN = 45


def bought_on(text: str, sent_day: str) -> str:
    """The day of the purchase in an email: the first date in it from the weeks before it was sent."""
    sent = date.fromisoformat(sent_day)
    return next((d.isoformat() for d in dates_in(text) if 0 <= (sent - d).days <= EMAILED_WITHIN), sent_day)


def _money(text: str) -> list[str]:
    return [m.group(0).strip() for m in MONEY.finditer(text)]


def find_total(text: str) -> str:
    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    best, best_rank = "", -1
    for i, line in enumerate(lines):
        for m in TOTAL_LINE.finditer(line):
            if NOT_TOTAL_BEFORE.search(line[:m.start()]) or NOT_TOTAL_AFTER.search(line[m.end():]):
                continue
            # The amount follows the label on its line, or is the next line when laid out as a table.
            after = _money(line[m.end():])
            following = [x for x in lines[i + 1:i + 3] if not x.startswith("(")][:1]
            if not after and following and not re.search(r"[A-Za-z]{3}", re.sub(CURRENCY, "", MONEY.sub("", following[0]))):
                after = _money(following[0])
            word = m.group(0).lower()
            if not after and word not in WEAK_TOTAL:
                # "Order total: £120": whole pounds count straight after a label that can only mean the total.
                rest = line[m.end():]
                if whole := WHOLE_MONEY.match(rest, re.match(r"[\s:\u2013-]*", rest).end()):
                    after = [whole.group(0)]
            if not after:
                continue
            # "Total / 58.00 / Net": a column of a VAT table.
            if not _money(line[m.end():]) and lines[i + 2:i + 3] and re.fullmatch(r"(?:net|vat|tax)\b.{0,8}", lines[i + 2], re.I):
                continue
            # "Grand total" and "amount paid" beat a bare "total", which beats "amount" or "cost"; a later total
            # beats an earlier one.
            rank = 2 if word not in WEAK_TOTAL else 1 if word in ("total", "paid") else 0
            if any(p[0].startswith(after[0]) for p in PER_UNIT.finditer(line, m.end())):
                rank = -1
            # "Total paid £18.00, balance due £0.00" was £18.00.
            if best and rank > 0 and best_rank > 0 and bool(_value(best)) != bool(_value(after[0])):
                if _value(after[0]):
                    best, best_rank = after[0], rank
                continue
            if rank >= best_rank:
                best, best_rank = after[0], rank
    return best


def paid_amount(text: str) -> str:
    """For receipts with no total line: "You sent a payment of £3.00", "Thanks for your £60 payment"."""
    for m in PAID_PHRASE.finditer(text):
        if amount := WHOLE_MONEY.match(text, m.end()):
            return amount.group(0)
    return ""


def with_currency(amount: str, text: str) -> str:
    """'42.10' as '£42.10' when the receipt's other amounts say which currency it is; 'GBP 42.10' as '£42.10'."""
    if code := re.search(r"GBP|USD|EUR", amount):
        figure = re.sub(r"[^\d.,-]", "", amount)
        return {"GBP": "£", "USD": "$", "EUR": "€"}[code[0]] + (f"{figure}0" if re.search(r"\.\d$", figure) else figure)
    if not amount or re.search(CURRENCY, amount):
        return re.sub(r"([£$€])\s+", r"\1", amount)
    sign = re.search(r"[£$€]", text)
    return f"{sign.group(0)}{amount}" if sign else amount


def find_lines(text: str) -> list[tuple[str, str]]:
    out = []
    for line in text.splitlines():
        m = ITEM_LINE.match(line)
        if not m or NOT_ITEM.search(m[2]) or not re.search(r"[A-Za-z]{2}", m[2]):
            continue
        what = re.sub(r"\s{2,}", " ", m[2]).strip(" .:-")
        out.append((f"{m[1]} × {what}" if m[1] and m[1] != "1" else what, m[3].strip()))
        if len(out) >= 40:
            break
    return out


def shop_from_text(text: str) -> str:
    """A scanned receipt's shop is nearly always its first line of words."""
    for line in text.splitlines()[:6]:
        line = line.strip()
        if (len(line) >= 3 and re.search(r"[A-Za-z]{3}", line) and not re.search(r"receipt|invoice|welcome", line, re.I)
                and not MONEY.search(line) and not parse_date(line)):
            return _soften(line) if line.isupper() else line
    return ""


SHORT_WORDS = {"THE", "AND", "OF", "CO", "LTD", "PLC", "FOR", "AT", "ON", "IN", "BY", "MY", "TO"}


def _soften(line: str) -> str:
    """'CURRYS PC WORLD' reads as 'Currys PC World': short words that aren't ordinary words stay in capitals."""
    words = []
    for w in line.split():
        keep = len(w) <= 3 and w.isalpha() and w not in SHORT_WORDS
        words.append(w if keep else w.title() if w not in {"LTD", "PLC"} else w.capitalize())
    return " ".join(words)


def shop_from_sender(sender: str) -> str:
    """'Argos <noreply@argos.co.uk>' as 'Argos'; 'orders@johnlewis.com' as 'Johnlewis'."""
    name = re.sub(r"<[^>]*>", "", sender).strip().strip('"')
    name = "" if "@" in name else name
    name = re.sub(r"^.{1,30}?\s+(?:at|from)\s+(?=\S)", "", name, flags=re.I)  # "Priya at Quay Kitchen"
    name = re.sub(r"\s+via\s+\S+$", "", name, flags=re.I)  # "Kim Hale via PayPal"
    name = re.sub(r"\b(?:no[- ]?reply|orders?|receipts?|customer services?|customer|support|team|store|billing|"
                  r"renewals?|help|accounts?|payments?|notifications?)\b", "", name, flags=re.I)
    name = re.sub(r"\s{2,}", " ", name).strip(" -|,")
    if name:
        return name
    m = re.search(r"@(?:[\w-]+\.)*?([\w-]+)\.(?:co\.uk|com|org|net|io|co|uk|de|fr|ai|app)\b", sender)
    return m[1].capitalize() if m else ""


# Longer than any receipt. What is read comes from strangers' emails, and the patterns here take far longer the longer
# the text, or a line or gap in it, is; while one runs, the whole server waits.
MAX_TEXT = 100_000
MAX_LINE = 1000


def _plain(text: str) -> str:
    """The text without long gaps or endless lines, which mean nothing in a receipt."""
    lines = (re.sub(r"\s+", " ", line).strip()[:MAX_LINE] for line in text[:MAX_TEXT].splitlines())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines))


def read(text: str, *, shop: str = "", day: str = "", bought: str | None = None, today: date | None = None) -> Receipt:
    """`day` stands in when the text has no date; `bought` is used whatever dates it has."""
    text = _plain(text)
    r = Receipt(shop=shop or shop_from_text(text))
    r.day = bought or parse_date(text, today) or day
    r.total = with_currency(find_total(text) or paid_amount(text), text)
    r.lines = find_lines(text)
    if m := ORDER.search(text):
        r.order = m[1]
    if m := PAID_WITH.search(text):
        r.paid_with = m[1].title() if m[1].islower() else m[1]
    start = date.fromisoformat(r.day) if r.day else (today or date.today())
    if m := RETURN_BY.search(text):
        r.return_by = parse_date(m[1], today) or ""
    if not r.return_by and (m := RETURN_DAYS.search(text)):
        r.return_by = (start + timedelta(days=int(m[1]))).isoformat()
    if m := WARRANTY.search(text):
        years = int(m[1] or m[2])
        if 0 < years <= 10:
            r.warranty_until = add_years(start, years).isoformat()
    return r


def add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        return d.replace(year=d.year + years, day=28)


def looks_like_receipt(text: str, subject: str = "") -> bool:
    """A total with an amount, plus the words receipts use. An email's subject must say it is an order or
    receipt, since newsletters have prices too."""
    text = _plain(text)
    if subject:
        if not EMAIL_SUBJECT.search(subject) or NOT_RECEIPT_SUBJECT.search(subject):
            return False
        return bool(find_total(text) or _money(text))
    return bool(find_total(text)) and len(RECEIPT_WORDS.findall(text)) >= 2 and not NOT_RECEIPT_TEXT.search(text)


def clean_email(text: str) -> str:
    """Links and invisible characters out, so the lines that are left are the ones a person reads."""
    return _plain(CAPITAL.sub("", INVISIBLE.sub("", URL.sub(" ", _plain(text)))))


def amounts_in(text: str) -> set[tuple[int, str]]:
    """Every amount an email mentions, as pence and currency ("" when it doesn't say)."""
    text = PER_UNIT.sub(" ", clean_email(text))
    return {(n, currency) for pattern in (MONEY, WHOLE_MONEY) for m in pattern.finditer(text)
            for n, currency in [pence(m[0])] if n}


def read_email(text: str, subject: str, sender: str, sent_day: str, me: str = "", sure: bool = False) -> Receipt | None:
    """The receipt in an email, or None if it isn't one. With `sure`, something else (a payment for the same amount)
    already says it is one, so its subject and words aren't judged. A forwarded receipt is read as the original, so it
    is from the shop rather than whoever forwarded it. `me` is the mailbox's own address."""
    text = clean_email(text)
    header = re.search(r"^From: (.+)$", text, re.MULTILINE)
    sender = header[1] if header else sender
    forwarded = FORWARDED.search(text)
    if m := forwarded:
        text = text[m.end():]
        inner_from = re.search(r"^From:\s*(.+)$", text, re.MULTILINE)
        # Forwarding something you sent yourself, or an invoice sent to someone else, isn't your purchase.
        inner_to = re.search(r"^To:\s*(.+)$", text, re.MULTILINE)
        if inner_from and sender_address(inner_from[1]) == sender_address(sender):
            return None
        if me and sender_address(sender) == me.lower() and inner_to and me.lower() not in inner_to[1].lower():
            return None
        inner_subject = re.search(r"^Subject:\s*(.+)$", text, re.MULTILINE)
        sender = inner_from[1] if inner_from else sender
        subject = inner_subject[1] if inner_subject else re.sub(r"^\s*(?:fwd?|fw):\s*", "", subject, flags=re.I)
    if not sure and not looks_like_receipt(text, subject):
        return None
    shop = shop_from_sender(sender)
    # Sent by whoever took the payment (PayPal, a council's payment provider) on behalf of the shop.
    if to := PAYMENT_TO.search(subject) or SENT_TO.search(text):
        shop = to[1]
    # A forward from a colleague or the receipt's own To line named as the shop: the subject knows better.
    recipient = re.search(r"^To:\s*(.+)$", text, re.MULTILINE)
    if recipient and shop and same_words(shop, shop_from_sender(recipient[1])) and (frm := SUBJECT_FROM.search(subject)):
        shop = frm[1]
    if sure:
        text = PER_UNIT.sub(" ", text)
    # A forward can be of something bought long before.
    r = read(text, shop=shop, day=sent_day, bought=None if forwarded else bought_on(text, sent_day))
    if m := PAYMENT_RECEIVED.search(text):
        r.total = with_currency(m[1] or m[2], text)
        # An instalment is paid when it's said to be, not on the day of the order it is for.
        r.day = r.day if forwarded else sent_day
    r.day = sent_day if not r.day or r.day > sent_day else r.day
    # The subject names the order more reliably than the first id-like thing in the body.
    if m := ORDER.search(subject) or (not r.order and SUBJECT_ID.search(subject)):
        r.order = m[1] or m[2]
    if not r.total:
        r.total = with_currency(usual_amount(text), text)
    # Free trials and £0 invoices aren't purchases worth keeping.
    if r.total and not re.search(r"[1-9]", r.total) and not sure:
        return None
    return r


def usual_amount(text: str) -> str:
    """With no total line, the amount the email repeats most (the price, then again as the total); the larger
    on a tie."""
    amounts = [a for a in _money(text) if re.search(r"[1-9]", a)]
    amounts = [a for a in amounts if re.search(CURRENCY, a)] or amounts
    if not amounts:
        return ""
    values = [_value(a) for a in amounts]
    return max(amounts, key=lambda a: (values.count(_value(a)), _value(a)))


def _value(amount: str) -> float:
    try:
        return float(re.sub(r"[^\d.]", "", amount) or 0)
    except ValueError:
        return 0.0


def pence(total: str) -> tuple[int | None, str]:
    """A total as whole pence and its currency: "£1,042.10" is (104210, "GBP"). The currency is "" when it isn't
    given, and there is no amount for a refund or for words."""
    amount = WHOLE_MONEY.search(total) or MONEY.search(total)
    if not amount or "-" in total:
        return None, ""
    written = with_currency(amount[0], "")
    return round(_value(written) * 100) or None, {"£": "GBP", "$": "USD", "€": "EUR"}.get(written[0], "")


def sender_address(sender: str) -> str:
    m = re.search(r"[\w.+-]+@[\w.-]+", sender[:MAX_LINE])
    return m[0].lower() if m else ""


def same_words(a: str, b: str) -> bool:
    return re.sub(r"\W", "", a).lower() == re.sub(r"\W", "", b).lower()
