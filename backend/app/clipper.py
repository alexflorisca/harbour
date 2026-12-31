"""Save a web page as a note: its readable text, title and address, without the menus and ads."""

import io
import mimetypes
import re
import socket
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from email.message import Message
from typing import BinaryIO
from urllib.parse import unquote, urljoin, urlsplit

import httpx
import trafilatura
from bs4 import BeautifulSoup, Tag
from trafilatura.utils import decode_file

from . import ai, article, items, modules
from .config import get_settings
from .db import connect, now, transaction
from .public import is_public

# The most to read of a page or a picture in one. Other files a link leads to may be as big as an upload.
MAX_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 5
TIMEOUT = 20
USER_AGENT = "Mozilla/5.0 (compatible; Harbour clipper)"

ALLOWED_TAGS = {
    "p", "br", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "blockquote", "pre", "code",
    "strong", "b", "em", "i", "u", "s", "a", "table", "thead", "tbody", "tr", "th", "td", "hr",
}
DROP_WITH_CONTENT = {"script", "style", "noscript", "iframe", "object", "embed", "svg", "math", "template", "form",
                     "head", "title"}
# Generic containers (most of an email's HTML): a leaf one becomes a paragraph so lines don't run together.
CONTAINERS = {"div", "section", "article", "header", "footer", "main", "aside", "center"}
BLOCKS = CONTAINERS | {"p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "blockquote", "pre"}


class ClipError(Exception):
    pass


def _public_ip(url: str) -> str:
    """The address to connect to for this URL. Refuses addresses on this machine or the local network, so a clip
    can't be used to read internal services."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as e:
        raise ClipError("that isn't a valid web address") from e
    if parts.scheme not in ("http", "https") or not parts.hostname or "\x00" in url:
        raise ClipError("only http and https addresses can be clipped")
    try:
        infos = socket.getaddrinfo(parts.hostname, port or (443 if parts.scheme == "https" else 80))
    except (socket.gaierror, UnicodeError) as e:
        raise ClipError(f"can't find {parts.hostname}") from e
    ips = [info[4][0] for info in infos]
    if not ips or not all(is_public(ip) for ip in ips):
        raise ClipError("addresses on a private network can't be clipped")
    return ips[0]


def _pinned(url: str) -> tuple[str, dict, dict]:
    """The URL rewritten to the checked IP, with the Host header and TLS name of the original, so a second DNS
    lookup can't swap in a private address after the check."""
    ip = _public_ip(url)
    parts = urlsplit(url)
    host = f"[{ip}]" if ":" in ip else ip
    netloc = host + (f":{parts.port}" if parts.port else "")
    target = parts._replace(netloc=netloc).geturl()
    host_header = parts.hostname + (f":{parts.port}" if parts.port else "")
    return target, {"Host": host_header}, {"sni_hostname": parts.hostname}


@dataclass
class Found:
    """What an address leads to, once its headers and first bytes have arrived."""

    url: str
    mime: str
    filename: str
    size: int | None
    chunks: Iterator[bytes]

    @property
    def is_page(self) -> bool:
        return not self.mime or "html" in self.mime or self.mime.startswith("text/")

    def save_to(self, out: BinaryIO, limit: int) -> None:
        """Write it to `out`, refusing it as soon as it's known to be over `limit` bytes."""
        def refuse():
            raise ClipError("the page is too large to clip" if self.is_page
                            else f"the file is larger than {limit // 1024**2} MB")

        if self.size is not None and self.size > limit:
            refuse()
        total = 0
        for chunk in self.chunks:
            total += len(chunk)
            if total > limit:
                refuse()
            out.write(chunk)


@contextmanager
def _open(url: str) -> Iterator[Found]:
    """What's at an address, following redirects and checking every hop. Nothing past the first bytes is downloaded
    until its chunks are read."""
    with httpx.Client(timeout=TIMEOUT, follow_redirects=False, trust_env=False,
                      headers={"User-Agent": USER_AGENT}) as client:
        for _ in range(MAX_REDIRECTS + 1):
            target, headers, extensions = _pinned(url)
            with client.stream("GET", target, headers=headers, extensions=extensions) as r:
                if r.is_redirect and "location" in r.headers:
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code >= 400:
                    raise ClipError(f"the page returned {r.status_code}")
                yield _found(url, r)
                return
    raise ClipError("too many redirects")


def _found(url: str, r: httpx.Response) -> Found:
    chunks = r.iter_bytes()
    first = next(chunks, b"")
    mime = r.headers.get("content-type", "").split(";")[0].strip().lower()
    # Some sites send a PDF without saying that it is one.
    if first.startswith(b"%PDF-"):
        mime = "application/pdf"
    length = r.headers.get("content-length", "")

    def everything() -> Iterator[bytes]:
        yield first
        yield from chunks

    return Found(url, mime, _sent_name(r) or filename_for(url, mime), int(length) if length.isdigit() else None, everything())


def _sent_name(r: httpx.Response) -> str:
    """The file name the site gives a download, without any folders."""
    m = Message()
    m["Content-Disposition"] = r.headers.get("content-disposition", "")
    return re.split(r"[/\\]", m.get_filename() or "")[-1].strip()[:200]


def fetch(url: str) -> tuple[str, bytes, str]:
    """Download a page or a picture. Returns (final url, body, content type)."""
    with _open(url) as found:
        body = io.BytesIO()
        found.save_to(body, MAX_BYTES)
        return found.url, body.getvalue(), found.mime


def look(url: str) -> dict:
    """What saving an address would save, to show before it's saved: a page's {title}, or the {file, size} of a PDF
    or other file, which is named from its text once it's saved."""
    with _open(url.strip()) as found:
        if not found.is_page:
            return {"title": "", "file": found.filename, "size": found.size}
        body = io.BytesIO()
        found.save_to(body, MAX_BYTES)
    return {"title": page_title(decode_file(body.getvalue()), url), "file": None, "size": None}


def _is_layout_table(table) -> bool:
    """Whether a table only arranges the page, as most email HTML does, rather than holding rows of data."""
    if (table.get("role") or "").lower() in ("presentation", "none") or table.find("table"):
        return True
    rows = table.find_all("tr")
    widest = max((len(r.find_all(("td", "th"), recursive=False)) for r in rows), default=0)
    return len(rows) < 2 or widest < 2


def flatten_layout_tables(soup) -> None:
    """Turn layout tables into plain blocks, one per cell, so a note shows the text rather than an empty grid.
    Tables of data (two rows or more, two columns or more, nothing nested) stay tables."""
    layout = [t for t in soup.find_all("table") if _is_layout_table(t)]
    for table in layout:
        for cell in table.find_all(("td", "th")):
            if cell.find_parent("table") is not table:
                continue
            if cell.find(BLOCKS | {"li", "img"}):
                cell.unwrap()
            elif cell.get_text(strip=True):
                cell.name, cell.attrs = "p", {}
            else:
                cell.decompose()
        for part in table.find_all(("tr", "tbody", "thead", "tfoot", "caption")):
            if part.find_parent("table") is table:
                part.unwrap()
        table.unwrap()


def clean_html(html: str) -> str:
    """Keep text structure and http(s) links; drop scripts, styles, images, attributes and anything active."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(DROP_WITH_CONTENT):
        tag.decompose()
    flatten_layout_tables(soup)
    for tag in soup.find_all(True):
        if tag.name in CONTAINERS and not tag.find(BLOCKS) and tag.get_text(strip=True):
            tag.name = "p"
        if tag.name not in ALLOWED_TAGS:
            tag.unwrap()
            continue
        href = tag.get("href") if tag.name == "a" else None
        tag.attrs = {}
        if href and re.match(r"\s*https?:", href, re.I):
            tag.attrs = {"href": href}
    return str(soup).strip()


def extract(html: str, url: str) -> dict:
    """Readable content of a page as {title, html, text}; falls back to the whole page's text."""
    meta = trafilatura.extract_metadata(article.for_reading(html), default_url=url)
    title = _title(meta, html)
    # The article as it looks on the page; failing that, its text and structure alone.
    if layout := article.find_article(html, url):
        return {"title": title.strip()[:300], "html": _drop_repeated_title(layout, title),
                "site": meta.sitename if meta else None}
    body = trafilatura.extract(article.for_reading(html), url=url, output_format="html", include_links=True, include_tables=True,
                               include_images=False, favor_recall=True)
    if body:
        body = clean_html(body)
    else:
        text = BeautifulSoup(html, "html.parser").get_text("\n", strip=True)
        body = "".join(f"<p>{_escape(line)}</p>" for line in text.splitlines()[:2000])
    body = _drop_repeated_title(body, title)
    return {"title": title.strip()[:300], "html": body, "site": meta.sitename if meta else None}


def _drop_repeated_title(body: str, title: str) -> str:
    """The note has its own title, so a heading at the top that repeats it is noise."""
    soup = BeautifulSoup(body, "html.parser")
    first = soup.find(True)
    # In a clip that kept its layout, the first heading may sit a few wrappers in.
    while first is not None and first.name in ("div", "article", "section", "main", "header") and \
            not first.find(string=lambda s: s.strip(), recursive=False):
        first = first.find(True)
    if first and first.name in ("h1", "h2") and first.get_text(strip=True).lower() == title.strip().lower():
        first.decompose()
        return str(soup).strip()
    return body


def page_title(html: str, url: str) -> str:
    return _title(trafilatura.extract_metadata(article.for_reading(html), default_url=url), html).strip()[:300]


def _title(meta, html: str) -> str:
    return (meta.title if meta and meta.title else "") or _title_tag(html)


def _title_tag(html: str) -> str:
    t = BeautifulSoup(html, "html.parser").title
    return t.get_text(strip=True) if t else ""


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def note_html(url: str, content_html: str, selection: str = "") -> str:
    """The note body: where it came from, the highlighted passage if any, then the page."""
    source = f'<p><a href="{_escape(url).replace(chr(34), "&quot;")}">{_escape(url)}</a></p>'
    quote = "".join(f"<p>{_escape(line)}</p>" for line in selection.strip().splitlines() if line.strip())
    return source + (f"<blockquote>{quote}</blockquote>" if quote else "") + content_html


def filename_for(url: str, mime: str) -> str:
    name = unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]).replace("/", " ") or "download"
    # A dot doesn't make an ending: a paper's address can finish in "2301.04567".
    if not mimetypes.guess_type(name)[0]:
        name += {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png"}.get(mime, "")
    return name


def clip(url: str, html: str | None = None, selection: str = "", title: str = "",
         notebook_id: str | None = None, tags: list[str] | None = None) -> dict:
    """Save a page as a note, or a linked PDF or image as a document. See _clip."""
    try:
        result = _clip(url, html, selection, title, notebook_id, tags)
    except sqlite3.IntegrityError:
        result = None
    if result and result["id"]:
        return result
    # Another request saved the same address while this one was fetching it.
    with connect() as c:
        row = c.execute("SELECT id FROM items WHERE source = 'web' AND source_ref = ?", (url.strip(),)).fetchone()
    if not row:
        raise ClipError("couldn't save this page")
    return {"id": row["id"], "existing": True}


def _clip(url: str, html: str | None = None, selection: str = "", title: str = "",
          notebook_id: str | None = None, tags: list[str] | None = None) -> dict:
    """Save a page as a note, or a linked PDF or image as a document. Pass the page's HTML when the caller already
    has it (a browser bookmarklet), so pages behind a login work; otherwise it is downloaded.
    Returns {"id", "existing"}; clipping the same address again returns the item saved before, marked as just edited."""
    url = url.strip()
    with transaction() as c:
        row = c.execute("SELECT id FROM items WHERE source = 'web' AND source_ref = ?", (url,)).fetchone()
        if row:
            # Saving a page again brings its note back to the top of the last edited list.
            c.execute("UPDATE items SET trashed_at = NULL, updated_at = ? WHERE id = ?", (now(), row["id"]))
            items.reindex(c, row["id"])
            return {"id": row["id"], "existing": True}
    if html is None:
        with _open(url) as found, tempfile.SpooledTemporaryFile(max_size=MAX_BYTES) as body:
            found.save_to(body, MAX_BYTES if found.is_page else get_settings().max_file_mb * 1024**2)
            body.seek(0)
            if not found.is_page:
                item_id = items.ingest_file(found.filename, body, found.mime, title=title.strip()[:300],
                                            notebook_id=notebook_id, tags=tags, source="web", source_ref=url)
                return {"id": item_id, "existing": False}
            html = decode_file(body.read())
    _check_scheme(url)
    extras = modules.on()
    for m in extras:
        if m.clip_page and (result := m.clip_page(html, url, title=title, notebook_id=notebook_id, tags=tags)):
            return result
    page = extract(html, url)
    with transaction() as c:
        item_id = items.create_item(
            c, kind="note", title=(title or page["title"]).strip()[:300], body_html=note_html(url, page["html"], selection),
            notebook_id=notebook_id, tags=tags, source="web", source_ref=url,
        )
        taken = any(m.clipped_note(c, item_id, html, url) for m in extras if m.clipped_note)
        if article.CLIP_ATTR in page["html"] and "<img" in page["html"]:
            items.enqueue(c, "clip_pictures", item_id, priority=items.PRIORITY_SOON)
        if not taken and ai.available() and not tags:
            items.enqueue(c, "organise", item_id)
    return {"id": item_id, "existing": False, **result_fields()}


def result_fields(result: dict | None = None) -> dict:
    """The fields modules add to a clip's result: as `result` has them, or as they are when no module took the page."""
    result = result or {}
    return {k: result.get(k, default) for m in modules.load() for k, default in m.clip_fields.items()}


def _check_scheme(url: str) -> None:
    if urlsplit(url).scheme not in ("http", "https"):
        raise ClipError("only http and https addresses can be clipped")


PICTURES = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/avif"}
MAX_PICTURES = 60


def keep_pictures(item_id: str) -> int:
    """Copy the pictures of a clipped page into the note, so the clip keeps them when the site changes or goes,
    and doesn't tell the site each time it's opened. A picture that can't be downloaded stays linked."""
    with connect() as c:
        linked = _linked_pictures(_body(c, item_id))
    copies = _download_pictures(item_id, linked)
    if not copies:
        return 0
    try:
        with transaction() as c:
            # Read again: the note may have been edited while the pictures downloaded.
            soup = _body(c, item_id)
            used = set()
            for img in _clipped_images(soup):
                if f := copies.get(img.get("src") or ""):
                    img["src"] = f"/api/files/{f.id}/content"
                    used.add(f.id)
            for f in copies.values():
                if f.id in used:
                    items.record_file(c, f)
                else:
                    f.discard()
            if used:
                c.execute("UPDATE items SET body_html = ? WHERE id = ?", (str(soup), item_id))
    except Exception:
        for f in copies.values():
            f.discard()
        raise
    return len(used)


def _body(c: sqlite3.Connection, item_id: str) -> BeautifulSoup:
    """An item's text, empty when the item has gone."""
    row = c.execute("SELECT body_html FROM items WHERE id = ?", (item_id,)).fetchone()
    return BeautifulSoup(row["body_html"] if row else "", "html.parser")


def _clipped_images(soup: BeautifulSoup) -> list[Tag]:
    """The pictures that came with a clipped page, not ones the user put in the note."""
    return [img for img in soup.find_all("img") if img.find_parent(attrs={article.CLIP_ATTR: True})]


def _linked_pictures(soup: BeautifulSoup) -> list[str]:
    """The addresses of clipped pictures still on their site, each once, in order."""
    srcs = [img.get("src") or "" for img in _clipped_images(soup)]
    return list(dict.fromkeys(s for s in srcs if s.startswith(("http://", "https://"))))[:MAX_PICTURES]


def _download_pictures(item_id: str, srcs: list[str]) -> dict[str, items.StoredFile]:
    copies: dict[str, items.StoredFile] = {}
    for src in srcs:
        try:
            final_url, data, mime = fetch(src)
        except (ClipError, httpx.HTTPError, ValueError):
            continue
        if mime in PICTURES:
            copies[src] = items.put_file(item_id, filename_for(final_url, mime), data, mime)
    return copies
