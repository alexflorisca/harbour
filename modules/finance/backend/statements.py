"""Reading a bank's statement export (CSV or OFX/QFX), for accounts no bank connection covers.

Columns are found by their headings, the way UK banks name them: a date, a description (or payee, merchant,
narrative), and either one amount or separate paid out and paid in columns. Lines already imported are skipped.
"""

import csv
import html
import io
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from . import ledger

DATE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d %b %Y", "%d %B %Y", "%d/%m/%y", "%d-%b-%Y", "%d.%m.%Y",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y%m%d")


class StatementError(ValueError):
    pass


def _day(text: str) -> str | None:
    text = text.strip()
    for candidate in dict.fromkeys((text, text.split(" ")[0] if " " in text else text, text[:10])):
        for fmt in DATE_FORMATS:
            try:
                return datetime.strptime(candidate, fmt).date().isoformat()
            except ValueError:
                continue
    m = re.match(r"(\d{4}-\d{2}-\d{2})", text)
    return m.group(1) if m else None


# A comma before the last two digits is a decimal comma (12,50 or 1.234,56), as many European banks write it. A
# UK thousands comma always has three digits after it.
DECIMAL_COMMA = re.compile(r"^[-(]?\d{1,3}(?:[. ]\d{3})*,\d{2}(?:\)|-|DR|CR)?$|^[-(]?\d+,\d{2}(?:\)|-|DR|CR)?$", re.IGNORECASE)


def _pence(text: str) -> int | None:
    t = text.strip().replace("£", "").replace("$", "").replace("€", "").replace("\u00a0", "").replace("\u2212", "-").strip()
    if DECIMAL_COMMA.match(t.replace(" ", "")):
        t = t.replace(".", "").replace(" ", "").replace(",", ".")
    t = t.replace(",", "").replace(" ", "")
    if not t:
        return None
    negative = t.startswith("(") and t.endswith(")") or t.endswith("-") or t.upper().endswith("DR")
    t = re.sub(r"[()]|DR$|CR$|-$", "", t, flags=re.I)
    try:
        value = int(round(float(t) * 100))
    except ValueError:
        return None
    return -abs(value) if negative else value


def _find(headers: list[str], *names: str) -> int | None:
    low = [h.strip().lower() for h in headers]
    for name in names:
        for i, h in enumerate(low):
            if h == name:
                return i
    # Then as whole words within a longer heading: "Paid in (GBP)" is paid in, but "Running balance" isn't "in".
    for name in names:
        word = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)")
        for i, h in enumerate(low):
            if word.search(h):
                return i
    return None


@dataclass
class _Columns:
    """Where each thing is in a line of the statement."""

    day: int
    description: int
    amount: int | None
    paid_out: int | None
    paid_in: int | None
    balance: int | None

    @classmethod
    def named(cls, headers: list[str]) -> "_Columns":
        day = _find(headers, "date", "transaction date", "posted", "booking date", "completed date")
        description = _find(headers, "description", "name", "payee", "merchant", "counter party", "narrative", "details",
                            "memo", "reference", "transaction description")
        amount = _find(headers, "amount", "value", "amount (gbp)", "money")
        paid_out = _find(headers, "paid out", "money out", "debit", "withdrawal", "out")
        paid_in = _find(headers, "paid in", "money in", "credit", "deposit", "in")
        if day is None or description is None or (amount is None and paid_out is None and paid_in is None):
            raise StatementError("Couldn't tell which columns are the date, description and amount.")
        return cls(day, description, amount, paid_out, paid_in, _find(headers, "balance", "running balance"))

    @property
    def width(self) -> int:
        """How many cells a line needs to be a transaction. The balance can be missing."""
        return 1 + max(i for i in (self.day, self.description, self.amount, self.paid_out, self.paid_in) if i is not None)

    def amount_in(self, line: list[str]) -> int | None:
        """What a line adds to the account. An amount column counts only when nothing is paid out or in."""
        out, inn, amount = (_pence(line[i]) if i is not None else None for i in (self.paid_out, self.paid_in, self.amount))
        return (inn or 0) - abs(out or 0) if out or inn else amount

    def balance_in(self, line: list[str]) -> int | None:
        return _pence(line[self.balance]) if self.balance is not None and len(line) > self.balance else None


def read_csv(text: str) -> list[dict]:
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    headers, body = _table(list(csv.reader(io.StringIO(text), dialect)))
    columns = _Columns.named(headers)
    rows: list[dict] = []
    seen: Counter = Counter()
    for line in body:
        if len(line) < columns.width:
            continue
        day, amount = _day(line[columns.day]), columns.amount_in(line)
        if not day or not amount:
            continue
        description = line[columns.description].strip() or "Transaction"
        n = seen[(day, amount, description)]
        seen[(day, amount, description)] += 1
        row = {"day": day, "amount": amount, "description": description,
               "external_id": ledger.external_id(day, amount, description, n)}
        if (balance := columns.balance_in(line)) is not None:
            row["balance"] = balance
        rows.append(row)
    if not rows:
        raise StatementError("No transactions found in this file.")
    return rows


def _is_heading(row: list[str]) -> bool:
    try:
        _Columns.named(row)
    except StatementError:
        return False
    return True


def _table(lines: list[list[str]]) -> tuple[list[str], list[list[str]]]:
    """The heading row and the lines under it."""
    # Some banks put account details above the table, and those can name a date too ("Statement date"): the heading row
    # is the first one with every column needed, or failing that the first naming a date, to say what is missing.
    dated = [i for i, row in enumerate(lines[:20]) if any("date" in c.lower() for c in row)]
    if dated:
        start = next((i for i in dated if _is_heading(lines[i])), dated[0])
        return lines[start], lines[start + 1:]
    # Some banks (HSBC among them) send no heading row at all: just date, description, amount.
    if lines and all(len(r) == 3 and _day(r[0]) and _pence(r[2]) is not None for r in lines[:5] if any(r)):
        return ["date", "description", "amount"], lines
    raise StatementError("Couldn't find a date column in this file.")


def read_ofx(text: str) -> list[dict]:
    rows = []
    seen: Counter = Counter()
    for block in re.findall(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|(?=</BANKTRANLIST>))", text, re.S | re.I):
        def tag(name: str) -> str:
            m = re.search(rf"<{name}>([^<\r\n]*)", block, re.I)
            return html.unescape(m.group(1)).strip() if m else ""

        raw_day, amount = tag("DTPOSTED")[:8], _pence(tag("TRNAMT"))
        day = _day(raw_day) if len(raw_day) == 8 else None
        if not day or not amount:
            continue
        name, memo = tag("NAME"), tag("MEMO")
        description = " ".join(x for x in (name, memo) if x) or "Transaction"
        fitid = tag("FITID")
        # Two the same on one day are two payments, as in a CSV.
        n = seen[(day, amount, description)]
        seen[(day, amount, description)] += 1
        rows.append({"day": day, "amount": amount, "description": description, "payee": name,
                     "external_id": f"ofx:{fitid}" if fitid else ledger.external_id(day, amount, description, n)})
    if not rows:
        raise StatementError("No transactions found in this file.")
    # The statement's own closing balance goes on its latest transaction, as a CSV's balance column would.
    ledger_balance = re.search(r"<LEDGERBAL>.*?<BALAMT>([^<\r\n]*)", text, re.S | re.I)
    if ledger_balance and (balance := _pence(ledger_balance.group(1))) is not None:
        max(reversed(rows), key=lambda r: r["day"])["balance"] = balance
    return rows


def closing_balance(rows: list[dict]) -> tuple[str, int] | None:
    """The day of the statement's latest transaction and the balance after it, when the file has a balance column.
    Statements list newest first or oldest first; which one shows in their order."""
    dated = [r for r in rows if "balance" in r]
    if not dated:
        return None
    latest = max(r["day"] for r in dated)
    on_latest = [r for r in dated if r["day"] == latest]
    newest_first = dated[0]["day"] >= dated[-1]["day"]
    return latest, (on_latest[0] if newest_first else on_latest[-1])["balance"]


def read(filename: str, data: bytes) -> list[dict]:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if filename.lower().endswith((".ofx", ".qfx")) or "<OFX>" in text[:2000].upper():
        return read_ofx(text)
    return read_csv(text)
