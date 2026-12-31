"""Markdown in and out of note bodies, for agents (MCP) and the export.

The editor keeps a checklist as `<ul data-type="taskList">` with `<li data-type="taskItem" data-checked=…>`. Plain
Markdown has `- [ ] milk` instead. Both directions are converted here, so a checklist an agent writes can be ticked
in the app, and one ticked in the app reads back with its ticks."""

import re
from collections.abc import Callable
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup, NavigableString, Tag
from markdown_it import MarkdownIt
from markdownify import MarkdownConverter

TASK = re.compile(r"^\s*\[([ xX])\](?:\s+|$)")
CODE = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`", re.DOTALL)
# [[Note]], [[Note|shown words]] or [[Note#heading]], as Obsidian and other Markdown note apps link notes. Not an
# embed, ![[picture.png]].
WIKILINK = re.compile(r"(?<!!)\[\[([^\[\]|#]+)(?:#[^\[\]|]*)?(?:\|([^\[\]]+))?\]\]")
YOUTUBE_HOSTS = re.compile(r"^(?:(?:www|m|music)\.)?(?:youtube\.com|youtube-nocookie\.com)$")
YOUTUBE_ID = re.compile(r"^[\w-]{11}$")
BARE_URL = re.compile(r"(?<![\w/\"'=])(https?://[^\s<>\"')\]]*[^\s<>\"')\].,;:!?])")


# A footnote's mark. CommonMark has no footnotes and reads "[^1]: word" as a link's address, which would lose the word.
FOOTNOTE = re.compile(r"\[\^([^\]\s]{1,40})\]")


def outside_code(text: str, change: Callable[[str], str]) -> str:
    """The text with `change` made to each stretch of it that isn't code."""
    out, at = [], 0
    for m in CODE.finditer(text):
        out += [change(text[at:m.start()]), m[0]]
        at = m.end()
    return "".join(out) + change(text[at:])


def to_html(text: str, line_breaks: bool = False) -> str:
    """Markdown as a note's body. `line_breaks` keeps each line on a line of its own, as note apps show them; standard
    Markdown runs the lines of a paragraph together."""
    md = MarkdownIt("commonmark", {"breaks": line_breaks}).enable(["table", "strikethrough"])
    soup = BeautifulSoup(md.render(outside_code(text, lambda t: FOOTNOTE.sub(r"\\[\1]", t))), "html.parser")
    for ul in soup.find_all("ul"):
        _checklists(soup, ul)
    # The editor holds a picture as a block of its own, so one alone in a paragraph would leave an empty line.
    for img in soup.find_all("img"):
        p = img.parent
        if p.name == "p" and not p.get_text(strip=True) and len(p.find_all(True)) == 1:
            p.replace_with(img)
    # A YouTube video's address on a line of its own becomes the video, as it does when pasted into the editor.
    for p in soup.find_all("p"):
        if len(p.find_all(True)) <= 1 and (video := youtube_video(p.get_text(strip=True))):
            p.replace_with(_video(soup, *video))
    # A bare address in the text becomes a link, as it would when typed into the editor.
    _replace_text(soup, BARE_URL, lambda m: _link(soup, m[1], m[1]))
    return str(soup).strip()


def answer_to_html(text: str, line_breaks: bool = False) -> str:
    """An answer from Ask as a note's body, with no pictures and no links but Harbour's own, as in the app's
    answerNote.ts: a source someone else wrote could have talked the AI into an address with words from other notes in
    it. Any HTML in it stays as text."""
    md = MarkdownIt("commonmark", {"breaks": line_breaks, "html": False}).enable(["table", "strikethrough"])
    soup = BeautifulSoup(md.render(text), "html.parser")
    for img in soup.find_all("img"):
        img.replace_with(img.get("alt", ""))
    for a in soup.find_all("a"):
        if not re.match(r"/(?![/\\])", a.get("href", "")):
            a.unwrap()
    for ul in soup.find_all("ul"):
        _checklists(soup, ul)
    return str(soup).strip()


def plain(text: str) -> str:
    """A line of Markdown as its words alone."""
    return BeautifulSoup(MarkdownIt("commonmark").renderInline(text), "html.parser").get_text().strip()


def _checklists(soup: BeautifulSoup, ul: Tag) -> None:
    """Turns the "[ ]" lines of a list into a checklist. The editor's lists are all ticks or all bullets, so a list
    with both becomes one list after another."""
    items = ul.find_all("li", recursive=False)
    ticks = [bool(TASK.match(li.get_text())) for li in items]
    if not any(ticks):
        return
    current, was = ul, None
    for li, tick in zip(items, ticks, strict=True):
        if was is not None and tick != was:
            new = soup.new_tag("ul")
            current.insert_after(new)
            current = new
        if current is not ul:
            current.append(li.extract())
        was = tick
        if not tick:
            continue
        current["data-type"] = "taskList"
        first = next(s for s in li.descendants if isinstance(s, NavigableString) and s.strip())
        li["data-type"] = "taskItem"
        li["data-checked"] = "true" if TASK.match(first)[1] in "xX" else "false"
        first.replace_with(TASK.sub("", first, count=1))


def youtube_video(text: str) -> tuple[str, int] | None:
    """The id and start (in seconds) of the YouTube video an address points at: a watch page, a youtu.be link, a
    Short, a live stream or an embed. None for anything else, a channel or a playlist included."""
    text = text.strip()
    if not text or re.search(r"\s", text):
        return None
    try:
        url = urlparse(text if re.match(r"^[a-z]+://", text, re.I) else f"https://{text}")
    except ValueError:  # "[like this]", which reads as half an IPv6 address
        return None
    if url.scheme not in ("http", "https"):
        return None
    host, parts, query = (url.hostname or "").lower(), [p for p in url.path.split("/") if p], parse_qs(url.query)
    video = None
    if host in ("youtu.be", "www.youtu.be"):
        video = parts[0] if parts else None
    elif YOUTUBE_HOSTS.match(host) and parts:
        if parts[0] == "watch":
            video = (query.get("v") or [None])[0]
        elif parts[0] in ("shorts", "live", "embed", "v") and len(parts) > 1:
            video = parts[1]
    if not video or not YOUTUBE_ID.match(video):
        return None
    return video, _start_seconds((query.get("t") or query.get("start") or [""])[0])


def _start_seconds(t: str) -> int:
    if re.fullmatch(r"\d+s?", t):
        return int(t.rstrip("s"))
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", t)
    return (int(m[1] or 0) * 60 + int(m[2] or 0)) * 60 + int(m[3] or 0) if m and t else 0


def youtube_watch_url(video: str, start: int = 0) -> str:
    return f"https://www.youtube.com/watch?v={video}" + (f"&t={start}s" if start else "")


def _video(soup: BeautifulSoup, video: str, start: int):
    """The video as the editor keeps it, so it plays in the note."""
    box = soup.new_tag("div", attrs={"data-youtube-video": ""})
    src = f"https://www.youtube-nocookie.com/embed/{video}" + (f"?start={start}" if start else "")
    box.append(soup.new_tag("iframe", attrs={"src": src, "allowfullscreen": "true", "title": "YouTube video",
                                             "referrerpolicy": "strict-origin-when-cross-origin"}))
    return box


def _link(soup: BeautifulSoup, href: str, text: str):
    a = soup.new_tag("a", href=href)
    a.string = text
    return a


def _replace_text(soup: BeautifulSoup, pattern: re.Pattern, make) -> bool:
    """Replaces each match of `pattern` in the text, outside links and code, with what `make(match)` returns (a
    tag, or None to leave that match as it is). Returns whether anything changed."""
    changed = False
    for s in list(soup.find_all(string=pattern)):
        if s.find_parent(["a", "code", "pre"]):
            continue
        new, at = [], 0
        for m in pattern.finditer(str(s)):
            if (tag := make(m)) is None:
                continue
            new += [NavigableString(str(s)[at:m.start()]), tag]
            at = m.end()
        if new:
            s.replace_with(*[n for n in new if n], NavigableString(str(s)[at:]))
            changed = True
    return changed


def link_notes(html: str, find) -> str | None:
    """The body with each [[Note]] turned into a link to the note `find(name)` returns the id of, or None when no
    link matched a note."""
    soup = BeautifulSoup(html, "html.parser")

    def make(m: re.Match):
        item_id = find(m[1].strip())
        return _link(soup, f"/?item={item_id}", (m[2] or m[1]).strip()) if item_id else None

    return str(soup) if _replace_text(soup, WIKILINK, make) else None


def to_markdown(html: str, **options) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for li in soup.select('li[data-type="taskItem"]'):
        mark = "[x] " if li.get("data-checked") == "true" else "[ ] "
        for label in li.find_all("label", recursive=False):
            label.decompose()
        (li.find("p") or li).insert(0, NavigableString(mark))
    # A video in the note reads as its address on a line of its own, which most Markdown apps show as the video.
    for box in soup.select("div[data-youtube-video]"):
        frame = box.find("iframe")
        video = youtube_video(frame.get("src", "")) if frame else None
        if video:
            url = youtube_watch_url(*video)
            p = soup.new_tag("p")
            p.append(_link(soup, url, url))
            box.replace_with(p)
    options.setdefault("code_language_callback", _code_language)
    # Converting the parsed body rather than its HTML saves parsing every note twice, which was most of an export.
    try:
        return MarkdownConverter(**options).convert_soup(soup).strip()
    except RecursionError:
        # A page nested thousands deep: its words alone, rather than no export at all.
        from .items import html_to_text

        return html_to_text(html)


def _code_language(pre) -> str | None:
    """The language a code block was marked with (`<code class="language-py">`), kept on its ``` fence."""
    code = pre.find("code")
    for name in (code.get("class") or []) if code else []:
        if name.startswith("language-"):
            return name.removeprefix("language-")
    return None
