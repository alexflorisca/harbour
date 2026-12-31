"""A note that begins with a YouTube video is named after the video, as a note app names a pasted link."""

import logging
import threading
from functools import lru_cache

import httpx
from bs4 import BeautifulSoup, Tag

from .markdown_io import youtube_video, youtube_watch_url
from .titles import needs_title

log = logging.getLogger(__name__)

OEMBED = "https://www.youtube.com/oembed"
TIMEOUT = 10
_lock = threading.Lock()


def first_video(body_html: str) -> str | None:
    """The id of the YouTube video a note begins with: the first thing in it, empty lines before it aside."""
    if "data-youtube-video" not in (body_html or ""):
        return None
    soup = BeautifulSoup(body_html, "html.parser")
    for el in soup.children:
        if not isinstance(el, Tag):
            if str(el).strip():
                return None
            continue
        if el.has_attr("data-youtube-video"):
            frame = el.find("iframe")
            video = youtube_video(frame.get("src", "")) if frame else None
            return video[0] if video else None
        if el.name == "p" and not el.get_text(strip=True) and not el.find(True, recursive=True):
            continue
        return None
    return None


def wants_video_title(item: dict) -> bool:
    """Whether the note's title is Harbour's to set from its video: none yet, a placeholder, or one Harbour made."""
    return (item.get("kind") == "note" and bool(item.get("title_is_auto") or needs_title(item["title"], False))
            and first_video(item.get("body_html") or "") is not None)


@lru_cache(maxsize=256)
def _fetch_title(video: str) -> str:
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        r = client.get(OEMBED, params={"url": youtube_watch_url(video), "format": "json"})
        r.raise_for_status()
        return " ".join(str(r.json().get("title") or "").split())


def video_title(video: str) -> str:
    """The video's title on YouTube, or "" when it can't be had (offline, private or removed)."""
    try:
        with _lock:
            return _fetch_title(video)
    except Exception as e:
        log.info("couldn't get the title of YouTube video %s: %s", video, e)
        return ""
