"""A photo for every recipe: the one the recipe's page publishes, or else one made on this computer.

Recipes saved from the web bring their own photo (see `recipes.save_image`). A recipe typed in, pasted, or from a page
without a photo gets one made by a local image model, from Claude's description of the finished dish. Without Claude
(Settings → AI), recipes wait for it. `tick` looks for such recipes about once a minute, so this holds for recipes
added later, not only the ones there now.

The model runs as its own program (by default mflux's Z-Image Turbo, installed with `uv tool install mflux`) so its
libraries never meet the server's. Set HARBOUR_RECIPE_PHOTO_COMMAND to use another command that takes --prompt,
--width, --height, --seed and --output, or to an empty value to turn this off. With no such program installed,
nothing happens.
"""

import hashlib
import io
import json
import logging
import os
import shlex
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta

from app import ai, items
from app.db import kv_get, kv_set, transaction

from . import recipes

log = logging.getLogger(__name__)

JOB = "recipe_photo"
DEFAULT_COMMAND = "mflux-generate-z-image-turbo --quantize 4 --steps 9"
WIDTH, HEIGHT = 768, 576
# A first run downloads the model (several GB), so it gets plenty of time.
TIMEOUT_SECONDS = 60 * 60
# A recipe being typed in is left alone until it has been quiet this long.
QUIET = timedelta(minutes=10)
# Less than this much text is an empty recipe template or a title on its own: nothing to picture yet.
MIN_TEXT = 120
RETRY_FAILED = timedelta(days=1)
TRIED_KEY = "recipe_photo_tried"
DEFAULT_TITLES = {"", "new recipe", "untitled", "untitled recipe"}


def command() -> list[str] | None:
    """The image program and its options, or None when it is turned off or isn't installed."""
    raw = os.environ.get("HARBOUR_RECIPE_PHOTO_COMMAND", DEFAULT_COMMAND).strip()
    if not raw:
        return None
    if os.name == "nt":
        raw = raw.replace("\\", "\\\\")  # Part of a path there, not an escape.
    args = shlex.split(raw)
    # The server may run with a short PATH (launchd); `uv tool install` puts programs here.
    found = shutil.which(args[0]) or shutil.which(args[0], path=os.path.expanduser("~/.local/bin"))
    return [found, *args[1:]] if found else None


# ---------- which recipes need one ----------


def _tried() -> set[str]:
    return set(json.loads(kv_get(TRIED_KEY) or "[]"))


def _mark_tried(item_id: str) -> None:
    # Each recipe gets one go: a picture someone deletes isn't made again, and a model that fails doesn't loop.
    kv_set(TRIED_KEY, json.dumps(sorted(_tried() | {item_id})))


def forget(item_id: str) -> None:
    kv_set(TRIED_KEY, json.dumps(sorted(_tried() - {item_id})))


def needs_photo(title: str, body_html: str, body_text: str) -> bool:
    return ("<img" not in body_html and title.strip().lower() not in DEFAULT_TITLES
            and len(body_text.strip()) >= MIN_TEXT)


def candidates() -> list[str]:
    """Recipes with no picture, not being typed in, not waiting for their page's photo, and not tried before."""
    cutoff = (datetime.now(UTC) - QUIET).isoformat(timespec="seconds")
    tried = _tried()
    with transaction() as c:
        rows = c.execute(
            """SELECT i.id, i.title, i.body_html, i.body_text FROM items i
               JOIN item_tags it ON it.item_id = i.id JOIN tags t ON t.id = it.tag_id AND t.name = ?
               WHERE i.kind = 'note' AND i.trashed_at IS NULL AND instr(i.body_html, '<img') = 0
                 AND i.updated_at < ?
                 AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.item_id = i.id AND j.status IN ('pending', 'running')
                                 AND j.type IN ('recipe', 'recipe_image', ?))
                 -- A recipe whose photo failed waits a day before another go.
                 AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.item_id = i.id AND j.type = ? AND j.status = 'failed'
                                 AND j.updated_at > ?)
               ORDER BY i.updated_at DESC""",
            (recipes.TAG, cutoff, JOB, JOB, (datetime.now(UTC) - RETRY_FAILED).isoformat(timespec="seconds")),
        ).fetchall()
    return [r["id"] for r in rows if r["id"] not in tried and needs_photo(r["title"], r["body_html"], r["body_text"])]


def tick() -> bool:
    """Queue a photo for the next recipe without one. One at a time: each takes the model a minute or two."""
    if not command() or not ai.available():
        return False
    with transaction() as c:
        if c.execute("SELECT 1 FROM jobs WHERE type = ? AND status IN ('pending', 'running')", (JOB,)).fetchone():
            return False
    todo = candidates()
    if not todo:
        return False
    with transaction() as c:
        # Background work: it waits for anything a person is waiting on.
        items.enqueue(c, JOB, todo[0], priority=-1)
    return True


# ---------- making one ----------


STYLE = ("served at home, on a wooden kitchen table, soft natural daylight, shallow depth of field, realistic food "
         "photography, no text, no people, no hands")

DESCRIBE = ("You write prompts for an image model that makes a photo of a home-cooked dish from a recipe. Describe what "
            "the finished dish looks like as served: its colour and texture, what it is served in, any garnish. Picture "
            "the end result of the method (a blended soup is smooth, a stew is chunky), not the raw ingredients. One or "
            "two sentences, starting with the dish's name. No list of ingredients, no quantities, no steps.")


def describe(title: str, text: str) -> str | None:
    """What the finished dish looks like, in Claude's words; None when Claude isn't set up or can't answer.

    An image model given the ingredients draws them literally (whole potatoes and a cube of butter beside a leek
    soup), and its name alone isn't enough for a less familiar dish (kitchari came out as a stir-fry), so Claude
    describes the dish as served from the recipe's text."""
    if not ai.available():
        return None
    try:
        response = ai.client().messages.create(
            model=ai.model(), max_tokens=300, system=DESCRIBE,
            messages=[{"role": "user", "content": f"{title}\n\n{text[:4000]}"}],
        )
    except Exception:  # noqa: BLE001 - the dish's name alone still makes a picture
        log.warning("couldn't ask Claude to describe %r; using its name", title, exc_info=True)
        return None
    answer = " ".join(b.text for b in response.content if b.type == "text").strip()
    return answer[:600] or None


def prompt(description: str) -> str:
    return f"An appetising photograph of a finished dish. {description.rstrip('.')}. {STYLE.capitalize()}."


def generate(description: str, seed: int) -> bytes:
    """A JPEG of the dish, from the local image model."""
    from PIL import Image

    cmd = command()
    if not cmd:
        raise RuntimeError("no image model is installed (uv tool install mflux)")
    env = {**os.environ, "PATH": os.environ.get("PATH", "") + os.pathsep + os.path.expanduser("~/.local/bin")}
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "photo.png")
        done = subprocess.run(
            [*cmd, "--prompt", prompt(description), "--width", str(WIDTH), "--height", str(HEIGHT),
             "--seed", str(seed), "--output", out],
            capture_output=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_SECONDS, check=False, env=env, cwd=tmp,
        )
        if done.returncode != 0 or not os.path.exists(out):
            raise RuntimeError(f"the image model failed: {(done.stderr or done.stdout)[-500:]}")
        with Image.open(out) as img:
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=85)
    return buf.getvalue()


def make(item_id: str) -> None:
    """The job: make a photo for this recipe and put it at the top of the note, unless it has one by now."""
    item = items.get_item(item_id)
    if not needs_photo(item["title"], item["body_html"], item["body_text"]):
        return
    description = describe(item["title"], item["body_text"])
    if not description:
        # Not marked tried: it is picked up again once Claude can answer.
        raise RuntimeError("Claude couldn't describe the dish")
    _mark_tried(item_id)
    seed = int(hashlib.sha256(item_id.encode()).hexdigest()[:8], 16)
    log.info("making a photo for the recipe %r", item["title"])
    data = generate(description, seed)
    recipes.attach_photo(item_id, "photo.jpg", data, "image/jpeg")
