"""Find the article on a web page and keep it as it looks, without the page around it.

A clip keeps the article's own layout: its headings, pictures, captions, columns, tables, colours and fonts. What
goes is everything around it: the site's header and menus, sidebars, footers, share buttons, related links,
comment sections and anything hidden. Pages clipped from the browser arrive with their styles written onto each
element (the clipper reads them from the page), so the layout survives without the site's style sheets.

The article is found with trafilatura, which is good at telling an article's text from the rest of a page but
keeps only the text: the element on the page that holds nearly all of that text is the article, and is kept whole.
When trafilatura finds nothing, paragraphs of running text (long, with few links) stand in for its text.

The result is one `<div data-clip="article">`, which the note editor shows as the page it came from.
"""

import re
from urllib.parse import unquote, urlsplit

import trafilatura
from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from .clip_html import carry_inherited, drop_empty, fit, sanitise, style_of

# Marks the block in a note body; the editor shows it as a page of its own.
CLIP_ATTR = "data-clip"

DROP_WITH_CONTENT = {
    "script", "style", "noscript", "template", "head", "title", "meta", "link", "base", "svg", "math", "object",
    "embed", "applet", "canvas", "audio", "video", "source", "track", "map", "area", "input", "button", "select",
    "textarea", "option", "dialog", "frame", "frameset", "iframe", "portal",
}
# Blocks that hold the article's running text, for finding it.
TEXT_BLOCKS = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "td", "th", "dd", "dt",
               "figcaption", "caption", "address"}
CONTAINERS = {"div", "section", "article", "main", "span", "font", "center", "body"}
INLINE_TAGS = {"a", "span", "em", "strong", "b", "i", "u", "s", "small", "code", "abbr", "time", "sub", "sup", "mark",
               "cite", "q", "font", "kbd", "del", "ins", "img", "br"}
CHROME_TAGS = {"nav", "aside", "footer"}
CHROME_ROLES = {"navigation", "banner", "contentinfo", "complementary", "search", "dialog", "alertdialog", "menu",
                "menubar", "toolbar", "tablist"}
# Class and id words of page furniture, on pages that still carry them.
CHROME_WORDS = re.compile(
    r"(^|[-_\s])(nav|navbar|menu|header|masthead|footer|sidebar|side-?bar|widget|share|sharing|social|comments?|"
    r"disqus|related|recommended|more-stories|newsletter|subscribe|signup|promo|sponsor(ed)?|advert|ads?|adslot|"
    r"banner|cookie|consent|gdpr|popup|modal|overlay|breadcrumbs?|pagination|pager|toolbar|print|skip|"
    r"jump-?link|outbrain|taboola|paywall|tags?-?list|editsection|mw-editsection|noprint|navbox|catlinks|"
    r"mw-jump|hatnote|metadata|centralnotice|sitenotice|fundrais\w*|donate|donation)($|[-_\s])", re.I)
ARTICLE_WORDS = re.compile(r"(^|[-_\s])(article|post|entry|story|content|body|text|main|prose)($|[-_\s])", re.I)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _direct_text(el: Tag) -> str:
    return "".join(str(c) for c in el.children if isinstance(c, NavigableString) and not isinstance(c, Comment))


def _hidden(el: Tag) -> bool:
    if el.has_attr("hidden") or (el.get("aria-hidden") or "").lower() == "true" and not el.find("img"):
        return True
    st = style_of(el)
    return st.get("display", "").lower() == "none" or st.get("visibility", "").lower() in ("hidden", "collapse")


def _words(el: Tag) -> str:
    cls = el.get("class") or []
    return " ".join([*(cls if isinstance(cls, list) else [cls]), el.get("id") or ""])


def _is_chrome(el: Tag) -> bool:
    """Page furniture by its tag, role or name: menus, banners, sidebars, footers, share bars and the like."""
    if el.name in CHROME_TAGS or (el.get("role") or "").lower() in CHROME_ROLES:
        return True
    if el.name == "header" and not el.find(("h1", "h2")):
        return True
    words = _words(el)
    return bool(words and CHROME_WORDS.search(words) and not ARTICLE_WORDS.search(words))


def _link_density(el: Tag) -> float:
    text = len(el.get_text(" ", strip=True))
    if not text:
        return 0.0
    return sum(len(a.get_text(" ", strip=True)) for a in el.find_all("a")) / text


def _strip_inactive(root: Tag) -> None:
    for c in root.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for tag in root.find_all(DROP_WITH_CONTENT):
        tag.decompose()
    for tag in root.find_all(True):
        if not tag.decomposed and _hidden(tag):
            tag.decompose()


# A run this long without a space, tag or quote is data, not words.
_DATA = re.compile(r"""(?<![^\s<>"'])[^\s<>"']{4000,}""")


def for_reading(html: str) -> str:
    """A page for trafilatura, which is after its words: some of its patterns take minutes over one endless word, and
    the whole server waits for them."""
    return _DATA.sub("", html)


def _main_text(html: str, url: str | None) -> str:
    try:
        text = trafilatura.extract(for_reading(html), url=url, output_format="txt", include_tables=True, include_comments=False,
                                   include_links=False, include_images=False, favor_recall=True)
    except Exception:  # noqa: BLE001 - a page trafilatura can't read is found the other way
        text = None
    return text or ""


def _text_units(root: Tag):
    """The pieces of running text on the page: text blocks, and text written straight into containers (as old
    pages and Evernote clips do)."""
    for el in root.find_all(True):
        if el.name in TEXT_BLOCKS:
            if el.find_parent(TEXT_BLOCKS - {"td", "th"}) is None or el.name in ("p", "li"):
                yield el, el.get_text(" ", strip=True)
        elif el.name in CONTAINERS | {"td", "th"} and len(_direct_text(el).strip()) >= 20:
            yield el, _direct_text(el)


def _weights(root: Tag, main: str) -> dict[int, int]:
    """How much of the article's text each element holds, by id(element)."""
    weights: dict[int, int] = {}
    # trafilatura writes list items as "- item" and table rows as "a | b".
    clean = [re.sub(r"^\s*([-*•]|\d+\.)\s+", "", line) for line in main.splitlines()]
    cells = [c for line in clean for c in line.split(" | ")]
    main_norm = _norm(" ".join(cells))
    lines = {_norm(line) for line in clean + cells if line.strip()}
    use_main = len(main_norm) >= 200
    for el, text in _text_units(root):
        t = _norm(text)
        if len(t) < 2:
            continue
        if use_main:
            hit = t in lines or (len(t) >= 12 and t[:80] in main_norm)
        else:
            hit = len(t) >= 60 and _link_density(el) < 0.4
        if not hit:
            continue
        node = el
        while node is not None and node is not root.parent:
            weights[id(node)] = weights.get(id(node), 0) + len(t)
            node = node.parent
    return weights


def _choose(root: Tag, weights: dict[int, int]) -> Tag | None:
    """The deepest element holding nearly all of the article's text, widened to take in its heading and lead
    picture when they sit just outside it."""
    total = weights.get(id(root), 0)
    if total < 150:
        return None
    node = root
    while True:
        best = max((c for c in node.find_all(True, recursive=False)), key=lambda c: weights.get(id(c), 0), default=None)
        if best is None or weights.get(id(best), 0) < 0.8 * total:
            break
        node = best
    # The title, byline and lead picture often sit just outside the text's own container.
    text_len = len(node.get_text(" ", strip=True))
    while node.parent is not None and node.parent is not root and node is not root:
        parent = node.parent
        extra = len(parent.get_text(" ", strip=True)) - text_len
        if extra <= max(300, 0.15 * text_len) or (parent.name == "article" and extra <= 0.3 * text_len):
            node = parent
            text_len += max(extra, 0)
        else:
            break
    # The article's own heading (and the byline and summary with it) a little further out.
    if node is not root and not node.find("h1"):
        for parent in node.parents:
            if parent is root or not isinstance(parent, Tag):
                break
            extra = len(parent.get_text(" ", strip=True)) - text_len
            if extra > max(1500, 0.6 * text_len):
                break
            if parent.find("h1"):
                node = parent
                break
    return node


def _prune(node: Tag, weights: dict[int, int]) -> None:
    """Take out the furniture inside the article: menus, share bars, related links and what trails the text."""
    total = weights.get(id(node), 0) or 1
    for el in node.find_all(True):
        if not el.decomposed and _is_furniture(el, weights, total):
            el.decompose()
    for text in node.find_all(string=SCRIPT_TEXT):
        text.extract()
    _cut_tail(node, weights)
    _cut_after_text(node, weights)


def _is_furniture(el: Tag, weights: dict[int, int], total: int) -> bool:
    if _is_ad(el):
        return True
    # Links and emphasis within the article's own sentences are part of them.
    if el.name in INLINE_TAGS and weights.get(id(el.parent), 0) and \
            len(el.parent.get_text(strip=True)) > len(el.get_text(strip=True)) + 20:
        return False
    if _is_junk(el):
        return True
    weight = weights.get(id(el), 0)
    if weight > 0.1 * total:
        return False
    return _is_chrome(el) or (weight == 0 and (_is_search_box(el) or _is_link_list(el) or _is_picture_menu(el)))


def _is_search_box(el: Tag) -> bool:
    text = el.get_text(" ", strip=True)
    return len(text) <= 150 and re.match(r"\W*search\b", text, re.I) is not None and _is_widget(el)


def _has_picture(el: Tag) -> bool:
    return el.name in ("img", "br", "hr") or el.find("img") is not None


def _is_link_list(el: Tag) -> bool:
    return not _has_picture(el) and len(el.get_text(strip=True)) > 0 and _link_density(el) > 0.6


def _cut_after_text(node: Tag, weights: dict[int, int]) -> None:
    """Take out whatever follows the last of the text without being part of it: "more from", sign-up boxes, page
    tools."""
    def holds_text(el: Tag) -> bool:
        return el.find(lambda t: weights.get(id(t), 0) > 0) is not None

    last = None
    for el in node.find_all(True):
        if weights.get(id(el), 0) and not holds_text(el):
            last = el
    if last is None:
        return
    for el in list(last.find_all_next(True)):
        if not el.decomposed and _inside(el, node) and weights.get(id(el), 0) == 0 \
                and not _has_picture(el) and not holds_text(el):
            el.decompose()


# Short bits of page furniture that survive as text: ad labels, share counts, edit links.
JUNK_TEXT = re.compile(
    r"^\W*(advertisement|advert|ad|ads|sponsored( content)?|promoted|\d[\d,.]*k?\s*(shares?|comments?|likes?|views?)|"
    r"shares?|share (this|on \w+)|tweet( this)?|pin it|print( this)?|e-?mail( this)?|\[?edit\]?|edit source|"
    r"this page has been shared .*|view these tweets\.?|loading\W*|skip to (main )?content|"
    r"(related|recommended|more)( stories| articles| posts| from .{0,40})?:?|read more|continue reading|"
    r"comments?( \(\d+\))?|leave a (comment|reply)|sign up|subscribe( now)?|follow us( on .{0,30})?|"
    r"back to top|top of page|cookie (settings|preferences))\W*$", re.I)
SHARE_WORDS = {"share", "shares", "shared", "sharing", "this", "article", "post", "page", "story", "like", "likes",
               "tweet", "tweets", "retweet", "pin", "pinit", "it", "email", "mail", "print", "comment", "comments",
               "follow", "us", "on", "reddit", "facebook", "twitter", "linkedin", "pinterest", "whatsapp", "google",
               "digg", "stumbleupon", "tumblr", "buffer", "pocket", "flipboard", "x", "save", "send", "recommend",
               "views", "view", "k", "m"}
SHARE_VERBS = {"share", "shares", "shared", "sharing", "like", "likes", "tweet", "tweets", "retweet", "pin", "pinit",
               "email", "print", "comment", "comments", "follow", "save", "send", "recommend", "views"}
SCRIPT_TEXT = re.compile(r"\w\.write(ln)?\(|^\s*(var|function|window\.|google_ad|googletag)\b")


# Where the article ends and the site's own lists begin.
TAIL_MARKER = re.compile(
    r"^\W*(also on .{1,60}|\d*\s*comments?|(show|hide|view) (all )?comments|leave a (comment|reply|message)\W*|"
    r"no one has commented yet\W*|.{0,20}register with disqus|comments powered by disqus|join the discussion|recommended( for you)?|"
    r"you (may|might) also like|more (from|on) .{1,60}|related (articles|posts|stories|reading)|read next|"
    r"popular (now|posts|stories)|most (read|popular)|trending( now)?)\W*$", re.I)


def _is_tail_marker(text: str) -> bool:
    return len(text) <= 300 and bool(TAIL_MARKER.match(text))


AD_LINK = re.compile(r"doubleclick|googleadservices|googlesyndication|adsystem|adclick|assoc-amazon|"
                     r"amazon\.[a-z.]+/.*[?&]tag=|/aff(iliate)?[/_]|utm_medium=(cpc|display|affiliate)", re.I)


# Inside these, short bits of text are part of what they say: an ingredient's quantity, an ISBN, a date in a
# byline, a string in code.
IN_TEXT = TEXT_BLOCKS | {"code", "pre", "kbd", "samp", "cite", "q", "time", "table", "ol"}


def _is_widget(el: Tag) -> bool:
    """Not inside the article's sentences, lists, tables or code: a candidate for page furniture."""
    return el.find_parent(IN_TEXT) is None


def _only_icons(el: Tag) -> bool:
    return all(str(img.get("width") or "99").isdigit() and int(img.get("width") or 99) <= 40 for img in el.find_all("img"))


def _is_junk(el: Tag) -> bool:
    if el.name in INLINE_TAGS - {"a", "span"} or el.find_parent(("pre", "code")) is not None or not _only_icons(el):
        return False
    text = el.get_text(" ", strip=True)
    if not 0 < len(text) <= 80:
        return False
    # Unmistakable anywhere: share notices, edit links and rules drawn with underscores.
    if (len(text) >= 15 and JUNK_TEXT.match(text)) or re.fullmatch(r"\[\s*edit\s*\]|[_\-–—=*~\s]{3,}", text, re.I):
        return True
    if not _is_widget(el):
        return False
    if JUNK_TEXT.match(text):
        return True
    if el.name == "ul":
        # A list of share buttons and their tallies.
        lis = el.find_all("li", recursive=False)
        return bool(lis) and all(_share_text(li.get_text(" ", strip=True)) for li in lis)
    if el.name in ("td", "th", "tr", "li"):
        return False
    # Share buttons and their tallies ("SHARE THIS ARTICLE: Like 151", "1.6k", "472 88"); not dates (11.25.13).
    return _share_text(text)


def _share_text(text: str) -> bool:
    if re.search(r"\d+[./-]\d+[./-]\d+", text):
        return False
    counts = re.findall(r"\b\d[\d,.]*[km]?\b", text.lower())
    words = re.findall(r"[^\W\d_]+", re.sub(r"\b\d[\d,.]*[km]?\b", " ", text.lower()))
    if not words:
        return bool(counts) and len(text) <= 16
    return all(w in SHARE_WORDS for w in words) and any(w in SHARE_VERBS for w in words)


# Ad pictures, by their file name (ads, banners, sponsor and shop pictures, standard ad sizes) or their alt text.
AD_PICTURE = re.compile(r"amazon|banner|advert|sponsor|(^|[_\-.\s])ads?([_\-.\s]|$)|(?<!\d)(728x90|300x250|336x280|"
                        r"160x600|120x600|300x600|320x50|468x60|970x90|970x250|234x60|88x31|125x125)(?!\d)", re.I)
AD_ALT = re.compile(r"\b(advertisement|sponsored|ads via)\b|^ad$|^amazon_|_amazon_", re.I)


def _is_ad(el: Tag) -> bool:
    if el.name == "img":
        name = unquote((el.get("src") or "").split("?")[0].rsplit("/", 1)[-1])
        if not name.startswith("content") and AD_PICTURE.search(name) or AD_ALT.search(el.get("alt") or ""):
            return True
    if el.name == "img" and el.get("usemap"):
        return True  # an image map: a menu drawn as one picture
    if el.name == "a" and el.find("img") and AD_LINK.search(el.get("href") or ""):
        return True
    return el.name == "img" and bool(AD_LINK.search(el.get("src") or ""))


def _cut_tail(node: Tag, weights: dict[int, int]) -> None:
    """Drop a comments box or "more from" list that follows the article, from its heading on."""
    total = weights.get(id(node), 0) or 1
    for el in node.find_all(("h2", "h3", "h4", "h5", "h6", "p", "div", "span", "strong", "b", "a", "li")):
        if el.decomposed or not _is_widget(el) and el.name not in TEXT_BLOCKS or \
                not _is_tail_marker(el.get_text(" ", strip=True)):
            continue
        after = list(el.find_all_next(True))
        rest = sum(weights.get(id(t), 0) for t in after if _inside(t, node) and t.name in TEXT_BLOCKS)
        before = total - rest
        if rest > 0.6 * total or before < 150:
            continue
        for t in after:
            if not t.decomposed and _inside(t, node):
                t.decompose()
        el.decompose()
        return


def _is_picture_menu(el: Tag) -> bool:
    """A row of picture links with no words: a site's menu or share buttons drawn as pictures."""
    if el.get_text(strip=True):
        return False
    imgs = el.find_all("img")
    return len(imgs) >= 3 and all(img.find_parent("a") is not None for img in imgs)


def _inside(el: Tag, node: Tag) -> bool:
    return any(p is node for p in el.parents)


def find_article(html: str, url: str | None = None, keep_local: bool = False) -> str | None:
    """The article on a page as layout HTML in a `<div data-clip="article">`, or None when there isn't one.

    `keep_local` keeps pictures and files already stored in Harbour (/api/files/...), for notes re-made from an
    import."""
    soup = BeautifulSoup(html, "lxml")
    main = _main_text(html, url)
    root = soup.body or soup
    _strip_inactive(root)
    weights = _weights(root, main)
    node = _choose(root, weights)
    # A page that is mostly links (a home page, an index) has no article to keep.
    if node is None or _link_density(node) > 0.5:
        return None
    if node.name in ("body", "html"):
        node.name = "div"
    carry_inherited(node)
    _prune(node, weights)
    sanitise(node, url, keep_local)
    drop_empty(node)
    fit(node)
    if not node.get_text(strip=True):
        return None
    inner = node.decode_contents() if node.name == "div" and not node.get("style") else str(node)
    return f'<div {CLIP_ATTR}="article">{inner.strip()}</div>'


def evernote_clip_url(body_html: str) -> str | None:
    """The address an Evernote web clip came from, when the note is one: Evernote's own marker, or the source
    link the importer puts last under a page that kept its styles."""
    m = re.search(r"--en-clipped-source-url:\s*([^;\"']+)", body_html)
    if m and m.group(1).strip().startswith(("http://", "https://")):
        return m.group(1).strip()
    soup = BeautifulSoup(body_html, "lxml")
    body = soup.body
    if body is None:
        return None
    last = [c for c in body.children if isinstance(c, Tag) or str(c).strip()]
    if not last or not isinstance(last[-1], Tag) or last[-1].name != "p":
        return None
    links = last[-1].find_all("a")
    if len(links) != 1 or links[0].get_text(strip=True) != last[-1].get_text(strip=True):
        return None
    href = links[0].get("href") or ""
    if not href.startswith(("http://", "https://")) or "evernote.com" in urlsplit(href).netloc:
        return None
    # A note someone wrote, with a link to where it came from, stays as written: clips carry the page's styles.
    if body_html.count("style=") < 5:
        return None
    return href


def _prose(soup) -> int:
    """How much running text there is: sentences long enough to be read rather than scanned."""
    return sum(len(t) for _el, t in _text_units(soup) if len(t.strip()) >= 80 and "." in t)


def reformat_evernote_clip(body_html: str, keep_local: bool = True) -> str | None:
    """An imported Evernote web clip laid out as Harbour's own clips are: its source address first, then the
    article without the page around it. None when the note isn't a clip or no article is found in it."""
    url = evernote_clip_url(body_html)
    if not url or CLIP_ATTR in body_html:
        return None
    soup = BeautifulSoup(body_html, "lxml")
    body = soup.body
    if body is not None:
        # The importer's source link, at the end, goes to the top as on other clips.
        tail = [c for c in body.children if isinstance(c, Tag)]
        if tail and tail[-1].name == "p" and tail[-1].find("a", href=url):
            tail[-1].decompose()
    before = len(soup.get_text(" ", strip=True))
    layout = find_article(str(soup), url, keep_local=keep_local)
    if not layout:
        return None
    clip = BeautifulSoup(layout, "lxml")
    after = len(clip.get_text(" ", strip=True))
    prose_before = _prose(soup)
    # Left as it is: a page with nothing around the article to take away, and anything that isn't an article
    # (a booking, a receipt, a form), whose layout matters more than any clutter.
    if after >= 0.99 * before or prose_before < 600 or _prose(clip) < 200:
        return None
    from .clipper import note_html

    return note_html(url, layout)
