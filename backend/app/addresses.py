"""Reading the addresses in an email's headers, which whoever sent it can fill with anything."""

import email.utils
import encodings.punycode
import re
from typing import Literal

MOST = 300_000

# An email can say it's written in Punycode, which is for names of websites. Python goes over all it has read for each
# letter of that, so a long one would hold the whole server up for minutes. No name is longer than this: anything else is
# a charset that isn't known, which every reader of email has an answer for.
_punycode = encodings.punycode.punycode_decode


def _short_punycode(text, errors):
    if len(text) > 300:
        raise LookupError("punycode is for names")
    return _punycode(text, errors)


encodings.punycode.punycode_decode = _short_punycode


def getaddresses(values: list[str]) -> list[tuple[str, str]]:
    """The (name, address) pairs in some headers. None from one that can't be read, so that the email still shows."""
    try:
        found = email.utils.getaddresses([str(v)[:MOST] for v in values])
        if any(address for _, address in found):
            return found
        # One that is badly made hides all the rest, and many are: shops write their address as their name, too.
        return [pair for v in values for pair in (_strictly(str(v)[:MOST]) or _loosely(str(v)[:MOST]))] or found
    except (RecursionError, ValueError, IndexError):
        # Brackets inside brackets, over and over.
        return []


def _strictly(value: str) -> list[tuple[str, str]]:
    return [pair for pair in email.utils.getaddresses([value]) if pair[1]]


_AN_ADDRESS = re.compile(r"[^\s<>()\",;@]{1,300}@[^\s<>()\",;@]{1,300}")


def _loosely(value: str) -> list[tuple[str, str]]:
    """The people in a header that isn't made as it should be: what is in the last brackets is the address, as mail servers
    read it, and all before it the name."""
    # Each with where its last brackets open. One in quotes is part of a name.
    pieces: list[tuple[str, int]] = []
    start, opens, quoted, inside, n = 0, -1, False, False, 0
    while n < len(value):
        letter = value[n]
        if letter == "\\":
            n += 1
        elif letter == '"' and not inside:
            quoted = not quoted
        elif not quoted and letter in "<>":
            inside = letter == "<"
            opens = n if inside else opens
        elif not quoted and not inside and letter in ",;":
            pieces.append((value[start:n], opens - start))
            start, opens = n + 1, -1
        n += 1
    pieces.append((value[start:], opens - start))
    found, before = [], []
    for piece, opens in pieces:
        address = piece[opens + 1:].partition(">")[0].strip() if opens >= 0 else piece.strip()
        if _AN_ADDRESS.fullmatch(address):
            name = piece[:opens].strip() if opens >= 0 else ""
            if len(name) > 1 and name[0] == name[-1] == '"':
                name = re.sub(r"\\(.)", r"\1", name[1:-1])
            found.append((", ".join(filter(None, (*before, name))), address))
            before = []
        elif opens < 0 and piece.strip():
            # A comma in a name.
            before = [*before[-5:], piece.strip().strip('"')]
    return found


# No sender is longer. Only the start of one would be read as another, whose address the sender put there.
LONGEST = 20_000


def parseaddr(value: str) -> tuple[str, str]:
    value = str(value)
    if len(value) > LONGEST:
        return "", ""
    try:
        found = email.utils.parseaddr(value)
        return found if found[1] else next(iter(_loosely(value)), found)
    except (RecursionError, ValueError, IndexError):
        return "", ""


def sender_within(value: str, most: int) -> str:
    """Who an email is from, no longer than this, and still the same person."""
    if len(value) <= most:
        return value
    name, address = parseaddr(value)
    name = re.sub(r'[\\"<>@\s]+', " ", name)[:most - 330]
    return f'"{name}" <{address}>' if 0 < len(address) <= 320 else name


def _in_ascii(domain: str) -> str | None:
    if domain.isascii():
        return domain
    try:
        return domain.encode("idna").decode() if len(domain) < 254 else None
    except UnicodeError:
        return None


# ---------- whether an email is from whom it says ----------

# Words a sender chose can be in quotes or brackets.
MOST_CHECKS = 9000
_ASIDE = re.compile(r'"(?:[^"\\]|\\.)*"|\([^()]*\)')
_VERDICT = re.compile(r"\s*(dmarc|dkim|spf)\s*=\s*(\w{1,20})\b(.*)", re.IGNORECASE | re.DOTALL)
_WHOSE = {"dmarc": re.compile(r"\bheader\.from=(\S+)", re.IGNORECASE), "dkim": re.compile(r"\bheader\.[di]=(\S+)", re.IGNORECASE), "spf": re.compile(r"\bsmtp\.mailfrom=(\S+)", re.IGNORECASE)}


def verdicts(header: str) -> list[tuple[str, str, str]]:
    """What a mailbox found when it checked an email, from its Authentication-Results: (check, result, domain it was about).
    Only a check in its own place counts, as the header also repeats addresses the sender chose, which can say anything."""
    found = []
    for clause in _ASIDE.sub(" ", header[:MOST_CHECKS]).split(";"):
        if m := _VERDICT.match(clause):
            check, result = m[1].lower(), m[2].lower()
            whose = _WHOSE[check].search(m[3]) if check in _WHOSE else None
            found.append((check, result, whose[1].rpartition("@")[2].lower().strip(".") if whose else ""))
    return found


def _related(one: str, other: str) -> bool:
    return "." in one and "." in other and (one == other or one.endswith("." + other) or other.endswith("." + one))


def checked(header: str | None, address: str) -> Literal["theirs", "forged", "unknown"]:
    """Whether an email is from the address it says, by its mailbox's own checks. "unknown" when they say nothing, as with
    mail within one organisation."""
    if len(header or "") > MOST_CHECKS:
        # Filled up by the sender, perhaps to keep the end of it from being read.
        return "forged"
    found = verdicts(header or "")
    domain = address.rpartition("@")[2].lower()
    results = {(check, result) for check, result, _ in found}
    if ("dmarc", "fail") in results:
        return "forged"
    if {("dmarc", "pass"), ("dmarc", "bestguesspass")} & results:
        # An email with two senders can have passed for the other.
        passed = {whose for check, result, whose in found if check == "dmarc" and "pass" in result and whose}
        plain = _in_ascii(domain)
        return "theirs" if not passed or plain and any(_related(_in_ascii(whose) or "", plain) for whose in passed) else "forged"
    # Not every domain says what to check. Then it's signed by that domain, or came from its servers, or is somebody else's.
    if any(check != "dmarc" and result == "pass" and _related(whose, domain) for check, result, whose in found):
        return "theirs"
    return "forged" if any(check != "dmarc" and result not in ("none", "temperror") for check, result, _ in found) else "unknown"
