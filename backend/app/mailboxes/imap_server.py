"""Reaching a mailbox over IMAP and SMTP: which servers, the way in, and the few connections kept to each account.

Nothing is ever said to a server unencrypted, and its certificate is checked. The one exception is a mail app on this very
computer (Proton Bridge), which makes its own certificate: the person accepts that one, and only that one is taken.
Where Harbour is shared, only mail servers on the public internet are reached, and only on the ports mail uses, or anyone
invited could use it to look around its network.
"""

import base64
import contextlib
import hashlib
import hmac
import imaplib
import ipaddress
import json
import logging
import re
import smtplib
import socket
import ssl
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from imapclient import IMAPClient, SocketTimeout, exceptions, imap4, tls

from .. import accounts, public, tenant
from ..db import kv_get, kv_set
from ..importers import gdrive
from . import connected, patience
from .pace import someone_waits

log = logging.getLogger(__name__)
# It would write every command out. Nothing about anyone's mail belongs in a log.
logging.getLogger("imapclient").setLevel(logging.WARNING)

KIND = "im"
SETTINGS = "mail_server"
CONNECT, READ = 20, 90
# The longest one answer may take from start to end, and the most it may hold besides emails themselves.
LONGEST = 300
MOST_SAID = 40_000_000
# The numbers of every email in a folder come on one line, and Python gives up at a hundred thousand of them.
imaplib._MAXLINE = MOST_SAID  # type: ignore[attr-defined]
# Longer than this without a word, and a connection is tried before it's used.
QUIET = 15
# The most a server may send in one piece: an email with the largest files anyone allows.
LARGEST = 150_000_000
ENCRYPTED_FROM_THE_START = {993, 465}
SHARED_PORTS = {"imap": {993, 143}, "smtp": {465, 587}}
HOST = re.compile(r"(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,62})(?:\.[A-Za-z0-9-]{1,63})*|[0-9A-Fa-f:.]{2,45}")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
REFUSED = re.compile(r"\[(?:AUTHENTICATIONFAILED|AUTHORIZATIONFAILED|EXPIRED)\]", re.IGNORECASE)
BUSY = re.compile(r"\[(?:UNAVAILABLE|LIMIT|INUSE|SERVERBUG|THROTTLED|OVERQUOTA)\]|too many|temporar|try again|rate limit|"
                  r"unavailable|maximum number", re.IGNORECASE)
# So many refusals in a row that don't say why count as the password being wrong.
REFUSALS = 4
# Turned away, it isn't asked again for this many seconds, then this many, and so on. Too many tries get an account locked.
WAITS = (10, 40, 120, 300, 600)
# A server that takes only one connection now may take two later.
ALONE_FOR = 1800
# After it sent more than Harbour takes at once, less is asked for at a time for this long.
LESS_FOR = 3600


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    domains: tuple[str, ...]
    imap: str
    smtp: str
    smtp_port: int
    how: str
    """What the person has to do there first."""
    link: str = ""
    imap_port: int = 993
    own: tuple[str, str] | None = None
    """The servers for addresses on a domain of the person's own, where they are others."""


ZOHO = ("Turn on IMAP in Zoho Mail’s settings, which its free plan doesn’t allow, and check that these are the server names it "
        "shows: they depend on your plan and country.")

ICLOUD = ("icloud.com", "me.com", "mac.com")

PROVIDERS = [
    Provider("icloud", "iCloud", ICLOUD, "imap.mail.me.com", "smtp.mail.me.com", 587,
             "Make an app-specific password at account.apple.com, under Sign-In and Security, and paste it here.",
             "https://support.apple.com/102654"),
    Provider("fastmail", "Fastmail", ("fastmail.com", "fastmail.fm"), "imap.fastmail.com", "smtp.fastmail.com", 465,
             "Make an app password in Fastmail, under Settings, Privacy & Security, and paste it here. Its Basic plan "
             "doesn’t allow this.", "https://www.fastmail.com/help/clients/apppassword.html"),
    Provider("yahoo", "Yahoo", ("yahoo.com", "yahoo.co.uk", "yahoo.fr", "yahoo.de", "yahoo.it", "yahoo.es", "yahoo.ca",
                                "yahoo.co.in", "yahoo.com.au", "yahoo.com.br", "ymail.com", "rocketmail.com"),
             "imap.mail.yahoo.com", "smtp.mail.yahoo.com", 465,
             "Make an app password in your Yahoo account, under Security, and paste it here. Yahoo doesn’t offer it on "
             "every account.", "https://help.yahoo.com/kb/SLN15241.html"),
    Provider("aol", "AOL", ("aol.com", "aol.co.uk", "aim.com"), "imap.aol.com", "smtp.aol.com", 465,
             "Make an app password in your AOL account, under Security, and paste it here."),
    Provider("gmx", "GMX", ("gmx.com", "gmx.us"), "imap.gmx.com", "mail.gmx.com", 587,
             "Turn on POP3 and IMAP in GMX’s email settings first. GMX turns it off again if it isn’t used.",
             "https://support.gmx.com/pop-imap/toggle.html"),
    Provider("gmx-net", "GMX", ("gmx.net", "gmx.de", "gmx.at", "gmx.ch"), "imap.gmx.net", "mail.gmx.net", 587,
             "Turn on POP3 and IMAP in GMX’s email settings first. GMX turns it off again if it isn’t used."),
    Provider("zoho", "Zoho", ("zohomail.com", "zoho.com"), "imap.zoho.com", "smtp.zoho.com", 465, ZOHO,
             "https://www.zoho.com/mail/help/imap-access.html", own=("imappro.zoho.com", "smtppro.zoho.com")),
    Provider("zoho-eu", "Zoho", ("zohomail.eu", "zoho.eu"), "imap.zoho.eu", "smtp.zoho.eu", 465, ZOHO,
             "https://www.zoho.com/mail/help/imap-access.html", own=("imappro.zoho.eu", "smtppro.zoho.eu")),
    Provider("proton", "Proton", ("proton.me", "protonmail.com", "pm.me", "protonmail.ch"), "127.0.0.1", "127.0.0.1", 1025,
             "Install Proton Mail Bridge on the computer Harbour runs on, which needs a paid plan, and use the password "
             "Bridge shows.", "https://proton.me/mail/bridge", imap_port=1143),
]

# These are connected in their own way, which works better there than IMAP does.
ELSEWHERE = {
    "Google": re.compile(r"(?:^|[@.])(?:gmail|googlemail)\.com$", re.IGNORECASE),
    "Outlook": re.compile(r"(?:^|[@.])(?:outlook|hotmail|live|msn|passport)\.(?:com|[a-z]{2}|co\.[a-z]{2}|com\.[a-z]{2})$"
                          r"|(?:^|\.)(?:office365|office)\.com$", re.IGNORECASE),
}


class CantConnect(Exception):
    """Said in words for the person."""


class UnknownCertificate(CantConnect):
    """A mail app on this computer has a certificate of its own, which the person hasn't accepted yet."""

    def __init__(self, fingerprint: str) -> None:
        super().__init__("The mail app on this computer uses a certificate it made itself.")
        self.fingerprint = fingerprint


class Busy(gdrive.DriveError):
    """The server won't let Harbour in just now, which says nothing about the password."""


class Waiting(Busy):
    """It was busy a moment ago, and isn't asked again yet."""


TURNED_AWAY = "API 429: the server is turning Harbour away for now"


class Refused(gdrive.DriveError):
    """The server didn't accept the password."""

    def __init__(self, sure: bool = True) -> None:
        super().__init__("the password wasn't accepted")
        self.sure = sure
        """Whether it said that this was why."""


@dataclass
class Server:
    """One of an account's two servers."""

    host: str
    port: int
    user: str


@dataclass
class Way:
    """How an account is reached."""

    name: str
    imap: Server
    smtp: Server
    certificate: str | None = None
    """The one certificate the person accepted, for an app on this computer."""
    able: list[str] = field(default_factory=list)
    """What the server can do that Harbour needs to know of: MOVE, UIDPLUS."""

    def kept(self) -> str:
        return json.dumps({"name": self.name, "imap": vars(self.imap), "smtp": vars(self.smtp),
                           "certificate": self.certificate, "able": self.able})


def way() -> Way:
    """How the account in effect is reached."""
    kept = json.loads(kv_get(gdrive.key(SETTINGS)) or "null")
    if not kept:
        raise connected.signed_out("Your mail server")
    return Way(kept["name"], Server(**kept["imap"]), Server(**kept["smtp"]), kept.get("certificate"), kept.get("able") or [])


def checks_senders() -> bool:
    """Whether the first Authentication-Results in this account's mail is always the provider's own. The providers here
    write one on everything that comes in; a server that writes none leaves the sender's own as the first."""
    kept = json.loads(kv_get(gdrive.key(SETTINGS)) or "null") or {}
    host = (kept.get("imap") or {}).get("host", "").lower()
    return any(host in (p.imap, *(p.own or ())) for p in PROVIDERS if p.id != "proton")


def name() -> str:
    kept = json.loads(kv_get(gdrive.key(SETTINGS)) or "null") or {}
    return kept.get("name") or "Email"


# ---------- reaching a server ----------


def _addresses(host: str, port: int) -> list[str]:
    if accounts.enabled():
        return public.addresses(host, port)
    try:
        return list(dict.fromkeys(i[4][0] for i in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)))
    except UnicodeError as e:
        raise OSError(f"can't find {host}") from e


def _on_this_computer(host: str, port: int) -> bool:
    if accounts.enabled():
        return False
    try:
        return all(ipaddress.ip_address(a.partition("%")[0]).is_loopback for a in _addresses(host, port))
    except (OSError, ValueError):
        return False


def _reach(host: str, port: int, timeout: float | None) -> socket.socket:
    """A plain connection. The address checked is the one connected to, so asking for it twice can't give another."""
    failed: Exception = OSError(f"can't find {host}")
    for address in _addresses(host, port)[:4]:
        try:
            return socket.create_connection((address, port), timeout=timeout or CONNECT)
        except OSError as e:
            failed = e
    raise failed


class _Context(ssl.SSLContext):
    def wrap_socket(self, sock, *args, **kwargs):
        made = super().wrap_socket(sock, *args, **{**kwargs, "do_handshake_on_connect": False})
        try:
            with patience.within(2 * CONNECT, made):
                made.do_handshake()
        except BaseException:
            made.close()
            raise
        return made


def _trust(certificate: str | None) -> ssl.SSLContext:
    context = _Context(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    if certificate:
        # Checked against the one that was accepted, in `_check`, before anything is said.
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


def _fingerprint(sock) -> str:
    return hashlib.sha256(sock.getpeercert(binary_form=True) or b"").hexdigest()


def _check(sock, certificate: str | None) -> None:
    if certificate and not hmac.compare_digest(_fingerprint(sock), certificate):
        raise UnknownCertificate(_fingerprint(sock))


class _Careful:
    """Takes only so much of an answer, and waits only so long for it."""

    _left, _lines_left = LARGEST, MOST_SAID
    longest: float | None = None

    def open(self, *args, **kwargs):
        super().open(*args, **kwargs)  # type: ignore[misc]
        self._answer_due()

    def _answer_due(self) -> None:
        self._left, self._lines_left = LARGEST, MOST_SAID
        patience.start(id(self), self.longest or LONGEST, lambda: patience.hang_up(self.sock))  # type: ignore[attr-defined]

    def answered(self) -> None:
        """Nothing is being waited for."""
        patience.stop(id(self))

    def send(self, data) -> None:
        self._answer_due()
        super().send(data)  # type: ignore[misc]

    def read(self, size: int) -> bytes:
        self._left -= size
        if self._left < 0:
            _too_much()
            raise exceptions.IMAPClientAbortError("the server sent more than Harbour can take")
        return super().read(size)  # type: ignore[misc]

    def readline(self) -> bytes:
        line = super().readline()  # type: ignore[misc]
        self._lines_left -= len(line)
        if self._lines_left < 0:
            _too_much()
            raise exceptions.IMAPClientAbortError("the server said more than Harbour can take")
        return line

    def shutdown(self) -> None:
        self.answered()
        super().shutdown()  # type: ignore[misc]


def _too_much() -> None:
    """The connection is lost with this, so what was asked for can't be halved there and then: the next try asks for less."""
    kept = tenant.state("imap_less", dict)
    kept[gdrive.current()] = (min(_divided() * 5, 1000), time.monotonic() + LESS_FOR)


def _divided() -> int:
    by, until = tenant.state("imap_less", dict).get(gdrive.current(), (1, 0))
    return by if time.monotonic() < until else 1


def at_once(many: int) -> int:
    """How many emails to ask for in one go, where `many` is usual."""
    return max(1, many // _divided())


class _Encrypted(_Careful, tls.IMAP4_TLS):
    def __init__(self, server: Server, certificate: str | None) -> None:
        self._certificate = certificate
        super().__init__(server.host, server.port, _trust(certificate), CONNECT)

    def _create_socket(self, timeout=None):
        sock = tls.wrap_socket(_reach(self.host, self.port, timeout or CONNECT), self.ssl_context, self.host)
        _check(sock, self._certificate)
        return sock


class _ToEncrypt(_Careful, imap4.IMAP4WithTimeout):
    """Plain until STARTTLS, which comes before anything else is said."""

    def _create_socket(self, timeout=None):
        return _reach(self.host, self.port, timeout or CONNECT)


class _Client(IMAPClient):
    def __init__(self, server: Server, certificate: str | None) -> None:
        self._server, self._certificate = server, certificate
        at_once = server.port in ENCRYPTED_FROM_THE_START
        super().__init__(server.host, server.port, ssl=at_once, timeout=SocketTimeout(CONNECT, READ))
        # Dates with their time zone.
        self.normalise_times = False
        self._imap.debug = 0
        if not at_once:
            try:
                self.starttls(_trust(certificate))
                _check(self._imap.sock, certificate)
            except BaseException:
                drop(self)
                raise

    def rest(self) -> None:
        self._imap.answered()

    def fetch(self, *args, **kwargs):
        try:
            return super().fetch(*args, **kwargs)
        except RecursionError as e:
            # An email of parts inside parts, over and over. Taken as one the server can't give, it doesn't stop the rest.
            raise exceptions.IMAPClientError("an answer that can't be read") from e

    @contextmanager
    def patiently(self, size: int) -> Iterator[None]:
        """Time enough to send something this large on a slow line."""
        seconds = size / 30_000
        self._imap.longest = max(LONGEST, seconds + READ)
        self._imap.sock.settimeout(max(READ, seconds))
        try:
            yield
        finally:
            self._imap.longest = None
            with contextlib.suppress(OSError, AttributeError):
                self._imap.sock.settimeout(READ)

    def _create_IMAP4(self):
        if self.ssl:
            return _Encrypted(self._server, self._certificate)
        return _ToEncrypt(self._server.host, self._server.port, CONNECT)


def drop(client: IMAPClient) -> None:
    """Close a connection, whatever state it is in."""
    with contextlib.suppress(Exception):
        client.shutdown()


def _sign_in_to_read(server: Server, password: str, certificate: str | None) -> _Client:
    client = _Client(server, certificate)
    try:
        try:
            if password.isascii() and re.fullmatch(r"[A-Za-z0-9@._+=-]+", server.user):
                client.login(server.user, password)
            else:
                client.plain_login(server.user, password)
        except exceptions.IMAPClientAbortError:
            raise
        except exceptions.IMAPClientError as e:
            # Its own words go no further: some servers repeat what they were sent, and that was the password.
            said = _words(e)
            if BUSY.search(said) and not REFUSED.search(said):
                raise Busy(TURNED_AWAY) from None
            raise Refused(sure=bool(REFUSED.search(said))) from None
        # Asked again now, as a server may say more once it knows who is asking.
        client.capabilities()
        client.rest()
        return client
    except BaseException:
        drop(client)
        raise


def _words(e: BaseException) -> str:
    """What a server said, on one line and without the wrapping Python gives it."""
    said = str(e)
    if m := re.search(r"b(['\"])(.*)\1", said, re.DOTALL):
        said = m[2]
    return re.sub(r"\s+", " ", said).strip()[:300]


class _Few:
    """The lines of one answer, up to a point."""

    def __init__(self, file) -> None:
        self.file, self.left = file, 0

    def readline(self, size: int = -1) -> bytes:
        line = self.file.readline(size)
        self.left -= len(line)
        if self.left < 0:
            raise OSError("the server said more than Harbour can take")
        return line

    def close(self) -> None:
        self.file.close()


class _Brief:
    """As with reading, an answer may only take so long and be so long."""

    def getreply(self):
        if self.file is None:
            self.file = _Few(self.sock.makefile("rb"))
        self.file.left = 200_000
        with patience.within(2 * READ, self.sock):
            return super().getreply()  # type: ignore[misc]


class _Smtp(_Brief, smtplib.SMTP):
    def _get_socket(self, host, port, timeout):
        return _reach(host, port, timeout)


class _SmtpEncrypted(_Brief, smtplib.SMTP_SSL):
    def _get_socket(self, host, port, timeout):
        return self.context.wrap_socket(_reach(host, port, timeout), server_hostname=self._host)


def sign_in_to_send(server: Server, password: str, certificate: str | None) -> smtplib.SMTP:
    """A connection ready to take an email. Raises Refused, Busy, OSError or an smtplib error."""
    here = "[127.0.0.1]"  # What this computer is called is nobody's business.
    if server.port in ENCRYPTED_FROM_THE_START:
        smtp: smtplib.SMTP = _SmtpEncrypted(server.host, server.port, here, timeout=CONNECT, context=_trust(certificate))
    else:
        smtp = _Smtp(server.host, server.port, here, timeout=CONNECT)
    try:
        if server.port not in ENCRYPTED_FROM_THE_START:
            # Raises when the server doesn't offer it: nothing is sent in the open.
            smtp.starttls(context=_trust(certificate))
        _check(smtp.sock, certificate)
        smtp.sock.settimeout(READ)
        smtp.ehlo()
        try:
            if "PLAIN" not in smtp.esmtp_features.get("auth", "").upper().split() and (server.user + password).isascii():
                smtp.login(server.user, password)
            else:
                # Once: smtplib would try a wrong password again in each way there is, and too many tries locks an account.
                said = base64.b64encode(f"\0{server.user}\0{password}".encode()).decode()
                code, reply = smtp.docmd("AUTH", f"PLAIN {said}")
                if code not in (235, 503):
                    raise smtplib.SMTPAuthenticationError(code, reply)
        except smtplib.SMTPAuthenticationError as e:
            # As above, its words stay here.
            said = (e.smtp_error if isinstance(e.smtp_error, bytes) else str(e.smtp_error).encode()).decode("utf-8", "replace")
            if e.smtp_code // 100 == 4 or (BUSY.search(said) and e.smtp_code != 535):
                raise Busy(TURNED_AWAY) from None
            raise Refused from None
        return smtp
    except BaseException:
        smtp.close()
        raise


# ---------- connecting an account ----------


def sort_out(address: str, provider: str | None, imap: tuple[str, int] | None, smtp: tuple[str, int] | None,
             user: str | None) -> Way:
    """The servers for an address: those typed, else its provider's. Raises CantConnect."""
    domain = address.rpartition("@")[2].lower()
    known = next((p for p in PROVIDERS if p.id == provider), None) or next((p for p in PROVIDERS if domain in p.domains), None)
    if not (imap and smtp) and not known:
        raise CantConnect("Harbour doesn’t know this provider’s servers. Fill in the server names, which its help pages list.")
    if known:
        names = known.own if known.own and domain not in known.domains else (known.imap, known.smtp)
        imap = imap or (names[0], known.imap_port)
        smtp = smtp or (names[1], known.smtp_port)
        if known.id == "icloud" and not (user or "").strip() and domain not in ICLOUD:
            raise CantConnect("iCloud signs you in by your iCloud address. Type that as the user name.")
    assert imap and smtp
    for whose, pattern in ELSEWHERE.items():
        if pattern.search(address) or pattern.search(imap[0]) or pattern.search(smtp[0]):
            raise CantConnect(f"Connect this one with “{'Google' if whose == 'Google' else 'Outlook'}” instead: more of Harbour "
                              "works with it that way.")
    for kind, (host, port) in (("imap", imap), ("smtp", smtp)):
        if not HOST.fullmatch(host):
            raise CantConnect(f"“{host}” isn’t a server name. It looks like {kind}.example.com.")
        if accounts.enabled() and port not in SHARED_PORTS[kind]:
            allowed = " or ".join(map(str, sorted(SHARED_PORTS[kind])))
            raise CantConnect(f"The {'reading' if kind == 'imap' else 'sending'} server’s port has to be {allowed}.")
    who = (user or "").strip() or address
    if CONTROL.search(who) or CONTROL.search(address):
        raise CantConnect("That address has something in it that can’t be typed.")
    return Way(known.name if known else domain, Server(imap[0], imap[1], who), Server(smtp[0], smtp[1], who))


def _why_not(e: Exception, server: Server) -> str:
    """Why a server couldn't be used, for after "Reading didn’t work: "."""
    if isinstance(e, Refused):
        return "it didn’t accept the password. Most providers want an app password here, not your usual one"
    if isinstance(e, Busy):
        return "it is turning everyone away just now. Try again in a few minutes"
    if isinstance(e, public.NotPublic):
        return f"{server.host} isn’t a mail server on the public internet"
    if isinstance(e, ssl.SSLCertVerificationError):
        return f"{server.host} couldn’t prove it is who it says, so nothing was sent to it"
    if isinstance(e, (exceptions.CapabilityError, smtplib.SMTPNotSupportedError)):
        return f"{server.host} doesn’t offer a safe way in on port {server.port}"
    if isinstance(e, ssl.SSLError):
        return f"{server.host} doesn’t answer safely on port {server.port}"
    return f"{server.host} isn’t answering on port {server.port}"


FAILURES = (OSError, exceptions.IMAPClientError, smtplib.SMTPException, Refused, Busy, public.NotPublic)


def _made_itself(e: Exception, server: Server) -> str | None:
    """The fingerprint of the certificate that an app on this computer made for itself, when that is all that's wrong."""
    if not isinstance(e, ssl.SSLCertVerificationError) or not _on_this_computer(server.host, server.port):
        return None
    # Any will do for the asking: it is compared as soon as it's seen, and nothing is said.
    try:
        drop(_Client(server, "-"))
    except UnknownCertificate as unknown:
        return unknown.fingerprint
    except FAILURES:
        pass
    return None


def try_out(way: Way, password: str) -> _Client:
    """Sign in to read and to send, without reading or sending anything. Fills in what the server can do. Returns the
    connection to read with. Raises CantConnect, saying which of the two failed."""
    if not password or CONTROL.search(password):
        raise CantConnect("Type the password, without line breaks.")
    if way.certificate and not (_on_this_computer(way.imap.host, way.imap.port) and _on_this_computer(way.smtp.host, way.smtp.port)):
        raise CantConnect("Only an app on this computer can use a certificate of its own.")
    try:
        client = _sign_in_to_read(way.imap, password, way.certificate)
    except Refused as e:
        # Apple wants the part before the @ for reading, on some accounts. Before any other @ it may be someone else's.
        short, _, domain = way.imap.user.partition("@")
        if way.imap.host != "imap.mail.me.com" or domain.lower() not in ICLOUD:
            raise CantConnect(f"Reading didn’t work: {_why_not(e, way.imap)}.") from e
        try:
            client = _sign_in_to_read(Server(way.imap.host, way.imap.port, short), password, way.certificate)
        except FAILURES as again:
            raise CantConnect(f"Reading didn’t work: {_why_not(again, way.imap)}.") from again
        way.imap.user = short
    except FAILURES as e:
        if made := _made_itself(e, way.imap):
            raise UnknownCertificate(made) from e
        raise CantConnect(f"Reading didn’t work: {_why_not(e, way.imap)}.") from e
    try:
        if client.has_capability("X-GM-EXT-1"):
            raise CantConnect("This is a Google mailbox. Connect it with “Google” instead: more of Harbour works with it that way.")
        way.able = _able(client)
        try:
            sign_in_to_send(way.smtp, password, way.certificate).close()
        except UnknownCertificate as e:
            raise CantConnect("Sending didn’t work: the app on this computer uses another certificate for it.") from e
        except FAILURES as e:
            raise CantConnect(f"Reading works, but sending didn’t: {_why_not(e, way.smtp)}.") from e
        return client
    except BaseException:
        drop(client)
        raise


def _able(client: _Client) -> list[str]:
    return [c for c in ("MOVE", "UIDPLUS") if client.has_capability(c)]


# ---------- the connections ----------


class Session:
    """A connection to the mailbox, in use by one thread."""

    def __init__(self, client: _Client, way: Way) -> None:
        self.client, self.name, self.able = client, way.name, set(way.able)
        self.used = time.monotonic()
        self.broken = False
        """Not to be used again."""
        self.tracks = client.has_capability("CONDSTORE")
        if self.tracks and client.has_capability("ENABLE"):
            with contextlib.suppress(exceptions.IMAPClientError):
                client.enable("CONDSTORE")

    def alive(self) -> bool:
        if time.monotonic() - self.used < QUIET:
            return True
        try:
            self.client.noop()
            self.client.rest()
            return True
        except (OSError, exceptions.IMAPClientError):
            return False


class _Lane:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.session: Session | None = None

    def close(self) -> None:
        had, self.session = self.session, None
        if had:
            drop(had.client)


class _Lanes:
    """The connections of one account. Providers allow few, so there are two: one is kept from the background's long
    reading, for whoever is waiting."""

    def __init__(self) -> None:
        self.quick, self.long = _Lane(), _Lane()
        self.alone_until = 0.0
        self.refusals = 0
        self.turned_away = 0
        self.wait_until = 0.0
        """Signing in isn't tried again before."""
        self.closed = False

    @property
    def alone(self) -> bool:
        """The server allows only one."""
        return time.monotonic() < self.alone_until

    def wait(self) -> None:
        self.wait_until = time.monotonic() + WAITS[min(self.turned_away, len(WAITS) - 1)]
        self.turned_away += 1

    def take(self) -> _Lane:
        """A lane, held."""
        order = [self.quick] if self.alone else [self.quick, self.long] if someone_waits() else [self.long, self.quick]
        for lane in order:
            if lane.lock.acquire(blocking=False):
                return lane
        if not order[0].lock.acquire(timeout=120):
            raise gdrive.DriveError(f"{name()} API 503: Harbour is busy reading this mailbox. Try again in a moment")
        return order[0]


_lanes_lock = threading.Lock()


def _lanes() -> _Lanes:
    with _lanes_lock:
        return tenant.state("imap_lanes", dict).setdefault(gdrive.current(), _Lanes())


def forget() -> None:
    """Close the connections of the account in effect."""
    with _lanes_lock:
        lanes = tenant.state("imap_lanes", dict).pop(gdrive.current(), None)
    if not lanes:
        return
    lanes.closed = True
    for lane in (lanes.quick, lanes.long):
        # One in use is closed by whoever is using it.
        if lane.lock.acquire(blocking=False):
            try:
                lane.close()
            finally:
                lane.lock.release()


def password() -> str:
    kept = connected.secret().get("password")
    if not kept:
        raise connected.signed_out(name())
    return kept


def _open(lanes: _Lanes) -> Session:
    if said := gdrive.last_error():
        # Refused before. Trying the same password over and over gets an account locked.
        raise connected.SignedOut(said)
    how = way()
    if time.monotonic() < lanes.wait_until:
        raise Waiting(f"{how.name} API 429: it turned Harbour away a moment ago")
    try:
        client = _sign_in_to_read(how.imap, password(), how.certificate)
    except Refused as e:
        raise refused(how.name, e.sure, lanes) from None
    except Busy as e:
        raise Busy(f"{how.name} {e}") from None
    lanes.refusals = lanes.turned_away = 0
    if (able := _able(client)) != how.able:
        how.able = able
        kv_set(gdrive.key(SETTINGS), how.kept())
    return Session(client, how)


def refused(who: str, sure: bool, lanes: _Lanes | None = None) -> gdrive.DriveError:
    """What to raise when a server refuses the password. Some say no when they are only busy, so one that doesn't give
    that as the reason is believed the third time."""
    lanes = lanes or _lanes()
    lanes.refusals += 1
    if sure or lanes.refusals >= REFUSALS:
        log.info("imap: a server refused a saved password")
        return connected.signed_out(who)
    return Busy(f"{who} API 503: it didn't let Harbour in just now")


@contextmanager
def session() -> Iterator[Session]:
    """A connection to the mailbox of the account in effect. Not to be asked for again by whoever holds one. What goes
    wrong is raised as a DriveError in the mailbox's name."""
    lanes = _lanes()
    lane = lanes.take()
    try:
        if lane.session and not lane.session.alive():
            lane.close()
        if not lane.session:
            try:
                lane.session = _open(lanes)
            except Waiting:
                raise
            except Busy:
                other = lanes.quick if lane is lanes.long else lanes.long
                if lanes.alone or not other.session:
                    lanes.wait()
                    raise
                # One connection is all it allows. Both are let go, and the next to ask gets the one.
                lanes.alone_until = time.monotonic() + ALONE_FOR
                if lane is lanes.long:
                    raise
                if other.lock.acquire(timeout=30):
                    try:
                        other.close()
                    finally:
                        other.lock.release()
                lane.session = _open(lanes)
        s = lane.session
        try:
            try:
                yield s
            finally:
                s.client.rest()
        except gdrive.DriveError:
            raise
        except exceptions.IMAPClientAbortError:
            lane.close()
            raise
        except exceptions.ProtocolError:
            lane.close()
            raise
        except exceptions.IMAPClientError:
            # The server said no, and is ready for the next thing.
            raise
        except BaseException:
            # Perhaps half way through an answer.
            lane.close()
            raise
        finally:
            s.used = time.monotonic()
            if lanes.closed or s.broken:
                lane.close()
    except (gdrive.DriveError, GeneratorExit):
        raise
    except (OSError, exceptions.IMAPClientError, public.NotPublic, UnknownCertificate) as e:
        raise trouble(e, name()) from e
    finally:
        lane.lock.release()


NOT_THERE = re.compile(r"\[(?:TRYCREATE|NONEXISTENT)\]|(?:mailbox|folder) (?:doesn'?t|does not) exist|no such mailbox|"
                       r"unknown mailbox", re.IGNORECASE)


class FolderGone(gdrive.DriveError):
    """The folder isn't there any more."""


def trouble(e: BaseException, who: str) -> gdrive.DriveError:
    if isinstance(e, UnknownCertificate):
        return gdrive.DriveError(f"{who} API 403: its certificate has changed. Connect it again in Settings if you expected that")
    if isinstance(e, (OSError, public.NotPublic, exceptions.IMAPClientAbortError)):
        return gdrive.DriveError(f"{who} API 503: couldn't be reached")
    said = _words(e)
    if NOT_THERE.search(said):
        return FolderGone(f"{who} API 404: That folder isn't there any more")
    if BUSY.search(said) and "OVERQUOTA" not in said.upper():
        return Busy(f"{who} API 429: {said}")
    return gdrive.DriveError(f"{who} API 400: {said}")


def works_again() -> bool:
    """Whether the server takes the saved password of an account it had refused after all. Unmarks the account if so."""
    try:
        how = way()
        drop(_sign_in_to_read(how.imap, password(), how.certificate))
    except (*FAILURES, gdrive.DriveError, UnknownCertificate):
        return False
    lanes = _lanes()
    lanes.refusals = lanes.turned_away = 0
    lanes.wait_until = 0.0
    kv_set(gdrive.key("gdrive_error"), None)
    return True
