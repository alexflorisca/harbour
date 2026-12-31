"""Each plant as a Markdown file with its photo beside it, for the export."""

import logging
from urllib.parse import quote

from app.db import new_id
from app.export import Files, Part, safe_name, unique_name
from app.portable import Kept, in_storage

from . import plants, records

log = logging.getLogger(__name__)


def _write() -> Files:
    taken: set[str] = set()
    for p in records.records([]):
        name = unique_name(safe_name(p["title"], "Plant"), taken)
        text = f"# {p['title']}\n\n" + "".join(f"- {line}\n" for line in p["text"].split("\n"))
        try:
            photo = plants.photo(p["id"])
        except (OSError, plants.NotFound):
            log.warning("the photo of plant %s isn't in storage", p["id"])
            photo = None
        if photo:
            yield f"Plants/{name}.jpg", photo, f"plants/{p['id']}"
            text += f"\n![{p['title']}]({quote(name)}.jpg)\n"
        yield f"Plants/{name}.md", text


part = Part("plants", "Plants", "Each plant’s photo, care and watering", ("plants",), _write, (
    Kept("plants", order="position", refs={"task_id": "tasks"}, leave=("photo_key", "picture_key"), called="Plants",
         attached=in_storage("photo_key", lambda row: f"plants/{new_id()}.jpg", at="photo_at")),
), lambda made: plants.start_library())
