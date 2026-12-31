"""Unsubscribing from a mailing list without leaving Harbour, and making sure it sticks.

Mailing lists say how to leave in their List-Unsubscribe header. In order of preference:

1. One-click (RFC 8058): the list also sends `List-Unsubscribe-Post: List-Unsubscribe=One-Click`, and a POST to its
   https address unsubscribes with nothing more to do. Gmail and Yahoo have required this of bulk senders since 2024.
   Some lists answer that with a page still asking you to confirm, or send it on somewhere else, so the answer is read
   rather than taken as done.
2. Its https page, opened in the background. When the page wants a button pressed, your email address or a choice
   made, Harbour does that (`unsubscribe_page`), in a real browser when the page needs one (`browser`), until the page
   says you're off the list.
3. An email to its mailto address, sent from your Gmail.
4. The unsubscribe link in the email itself.

If none of those is confirmed, the page is offered for you to open. Either way the sender's mail in the inbox is
archived, the list is remembered as left, and `left` keeps later mail from it out of the inbox and tries again.
"""

import logging
import re
from email.message import EmailMessage
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlsplit

import httpx

from app import contacts, gmail_index, mailboxes
from app.addresses import getaddresses
from app.db import connect, kv_get
from app.importers import gdrive
from app.public import NotPublic, PublicTransport, resolve

from . import browse, browser, inbox, left, render, sorting
from . import unsubscribe_page as pages

log = logging.getLogger(__name__)

TIMEOUT = 15
MAX_REDIRECTS = 8
MAX_STEPS = 5
MAX_PAGE = 5_000_000
USER_AGENT = "Harbour (unsubscribe)"


class Refused(Exception):
    """There's no safe way to unsubscribe from this list."""


class NotTheirs(Exception):
    """An email that only says it is from a list you left. Its ways to unsubscribe could be anyone's."""


def _message(message_id: str, vouched: bool = False) -> tuple[dict[str, str], str]:
    """A message's headers and its HTML. With `vouched`, only if the mailbox checked who it is from."""
    msg = mailboxes.current().message(message_id)
    if not msg:
        raise mailboxes.Gone("That email has gone")
    if vouched and gmail_index.checked(msg) != "theirs":
        raise NotTheirs(message_id)
    payload = msg.get("payload") or {}
    return {h["name"].lower(): h["value"] for h in payload.get("headers") or []}, render._parts_of(payload)[1]


def offered(msg: dict, row: dict) -> bool:
    """Whether a message, read in full, says how to leave its list: in its header, or in a mailing's own text. A link
    in something a person forwarded would take them off their list, not you off one."""
    if row["unsubscribe"]:
        return True
    if row["mine"] or not sorting.kind_of(row):
        return False
    return bool(pages.links_in(render._parts_of(msg.get("payload") or {})[1], settings=False))


def _latest(thread_id: str) -> dict | None:
    """The message to leave by in a conversation that isn't in the inbox, such as one archived long ago, or whose
    headers don't say how. None when it offers no way."""
    thread = mailboxes.current().conversation(thread_id)
    me = contacts.my_addresses()
    for msg in reversed(browse.shown(thread)):
        row = browse.row(msg, me)
        if not row["mine"]:
            return row if offered(msg, row) else None
    return None


def _written_to(headers: dict[str, str]) -> str:
    """The address the list knows you by, which its form may ask for: the one it wrote to, which can be a
    you+shop@gmail.com kind of address, else the account's own."""
    me = (kv_get(gdrive.key("gmail_address")) or "").lower()

    def plain(address: str) -> str:
        local, _, domain = address.lower().partition("@")
        local = local.partition("+")[0]
        return f"{local.replace('.', '') if domain in ('gmail.com', 'googlemail.com') else local}@{domain}"

    mine = {plain(a) for a in contacts.my_addresses() | ({me} if me else set())}
    to = [a for _, a in getaddresses([headers.get("to", ""), headers.get("delivered-to", "")]) if "@" in a]
    return next((a for a in to if plain(a) in mine), me or (to[0] if to else ""))


def _choices(header: str) -> tuple[list[str], list[str]]:
    """The https and mailto addresses in a List-Unsubscribe header, in its order."""
    links, mails = [], []
    for part in header.split(","):
        value = part.strip().strip("<>").strip()
        if value.lower().startswith("http://"):
            value = "https://" + value[len("http://"):]
        if value.lower().startswith("https://"):
            links.append(value)
        elif value.lower().startswith("mailto:"):
            mails.append(value)
    return links, mails


def _public(url: str) -> None:
    """Refuse addresses that aren't https or that point inside the network Harbour runs on."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise Refused("not an https address")
    try:
        resolve(parts.hostname, parts.port or 443)
    except (NotPublic, ValueError) as e:
        raise Refused(str(e)) from e


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers={"User-Agent": USER_AGENT},
                        transport=PublicTransport(), trust_env=False)


def _read(client: httpx.Client, method: str, url: str, **kwargs) -> httpx.Response:
    """The answer, with no more of its page than is any use."""
    with client.stream(method, url, **kwargs) as response:
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) >= MAX_PAGE:
                break
        headers = [(k, v) for k, v in response.headers.multi_items()
                   if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
        return httpx.Response(response.status_code, headers=headers, content=bytes(body[:MAX_PAGE]), request=response.request)


def _request(client: httpx.Client, method: str, url: str, **kwargs) -> tuple[httpx.Response, str]:
    """A request that follows redirects only to public https addresses, and the address it ended at."""
    for _ in range(MAX_REDIRECTS + 1):
        _public(url)
        response = _read(client, method, url, **kwargs)
        if not response.is_redirect:
            return response, url
        url = urljoin(url, response.headers.get("location", ""))
        # Link trackers often pass through http on the way to a page that has https.
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        # A redirected POST becomes a GET, as browsers do.
        if response.status_code in (301, 302, 303):
            method, kwargs = "GET", {}
    raise Refused("too many redirects")


def _work(client: httpx.Client, response: httpx.Response, url: str, email: str, sent: bool = False) -> bool:
    """Do what an unsubscribe page asks by sending its forms, page after page. True once it says it's done."""
    done: set[tuple] = set()
    visited = {url}
    for step in range(MAX_STEPS + 1):
        if response.status_code >= 400 or "html" not in response.headers.get("content-type", "text/html"):
            return False
        soup = pages.parse(response.text)
        if pages.says_done(soup, sent):
            return True
        if step == MAX_STEPS:
            return False
        onward = pages.refresh_to(soup, url)
        plan = None if onward else pages.plan(soup, url, email, visited)
        if onward and onward not in visited:
            method, address, data = "GET", onward, {}
        else:
            request = pages.submission(plan, url) if plan and plan.key() not in done else None
            if not request:
                return False
            done.add(plan.key())
            method, address, data = request
            sent = sent or not plan.link
        if address.startswith("http://"):
            address = "https://" + address[len("http://"):]
        headers = {"Referer": url}
        if method == "POST":
            parts = urlsplit(url)
            headers["Origin"] = f"{parts.scheme}://{parts.netloc}"
            response, url = _request(client, "POST", address, data=data, headers=headers)
        else:
            # A form sent with GET replaces the address's own query, as browsers do.
            address = f"{address.split('?')[0]}?{urlencode(data, doseq=True)}" if data else address
            response, url = _request(client, "GET", address, headers=headers)
        visited.add(url)
    return False


def _one_click(link: str, email: str) -> str:
    """"done", "sent" (accepted, but it answered with something else entirely) or a reason it failed."""
    with _client() as client:
        response, url = _request(client, "POST", link, data={"List-Unsubscribe": "One-Click"})
        if response.status_code >= 400:
            raise Refused(f"{urlsplit(link).hostname} answered {response.status_code}")
        soup = pages.parse(response.text) if response.text.strip() else None
        if soup is None or pages.says_done(soup, sent=True):
            return "done"
        if pages.plan(soup, url, email, {url}):
            return "done" if _work(client, response, url, email) else "sent"
        # The standard forbids redirects, because the POST can be lost on the way.
        return "done" if url == link else "sent"


def _page(link: str, email: str) -> bool:
    """Open an unsubscribe page and do what it asks. True once it says it's done; raises if it can't be opened."""
    trouble: Exception | None = None
    try:
        with _client() as client:
            response, url = _request(client, "GET", link)
            if _work(client, response, url, email):
                return True
            if response.status_code >= 400:
                trouble = Refused(f"{urlsplit(link).hostname} answered {response.status_code}")
    except (httpx.HTTPError, Refused) as e:
        trouble = e
    try:
        if browser.leave(link, email, _public):
            return True
    except (browser.Trouble, Refused) as e:
        log.info("unsubscribe page in the browser: %s", e)
    if trouble:
        raise trouble
    return False


def _send_mail(mailto: str) -> None:
    inbox._check()
    parts = urlsplit(mailto)
    # To one address, and nobody else the list may have added: it goes out in the person's name.
    found = getaddresses([unquote(parts.path)])
    to = found[0][1] if len(found) == 1 else ""
    if not re.fullmatch(r"[^\s<>()\",;:@]{1,64}@[^\s<>()\",;:@]{1,253}", to):
        raise Refused("not an email address")
    query = parse_qs(parts.query)
    message = EmailMessage()
    message["To"] = to
    if kv_get(gdrive.key("gmail_address")):
        message["From"] = kv_get(gdrive.key("gmail_address"))
    message["Subject"] = (query.get("subject") or ["Unsubscribe"])[0][:200]
    message.set_content((query.get("body") or ["Please unsubscribe me from this list."])[0][:2000])
    mailboxes.current().send(message, small=True)


class _Attempt:
    """One try at leaving a list, and what has come of it so far."""

    def __init__(self, email: str) -> None:
        self.email = email
        self.ways: list[str] = []
        self.problems: list[str] = []
        self.accepted = False  # a request to leave went through, though nothing said it worked
        self.opened: str | None = None  # the first page that opened without saying it worked
        self._tried: set[str] = set()

    def one_click(self, links: list[str]) -> bool:
        """Send the request mail services send for the user. True when the list says it worked."""
        for link in links:
            try:
                answer = _one_click(link, self.email)
            except (httpx.HTTPError, Refused) as e:
                self.problems.append(str(e))
                continue
            self.ways.append("one-click")
            self.accepted = True
            return answer == "done"
        return False

    def open_pages(self, links: list[str]) -> bool:
        """Go through the pages' own forms. True when one says it worked."""
        for link in links:
            if link.startswith("http://"):
                link = "https://" + link[len("http://"):]
            if link in self._tried:
                continue
            self._tried.add(link)
            try:
                if _page(link, self.email):
                    self.ways.append("page")
                    return True
                self.opened = self.opened or link
            except (httpx.HTTPError, Refused) as e:
                self.problems.append(str(e))
        return False

    def send_mail(self, mailto: str) -> None:
        try:
            _send_mail(mailto)
        except (Refused, gdrive.DriveError, mailboxes.MaybeSent) as e:
            self.problems.append(str(e))
        else:
            self.ways.append("email")
            self.accepted = True

    def result(self, status: str, page: str | None = None) -> dict:
        return {"status": status, "how": "+".join(self.ways) or "none", "page": page}


def attempt(message_id: str, address: str, again: bool = False, alone: bool = False) -> dict:
    """Leave the list that sent a message. Returns {"status": "done" | "check", "how", "page"}: "check" means nothing
    confirmed it, and `page` is where to finish by hand, if there is anywhere. `again` is for a list that kept
    writing after it said it was done, so every way it offers is tried. `alone` is without anybody having asked, which takes an email known to be the
    list's own: raises NotTheirs for any other."""
    headers, html = _message(message_id, vouched=alone)
    links, mails = _choices(headers.get("list-unsubscribe", ""))
    this = _Attempt(_written_to(headers))
    if "one-click" in headers.get("list-unsubscribe-post", "").lower() and this.one_click(links) and not again:
        return this.result("done")
    if this.open_pages(links):
        return this.result("done")
    if mails and inbox.can_act():
        this.send_mail(mails[0])
    if (again or not this.accepted) and this.open_pages(pages.links_in(html)):
        return this.result("done")
    if this.accepted:
        return this.result("done")
    log.info("couldn't confirm unsubscribing from %s: %s", address, "; ".join(this.problems) or "the page didn't say")
    by_hand = next((x for x in [*links, *pages.links_in(html)] if x.startswith("https://")), None)
    return this.result("check", this.opened or by_hand)


def leave(thread_id: str) -> dict:
    """Unsubscribe from the list behind a conversation, then archive the sender's inbox mail, less any starred or kept
    to reply to.

    Returns {"status": "done" | "check", "sender", "archived", "page"}: "check" means nothing confirmed it, and
    `page` is where to finish by hand, if there is anywhere. Their mail is kept out of the inbox either way."""
    with connect() as c:
        row = c.execute(
            """SELECT id, sender, address FROM mail_messages WHERE thread_id = ? AND mine = 0 AND unsubscribe != ''
               ORDER BY sent_at DESC LIMIT 1""", (thread_id,)).fetchone()
    row = row or _latest(thread_id)
    if not row:
        raise LookupError(thread_id)
    out = attempt(row["id"], row["address"])
    left.remember(row["address"], row["sender"], out)
    key = left.key(row["address"], row["sender"])
    with connect() as c:
        threads = {r["thread_id"] for r in c.execute(
            """SELECT i.thread_id, m.address, m.sender FROM mail_inbox i JOIN mail_messages m ON m.id = i.id
               WHERE m.address = ? AND (i.thread_id = ? OR (
                   i.thread_id NOT IN (SELECT thread_id FROM mail_inbox WHERE starred = 1)
                   AND i.thread_id NOT IN (SELECT thread_id FROM mail_threads WHERE later = 1)))""",
            (row["address"], thread_id)) if left.key(r["address"], r["sender"]) == key}
    archived = inbox.archive(list(threads), undoable=False) if threads and inbox.can_act() else 0
    return {"status": out["status"], "sender": row["sender"], "archived": archived, "page": out["page"]}


def job(_item_id: str | None = None, _payload: dict | None = None) -> None:
    """Leave the lists that wrote again, in the account in effect."""
    for row in left.waiting():
        try:
            out = attempt(row["pending"], row["address"].partition("|")[0], again=row["tries"] > 0, alone=True)
        except NotTheirs:
            left.settle(row["address"], None)  # its mail is kept out all the same
            continue
        except gdrive.DriveError as e:
            if not mailboxes.is_gone(e):
                raise
            left.settle(row["address"], None)  # the message has been deleted
            continue
        left.settle(row["address"], out)
