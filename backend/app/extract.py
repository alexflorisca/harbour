"""Turn stored files into searchable text: PDF text layers, OCR, Office docs and audio transcription."""

import html
import importlib.util
import io
import logging
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import idle
from .config import get_settings
from .hf import local_repo as _local_repo
from .pictures import open_picture

log = logging.getLogger(__name__)

# Below this many characters per page a PDF is treated as a scan and OCR'd.
MIN_CHARS_PER_PAGE = 40


@dataclass
class Extraction:
    text: str
    searchable_pdf: bytes | None = None


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def ocrmypdf_available() -> bool:
    return shutil.which("ocrmypdf") is not None


def extract(data: bytes | Path, filename: str, mime: str, progress: Callable[[str], None] | None = None,
            ocr: bool = True) -> Extraction:
    """The text of a file, given as bytes or as a path on disk. A path lets a PDF or recording be read from the
    file as needed rather than held in memory whole. `progress`, if given, gets partial text during long work
    (transcription). Without `ocr`, scans and images give only the text they already carry, which is far quicker."""
    name = filename.lower()
    if mime == "application/pdf" or name.endswith(".pdf"):
        return _pdf(data, ocr)
    if mime.startswith("audio/") or mime.startswith("video/") or name.endswith((".m4a", ".mp3", ".wav", ".webm", ".ogg", ".opus", ".flac")):
        return Extraction(transcribe(data, filename, progress))
    if isinstance(data, Path):
        data = data.read_bytes()
    # Checked by content: web clippers and exports often save an SVG icon under a .jpg name and image/jpeg.
    if _is_svg(data):
        return Extraction(_svg_text(data))
    if mime.startswith("image/"):
        return Extraction(_ocr_image(data) if ocr else "")
    if name.endswith(".docx"):
        return Extraction(_docx(data))
    if mime in ("text/html", "application/xhtml+xml") or name.endswith((".html", ".htm")):
        from .items import html_to_text

        return Extraction(html_to_text(data.decode("utf-8", "replace")))
    if mime.startswith("text/") or name.endswith((".md", ".txt", ".csv", ".json", ".xml", ".yaml", ".yml")):
        return Extraction(data.decode("utf-8", "replace"))
    return Extraction("")


class PasswordProtected(ValueError):
    """A PDF that needs a password to open."""


def _pdf(data: bytes | Path, ocr: bool = True) -> Extraction:
    import pymupdf

    with (pymupdf.open(data, filetype="pdf") if isinstance(data, Path) else pymupdf.open(stream=data, filetype="pdf")) as doc:
        # Many PDFs are locked only against editing and open with an empty password.
        if doc.needs_pass and not doc.authenticate(""):
            raise PasswordProtected("this PDF needs a password")
        pages = doc.page_count or 1
        text = "\n".join(page.get_text() for page in doc).strip()
    if not ocr or len(text) >= MIN_CHARS_PER_PAGE * pages or not ocrmypdf_available():
        return Extraction(text)

    # A broken PDF can make ocrmypdf hang; without a limit it would hold a worker thread until restart.
    timeout = min(120 + 30 * pages, 3600)
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in.pdf", Path(tmp) / "out.pdf"
        if isinstance(data, Path):
            src = data
        else:
            src.write_bytes(data)
        try:
            result = subprocess.run(
                ["ocrmypdf", "--skip-text", "--rotate-pages", "--deskew", "--optimize", "1", "-q",
                 "-l", get_settings().ocr_languages, str(src), str(dst)],
                capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
            )
            if result.returncode != 0 or not dst.exists():
                # Deskew fails on some PDFs; a plain OCR pass still gives searchable text.
                result = subprocess.run(
                    ["ocrmypdf", "--skip-text", "-q", "-l", get_settings().ocr_languages, str(src), str(dst)],
                    capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
                )
        except subprocess.TimeoutExpired:
            log.warning("ocrmypdf took over %d s on a %d-page PDF; keeping its own text", timeout, pages)
            return Extraction(text)
        if result.returncode != 0 or not dst.exists():
            log.warning("ocrmypdf failed: %s", result.stderr[-500:])
            return Extraction(text)
        ocr_bytes = dst.read_bytes()
    with pymupdf.open(stream=ocr_bytes, filetype="pdf") as doc:
        ocr_text = "\n".join(page.get_text() for page in doc).strip()
    return Extraction(ocr_text or text, searchable_pdf=ocr_bytes)


def _is_svg(data: bytes) -> bool:
    head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return head.startswith(b"<svg") or (head.startswith((b"<?xml", b"<!doctype", b"<!--")) and b"<svg" in head)


# Each start and end on its own rather than a pair in one pattern, which takes forever on many starts with no end.
_SVG_TEXT = re.compile(rb"<text\b[^<>]*>|(</text)", re.I)
_TAG = re.compile(rb"<[^<>]*>")


def _svg_text(data: bytes) -> str:
    """The words an SVG draws (its <text> elements). Most SVGs are icons and logos with none, which is fine."""
    found, start = [], None
    for m in _SVG_TEXT.finditer(data):
        if not m[1]:
            start = m.end() if start is None else start
        elif start is not None:
            found.append(data[start:m.start()])
            start = None
    parts = (html.unescape(_TAG.sub(b" ", f).decode("utf-8", "replace")) for f in found)
    return "\n".join(" ".join(p.split()) for p in parts if p.strip())


def _ocr_image(data: bytes) -> str:
    if not ocr_available():
        return ""
    import pytesseract
    from PIL import ImageOps, UnidentifiedImageError

    try:
        img = ImageOps.exif_transpose(open_picture(data))
    except UnidentifiedImageError:
        # A format Pillow can't open (or a file that isn't really an image) holds no text it could read, and
        # trying again won't change that; it is still kept and can be opened.
        log.info("not an image Pillow can open (%d bytes); no text read from it", len(data))
        return ""
    # Greyscale is a third faster to OCR than colour and reads the same.
    # A page takes seconds; an image that keeps Tesseract going for minutes would hold a worker thread.
    return pytesseract.image_to_string(img.convert("L"), lang=get_settings().ocr_languages, timeout=180).strip()


# A real document's XML is a few MB; the rest of its size is pictures.
MAX_DOCX_XML = 60 * 1024 * 1024
MAX_DOCX = 600 * 1024 * 1024


def docx_too_big(data: bytes) -> bool:
    """Whether a Word file unpacks to more than any real one does. It is a zip, so a small attachment in an email
    could otherwise unpack into more memory than the machine has."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            parts = zf.infolist()
    except zipfile.BadZipFile:
        return False  # not a Word file either; its reader says so
    return (sum(p.file_size for p in parts) > MAX_DOCX
            or sum(p.file_size for p in parts if p.filename.lower().endswith((".xml", ".rels"))) > MAX_DOCX_XML)


def _docx(data: bytes) -> str:
    import docx

    if docx_too_big(data):
        log.warning("a Word file that unpacks to an unreasonable size; no text read from it")
        return ""
    doc = docx.Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts).strip()


_whisper = None
_whisper_lock = threading.Lock()


def transcription_available() -> bool:
    return get_settings().transcription == "local"


def transcribe(data: bytes | Path, filename: str, progress: Callable[[str], None] | None = None, names: str = "") -> str:
    """What is said in a recording. `names` are words it is likely to have, which helps with how they are spelt."""
    if not transcription_available():
        return ""
    return _transcribe_samples(decode_audio(str(data)) if isinstance(data, Path) else decode_bytes(data), progress, names)


def decode_bytes(data: bytes):
    """decode_audio() for a file held in memory."""
    # A temp file rather than stdin: MP4/M4A files often keep their index at the end, which needs seeking.
    with tempfile.NamedTemporaryFile(delete_on_close=False) as f:
        f.write(data)
        f.close()  # Windows lets nothing else read it while it's open.
        return decode_audio(f.name)


def transcribe_source(source: str, headers: dict[str, str] | None = None) -> str:
    """Transcribe a file path or an HTTP URL. ffmpeg reads a URL with Range requests and keeps only the audio."""
    if not transcription_available():
        return ""
    return _transcribe_samples(decode_audio(source, headers))


def _load_whisper():
    """Whisper on the Apple GPU where there is one (about twice as fast), otherwise on the CPU."""
    global _whisper
    if _whisper is None:
        import ctranslate2
        from faster_whisper import WhisperModel

        name = get_settings().whisper_model
        if "float16" in _supported("mps", ctranslate2):
            try:
                _whisper = WhisperModel(name, device="mps", compute_type="float16")
                log.info("loaded whisper model %s on the GPU", name)
                return _whisper
            except Exception:
                log.exception("whisper couldn't use the GPU; using the CPU")
        _whisper = WhisperModel(name, device="cpu", compute_type="int8")
        log.info("loaded whisper model %s on the CPU", name)
    idle.used("whisper", _free_whisper, _whisper_lock)
    return _whisper


def _free_whisper() -> bool:
    global _whisper
    loaded, _whisper = _whisper is not None, None
    return loaded


def _supported(device: str, ctranslate2) -> set[str]:
    try:
        return set(ctranslate2.get_supported_compute_types(device))
    except Exception:
        return set()


def warm_whisper() -> None:
    """Load the speech models ahead of the first recording, which would otherwise wait for them."""
    if not transcription_available():
        return
    try:
        # With MLX for commands, the model for recordings loads when one comes in: memory is short with all the
        # models in, and a recording waits in the background anyway.
        if not _mlx_repo():
            with _whisper_lock:
                _load_whisper()
        import numpy as np

        silence = np.zeros(SAMPLE_RATE, dtype=np.float32)
        if repo := _mlx_repo():
            import mlx_whisper

            with _live_lock:
                mlx_whisper.transcribe(silence, path_or_hf_repo=repo, language="en")
        segments(silence)
    except Exception:
        log.exception("couldn't load the speech model")


def _transcribe_samples(samples, progress: Callable[[str], None] | None = None, names: str = "") -> str:
    """The transcript. `progress` gets the text so far every few seconds, so long recordings show up as they go."""
    with _whisper_lock:
        model = _load_whisper()
        segments, _info = model.transcribe(samples, vad_filter=True, beam_size=get_settings().whisper_beam_size,
                                           initial_prompt=names or None)
        parts: list[str] = []
        reported = time.monotonic()
        for seg in segments:
            parts.append(seg.text.strip())
            if progress and time.monotonic() - reported >= PROGRESS_EVERY:
                progress(" ".join(parts).strip())
                reported = time.monotonic()
        return " ".join(parts).strip()


PROGRESS_EVERY = 2.0


def transcribe_words(samples, progress: Callable[[str], None] | None = None) -> list[tuple[float, float, str]]:
    """Every word heard, as (start, end, text) with times in seconds, for telling speakers apart. The text keeps
    Whisper's leading space, so joining the words gives the sentence back. `progress` works as for transcribe()."""
    with _whisper_lock:
        model = _load_whisper()
        segments, _info = model.transcribe(samples, vad_filter=True, beam_size=get_settings().whisper_beam_size,
                                           word_timestamps=True)
        words: list[tuple[float, float, str]] = []
        reported = time.monotonic()
        for seg in segments:
            if seg.words:
                words += [(w.start, w.end, w.word) for w in seg.words]
            elif seg.text.strip():
                words.append((seg.start, seg.end, " " + seg.text.strip()))
            if progress and time.monotonic() - reported >= PROGRESS_EVERY:
                progress("".join(w[2] for w in words).strip())
                reported = time.monotonic()
        return words


# A second copy of Whisper for spoken commands. On a Mac with Apple silicon it runs on MLX, about three times faster
# than the CPU and with no trouble beside the local text model. Elsewhere it runs on the CPU: faster-whisper on the
# GPU, beside the text model, now and then took 50 seconds over a sentence it reads in one. Its own copy also means
# a long recording being transcribed in the background doesn't hold up a command.
_live_whisper = None
_live_lock = threading.Lock()
_mlx_failed = False


def _mlx_repo() -> str | None:
    """The MLX copy of the Whisper model, or None when MLX isn't installed."""
    if importlib.util.find_spec("mlx_whisper") is None:
        return None
    return _local_repo(f"mlx-community/whisper-{get_settings().whisper_model}-mlx")


def speech(samples, min_silence_ms: int = 250) -> list[tuple[float, float]]:
    """Where someone is speaking in `samples`: (start, end) in seconds, split wherever they stop for
    `min_silence_ms` or longer. Uses the voice detector Whisper filters with, which takes a few milliseconds a
    second of audio."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    found = get_speech_timestamps(samples, VadOptions(min_silence_duration_ms=min_silence_ms, speech_pad_ms=30))
    return [(r["start"] / SAMPLE_RATE, r["end"] / SAMPLE_RATE) for r in found]


def segments(samples, context: str = "", language: str | None = None) -> list[tuple[float, float, str]]:
    """The transcript of a short recording, such as a spoken command, in Whisper's pieces: (start, end, text)
    with times in seconds into `samples`. `context` is what was said just before, which helps with names and
    with where sentences end. Naming the `language` saves Whisper working it out, which takes as long as
    transcribing a short sentence."""
    with _live_lock:
        global _live_whisper, _mlx_failed
        idle.used("whisper for commands", _free_live_whisper, _live_lock)
        if not _mlx_failed and (repo := _mlx_repo()):
            try:
                return _mlx_segments(repo, samples, context, language)
            except Exception:
                # Such as no MLX copy of the configured model to download.
                log.exception("MLX Whisper failed; spoken commands use the CPU from now on")
                _mlx_failed = True
        if _live_whisper is None:
            from faster_whisper import WhisperModel

            _live_whisper = WhisperModel(get_settings().whisper_model, device="cpu", compute_type="int8")
        found, _info = _live_whisper.transcribe(samples, vad_filter=True, beam_size=get_settings().whisper_beam_size,
                                                initial_prompt=context or None, language=language)
        return [(s.start, s.end, s.text.strip()) for s in found if s.text.strip()]


def _free_live_whisper() -> bool:
    global _live_whisper
    loaded = _live_whisper is not None
    _live_whisper = None
    if importlib.util.find_spec("mlx_whisper"):
        from mlx_whisper.transcribe import ModelHolder

        loaded = loaded or ModelHolder.model is not None
        ModelHolder.model = ModelHolder.model_path = None
    return loaded


def _mlx_segments(repo: str, samples, context: str, language: str | None) -> list[tuple[float, float, str]]:
    import mlx_whisper

    # MLX Whisper has no voice filter, and makes up words ("Thank you.") for silence, so it hears only the speech.
    spoken = speech(samples)
    if not spoken:
        return []
    start = max(0.0, spoken[0][0] - 0.1)
    end = min(len(samples) / SAMPLE_RATE, spoken[-1][1] + 0.1)
    found = mlx_whisper.transcribe(samples[int(start * SAMPLE_RATE):int(end * SAMPLE_RATE)], path_or_hf_repo=repo,
                                   language=language, initial_prompt=context or None,
                                   condition_on_previous_text=False)["segments"]
    return [(start + s["start"], start + s["end"], s["text"].strip()) for s in found if s["text"].strip()]


SAMPLE_RATE = 16000

# Decoded audio takes 230 MB per hour in memory; longer recordings are cut off here.
MAX_AUDIO_SECONDS = 3 * 60 * 60


# The recording formats ffmpeg may open. Left to itself it goes by a file's content, whatever its name or type says,
# and some formats are lists of other files or addresses (HLS, DASH, concat): one made to look like a recording could
# have it read other files here, or send a Google sign-in to an address of its choosing.
MEDIA_FORMATS = ("aac,ac3,aiff,amr,amrnb,amrwb,ape,asf,au,avi,caf,dts,dv,eac3,flac,flv,gsm,h264,hevc,loas,m4v,"
                 "matroska,mov,mp3,mp4,mpc,mpc8,mpeg,mpegts,mpegvideo,mxf,nut,ogg,oma,rm,sox,tta,voc,w64,wav,webm,wv,xwma")


def ffmpeg_input(source: str) -> list[str]:
    """The arguments that have ffmpeg or ffprobe open one recording, and nothing it points at."""
    web = source.startswith(("http://", "https://"))
    protocols = "http,https,httpproxy,tcp,tls" if web else "file"
    return ["-protocol_whitelist", protocols, "-format_whitelist", MEDIA_FORMATS, "-i", source]


def decode_audio(source: str, headers: dict[str, str] | None = None, channels: int = 1):
    """Decode any audio/video format to 16 kHz mono float32 samples, the input Whisper expects. With `channels=2`,
    left and right come interleaved: a mono file gives the same samples on both."""
    import numpy as np

    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error"]
    if source.startswith(("http://", "https://")):
        # Give up on a download that stalls for a minute, rather than waiting on it forever.
        cmd += ["-rw_timeout", "60000000"]
    if headers:
        cmd += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
    cmd += [*ffmpeg_input(source), "-vn", "-t", str(MAX_AUDIO_SECONDS), "-f", "f32le", "-ac", str(channels), "-ar", str(SAMPLE_RATE), "pipe:1"]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=1800)
    except subprocess.TimeoutExpired:
        raise RuntimeError("ffmpeg took over 30 minutes to decode the audio") from None
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace")
        # A video with no audio track is not an error; there is just nothing to transcribe.
        if "does not contain any stream" in stderr or "matches no streams" in stderr:
            return np.zeros(0, dtype=np.float32)
        raise RuntimeError(f"ffmpeg could not decode audio: {stderr[-300:]}")
    if not result.stdout:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(result.stdout, dtype=np.float32)
