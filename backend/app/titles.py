"""Give untitled notes, voice memos and generically named files a short descriptive title, locally."""

import importlib.util
import logging
import re
import threading
from collections.abc import Iterator

from . import idle
from .config import get_settings
from .hf import local_first
from .weights import aligned

log = logging.getLogger(__name__)

MAX_INPUT_CHARS = 2000
MAX_TITLE_CHARS = 80

# Names cameras, scanners and recorders give files, a date and time among them. A file the user named themselves keeps its name.
GENERIC_NAME = re.compile(
    r"""^(
        (img|vid|mov|mvi|gopr|dji|dsc|dscn|pxl|photo|image|video|scan|scanned\ document|document|doc|file|untitled|audio|recording|
         new\ recording|voice\ memo|voice\ note|memo|note|screenshot|screen\ shot|whatsapp\ (image|audio|ptt)|ptt|rec)?
        [\s._()-]*
        [\d\s._:()-]*
        (at[\d\s._:()apm-]*)?
        |[0-9a-f]{8,}
        |(?=.*\d)(((mon|tues?|wed(nes)?|thu(rs)?|fri|sat(ur)?|sun)(day)?|jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|
         aug(ust)?|sept?(ember)?|oct(ober)?|nov(ember)?|dec(ember)?|at|am|pm|\d+(st|nd|rd|th|am|pm)?)([\s._:,()-]+|$))+
    )$""",
    re.IGNORECASE | re.VERBOSE,
)

FILLER = re.compile(r"^(?:(?:so|um+|uh+|er+|okay|ok|right|well|like|yeah|hi|hello|hey)[\s,.]+)+", re.IGNORECASE)

PROMPT = (
    "You write short titles for notes, like an email subject line. Reply with only the title: 3 to 7 words, "
    "no quotes, no full stop. Describe what the note is about; don't add facts that aren't in it."
)

# Loaded models by name: titles and spoken commands may share one or use their own.
_models: dict[str, tuple] = {}
_lock = threading.Lock()


def titles_available() -> bool:
    return get_settings().auto_titles != "off"


# Placeholder titles other apps give notes; imported ones count as missing even though they weren't set by Harbour.
PLACEHOLDER = re.compile(r"^(untitled( (note|document|page))?|new (note|document|page)|no title)( ?\d+)?$", re.IGNORECASE)


# Starts of titles older versions made from an attachment line or a page header.
STALE_AUTO_TITLE = re.compile(r"^(📎|page \d+\b)", re.IGNORECASE)


def needs_title(title: str, title_is_auto: bool) -> bool:
    title = (title or "").strip()
    return not title or bool(PLACEHOLDER.match(title)) or (
        title_is_auto and len(title) <= 300 and bool(GENERIC_NAME.match(title) or STALE_AUTO_TITLE.match(title))
    )


def clean_title(raw: str) -> str:
    line = next((ln[:1000] for ln in raw.strip().splitlines() if ln.strip()), "")
    line = re.sub(r"^(title|subject)\s*:\s*", "", line.strip(), flags=re.IGNORECASE)
    line = line.strip().strip("\"'“”‘’*#").strip()
    line = re.sub(r"[.。!]+$", "", line).strip()
    if len(line) > MAX_TITLE_CHARS:
        line = line[:MAX_TITLE_CHARS].rsplit(" ", 1)[0]
    return line[:1].upper() + line[1:]


PAGE_NUMBER = re.compile(r"^[-–—\s]*(page\s*)?\d+(\s*(of|/)\s*\d+)?[-–—\s]*$", re.IGNORECASE)


ATTACHMENT_LINE = re.compile(r"^📎")
_tokenizer = None


def _wordlist_tokenizer():
    """The embedding model's tokenizer, used as an English word list: it keeps common words whole and breaks
    OCR noise into fragments. None when meaning search isn't installed."""
    global _tokenizer
    if _tokenizer is None:
        if importlib.util.find_spec("transformers") is None:
            _tokenizer = False
            return None
        try:
            from transformers import AutoTokenizer

            _tokenizer = local_first(AutoTokenizer.from_pretrained, get_settings().embed_model)
        except Exception:
            # Loading can fail for a moment, as when another model is loading alongside: try again next time.
            log.warning("couldn't load the word list tokenizer", exc_info=True)
            return None
    return _tokenizer or None


SHORT_WORDS = frozenset(
    "a i am an as at be by do dr go he hi hm if in is it me mr ms my no of ok on or pm re so to tv uk up us we".split()
)


def _is_word(word: str, tokenizer) -> bool:
    if len(word) <= 2:
        return word in SHORT_WORDS
    return len(tokenizer.tokenize(word)) == 1


def looks_garbled(line: str) -> bool:
    """True for a line with no words, or one that is mostly not English words (allowing for a name or two)."""
    words = re.findall(r"[^\W\d_]+", line.lower())
    if not words:
        return True
    tokenizer = _wordlist_tokenizer()
    if not tokenizer:
        return False
    real = sum(_is_word(w, tokenizer) for w in words)
    return real / len(words) < (0.5 if len(words) <= 2 else 0.6)


def _lines(text: str) -> list[str]:
    lines = [ln.strip() for ln in text.splitlines()[:200]]
    return [ln for ln in lines if ln and not PAGE_NUMBER.match(ln) and not ATTACHMENT_LINE.match(ln)]


def heuristic_title(text: str, scanned: str = "", max_words: int = 8) -> str:
    """A title from the first line or sentence of `text`, or failing that of `scanned` (OCR text), skipping
    the noise OCR leaves at the top of a scan. Empty rather than a title made of noise."""
    lines = _lines(text)
    if not lines:
        lines = _lines(scanned)
        while lines and looks_garbled(lines[0]):
            lines.pop(0)
    if not lines:
        return ""
    # A short first line is usually a heading; otherwise lines are wrapped prose, so take the first sentence.
    if len(lines) > 1 and len(lines[0].split()) <= max_words and not lines[1][:1].islower():
        first = FILLER.sub("", lines[0])
    else:
        text = FILLER.sub("", " ".join(lines))
        first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    words = first.split()
    title = " ".join(words[:max_words]).rstrip(",;:-")
    return clean_title(title + ("…" if len(words) > max_words else ""))


def _load(name: str | None = None):
    name = name or get_settings().title_model
    if name not in _models:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        device = "mps" if torch.backends.mps.is_available() else "cpu"
        log.info("loading title model %s on %s", name, device)
        tokenizer = local_first(AutoTokenizer.from_pretrained, name)
        model = aligned(local_first(
            AutoModelForCausalLM.from_pretrained, name, dtype=torch.float16 if device == "mps" else torch.float32
        )).to(device)
        model.eval()
        _models[name] = (tokenizer, model, device)
    idle.used("text model", _free, _lock)
    return _models[name]


def _free() -> bool:
    loaded = bool(_models or _mlx_models)
    _models.clear()
    _prefixes.clear()
    _mlx_models.clear()
    _mlx_prefixes.clear()
    return loaded


def loaded(name: str) -> bool:
    return name in _models or (_mlx_repo(name) or "") in _mlx_models


_warming: set[str] = set()
_warm_lock = threading.Lock()


def warm_soon(name: str | None = None) -> None:
    """Start loading a local model in the background (about ten seconds), so it is ready by the time it is needed.
    Without a name it is the title model, and nothing happens unless titles come from the local model."""
    if name is None and get_settings().auto_titles != "local":
        return
    name = name or get_settings().title_model
    with _warm_lock:
        if loaded(name) or name in _warming:
            return
        _warming.add(name)

    def load() -> None:
        try:
            with _lock:
                if repo := _mlx_repo(name):
                    _load_mlx(repo)
                else:
                    _load(name)
        except Exception:
            log.exception("couldn't load the local model %s", name)
        finally:
            with _warm_lock:
                _warming.discard(name)

    threading.Thread(target=load, name="recall-warm-titles", daemon=True).start()


# The model's reading of fixed opening messages, kept so each call only reads what's new. Keyed by model and text.
_prefixes: dict[tuple[str, int], object] = {}
MAX_PREFIXES = 4


def generate(messages: list[dict], max_new_tokens: int, model_name: str | None = None, fixed: int = 0) -> str:
    """Run a local model (the title model unless named) on a chat and return its reply. Shared by titles, recipe
    extraction and spoken commands. The first `fixed` messages, such as instructions and examples, must be the
    same on every call: the model reads them once and keeps that, which saves most of the time for a short chat."""
    if repo := _mlx_repo(model_name or get_settings().title_model):
        try:
            with _lock:
                from mlx_lm import generate as mlx_generate

                model, tokenizer = _load_mlx(repo)
                prompt, cache = _mlx_prompt(repo, model, tokenizer, messages, fixed)
                reply = mlx_generate(model, tokenizer, prompt, max_tokens=max_new_tokens, prompt_cache=cache)
                _mlx_failures.pop(repo, None)
                return reply
        except Exception:
            # A passing failure, such as an import racing another thread's, mustn't switch this model to PyTorch:
            # that loads a second, larger copy. Only one that keeps happening does.
            if not _mlx_gave_up(repo):
                raise

    import torch

    with _lock:
        tokenizer, model, device = _load(model_name)
        inputs = tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, return_tensors="pt", return_dict=True
        ).to(device)
        cache = _prefix_cache(tokenizer, model, device, messages[:fixed], inputs["input_ids"][0]) if fixed else None
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False, past_key_values=cache)
        return tokenizer.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)


def _prefix_cache(tokenizer, model, device, prefix: list[dict], ids):
    """A copy of the model's state after reading `prefix`, or None when the chat doesn't start with it."""
    import copy

    import torch
    from transformers import DynamicCache

    start = tokenizer.apply_chat_template(prefix, return_tensors="pt", return_dict=True)["input_ids"][0].to(device)
    if len(start) >= len(ids) or not torch.equal(ids[: len(start)], start):
        return None
    key = (model.name_or_path, hash(tuple(start.tolist())))
    if key not in _prefixes:
        cache = DynamicCache()
        with torch.no_grad():
            model(input_ids=start[None], past_key_values=cache, use_cache=True)
        while len(_prefixes) >= MAX_PREFIXES:
            _prefixes.pop(next(iter(_prefixes)))
        _prefixes[key] = cache
    return copy.deepcopy(_prefixes[key])


# On a Mac with Apple silicon, local models run on MLX, in 8-bit copies: about twice as fast as full-size models
# through PyTorch, in half the memory, and in testing they wrote the same replies. A machine short of memory pushes
# idle models out to disk, so the first request after a pause then waits for them to be read back.
_mlx_models: dict[str, tuple] = {}
_mlx_prefixes: dict[tuple[str, int], object] = {}
_mlx_failed: set[str] = set()


def _mlx_repo(name: str) -> str | None:
    """The MLX copy of a model, or None when MLX isn't installed or failed with it."""
    if importlib.util.find_spec("mlx_lm") is None:
        return None
    repo = f"mlx-community/{name.rsplit('/', 1)[-1]}-8bit"
    return None if repo in _mlx_failed else repo


MLX_TRIES = 3
_mlx_failures: dict[str, int] = {}


def _mlx_gave_up(repo: str) -> bool:
    """Counts a failure; True once there have been MLX_TRIES in a row and PyTorch takes over."""
    _mlx_failures[repo] = _mlx_failures.get(repo, 0) + 1
    if _mlx_failures[repo] < MLX_TRIES:
        log.warning("local model %s failed on MLX", repo, exc_info=True)
        return False
    log.exception("local model %s keeps failing on MLX; using PyTorch from now on", repo)
    _mlx_failed.add(repo)
    _mlx_models.pop(repo, None)
    return True


def _load_mlx(repo: str):
    if repo not in _mlx_models:
        from mlx_lm import load

        log.info("loading local model %s on MLX", repo)
        _mlx_models[repo] = load(repo)
    idle.used("text model", _free, _lock)
    return _mlx_models[repo]


def _mlx_prompt(repo: str, model, tokenizer, messages: list[dict], fixed: int):
    """The prompt for MLX, with a copy of the model's state after the first `fixed` messages when there are any,
    so only the rest is read."""
    import copy

    full = tokenizer.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
    if not fixed:
        return full, None
    start = tokenizer.apply_chat_template(messages[:fixed], tokenize=False)
    if not full.startswith(start) or len(full) == len(start):
        return full, None
    key = (repo, hash(start))
    if key not in _mlx_prefixes:
        import mlx.core as mx
        from mlx_lm.models.cache import make_prompt_cache

        cache = make_prompt_cache(model)
        model(mx.array(tokenizer.encode(start))[None], cache=cache)
        mx.eval([c.state for c in cache])
        while len(_mlx_prefixes) >= MAX_PREFIXES:
            _mlx_prefixes.pop(next(iter(_mlx_prefixes)))
        _mlx_prefixes[key] = cache
    return tokenizer.encode(full[len(start):], add_special_tokens=False), copy.deepcopy(_mlx_prefixes[key])


def generate_stream(messages: list[dict], max_new_tokens: int) -> Iterator[str]:
    """As generate, but yields the reply as it is written."""
    if repo := _mlx_repo(get_settings().title_model):
        with _lock:
            from mlx_lm import stream_generate

            model, tokenizer = _load_mlx(repo)
            prompt, _ = _mlx_prompt(repo, model, tokenizer, messages, 0)
            for part in stream_generate(model, tokenizer, prompt, max_tokens=max_new_tokens):
                yield part.text
        return

    import torch
    from transformers import TextIteratorStreamer

    with _lock:
        tokenizer, model, device = _load()
        inputs = tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, return_tensors="pt", return_dict=True
        ).to(device)
        streamer = TextIteratorStreamer(tokenizer, skip_prompt=True, skip_special_tokens=True)

        failed: list[BaseException] = []

        def run() -> None:
            try:
                with torch.no_grad():
                    model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False, streamer=streamer)
            except BaseException as e:
                failed.append(e)
            finally:
                # Without this, a failed generate leaves the reader below waiting forever, holding the model lock.
                streamer.end()

        thread = threading.Thread(target=run, name="recall-ask-local", daemon=True)
        thread.start()
        try:
            yield from streamer
        finally:
            thread.join()
        if failed:
            raise failed[0]


def model_available() -> bool:
    return get_settings().auto_titles == "local"


def _model_title(text: str) -> str:
    return generate([
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": f"Write a title for this note:\n\n{text[:MAX_INPUT_CHARS]}"},
    ], max_new_tokens=24)


def make_title(text: str, scanned: str = "") -> str:
    """Title from typed or transcribed `text` and OCR `scanned` text."""
    text, scanned = text.strip(), scanned.strip()
    if not text and not scanned:
        return ""
    if get_settings().auto_titles == "local":
        try:
            title = clean_title(_model_title("\n\n".join(t for t in (text, scanned) if t)))
            if 2 <= len(title) <= MAX_TITLE_CHARS:
                return title
        except Exception:
            log.exception("local title model failed; using the first sentence instead")
    return heuristic_title(text, scanned)
