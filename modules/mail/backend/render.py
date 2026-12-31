"""An email as it was meant to look, made safe to show inside Harbour.

Mail is shown from its HTML part where there is one, the way Gmail shows it, rather than its plain-text part,
which senders often fill with hard-wrapped lines, stray CSS and bare links. The HTML is cleaned here (no scripts,
forms, frames or event handlers, no tracking pixels, quoted earlier mail dropped) and shown by the page in a
sandboxed frame that can't run anything. Mail with only plain text is tidied into paragraphs instead.
"""

import re
from html import escape
from itertools import islice

from bs4 import BeautifulSoup, Comment, Tag

from app import gmail_index
from app.email_text import tidy_text

MAX_HTML = 400_000
DROP = ["script", "noscript", "iframe", "frame", "frameset", "object", "embed", "applet", "form", "input", "button",
        "select", "textarea", "link", "meta", "base", "title", "svg", "math", "audio", "video", "canvas", "template"]
SAFE_SCHEMES = ("http:", "https:", "mailto:", "tel:", "#")
# Styling that can reach outside the message or fetch things on its own.
BAD_CSS = re.compile(r"expression\s*\(|javascript:|behavio(u)?r\s*:|-moz-binding|@import", re.IGNORECASE)
# Quoted earlier mail, which the conversation shows as its own message.
QUOTES = [("div", {"class": "gmail_quote"}), ("div", {"class": "gmail_extra"}), ("blockquote", {"type": "cite"}),
          ("div", {"id": "appendonsend"}), ("div", {"id": "divRplyFwdMsg"}), ("div", {"class": "yahoo_quoted"})]


CSS_ESCAPE = re.compile(r"\\([0-9a-f]{1,6})\s?", re.IGNORECASE)


def _bad_css(css: str) -> bool:
    """Letters can be written as numbers there, which hides a word from anything that only looks for it."""
    plain = CSS_ESCAPE.sub(lambda m: chr(n) if (n := int(m[1], 16)) < 0x110000 else "", css)
    return bool(BAD_CSS.search(css) or BAD_CSS.search(plain))


def _parts_of(payload: dict) -> tuple[str, str]:
    plain = html = ""
    for part in gmail_index._parts(payload):
        data = (part.get("body") or {}).get("data")
        if not data or part.get("filename"):
            continue
        if part.get("mimeType") == "text/plain" and not plain:
            plain = gmail_index._decode(data)
        elif part.get("mimeType") == "text/html" and not html:
            html = gmail_index._decode(data)
    return plain, html


def _tracker(img) -> bool:
    w, h = str(img.get("width", "")).strip("px "), str(img.get("height", "")).strip("px ")
    style = (img.get("style") or "").replace(" ", "").lower()
    return (w in ("0", "1") or h in ("0", "1") or "width:1px" in style or "height:1px" in style
            or "display:none" in style)


def attachment_url(message_id: str, part_id: str) -> str:
    """Where Harbour serves one of a message's files; the page puts its own server address in front."""
    return f"/api/mail/messages/{message_id}/attachments/{part_id}"


def _cid(value: str) -> str:
    return value.strip().strip("<>").strip().lower()


# A button built as a table inside its link, as Google Calendar's Yes and No are. No other link or stray bracket can sit
# in between, which also keeps this quick on a long email.
BUTTON_TAG = re.compile(r"<a(\s[^<>]*)>|<a(?=[\s>])|<table|</a(\s*>)?(?=[\s>]|(?<=>))", re.IGNORECASE)
BUTTON_LINK = "harbour-link"


def _set_aside(html: str) -> tuple[str, list[str]]:
    """The HTML with each comment swapped for its number. Buttons carry a second link in one, for Outlook."""
    out, comments, at = [], [], 0
    while (start := html.find("<!--", at)) >= 0 and (end := html.find("-->", start + 4)) >= 0:
        out += [html[at:start], f"<!--{len(comments)}-->"]
        comments.append(html[start:end + 3])
        at = end + 3
    return "".join([*out, html[at:]]), comments


def _name_buttons(html: str) -> str:
    """The HTML with those links by another name. Read once from start to end, however it is written."""
    out, at = [], 0
    link: re.Match | None = None
    table = False
    for m in BUTTON_TAG.finditer(html):
        tag = m.group(0).lower()
        if tag == "<table":
            table = True
        elif tag.startswith("</a"):
            if link and table and m[2]:
                out += [html[at:link.start()], f"<{BUTTON_LINK}{link[1]}>", html[link.end():m.start()], f"</{BUTTON_LINK}>"]
                at = m.end()
            link = None
        else:
            link, table = m if m[1] else None, False
    return "".join([*out, html[at:]])


def _parse(html: str) -> BeautifulSoup:
    """An email's HTML, read as a browser would. The parser ends a link where a table starts, leaving a button that goes
    nowhere, so those links go by another name while it works."""
    html, comments = _set_aside(html)
    html = _name_buttons(html)
    if comments:
        html = re.sub(r"<!--(\d+)-->", lambda m: comments[int(m[1])], html)
    soup = BeautifulSoup(html, "lxml")
    for link in soup.find_all(BUTTON_LINK):
        link.name = "a"
    return soup


def clean_html(html: str, pictures: dict[str, str] | None = None) -> str:
    """The message's HTML with everything that could run, phone home or reach the page taken out. `pictures`
    maps the message's embedded pictures (by Content-ID) to where Harbour serves them."""
    soup = _parse(html[:MAX_HTML * 2])
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for tag in soup(DROP):
        tag.decompose()
    for name, attrs in QUOTES:
        for tag in soup.find_all(name, attrs=attrs):
            tag.decompose()
    _clean_pictures(soup, pictures or {})
    for tag in soup.find_all(True):
        for attr in [a for a, value in tag.attrs.items() if _unsafe(tag.name, a.lower(), value)]:
            del tag.attrs[attr]
        if tag.name == "a" and tag.get("href"):
            _open_outside(tag)
    _link_bare_urls(soup)
    for style in soup.find_all("style"):
        if _bad_css(style.get_text()):
            style.decompose()
    head_styles = "".join(str(s) for s in soup.find_all("style"))
    inner = "".join(str(x) for x in soup.body.contents) if soup.body else str(soup)
    return (head_styles + inner)[:MAX_HTML]


def _clean_pictures(soup: BeautifulSoup, pictures: dict[str, str]) -> None:
    """Point embedded pictures at Harbour's copies. Those that lead nowhere are dropped, and so are 1px trackers."""
    for img in soup.find_all("img"):
        src = (img.get("src") or "").strip()
        if src.lower().startswith("cid:") and _cid(src[4:]) in pictures:
            img["src"] = pictures[_cid(src[4:])]
        elif not src.lower().startswith(("https:", "http:", "data:image/")) or _tracker(img):
            img.decompose()


def _unsafe(tag: str, attr: str, value: str | list[str]) -> bool:
    """Whether an attribute could run something, or send the reader somewhere other than a web page or an email."""
    text = " ".join(value) if isinstance(value, list) else str(value)
    if attr.startswith("on") or attr in ("srcdoc", "formaction", "ping"):
        return True
    if attr in ("href", "src", "action", "xlink:href") and tag != "img":
        return not text.strip().lower().startswith(SAFE_SCHEMES)
    return attr == "style" and _bad_css(text)


def _open_outside(link: Tag) -> None:
    link["target"] = "_blank"
    link["rel"] = "noopener noreferrer"


# A web address written out in the text rather than linked: http(s)://… or www.…, without trailing punctuation.
BARE_URL = re.compile(r"\b(?:https?://|www\.)[^\s<>\"']*[^\s<>\"'.,;:!?\]}]", re.IGNORECASE)
# Text where a link can't go or would mean something else.
# More addresses than anyone writes out by hand. The rest stay as text.
MOST_LINKED = 500
NOT_LINKED = {"a", "style", "head", "code"}


def _link_bare_urls(soup) -> None:
    """Web addresses written out as plain text become links, as Gmail shows them."""
    left = MOST_LINKED
    for node in list(soup.find_all(string=BARE_URL)):
        if left <= 0:
            break
        if isinstance(node, Comment) or any(p.name in NOT_LINKED for p in node.parents):
            continue
        text, pieces, at = str(node), [], 0
        for m in islice(BARE_URL.finditer(text), left):
            left -= 1
            url = m.group(0)
            # A closing bracket belongs to the address only if the address opened one.
            extra = min(url.count(")") - url.count("("), len(url) - len(url.rstrip(")")))
            if extra > 0:
                url = url[:-extra]
            if at < m.start():
                pieces.append(text[at:m.start()])
            a = soup.new_tag("a", href=url if url.lower().startswith("http") else "https://" + url)
            _open_outside(a)
            a.string = url
            pieces.append(a)
            at = m.start() + len(url)
        pieces.append(text[at:])
        for piece in pieces:
            node.insert_before(piece)
        node.extract()


def looks_designed(html: str) -> bool:
    """Whether the sender laid the message out (a newsletter, a receipt) rather than just wrote it. A designed
    message keeps its own colours on a white card; a written one takes Harbour's colours, dark mode included."""
    return bool(re.search(r"<table|<style|bgcolor=|background(-color)?\s*:|<img", html, re.IGNORECASE))


URL = re.compile(r"https?://[^\s<>()\"']+[^\s<>()\"'.,;:!?]")


def file_parts(payload: dict) -> list[dict]:
    """Every part that is a file: named attachments, and embedded pictures, which often have no name."""
    found = []
    for part in gmail_index._parts(payload):
        body = part.get("body") or {}
        mime = (part.get("mimeType") or "").lower()
        if not part.get("partId") or not (body.get("attachmentId") or body.get("data")):
            continue
        headers = {h["name"].lower(): h["value"] for h in part.get("headers") or []}
        cid = _cid(headers.get("content-id", ""))
        if not part.get("filename") and not (cid and mime.startswith("image/")):
            continue
        found.append({"part_id": part["partId"], "name": (part.get("filename") or cid or "picture")[:300],
                      "mime": mime, "size": int(body.get("size") or 0), "cid": cid, "body": body})
    return found


# An invitation is a few kilobytes; anything much larger is somebody's whole calendar.
MAX_CALENDAR = 200_000


def calendar_part(payload: dict) -> dict | None:
    """The part of an email that is an invitation, for calendars to read. It often comes twice, in the message and as
    a file; the first does."""
    for part in gmail_index._parts(payload):
        body = part.get("body") or {}
        is_calendar = (part.get("mimeType") or "").lower() in ("text/calendar", "application/ics") \
            or (part.get("filename") or "").lower().endswith(".ics")
        if is_calendar and (body.get("data") or body.get("attachmentId")) and int(body.get("size") or 0) <= MAX_CALENDAR:
            return {"body": body}
    return None


def find_file(payload: dict, part_id: str) -> dict | None:
    return next((p for p in file_parts(payload) if p["part_id"] == part_id), None)


def _files(message_id: str, payload: dict) -> tuple[list[dict], dict[str, str]]:
    """The message's files, and its embedded pictures by Content-ID."""
    files, pictures = [], {}
    for part in file_parts(payload):
        url = attachment_url(message_id, part["part_id"])
        if part["cid"] and part["mime"].startswith("image/"):
            pictures[part["cid"]] = url
        files.append({"part_id": part["part_id"], "name": part["name"], "mime": part["mime"], "size": part["size"],
                      "url": url, "cid": part["cid"]})
    return files, pictures


def message_body(payload: dict, message_id: str = "") -> dict:
    """What the reader shows: the cleaned HTML where there is one, the tidied text, always, and the files."""
    _, html = _parts_of(payload)
    text = gmail_index.body_text(payload)
    files, pictures = _files(message_id, payload) if message_id else ([], {})
    body: dict = {"text": tidy_text(text) if text else ""}
    if html.strip():
        cleaned = clean_html(html, pictures)
        # A picture shown in the message isn't listed again below it.
        shown = {cid for cid, url in pictures.items() if url in cleaned}
        files = [f for f in files if not (f["cid"] and f["cid"] in shown)]
        if BeautifulSoup(cleaned, "lxml").get_text(strip=True) or "<img" in cleaned:
            body["html"] = cleaned
            body["designed"] = looks_designed(cleaned)
    body["files"] = [{k: v for k, v in f.items() if k != "cid"} for f in files]
    return body


def html_to_text(html: str) -> str:
    """A written email's HTML as the plain text sent beside it."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["style", "script", "head"]):
        tag.decompose()
    for a in soup.find_all("a", href=True):
        # Not where the address is what the link says already.
        if a["href"].startswith("http") and re.sub(r"^https?://|/$", "", a["href"]) not in a.get_text():
            a.append(f" ({a['href']})")
    for n, item in ((n, li) for ol in soup.find_all("ol") for n, li in enumerate(ol.find_all("li", recursive=False), 1)):
        item.insert(0, f"{n}. ")
    for item in soup.select("ul > li"):
        item.insert(0, "- ")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for block in soup.find_all(["p", "div", "li"]):
        # A paragraph inside a list item is the item's own line.
        if not (block.name != "li" and block.parent.name == "li" and block is block.parent.find_all(["p", "div"])[-1]):
            block.append("\n")
    return re.sub(r"\n{3,}", "\n\n", soup.get_text()).strip()


def written_html(html: str) -> str:
    """An email written in Harbour, ready to send. Lines are divs, as Gmail writes them, so other mail apps don't
    add space around each one that wasn't there in the editor."""
    soup = BeautifulSoup(clean_html(html), "lxml")
    for p in soup.find_all("p"):
        p.name = "div"
        if not p.contents:
            p.append(soup.new_tag("br"))
    for quote in soup.find_all("blockquote"):
        quote["style"] = "margin:0 0 0 0.8ex;border-left:1px solid #ccc;padding-left:1ex"
    return "".join(str(x) for x in soup.body.contents) if soup.body else ""


TOO_LONG = "[The rest of this email was too long to forward.]"


def to_forward(payload: dict, about: list[tuple[str, str]], note: str) -> tuple[str, str, set[str]]:
    """A message to send on, as plain text and as HTML, under a note and a few lines saying whose it was. Its HTML
    goes as it came, earlier quoted mail included, without scripts. Also gives the Content-IDs of the pictures it
    shows, which must be sent with it."""
    plain, html = _parts_of(payload)
    # As much as is shown when it is opened.
    cut, html = len(html) > MAX_HTML * 2, html[:MAX_HTML * 2]
    if not plain and html:
        soup = BeautifulSoup(html, "lxml")
        for tag in soup(["style", "script", "head"]):
            tag.decompose()
        plain = re.sub(r"\n\s*\n+", "\n\n", soup.get_text("\n")).strip()
    title = "---------- Forwarded message ----------"
    text = "\n".join([title, *(f"{k}: {v}" for k, v in about), "", plain, *([TOO_LONG] if cut else [])])
    shown: set[str] = set()
    if html.strip():
        soup = _parse(html)
        for tag in soup(["script", "title", "meta", "base"]):
            tag.decompose()
        known = {p["cid"] for p in file_parts(payload) if p["cid"] and p["mime"].startswith("image/")}
        for img in soup.find_all("img", src=re.compile(r"^\s*cid:", re.IGNORECASE)):
            cid = _cid(img["src"].strip()[4:])
            if cid in known:
                img["src"] = f"cid:{cid}"
                shown.add(cid)
        styles = "".join(str(s.extract()) for s in soup.find_all("style"))
        # The body's own colours move to a block around it, since a message has only one body.
        look = ""
        if soup.body:
            style = soup.body.get("style") or ""
            if soup.body.get("bgcolor"):
                style = f"background-color:{soup.body['bgcolor']};{style}"
            look = f' style="{escape(style)}"' if style else ""
        inner = "".join(str(x) for x in (soup.body or soup).contents)
        original = f"{styles}<div{look}>{inner}</div>" + (f"<p>{TOO_LONG}</p>" if cut else "")
    else:
        original = f'<div style="white-space:pre-wrap">{escape(plain)}</div>'
    lines = "<br>".join(f"<b>{k}:</b> {escape(v)}" for k, v in about)
    page = f"<div>{title}<br>{lines}</div><br>{original}"
    if note.strip():
        text = f"{note.strip()}\n\n{text}"
        page = f'<div style="white-space:pre-wrap">{escape(note.strip())}</div><br>{page}'
    return text, page, shown
