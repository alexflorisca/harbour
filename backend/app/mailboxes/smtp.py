"""Sending an email by SMTP: to everyone it's for or to nobody, and never twice."""

import copy
import logging
import smtplib
from email.message import EmailMessage
from email.policy import SMTP

from .. import public
from ..importers import gdrive
from . import imap_server
from .base import MaybeSent

log = logging.getLogger(__name__)

# Plain letters only, which every server takes. Whatever isn't is packed.
AS_SENT = SMTP.clone(cte_type="7bit")


def as_sent(message: EmailMessage, keep_bcc: bool = False) -> bytes:
    """The email as it goes out. Who was in Bcc is only in the sender's own copy."""
    if message["Bcc"] and not keep_bcc:
        message = copy.copy(message)
        del message["Bcc"]
    return message.as_bytes(policy=AS_SENT)


def _everyone(message: EmailMessage) -> list[str]:
    found = [a.addr_spec for name in ("To", "Cc", "Bcc") for header in message.get_all(name, []) for a in header.addresses]
    return list(dict.fromkeys(a for a in found if a))


def _said(reply: bytes | str) -> str:
    text = reply.decode("utf-8", "replace") if isinstance(reply, bytes) else str(reply)
    return " ".join(text.split())[:300]


def send(how: imap_server.Way, password: str, message: EmailMessage) -> None:
    """Hand an email over. Raises MaybeSent when the connection is lost after that began, and a DriveError when it
    certainly hasn't gone."""
    name = how.name
    people = _everyone(message)
    sender = message["From"].addresses[0].addr_spec
    if odd := next((a for a in (sender, *people) if not a.isascii()), None):
        raise gdrive.DriveError(f"{name} API 400: Harbour can’t send to {odd}, as it has letters outside the English alphabet")
    content = as_sent(message)
    try:
        smtp = imap_server.sign_in_to_send(how.smtp, password, how.certificate)
    except imap_server.Refused:
        # Reading may still work with it, and says so for itself: this isn't enough to call the account signed out.
        raise gdrive.DriveError(f"{name} API 400: its sending server didn’t accept the password, so the email wasn’t sent") from None
    except (OSError, smtplib.SMTPException, imap_server.Busy, public.NotPublic, imap_server.UnknownCertificate) as e:
        raise gdrive.DriveError(f"{name} API 503: couldn’t reach its sending server, so the email wasn’t sent") from e
    try:
        _hand_over(smtp, name, sender, people, content)
    finally:
        smtp.close()


def _hand_over(smtp: smtplib.SMTP, name: str, sender: str, people: list[str], content: bytes) -> None:
    try:
        most = smtp.esmtp_features.get("size", "")
        if most.isdigit() and 0 < int(most) < len(content):
            raise gdrive.DriveError(f"{name} API 400: The email is too large. {name} takes up to {int(most) // 1_400_000} MB of files")
        code, said = smtp.mail(sender, [f"size={len(content)}"] if "size" in smtp.esmtp_features else [])
        if code != 250:
            raise gdrive.DriveError(f"{name} API 400: The email wasn’t sent: {_said(said)}")
        refused = []
        for address in people:
            code, said = smtp.rcpt(address)
            if code not in (250, 251):
                refused.append((address, _said(said)))
        if refused:
            # To everyone or to nobody: some would otherwise have it, and sending again would give it to them twice.
            who = ", ".join(a for a, _ in refused)
            raise gdrive.DriveError(f"{name} API 400: The email wasn’t sent to anyone, as {name} didn’t accept {who}: {refused[0][1]}")
        code, said = smtp.docmd("DATA")
        if code != 354:
            raise gdrive.DriveError(f"{name} API 400: The email wasn’t sent: {_said(said)}")
    except (OSError, smtplib.SMTPException) as e:
        raise gdrive.DriveError(f"{name} API 503: lost touch with its sending server, so the email wasn’t sent") from e
    try:
        # A line that starts with a dot gets another, as one on its own ends the email.
        # Time enough for a large one on a slow line.
        smtp.sock.settimeout(max(imap_server.READ, len(content) / 30_000))
        smtp.send(b"\r\n".join(b"." + line if line.startswith(b".") else line for line in content.split(b"\r\n")).rstrip(b"\r\n") + b"\r\n.\r\n")
        code, said = smtp.getreply()
    except (OSError, smtplib.SMTPException) as e:
        raise MaybeSent(str(e)) from e
    if code // 100 == 2:
        return
    if code // 100 not in (4, 5):
        raise MaybeSent(f"it answered {code}")
    raise gdrive.DriveError(f"{name} API 400: The email wasn’t sent: {_said(said)}")
