"""Reading one file of an import as a note: Markdown as Obsidian, Notion, Bear and others write it, or plain text."""

import html
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import PurePosixPath
from urllib.parse import quote

from .. import markdown_io

MARKDOWN = (".md", ".markdown")
TEXT = (".txt",)
PICTURE = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".heic", ".bmp", ".avif", ".tiff")
MAX_NOTE_BYTES = 2 * 1024 * 1024
MAX_TITLE = 300
FRONT_MATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
FIRST_HEADING = re.compile(r"\A\s*#[ \t]++(.*[^ \t#\r\n])[ \t#]*(?:\r?\n|\Z)")
# An inline #tag, as Obsidian and Bear write them: a letter first, so "#1" and headings ("# Title") aren't tags,
# and not straight after a word or "/", so "page#part" in an address isn't one either.
HASHTAG = re.compile(r"(?<![\w&#/\\])#([^\W\d_][\w/-]*)")
# Notion ends every exported page and folder name with its 32 character id.
NOTION_ID = re.compile(r"(?<!\s)\s+([0-9a-f]{32})$")

# What Obsidian adds to Markdown. An embed or link by name: ![[picture.png|300]], [[Note#part|shown words]].
OBSIDIAN_REF = re.compile(r"(!?)\[\[([^\[\]|#\n]+)(#[^\[\]|\n]*)?(?:\|([^\[\]\n]*))?\]\]")
CALLOUT = re.compile(r"^([ \t]*(?:>[ \t]*)+)\[!([\w-]+)\][+-]?[ \t]*(.*)$", re.MULTILINE)
HIGHLIGHT = re.compile(r"==(?=[^\s=])([^=\n]{1,1000})(?<=\S)==")
BLOCK_ID = re.compile(r"(?<![ \t])[ \t]+\^[a-z0-9]{6}[ \t]*$", re.MULTILINE)
# A link to a file whose name has spaces, which Markdown wants in <> and some apps leave bare.
SPACED_LINK = re.compile(r"\]\((?![<#]|[a-z][a-z0-9+.-]*:)([^()<>\"\n]{1,400}\.\w{1,8})\)", re.IGNORECASE)
IMAGE_SIZE = re.compile(r"(!\[[^\[\]\n|]*)\|[\dx]+\]")

# Front matter that sets up the app it came from, or that Harbour's own export writes, and says nothing of the note.
PLUMBING = {
    "cssclass", "cssclasses", "publish", "permalink", "id", "uid", "uuid", "position", "layout", "draft", "template",
    "kanban-plugin", "excalidraw-plugin", "notebook", "source", "url", "summary", "pinned", "icon", "banner", "cover",
    "latitude", "longitude", "altitude", "linter-yaml-title-alias", "slug", "lastmod",
}
CREATED = ("created", "date created", "created at", "created_at", "creation date", "date")
UPDATED = ("updated", "modified", "date modified", "updated at", "updated_at", "last modified")


@dataclass
class Draft:
    """A note read from an import and not yet saved. Its links and pictures still point at files of the archive."""

    title: str
    body_html: str = ""
    tags: list[str] = field(default_factory=list)
    created_at: str | None = None
    updated_at: str | None = None
    # Other names its app's notes may link to it by.
    aliases: list[str] = field(default_factory=list)
    # The notebook it belongs in: None for its folder's, "" for none.
    notebook: str | None = None
    # Left in its old app's bin, so not brought over.
    trashed: bool = False

    def fields(self) -> dict:
        """What `items.create_item` takes of it."""
        return {k: v for k in ("title", "body_html", "tags", "created_at", "updated_at") if (v := getattr(self, k)) is not None}


def clean_name(stem: str) -> str:
    return NOTION_ID.sub("", stem).strip() or stem


def _value(text: str):
    """A front matter value: JSON where it is JSON (Harbour's own export writes it that way), otherwise the text."""
    text = text.strip()
    if text[:1] in ('"', "["):
        try:
            return json.loads(text)
        except ValueError:
            pass
    if text[:1] == "[" and text[-1:] == "]":
        return [v for part in text[1:-1].split(",") if (v := part.strip().strip("'\""))]
    return text.strip("'\"")


def date(value) -> str | None:
    """A date or time as stored, in UTC; a time with no zone is taken as UTC."""
    try:
        when = datetime.fromisoformat(str(value).strip())
    except ValueError:
        return None
    return (when if when.tzinfo else when.replace(tzinfo=UTC)).astimezone(UTC).isoformat(timespec="seconds")


def front_matter(block: str) -> dict[str, str | list]:
    """A note's front matter by lower-case name, each value as text or a list. Reads the plain `name: value` lines and
    `- item` lists people and apps write, not all of YAML."""
    meta: dict[str, str | list] = {}
    key = ""
    for line in block.splitlines():
        if key and (item := re.match(r"\s*-\s+(.+)", line)):
            if not isinstance(meta[key], list):
                meta[key] = [meta[key]] if meta[key] else []
            meta[key].append(_value(item[1]))
            continue
        name, colon, raw = line.partition(":")
        if colon and name.strip() and not name[0].isspace():
            key = name.strip().lower()
            meta[key] = _value(raw)
    return meta


def _listed(value: str | list | None) -> list[str]:
    """A list from front matter, also where it is written on one line: `a, b`, or `a b` for tags."""
    if isinstance(value, str):
        value = re.split(r"\s*,\s*" if "," in value else r"\s+", value)
    return [t for t in (str(v).strip().strip("'\"").lstrip("#") for v in value or []) if t]


def _first_date(meta: dict, names: tuple[str, ...]) -> str | None:
    return next((day for n in names if (day := date(meta.pop(n, "")))), None)


def properties(pairs: list[tuple[str, str]]) -> str:
    """What an app keeps about a note beside its text, such as a status or an author, as lines to start the note."""
    lines = [f"<strong>{html.escape(k)}:</strong> {html.escape(v)}" for k, v in pairs if v]
    return f"<p>{'<br>'.join(lines)}</p>" if lines else ""


def text_html(text: str) -> str:
    """Plain text as a note's body: a paragraph for each block of lines, and its "- [ ]" lines as a checklist."""
    out = []
    for paragraph in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = paragraph.split("\n")
        if paragraph.strip() and all(re.match(r"\s*[-*] \[[ xX]\]", line) for line in lines):
            out.append(markdown_io.to_html("\n".join(line.strip() for line in lines)))
        elif paragraph.strip():
            out.append(f"<p>{html.escape(paragraph).replace(chr(10), '<br>')}</p>")
    return "".join(out)


def _asides(text: str) -> str:
    """Notion's callouts, <aside> blocks holding Markdown, as quotes."""
    first, *rest = text.split("<aside>")
    out = [first]
    for part in rest:
        inside, closed, after = part.partition("</aside>")
        if closed:
            icon, _, words = inside.strip().partition("\n")
            # Its icon comes on a line of its own.
            inside = f"{icon} {words.lstrip()}" if len(icon.strip()) <= 4 and words.strip() else inside.strip()
            out += ["\n", *(f"> {line}\n" for line in inside.splitlines()), after]
        else:
            out += ["<aside>", part]
    return "".join(out)


def _callout(m: re.Match) -> str:
    title = m[3].strip() or m[2].replace("-", " ").capitalize()
    return f"{m[1]}**{title}**"


def _app_markdown(text: str, is_file: Callable[[str], bool]) -> str:
    """Markdown with what Obsidian and Notion add to it put as standard Markdown. `is_file` says whether a name is a
    file in the archive other than a note."""

    def ref(m: re.Match) -> str:
        embed, name, shown = m[1], m[2].strip(), (m[4] or "").strip()
        if is_file(name):
            label = name if embed or not shown else shown
            return f"{'!' if name.lower().endswith(PICTURE) else ''}[{label}](<{quote(name)}>)"
        # Showing a note inside another becomes a link to it. A missing file is left as written.
        return m[0][1:] if embed and not re.search(r"\.\w{2,5}$", name) else m[0]

    def change(part: str) -> str:
        part = OBSIDIAN_REF.sub(ref, part)
        part = CALLOUT.sub(_callout, part)
        part = HIGHLIGHT.sub(r"**\1**", part)
        part = BLOCK_ID.sub("", part)
        part = IMAGE_SIZE.sub(r"\1]", part)
        part = SPACED_LINK.sub(lambda m: f"](<{m[1]}>)" if " " in m[1] else m[0], part)
        return part.replace("%%", "")

    return markdown_io.outside_code(_asides(text), change)


def markdown_note(name: str, text: str, is_file: Callable[[str], bool] = lambda name: False, titled: bool = False) -> Draft:
    """A Markdown file as a note. Front matter gives the title, tags and dates where it has them; otherwise the first
    heading names it, then its file name; `titled` means the name given is its title, so a heading stays in the text.
    What else the front matter says is kept as lines at the top."""
    named, tags, aliases, kept = "", [], [], ""
    created = updated = None
    if m := FRONT_MATTER.match(text):
        text = text[m.end():]
        meta = front_matter(m[1])
        title = meta.pop("title", "")
        named = title if isinstance(title, str) else ""
        tags = _listed(meta.pop("tags", None)) + _listed(meta.pop("tag", None))
        aliases = [str(a) for v in (meta.pop("aliases", []), meta.pop("alias", [])) for a in (v if isinstance(v, list) else [v]) if a]
        created, updated = _first_date(meta, CREATED), _first_date(meta, UPDATED)
        kept = properties([(k[:1].upper() + k[1:], ", ".join(map(str, v)) if isinstance(v, list) else v)
                           for k, v in meta.items() if k not in PLUMBING or str(v).startswith(("http://", "https://"))])
    # The board settings an Obsidian kanban plugin keeps at the end of its notes.
    text = text.partition("%% kanban:settings")[0]
    if titled:
        named = name
    title = named or clean_name(name)
    heading = FIRST_HEADING.match(text)
    if heading and (not named or heading[1] == named):
        title = _plain(heading[1])
        text = text[heading.end():]
    body = markdown_io.to_html(_app_markdown(text, is_file), line_breaks=True)
    return Draft(title[:MAX_TITLE], kept + body, with_hashtags(tags, text), created, updated or created, aliases)


def _plain(heading: str) -> str:
    """A heading's words, without the Markdown around them."""
    if not re.search(r"[*_`\[~=\\]", heading):
        return heading
    return markdown_io.plain(heading) or heading


def with_hashtags(tags: list[str], text: str) -> list[str]:
    """The tags given, then any #tags in the text outside code, each once. The #tags stay in the text."""
    found: list[str] = []
    markdown_io.outside_code(text, lambda part: found.extend(m[1].rstrip("/-") for m in HASHTAG.finditer(part)) or part)
    return unique([*tags, *found])


def unique(tags: list[str]) -> list[str]:
    first: dict[str, str] = {}
    for t in tags:
        if t:
            first.setdefault(t.lower(), t)
    return list(first.values())


def text_note(path: str, data: bytes, is_file: Callable[[str], bool] = lambda name: False) -> Draft | None:
    """A Markdown or text file as a note, or None for any other file."""
    p = PurePosixPath(path)
    if p.suffix.lower() not in MARKDOWN + TEXT or len(data) > MAX_NOTE_BYTES:
        return None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    if p.suffix.lower() in TEXT:
        return Draft(clean_name(p.stem), text_html(text))
    return markdown_note(p.stem, text, is_file)
