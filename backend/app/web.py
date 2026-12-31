"""Small things API routes share, in core and in modules."""

import re
from urllib.parse import quote

# A calendar date, as a path or query parameter. Only days there are: no 31 April, and 29 February in leap years alone.
DAY = (r"^((19|20|21)\d{2}-((0[1-9]|1[0-2])-(0[1-9]|1\d|2[0-8])|(0[13-9]|1[0-2])-(29|30)|(0[13578]|1[02])-31)"
       r"|((19|2[01])(0[48]|[2468][048]|[13579][26])|2000)-02-29)$")

# An id a device chose for something it made, so it can go on changing it before the server has heard of it.
NEW_ID = r"^[0-9a-f]{32}$"


# Uploaded files are served from the app's own origin, so only types a browser won't run as a page are shown inline.
INLINE_SAFE = ("image/png", "image/jpeg", "image/gif", "image/webp", "image/heic", "image/avif", "application/pdf", "text/plain")


MIME_RE = re.compile(r"[a-z0-9][a-z0-9.+-]*/[a-z0-9][a-z0-9.+-]*")


def file_headers(filename: str, mime: str, download: bool) -> tuple[str, dict[str, str]]:
    """The Content-Type to send and the headers that go with it. Anything not known to be safe is a download."""
    norm = mime.split(";", 1)[0].strip().lower()
    valid = bool(MIME_RE.fullmatch(norm))
    inline = valid and not download and (norm in INLINE_SAFE or norm.split("/")[0] in ("audio", "video"))
    ascii_name = filename.encode("ascii", "replace").decode().replace('"', "").replace("\r", "").replace("\n", "")
    return (norm if inline else "application/octet-stream"), {
        "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{ascii_name}"; '
                               f"filename*=UTF-8''{quote(filename)}",
        "X-Content-Type-Options": "nosniff",
    }


SESSION_COOKIE = "recall_session"
