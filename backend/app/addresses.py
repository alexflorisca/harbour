"""Reading the addresses in an email's headers, which whoever sent it can fill with anything."""

import email.utils
import re
from typing import Literal

MOST = 300_000


def getaddresses(values: list[str]) -> list[tuple[str, str]]:
    """The (name, address) pairs in some headers. None from one that can't be read, so that the email still shows."""
    try:
        return email.utils.getaddresses([str(v)[:MOST] for v in values])
    except (RecursionError, ValueError, IndexError):
        # Brackets inside brackets, over and over.
        return []


def parseaddr(value: str) -> tuple[str, str]:
    try:
        return email.utils.parseaddr(str(value)[:MOST])
    except (RecursionError, ValueError, IndexError):
        return "", ""


# ---------- whether an email is from whom it says ----------

# Words a sender chose can be in quotes or brackets.
MOST_CHECKS = 9000
_ASIDE = re.compile(r'"(?:[^"\\]|\\.)*"|\([^()]*\)')
_VERDICT = re.compile(r"\s*(dmarc|dkim|spf)\s*=\s*(\w{1,20})\b(.*)", re.IGNORECASE | re.DOTALL)
_WHOSE = {"dkim": re.compile(r"\bheader\.[di]=(\S+)", re.IGNORECASE), "spf": re.compile(r"\bsmtp\.mailfrom=(\S+)", re.IGNORECASE)}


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
        return "theirs"
    # Not every domain says what to check. Then it's signed by that domain, or came from its servers, or is somebody else's.
    if any(check != "dmarc" and result == "pass" and _related(whose, domain) for check, result, whose in found):
        return "theirs"
    return "forged" if any(check != "dmarc" and result not in ("none", "temperror") for check, result, _ in found) else "unknown"
