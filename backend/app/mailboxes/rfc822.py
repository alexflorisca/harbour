"""An email as mail servers keep it, turned into the shape Harbour reads (see `base`).

Everything here was written by whoever sent the email, so nothing in it is trusted to be well made.
"""

import base64
import binascii
import codecs
import contextlib
import hashlib
import quopri
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy
from email.errors import HeaderParseError
from email.header import decode_header
from email.message import Message
from email.utils import parsedate_to_datetime
from urllib.parse import unquote

from ..addresses import getaddresses
from .base import readable

PEOPLE = {"from", "to", "cc", "bcc", "reply-to", "sender"}
# What says which email this is. The same whichever folder it is in, and different for two that say the same thing.
TELLING = ("message-id", "date", "from", "subject")
# Read of each email to know it by and to file it, without reading the rest.
KNOWN_BY = "MESSAGE-ID DATE FROM SUBJECT RECEIVED REFERENCES IN-REPLY-TO TO CC CONTENT-TYPE"
MOST_HEADERS = 300
MAX_HEADER = 10_000
MOST_PARTS = 300
DEEPEST = 20
# More text than this in one part isn't read.
MOST_TEXT = 2_000_000
HEADER = re.compile(r"([!-9;-~]{1,200})[ \t]*:")
ENCODED = re.compile(r"=\?[^?\s]{1,60}\?[bqBQ]\?[^?\s]{0,2000}\?=")
# Whatever some reader takes for the end of a line, with the rest of what isn't writing.
BREAKS = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029]+")
# What a charset really is, where most senders use more letters than the one they name has. As browsers do.
CHARSETS = {
    "gb2312": "gb18030", "gb_2312-80": "gb18030", "gbk": "gb18030", "x-gbk": "gb18030", "shift_jis": "cp932", "shift-jis": "cp932",
    "x-sjis": "cp932", "sjis": "cp932", "ms_kanji": "cp932", "windows-31j": "cp932", "ks_c_5601-1987": "cp949", "ks_c_5601-1989": "cp949",
    "euc-kr": "cp949", "ksc5601": "cp949", "korean": "cp949", "big5": "big5hkscs", "iso-8859-1": "cp1252", "latin1": "cp1252",
    "iso-8859-9": "cp1254", "iso-8859-11": "cp874", "tis-620": "cp874", "iso-8859-8-i": "iso-8859-8", "iso-8859-8-e": "iso-8859-8",
    "iso-8859-6-i": "iso-8859-6", "iso-8859-6-e": "iso-8859-6",
}
# These aren't what anyone writes in.
NOT_WRITING = {"punycode", "idna", "unicode-escape", "raw-unicode-escape", "undefined", "mbcs", "oem"}
MESSAGE_ID = re.compile(r"<([^<>\s]{1,500})>")


# ---------- headers ----------


def headers_of(content: bytes) -> list[tuple[str, str]]:
    """The headers as they were sent, each on one line. A line that isn't one is passed over: Python's own reader takes it
    for the end of them, and old mail has some."""
    found: list[tuple[str, list[str]]] = []
    ours = False
    for line in content.decode("utf-8", "replace").split("\n"):
        line = line.rstrip("\r")
        if not line:
            if found:
                break
        elif line[0] in " \t":
            if ours:
                found[-1][1].append(line.strip())
        elif ours := bool(m := HEADER.match(line)):
            found.append((m[1], [line[m.end():].strip()]))
    return [(name, " ".join(v for v in value if v)) for name, value in found]


def unchecked(headers: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Without what is said of checks on the sender, unless the mailbox's own server says it: what it writes goes on top,
    and the line saying it took the email in is beneath that only when it wrote both."""
    came = next((n for n, (k, _) in enumerate(headers) if k.lower() == "received"), 0)
    return [(k, v) for n, (k, v) in enumerate(headers) if n < came or k.lower() != "authentication-results"]


def first(headers: list[tuple[str, str]], name: str) -> str:
    return next((v for k, v in headers if k.lower() == name), "")


def words(value: str) -> str:
    """A header's text, whatever letters it was written in, on one line."""
    value = value[:MAX_HEADER]
    if "=?" in value:
        try:
            value = _unpacked(value)
        except (LookupError, ValueError, HeaderParseError, binascii.Error):
            # One word that can't be read leaves the others.
            value = ENCODED.sub(_one_word, value)
    return BREAKS.sub(" ", readable(value))


def _unpacked(value: str) -> str:
    return "".join(said if isinstance(said, str) else said.decode("raw-unicode-escape", "replace") if charset is None
                   else in_utf8(said, charset).decode("utf-8", "replace") for said, charset in decode_header(value))


def _one_word(found: re.Match) -> str:
    try:
        return _unpacked(found[0])
    except (LookupError, ValueError, HeaderParseError, binascii.Error):
        return found[0]


def person(name: str, address: str) -> str:
    """Someone in a header, whose name can't be taken for an address."""
    address = re.sub(r"[\s<>]+", "", readable(address)[:300])
    name = re.sub(r"[\x00-\x1f]+", " ", readable(name)[:300]).strip()
    if not name or name == address:
        return address
    name = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{name}" <{address}>'


def people(value: str) -> str:
    """The people in a header. Taken apart before their names are read, so a name can't add anyone."""
    return ", ".join(person(words(name), address) for name, address in getaddresses([value]) if address)


def shown(headers: list[tuple[str, str]]) -> list[dict]:
    return [{"name": k, "value": people(v) if k.lower() in PEOPLE else words(v)} for k, v in headers[:MOST_HEADERS]]


def _squeezed(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def identity(headers: list[tuple[str, str]]) -> str:
    """What tells an email from every other: its own headers and the last server to handle it on its way here. A copy
    in another folder has the same; an email made to look like it, or the same one delivered twice, hasn't."""
    said = [_squeezed(first(headers, name)) for name in (*TELLING, "received")]
    return hashlib.sha256("\0".join(said).encode("utf-8", "replace")).hexdigest()


def message_ids(value: str) -> list[str]:
    return MESSAGE_ID.findall(value[:50_000])


def _date(value: str) -> datetime | None:
    try:
        at = parsedate_to_datetime(value.strip())
        at = at if at.tzinfo else at.replace(tzinfo=UTC)
        return at if 1970 < at.year < 3000 else None
    except (ValueError, TypeError, IndexError, OverflowError):
        return None


def arrived(headers: list[tuple[str, str]], kept: datetime | None) -> int:
    """When an email came, in seconds. The mailbox's own word for it is when it was `kept` there, which for one moved from
    another provider is the day of the move; the last server on its way says better."""
    said = _date(first(headers, "received").rpartition(";")[2]) or _date(first(headers, "date"))
    if kept and kept.tzinfo is None:
        kept = kept.replace(tzinfo=UTC)
    if said and (not kept or said < kept + timedelta(days=1)):
        return max(0, int(said.timestamp()))
    return max(0, int(kept.timestamp())) if kept else 0


# ---------- text ----------


def decoded(content: bytes, encoding: str) -> bytes:
    """A part's content as it was before it was packed for sending. Part of it does, where only the start was read."""
    encoding = encoding.lower()
    if encoding == "base64":
        packed = re.sub(rb"[^A-Za-z0-9+/]", b"", content)
        try:
            return base64.b64decode(packed + b"=" * (-len(packed) % 4) if len(packed) % 4 != 1 else packed[:-1])
        except binascii.Error:
            return content
    return quopri.decodestring(content) if encoding == "quoted-printable" else content


def _read_as(content: bytes, charset: str, errors: str = "strict") -> str:
    """Without the last letter where only half of it is there, as only the start of a long text is read."""
    return codecs.getincrementaldecoder(charset)(errors).decode(content)


def _writing(charset: str) -> str | None:
    """Python's name for a charset, if it has one."""
    named = charset.strip().strip("'\"").lower()
    try:
        found = codecs.lookup(CHARSETS.get(named, named))
    except (LookupError, ValueError):
        return None
    return found.name if found._is_text_encoding and found.name.replace("_", "-") not in NOT_WRITING else None


def in_utf8(content: bytes, charset: str) -> bytes:
    said = _writing(charset or "utf-8")
    for one in dict.fromkeys(filter(None, (said, "utf-8"))):
        with contextlib.suppress(ValueError):
            text = _read_as(content, one)
            if one == "utf-8" and text.isascii() and len(text) < len(content):
                # The only letter that isn't plain is the last one: rather an old é than half of something.
                break
            return text.encode("utf-8", "replace")
    if said and said != "utf-8" and said != "ascii":
        return _read_as(content, said, "replace").encode("utf-8", "replace")
    # A letter or two broken on the way, or old mail that doesn't say what it is written in.
    text = _read_as(content, "utf-8", "replace")
    odd, letters = text.count("\ufffd"), sum(c > "\x7f" for c in text)
    if not letters or odd * 2 > letters:
        text = content.decode("cp1252", "replace")
    return text.encode("utf-8", "replace")


def data(content: bytes) -> dict:
    return {"size": len(content), "data": base64.urlsafe_b64encode(content).decode()}


# ---------- parts ----------


@dataclass
class Part:
    """A part of an email, by its number there ("1.2")."""

    number: str
    mime: str
    params: dict[str, str] = field(default_factory=dict)
    cid: str = ""
    encoding: str = "7bit"
    size: int = 0
    disposition: str = ""
    filename: str = ""
    children: list["Part"] = field(default_factory=list)
    content: bytes | None = None
    """What it holds, once read."""

    @property
    def is_text(self) -> bool:
        """Whether it is the email's own words, or an invitation, and not a file sent with it."""
        if self.children or self.disposition == "attachment":
            return False
        if self.mime == "text/calendar":
            return self.size <= MOST_TEXT
        return self.mime in ("text/plain", "text/html") and not self.filename

    def every(self) -> Iterator["Part"]:
        yield self
        for child in self.children:
            yield from child.every()

    def in_shape(self) -> dict:
        made: dict = {"partId": self.number, "mimeType": self.mime, "filename": self.filename, "headers": [], "body": {"size": 0}}
        if self.children:
            return {**made, "partId": "", "parts": [c.in_shape() for c in self.children]}
        if self.disposition:
            made["headers"].append({"name": "Content-Disposition", "value": self.disposition})
        if self.cid:
            made["headers"].append({"name": "Content-ID", "value": self.cid})
        if self.is_text or self.content is not None:
            content = decoded(self.content or b"", self.encoding)
            made["body"] = data(in_utf8(content, self.params.get("charset", "")) if self.is_text else content)
        else:
            # Three letters for every four, once unpacked.
            size = self.size * 3 // 4 if self.encoding.lower() == "base64" else self.size
            made["body"] = {"size": size, "attachmentId": f"{self.encoding.lower()}:{self.number}"}
        return made


def _text(value) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return re.sub(r"[\x00-\x1f]+", " ", str(value or ""))


def _pairs(value) -> dict[str, str]:
    if not isinstance(value, (tuple, list)):
        return {}
    found = [_text(v) for v in value]
    return {k.lower(): v for k, v in zip(found[::2], found[1::2])}


def _name(*of: dict[str, str]) -> str:
    """A file's name, from what is said of the part. Long ones and those in other letters are written in several ways."""
    for params in of:
        for key in ("filename", "name"):
            if value := params.get(key):
                return words(value)[:300]
            if value := params.get(f"{key}*"):
                charset, _, rest = value.partition("'")
                return _text(_percent(rest.partition("'")[2], charset))[:300]
            pieces = sorted((int(m[1]), v, bool(m[2])) for k, v in params.items() if (m := re.fullmatch(rf"{key}\*(\d{{1,3}})(\*?)", k)))
            if pieces:
                whole = "".join(v for _, v, _ in pieces)
                if pieces[0][2]:
                    charset, _, rest = whole.partition("'")
                    whole = _percent(rest.partition("'")[2], charset)
                return _text(whole)[:300]
    return ""


def _percent(value: str, charset: str) -> str:
    try:
        return unquote(value, encoding=charset or "utf-8", errors="replace")
    except LookupError:
        return unquote(value)


def _file_name(mime: str, name: str) -> str:
    if mime == "message/rfc822":
        name = name or "Email"
        return name if name.lower().endswith(".eml") else f"{name}.eml"
    return name


def from_structure(told, number: str = "", depth: int = 0) -> Part:
    """An email's parts, from what the server says of them (BODYSTRUCTURE)."""
    if isinstance(told[0], (tuple, list)):
        inside = told[0]
        kind = _text(told[1] if len(told) > 1 and isinstance(told[1], bytes) else b"mixed").lower()
        children = [] if depth > DEEPEST else [
            from_structure(t, f"{number}.{n}" if number else str(n), depth + 1) for n, t in enumerate(inside[:MOST_PARTS], 1)]
        return Part(number, f"multipart/{kind}", children=children)
    main, sub = _text(told[0]).lower(), _text(told[1]).lower()
    mime = f"{main}/{sub}"
    params = _pairs(told[2] if len(told) > 2 else None)
    # What comes after depends on the kind of part: a text has its lines, an email in an email what that one is.
    after = 8 if main == "text" else 10 if mime == "message/rfc822" else 7
    disposition, about = "", {}
    said = told[after + 1] if len(told) > after + 1 else None
    if isinstance(said, (tuple, list)) and said and isinstance(said[0], bytes):
        disposition = _text(said[0]).lower()
        about = _pairs(said[1] if len(said) > 1 else None)
    size = told[6] if len(told) > 6 and isinstance(told[6], int) else 0
    return Part(number or "1", mime, params, _text(told[3] if len(told) > 3 else ""), _text(told[5] if len(told) > 5 else "") or "7bit",
                size, "attachment" if disposition == "attachment" else "inline" if disposition == "inline" else "",
                _file_name(mime, _name(about, params)))


class _Bounded(policy.Compat32):
    """What says how a part is made, no longer than anyone needs: Python goes over all of it again for each thing in it."""

    def header_source_parse(self, sourcelines):
        name, value = super().header_source_parse(sourcelines)
        return name, value[:MAX_HEADER] if name.lower().startswith("content-") else value


def from_whole(content: bytes) -> tuple[bytes, Part]:
    """A whole email's headers and its parts, for a server that can't say what the parts are."""
    header = re.split(rb"\r?\n\r?\n", content, maxsplit=1)[0]
    try:
        return header, _taken_apart(message_from_bytes(content, policy=_Bounded()))
    except (RecursionError, ValueError, LookupError):
        # Parts inside parts, over and over. It's shown by its headers, and says so.
        return header, Part("1", "text/plain", encoding="8bit", content=b"[This email is made in a way Harbour can't read.]")


def _taken_apart(message: Message, number: str = "", depth: int = 0) -> Part:
    mime = message.get_content_type()
    if message.is_multipart() and mime.startswith("multipart/") and depth <= DEEPEST:
        inside = message.get_payload()[:MOST_PARTS]
        return Part(number, mime, children=[_taken_apart(m, f"{number}.{n}" if number else str(n), depth + 1)
                                            for n, m in enumerate(inside, 1)])
    if message.is_multipart():
        inner = message.get_payload()
        content = inner[0].as_bytes() if inner else b""
    else:
        content = message.get_payload(decode=True) or b""
    disposition = message.get_content_disposition() or ""
    return Part(number or "1", mime, {"charset": message.get_content_charset() or ""}, _text(message.get("Content-ID")), "8bit",
                len(content), disposition if disposition in ("attachment", "inline") else "",
                _file_name(mime, words(_text(message.get_filename()))[:300]), content=content)
