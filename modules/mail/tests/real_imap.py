"""A real mail server to test against (Dovecot, on this computer), with a small one to send through beside it.

Dovecot can say it lacks what it has, which is how servers without MOVE, UIDPLUS or CONDSTORE are tried.
"""

import base64
import contextlib
import getpass
import os
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from imapclient import IMAPClient

DOVECOT = shutil.which("dovecot") or ("/usr/sbin/dovecot" if Path("/usr/sbin/dovecot").exists() else None)
PASSWORD = "app-pass-word"
EVERYTHING = "IMAP4rev1 LITERAL+ SASL-IR ID ENABLE IDLE NAMESPACE UIDPLUS UNSELECT CONDSTORE QRESYNC MOVE SPECIAL-USE ESEARCH AUTH=PLAIN"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def certificates(folder: Path) -> None:
    """One authority, and a certificate it gives to localhost."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    now = datetime.now(UTC)
    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test authority")])

    def usage(ca: bool) -> x509.KeyUsage:
        return x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False, data_encipherment=False,
                             key_agreement=False, key_cert_sign=ca, crl_sign=ca, encipher_only=False, decipher_only=False)

    def made(name, public, ca: bool):
        built = (x509.CertificateBuilder().subject_name(name).issuer_name(ca_name).public_key(public)
                 .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=30))
                 .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True).add_extension(usage(ca), critical=True)
                 .add_extension(x509.SubjectKeyIdentifier.from_public_key(public), critical=False)
                 .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False))
        if not ca:
            built = built.add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        return built.sign(ca_key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)

    (folder / "ca.pem").write_bytes(made(ca_name, ca_key.public_key(), True))
    (folder / "cert.pem").write_bytes(made(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]), key.public_key(), False))
    (folder / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))


class Dovecot:
    def __init__(self, capability: str = EVERYTHING) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="hbimap", dir="/tmp"))
        self.port = free_port()
        certificates(self.base)
        root = os.getuid() == 0
        me = "nobody" if root else getpass.getuser()
        mail = self.base / "mail"
        mail.mkdir()
        if root:
            self.base.chmod(0o755)
            shutil.chown(mail, "nobody", "nogroup")
        group = "nogroup" if root else subprocess.check_output(["id", "-gn"], text=True).strip()
        own = "" if root else f"default_internal_user = {me}\ndefault_internal_group = {group}\ndefault_login_user = {me}\n"
        # Without being root it can't shut its parts away from each other.
        open_ = "" if root else "".join(f"service {s} {{\n  chroot =\n}}\n" for s in ("anvil", "imap-login", "stats"))
        # Ubuntu 26.04 has Dovecot 2.4, which writes some settings another way and has to be told so first.
        version = subprocess.check_output([DOVECOT, "--version"], text=True)
        if version.startswith("2.3."):
            first = ""
            places = f"""ssl_cert = <{self.base}/cert.pem
ssl_key = <{self.base}/key.pem
mail_location = maildir:{mail}/%u
passdb {{
  driver = static
  args = password={PASSWORD}
}}
userdb {{
  driver = static
  args = uid={me} gid={group} home={mail}/%u
}}"""
        else:
            first = "dovecot_config_version = 2.4.0\ndovecot_storage_version = 2.4.0"
            places = f"""ssl_server_cert_file = {self.base}/cert.pem
ssl_server_key_file = {self.base}/key.pem
mail_driver = maildir
mail_path = {mail}/%{{user}}
passdb static {{
  password = {PASSWORD}
}}
userdb static {{
  fields {{
    uid = {me}
    gid = {group}
    home = {mail}/%{{user}}
  }}
}}"""
        (self.base / "dovecot.conf").write_text(f"""{first}
base_dir = {self.base}/run
state_dir = {self.base}/state
log_path = {self.base}/log
protocols = imap
listen = 127.0.0.1
ssl = required
{own}first_valid_uid = 1
last_valid_uid = 0
auth_failure_delay = 0
mail_max_userip_connections = 50
imap_capability = {capability}
{places}
namespace inbox {{
  inbox = yes
  separator = /
  mailbox Drafts {{
    special_use = \\Drafts
    auto = create
  }}
  mailbox Sent {{
    special_use = \\Sent
    auto = create
  }}
  mailbox Archive {{
    special_use = \\Archive
  }}
  mailbox Trash {{
    special_use = \\Trash
    auto = create
  }}
  mailbox Junk {{
    special_use = \\Junk
    auto = create
  }}
}}
service imap-login {{
  inet_listener imap {{
    port = {self.port}
  }}
  inet_listener imaps {{
    port = 0
  }}
}}
{open_}""")
        self.process = subprocess.Popen([DOVECOT, "-F", "-c", str(self.base / "dovecot.conf")], stdout=subprocess.DEVNULL,
                                        stderr=(self.base / "said").open("wb"))
        for _ in range(100):
            with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", self.port), 1) as s:
                if s.recv(100).startswith(b"* OK"):
                    return
            if self.process.poll() is not None:
                break
            time.sleep(0.05)
        # What's wrong with its settings goes to the terminal, as it has no log yet.
        log = "".join(p.read_text() for p in (self.base / "said", self.base / "log") if p.exists())
        self.stop()
        raise RuntimeError(f"Dovecot didn't start: {log[-2000:]}")

    def stop(self) -> None:
        self.process.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.process.wait(10)
        shutil.rmtree(self.base, ignore_errors=True)

    def trusted(self) -> ssl.SSLContext:
        return ssl.create_default_context(cafile=str(self.base / "ca.pem"))


def email(subject: str = "Hello", sender: str = "Sam Lee <sam@example.com>", to: str = "me@mail.example", days_ago: float = 0,
          body: str = "Hello there", headers: dict | None = None, message_id: str | None = None, html: str | None = None,
          files: list[tuple[str, str, bytes]] = (), received: bool = True) -> bytes:
    at = datetime.now(UTC) - timedelta(days=days_ago)
    made = EmailMessage()
    made["From"], made["To"], made["Subject"], made["Date"] = sender, to, subject, format_datetime(at)
    made["Message-ID"] = message_id or f"<{abs(hash((subject, days_ago)))}@mail.example>"
    for name, value in (headers or {}).items():
        made[name] = value
    made.set_content(body)
    if html:
        made.add_alternative(html, subtype="html")
    for name, mime, data in files:
        main, _, sub = mime.partition("/")
        made.add_attachment(data, main, sub, filename=name)
    first = f"Received: from a.example by b.example id {abs(hash((subject, at)))}; {format_datetime(at)}\r\n" if received else ""
    return first.encode() + made.as_bytes()


class Mailbox:
    """One person's mailbox on it, as another app sees it."""

    def __init__(self, server: Dovecot, user: str) -> None:
        self.server, self.user = server, user
        self.client = IMAPClient("localhost", server.port, ssl=False)
        self.client.starttls(server.trusted())
        self.client.login(user, PASSWORD)
        for name in ("Archive", "Projects"):
            self.client.create_folder(name)

    def add(self, subject: str = "Hello", folder: str = "INBOX", flags: tuple = (), **kwargs) -> int:
        self.put(email(subject, **kwargs), folder, flags)
        self.client.select_folder(folder)
        return max(self.client.search("ALL"))

    def put(self, content: bytes, folder: str = "INBOX", flags: tuple = ()) -> None:
        self.client.append(folder, content, flags)

    def subjects(self, folder: str = "INBOX") -> list[str]:
        self.client.select_folder(folder, readonly=True)
        found = self.client.fetch("1:*", ["BODY.PEEK[HEADER.FIELDS (SUBJECT)]"]) if self.client.search("ALL") else {}
        return sorted(next(v for k, v in a.items() if k != b"SEQ").decode().partition(": ")[2].strip() for a in found.values())

    def move(self, uids: list[int], folder: str) -> None:
        """From the open folder, as an app that knows nothing of what the server says it can't do."""
        self.client._imap.uid("MOVE", ",".join(map(str, uids)), folder)

    def flags(self, subject: str, folder: str = "INBOX") -> set[bytes]:
        self.client.select_folder(folder, readonly=True)
        uid = self.client.search(["SUBJECT", subject])[0]
        return set(self.client.fetch([uid], ["FLAGS"])[uid][b"FLAGS"]) - {b"\\Recent"}

    def everything(self) -> list[str]:
        """Every email in every folder, to see that none is ever lost."""
        return sorted(s for _, _, name in self.client.list_folders() for s in self.subjects(name))

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.client.shutdown()


class Smtp:
    """Takes emails, and can be told to misbehave."""

    def __init__(self, server: Dovecot) -> None:
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(server.base / "cert.pem", server.base / "key.pem")
        self.socket = socket.create_server(("127.0.0.1", 0))
        self.port = self.socket.getsockname()[1]
        self.reset()
        threading.Thread(target=self._serve, daemon=True).start()

    def reset(self) -> None:
        self.sent: list[tuple[str, list[str], bytes]] = []
        self.refuse: set[str] = set()
        self.password = PASSWORD
        self.features = ["AUTH PLAIN LOGIN", "SIZE 30000000"]
        self.offers_tls = True
        self.data_reply = "250 2.0.0 taken"
        self.hang_up: str | None = None
        """When to drop the connection: "before" the email is taken, or "after" it is, without a word."""
        self.on_sent = None

    def stop(self) -> None:
        # Closing alone leaves the thread that waits on it taking one more.
        with contextlib.suppress(OSError):
            self.socket.shutdown(socket.SHUT_RDWR)
        self.socket.close()

    def _serve(self) -> None:
        while True:
            try:
                sock, _ = self.socket.accept()
            except OSError:
                return
            threading.Thread(target=self._talk, args=(sock,), daemon=True).start()

    def _talk(self, sock) -> None:
        with contextlib.suppress(OSError, ValueError):
            self._session(sock)
        with contextlib.suppress(OSError):
            sock.close()

    def _session(self, sock) -> None:
        file, encrypted, allowed = sock.makefile("rb"), False, False
        sender, people = "", []

        def say(line: str) -> None:
            sock.sendall(line.encode() + b"\r\n")

        say("220 mail.example ready")
        while line := file.readline():
            verb, _, rest = line.decode().strip().partition(" ")
            verb = verb.upper()
            if verb == "EHLO":
                lines = ["mail.example", *(self.features if encrypted else []), *(["STARTTLS"] if self.offers_tls and not encrypted else [])]
                for n, feature in enumerate(lines):
                    say(f"250{'-' if n < len(lines) - 1 else ' '}{feature}")
            elif verb == "STARTTLS":
                say("220 go on")
                sock = self.context.wrap_socket(sock, server_side=True)
                file, encrypted = sock.makefile("rb"), True
            elif verb == "AUTH":
                assert encrypted, "a password sent in the open"
                allowed = base64.b64decode(rest.split(" ")[1]).split(b"\0")[2].decode() == self.password
                say("235 welcome" if allowed else "535 5.7.8 wrong password")
            elif not allowed and verb in ("MAIL", "RCPT", "DATA"):
                say("530 sign in first")
            elif verb == "MAIL":
                sender, people = rest.partition("<")[2].partition(">")[0], []
                say("250 ok")
            elif verb == "RCPT":
                address = rest.partition("<")[2].partition(">")[0]
                if address in self.refuse:
                    say("550 5.1.1 nobody here by that name")
                else:
                    people.append(address)
                    say("250 ok")
            elif verb == "DATA":
                if self.hang_up == "before":
                    return
                say("354 go on")
                content = b""
                while (got := file.readline()) != b".\r\n":
                    content += got[1:] if got.startswith(b".") else got
                if self.data_reply.startswith("250"):
                    self.sent.append((sender, people, content))
                    if self.on_sent:
                        self.on_sent(content)
                if self.hang_up == "after":
                    return
                say(self.data_reply)
            else:
                say("250 ok")
