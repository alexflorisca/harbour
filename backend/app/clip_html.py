"""The HTML of a clipped article: which tags, attributes and layout it keeps, made safe and made to fit any window."""

import re
from urllib.parse import urljoin, urlsplit

from bs4 import Tag

KEEP_TAGS = {
    "div", "p", "span", "section", "article", "main", "header", "footer", "aside", "nav", "figure", "figcaption",
    "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "dl", "dt", "dd", "blockquote", "q", "cite", "pre", "code",
    "kbd", "samp", "var", "strong", "b", "em", "i", "u", "s", "strike", "del", "ins", "mark", "small", "sub", "sup",
    "abbr", "time", "address", "a", "img", "br", "hr", "wbr", "table", "caption", "colgroup", "col", "thead",
    "tbody", "tfoot", "tr", "th", "td", "details", "summary", "center", "font",
}
CARD_TAGS = {"div", "article", "section", "li", "figure", "a"}
# CSS properties kept from a page; anything else (positioning, animation, vendor extensions...) goes.
CSS_PROPS = {
    "color", "background-color", "font", "font-family", "font-size", "font-weight", "font-style", "font-variant",
    "line-height", "letter-spacing", "word-spacing", "text-align", "text-decoration", "text-decoration-line",
    "text-decoration-color", "text-decoration-style", "text-transform", "text-indent", "white-space", "word-break",
    "overflow-wrap", "vertical-align", "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
    "padding", "padding-top", "padding-right", "padding-bottom", "padding-left", "border", "border-top",
    "border-right", "border-bottom", "border-left", "border-width", "border-style", "border-color",
    "border-top-width", "border-right-width", "border-bottom-width", "border-left-width", "border-top-style",
    "border-right-style", "border-bottom-style", "border-left-style", "border-top-color", "border-right-color",
    "border-bottom-color", "border-left-color", "border-radius", "border-collapse", "border-spacing", "display",
    "flex", "flex-direction", "flex-wrap", "flex-grow", "flex-shrink", "flex-basis", "justify-content", "align-items",
    "align-self", "align-content", "gap", "row-gap", "column-gap", "order", "grid-template-columns", "grid-column",
    "grid-row", "float", "clear", "width", "max-width", "min-width", "height", "list-style-type", "list-style-position",
    "column-count", "table-layout", "caption-side", "object-fit", "aspect-ratio",
}
DISPLAYS = {"block", "inline", "inline-block", "flex", "inline-flex", "grid", "inline-grid", "list-item", "table",
            "table-row", "table-cell", "table-row-group", "table-header-group", "table-footer-group", "table-caption",
            "flow-root"}
# Values that say nothing beyond the default, which old clippers wrote out for every property.
DEFAULTS = {
    "background-color": {"transparent", "rgba(0, 0, 0, 0)", "rgba(0,0,0,0)", "initial"},
    "float": {"none"}, "clear": {"none"}, "vertical-align": {"baseline"}, "letter-spacing": {"normal", "0px"},
    "word-spacing": {"normal", "0px"}, "text-indent": {"0px", "0"}, "text-transform": {"none"},
    "white-space": {"normal"}, "max-width": {"none"}, "word-break": {"normal"}, "overflow-wrap": {"normal"},
    "font-variant": {"normal"}, "flex-grow": {"0"}, "flex-shrink": {"1"}, "flex-basis": {"auto"}, "order": {"0"},
    "column-count": {"auto"}, "table-layout": {"auto"}, "caption-side": {"top"}, "aspect-ratio": {"auto"},
    "object-fit": {"fill"}, "border-radius": {"0px", "0"}, "list-style-position": {"outside"},
    "text-decoration-color": set(), "text-decoration-style": {"solid"}, "align-self": {"auto"},
    "justify-content": {"normal", "flex-start"}, "align-items": {"normal", "stretch"},
    "align-content": {"normal"}, "gap": {"normal", "0px"}, "row-gap": {"normal", "0px"}, "column-gap": {"normal", "0px"},
    "flex-wrap": {"nowrap"}, "flex-direction": {"row"}, "grid-column": {"auto", "auto / auto"},
    "grid-row": {"auto", "auto / auto"}, "border-spacing": {"0px", "0px 0px"}, "border-collapse": {"separate"},
}
ZERO = {"0", "0px", "0em", "0%", "0pt"}
MAX_DATA_IMAGE = 400_000


def style_of(el: Tag) -> dict[str, str]:
    """An element's inline style as {property: value}, with url(...) values taken out first (they can hold ';')."""
    raw = el.get("style")
    if not raw or not isinstance(raw, str):
        return {}
    raw = re.sub(r"url\([^()]*\)", "url()", raw, flags=re.I)
    decls = {}
    for part in raw.split(";"):
        if ":" not in part or len(part) > 1000:  # no real one is that long
            continue
        prop, value = part.split(":", 1)
        prop, value = prop.strip().lower(), re.sub(r"\s*!important\s*$", "", value.strip(), flags=re.I)
        if prop and value:
            decls[prop] = value
    return decls


def sanitise(node: Tag, base: str | None, keep_local: bool) -> None:
    """Leave only the tags and attributes a clip may have, with their layout as safe inline styles."""
    for el in [node, *node.find_all(True)]:
        if el.decomposed:
            continue
        if el.name == "picture":
            for s in el.find_all("source"):
                s.decompose()
            el.unwrap()
            continue
        if el.name not in KEEP_TAGS:
            el.unwrap()
            continue
        if el.name == "img":
            kept = _image_attributes(el, base, keep_local)
            if kept is None:
                el.decompose()
                continue
        else:
            kept = _attributes(el, base, keep_local)
        decls = _layout(el)
        el.name = {"font": "span", "center": "div"}.get(el.name, el.name)
        css = _clean_css(el, decls)
        if css:
            kept["style"] = css
        el.attrs = kept


def _layout(el: Tag) -> dict[str, str]:
    """An element's style, with what old HTML said in attributes and tags as declarations too."""
    decls = style_of(el)

    def add(prop: str, attribute: str) -> None:
        if el.get(attribute):
            decls.setdefault(prop, str(el[attribute]))

    if el.name != "img":
        add("text-align", "align")
    add("background-color", "bgcolor")
    if el.name == "font":
        add("color", "color")
        add("font-family", "face")
    if el.name == "center":
        decls.setdefault("text-align", "center")
    if el.name in ("td", "th"):
        add("vertical-align", "valign")
    width = str(el.get("width") or "")
    if el.name in ("td", "th", "table") and width.rstrip("%").isdigit():
        decls.setdefault("width", width if width.endswith("%") else f"{width}px")
    return decls


def _attributes(el: Tag, base: str | None, keep_local: bool) -> dict[str, str]:
    """The attributes worth keeping on anything but a picture."""
    if el.name == "a":
        href = _safe_url(str(el.get("href") or ""), base, keep_local)
        kept = {"href": href} if href else {}
        if el.get("data-file-id"):
            kept["data-file-id"] = str(el["data-file-id"])
        return kept
    if el.name in ("td", "th"):
        return _numbers(el, "colspan", "rowspan")
    if el.name == "ol":
        return {a: str(el[a]) for a in ("start", "type", "reversed") if el.get(a) is not None}
    if el.name == "details" and el.get("open") is not None:
        return {"open": ""}
    return {}


def _image_attributes(img: Tag, base: str | None, keep_local: bool) -> dict[str, str] | None:
    """The attributes worth keeping on a picture. None for one not worth keeping itself."""
    src = _image_src(img, base, keep_local)
    if not src:
        return None
    size = _numbers(img, "width", "height")
    # Tracking pixels and spacers.
    if any(int(n) <= 2 for n in size.values()):
        return None
    return {"src": src, **{a: str(img[a])[:500] for a in ("alt", "title") if img.get(a)}, **size}


def _numbers(el: Tag, *names: str) -> dict[str, str]:
    return {a: str(el[a]) for a in names if str(el.get(a) or "").isdigit()}


def _image_src(img: Tag, base: str | None, keep_local: bool) -> str | None:
    src = img.get("src") or ""
    # Pages that load pictures as you scroll keep the real address elsewhere.
    for lazy in ("data-src", "data-lazy-src", "data-original", "data-url", "data-hi-res-src"):
        if img.get(lazy) and (not src or src.startswith("data:")):
            src = img[lazy]
    if (not src or src.startswith("data:")) and img.get("srcset"):
        candidates = [c.strip().split(" ")[0] for c in str(img["srcset"]).split(",") if c.strip()]
        if candidates:
            src = candidates[-1]
    if src.startswith("data:"):
        return src if re.match(r"data:image/(png|jpe?g|gif|webp);base64,", src, re.I) and len(src) < MAX_DATA_IMAGE else None
    return _safe_url(src, base, keep_local)


def _safe_url(value: str, base: str | None, keep_local: bool) -> str | None:
    value = (value or "").strip()
    if not value or value.startswith("#"):
        return None
    if keep_local and value.startswith("/api/files/"):
        return value
    full = urljoin(base, value) if base else value
    scheme = urlsplit(full).scheme.lower()
    if scheme in ("http", "https", "mailto"):
        return full
    return None


def _clean_css(el: Tag, decls: dict[str, str]) -> str:
    """The declarations worth keeping, made safe and made to fit a narrow window."""
    keep: dict[str, str] = {}
    for prop, value in decls.items():
        value = value.strip()
        if prop not in CSS_PROPS or not _safe_css(value) or not _worth_keeping(el, prop, value.lower()):
            continue
        if prop == "width" and re.fullmatch(r"[\d.]+(px|em|rem|pt)", value.lower()) and el.name != "img":
            # A fixed width becomes a largest width, so the page still fits a phone.
            keep.setdefault("max-width", value)
        else:
            keep[prop] = value
    _drop_undrawn_borders(keep)
    return "; ".join(f"{k}: {v}" for k, v in keep.items())


def _safe_css(value: str) -> bool:
    low = value.lower()
    return not any(bad in low for bad in ("url(", "expression", "javascript", "\\", "<"))


def _worth_keeping(el: Tag, prop: str, value: str) -> bool:
    if value in ("initial", "inherit", "unset", "revert") or value in DEFAULTS.get(prop, ()):
        return False
    if prop.startswith(("margin", "padding")):
        if value in ZERO or value.startswith("-"):
            return False
        # Room the page kept for a sidebar or menu that's gone.
        room = re.fullmatch(r"([\d.]+)px", value) if prop.endswith(("left", "right")) else None
        return not (room and float(room.group(1)) > 40)
    is_image = el.name == "img"
    match prop:
        case "display":
            return value in DISPLAYS
        case "min-width":
            return False
        case "max-width":
            return is_image or not value.endswith("%")
        case "height":
            return is_image
        case "width":
            return value != "auto" and (is_image or bool(re.fullmatch(r".*%|[\d.]+(px|em|rem|pt)", value, re.DOTALL)))
    return True


def _drop_undrawn_borders(keep: dict[str, str]) -> None:
    for side in ("top", "right", "bottom", "left"):
        style = keep.get(f"border-{side}-style", "").lower()
        width = keep.get(f"border-{side}-width", "").lower()
        if style in ("none", "hidden") or width in ZERO:
            for part in ("style", "width", "color"):
                keep.pop(f"border-{side}-{part}", None)
    for prop in ("border", "border-top", "border-right", "border-bottom", "border-left"):
        value = keep.get(prop, "").lower()
        if value in ("0", "none") or value.startswith(("none", "0px none", "0 none", "medium none", "0px")):
            keep.pop(prop, None)


INHERITED = ("color", "font-family", "font-size", "font-weight", "font-style", "line-height", "letter-spacing",
             "text-align")


def carry_inherited(node: Tag) -> None:
    """The article's font and colour, when they were set on the page around it (the body, a wrapper)."""
    own = style_of(node)
    carried = {}
    for parent in node.parents:
        if not isinstance(parent, Tag):
            continue
        for prop, value in style_of(parent).items():
            if prop in INHERITED and prop not in own and prop not in carried:
                carried[prop] = value
    if carried:
        node["style"] = "; ".join(f"{k}: {v}" for k, v in {**carried, **own}.items())


GRID_PROPS = ("display", "gap", "row-gap", "column-gap", "grid-template-columns", "justify-content", "align-items")


def fit(node: Tag) -> None:
    """Make the layout fit any window, and fit what's left of the page.

    Rows of columns wrap onto new lines when the window is narrow. Widths that shared a row with what was taken out
    (a sidebar, a menu) go, as do percentage widths on anything that isn't a column in a row."""
    for el in [node, *node.find_all(True)]:
        decls = _kept_style(el)
        if not decls:
            continue
        _fit_columns(el, decls)
        _drop(decls, "grid-column", "grid-row")
        if decls.get("display") == "flow-root":
            # Would squeeze a heading into the gap beside a floated picture.
            del decls["display"]
        if decls.get("width", "").endswith("%") and el.name not in ("img", "td", "th", "table", "col"):
            _share_row(el, decls, in_article=el is not node)
        if el is node:
            _drop(decls, "margin-left", "margin-right", "max-width", "float")
        if decls:
            el["style"] = "; ".join(f"{k}: {v}" for k, v in decls.items())
        else:
            del el["style"]


def _kept_style(el: Tag) -> dict[str, str]:
    """The declarations _clean_css wrote on an element."""
    return dict(d.split(": ", 1) for d in (el.get("style") or "").split("; ") if ": " in d)


def _drop(decls: dict[str, str], *props: str) -> None:
    for prop in props:
        decls.pop(prop, None)


def _fit_columns(el: Tag, decls: dict[str, str]) -> None:
    """Have an element that lays its children out in columns wrap them, or stop where there is nothing to lay out."""
    display = decls.get("display", "")
    flex, grid = display in ("flex", "inline-flex"), display in ("grid", "inline-grid")
    if not flex and not grid:
        return
    kids = el.find_all(True, recursive=False)
    if len(kids) < 2:
        _drop(decls, *GRID_PROPS, "flex-direction", "flex-wrap")
    elif grid and el.name == "dl":
        # Terms beside their descriptions.
        decls["grid-template-columns"] = "max-content minmax(0, 1fr)"
    elif grid and _is_cards(kids):
        decls["grid-template-columns"] = "repeat(auto-fit, minmax(min(100%, 14em), 1fr))"
    elif grid:
        _drop(decls, *GRID_PROPS)
    elif decls.get("flex-direction", "row") == "row":
        decls["flex-wrap"] = "wrap"


def _is_cards(kids: list[Tag]) -> bool:
    """Whether a grid holds a set of cards (three or more, each with words or a picture), laid out as many to a row
    as fit. Where a page placed things in its grid isn't kept, so any other grid (one that centred a column, or put a
    sidebar beside the text) becomes a plain block."""
    if len(kids) < 3 or len({k.name for k in kids}) > 1 or kids[0].name not in CARD_TAGS:
        return False
    sizes = [len(k.get_text(" ", strip=True)) for k in kids]
    return (all(n or k.find("img") for n, k in zip(sizes, kids, strict=True)) and max(sizes) < 3000
            and max(sizes) <= 5 * max(min(sizes), 40))


def _share_row(el: Tag, decls: dict[str, str], in_article: bool) -> None:
    """Turn a percentage width into a share of the row, for a column in one, and drop it otherwise."""
    width = decls.pop("width")
    row = el.parent if in_article else None
    if not isinstance(row, Tag) or _kept_style(row).get("display") not in ("flex", "inline-flex") \
            or len(row.find_all(True, recursive=False)) < 2:
        return
    # A column keeps its share of the row, and wraps below its neighbour before it gets too narrow.
    try:
        share = max(1, round(float(width[:-1])))
    except ValueError:
        share = 1
    decls["flex"] = f"{share} 1 14em"
    decls["min-width"] = "0"


MEANINGFUL_EMPTY = {"img", "br", "hr", "td", "th", "tr", "col", "colgroup", "wbr"}


def drop_empty(node: Tag) -> None:
    changed = True
    while changed:
        changed = False
        for el in node.find_all(True):
            if el.decomposed or el.name in MEANINGFUL_EMPTY:
                continue
            if not el.get_text(strip=True) and not el.find(MEANINGFUL_EMPTY - {"br", "wbr"}):
                el.decompose()
                changed = True
