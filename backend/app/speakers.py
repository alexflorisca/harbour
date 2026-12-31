"""Telling the people in a recording apart: who spoke when, as "speaker 1", "speaker 2" and so on.

Each stretch of speech is cut into short overlapping windows, and each window gets a voiceprint from WeSpeaker's
ResNet34 model (26 MB, CC BY 4.0, run with ONNX Runtime on the CPU). Windows whose voiceprints are alike are grouped,
and each group is one speaker. Words then take the speaker of the window they fall in. Nothing leaves the computer.
"""

import importlib.util
import logging
import threading
from dataclasses import dataclass

from . import idle
from .hf import local_repo

log = logging.getLogger(__name__)

REPO = "Wespeaker/wespeaker-voxceleb-resnet34-LM"
MODEL_FILE = "voxceleb_resnet34_LM.onnx"
SAMPLE_RATE = 16000

# A window long enough to carry a voice, short enough to rarely hold two people.
WINDOW_SECONDS = 2.0
STEP_SECONDS = 1.0
# The shortest speech worth a voiceprint of its own; shorter stretches take their neighbours' speaker.
SHORTEST_SECONDS = 0.6
# Clustering compares every window with every other; past this many, windows are spaced further apart.
MOST_WINDOWS = 4000
# How far apart two groups of voiceprints may be on average (cosine distance) and still be the same person. Short
# windows give noisy voiceprints, so this is looser than for whole sentences.
SAME_SPEAKER = 0.6
# A group with less of the speech than this is folded into the nearest bigger one: a cough, a laugh, crosstalk.
SMALLEST_SHARE = 0.03

_session = None
_lock = threading.Lock()


def available() -> bool:
    return importlib.util.find_spec("onnxruntime") is not None


@dataclass
class Turn:
    """One person speaking without interruption."""

    speaker: int
    start: float
    end: float
    text: str


def _load():
    global _session
    if _session is None:
        import os

        import onnxruntime as ort

        folder = local_repo(REPO)
        if not os.path.isdir(folder):
            from huggingface_hub import snapshot_download

            folder = snapshot_download(REPO, allow_patterns=[MODEL_FILE])
        options = ort.SessionOptions()
        options.log_severity_level = 3
        _session = ort.InferenceSession(os.path.join(folder, MODEL_FILE), options, providers=["CPUExecutionProvider"])
        log.info("loaded the speaker model")
    idle.used("speaker model", _free, _lock)
    return _session


def _free() -> bool:
    global _session
    loaded, _session = _session is not None, None
    return loaded


_mel_cache: dict = {}


def _mel_bank(n_fft: int, bins: int):
    """Kaldi's triangular mel filters, 20 Hz to half the sample rate."""
    import numpy as np

    key = (n_fft, bins)
    if key not in _mel_cache:
        def mel(f):
            return 1127.0 * np.log(1.0 + f / 700.0)

        low, high = mel(20.0), mel(SAMPLE_RATE / 2)
        centres = np.linspace(low, high, bins + 2)
        freqs = mel(np.arange(n_fft // 2) * SAMPLE_RATE / n_fft)
        bank = np.zeros((bins, n_fft // 2 + 1), dtype=np.float32)
        for b in range(bins):
            left, centre, right = centres[b], centres[b + 1], centres[b + 2]
            up = (freqs - left) / (centre - left)
            down = (right - freqs) / (right - centre)
            bank[b, :n_fft // 2] = np.maximum(0.0, np.minimum(up, down))
        _mel_cache[key] = bank
    return _mel_cache[key]


def fbank(samples):
    """80 log mel filterbank energies every 10 ms, as Kaldi and WeSpeaker compute them, with the mean taken off."""
    import numpy as np

    frame, shift, n_fft = 400, 160, 512
    wave = samples.astype(np.float32) * 32768.0
    if len(wave) < frame:
        wave = np.pad(wave, (0, frame - len(wave)))
    count = 1 + (len(wave) - frame) // shift
    idx = np.arange(frame)[None, :] + shift * np.arange(count)[:, None]
    frames = wave[idx]
    frames = frames - frames.mean(axis=1, keepdims=True)
    frames = np.concatenate([frames[:, :1] - 0.97 * frames[:, :1], frames[:, 1:] - 0.97 * frames[:, :-1]], axis=1)
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(frame) / (frame - 1))) ** 0.85
    power = np.abs(np.fft.rfft(frames * window, n=n_fft)) ** 2
    feats = np.log(np.maximum(power @ _mel_bank(n_fft, 80).T, np.finfo(np.float32).eps))
    return (feats - feats.mean(axis=0, keepdims=True)).astype(np.float32)


def voiceprints(samples, windows: list[tuple[float, float]]):
    """A unit-length voiceprint for each (start, end) window of `samples`, in seconds."""
    import numpy as np

    with _lock:
        session = _load()
        name = session.get_inputs()[0].name
        out = []
        for start, end in windows:
            feats = fbank(samples[int(start * SAMPLE_RATE):int(end * SAMPLE_RATE)])
            emb = session.run(None, {name: feats[None]})[0][0]
            out.append(emb / (np.linalg.norm(emb) or 1.0))
        return np.array(out, dtype=np.float32)


def windows_over(speech: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Overlapping windows across each stretch of speech; a stretch shorter than a window is one window."""
    total = sum(e - s for s, e in speech)
    step = max(STEP_SECONDS, total / MOST_WINDOWS)
    found = []
    for s, e in speech:
        if e - s < SHORTEST_SECONDS:
            continue
        if e - s <= WINDOW_SECONDS:
            found.append((s, e))
            continue
        t = s
        while t + WINDOW_SECONDS < e:
            found.append((t, t + WINDOW_SECONDS))
            t += step
        found.append((max(s, e - WINDOW_SECONDS), e))
    return found


def cluster(prints, most: int | None = None) -> list[int]:
    """A speaker number for each voiceprint, numbered in the order each speaker is first heard. `most` caps how many
    speakers there can be, such as the number of people invited."""
    import numpy as np

    n = len(prints)
    if n == 0:
        return []
    if n == 1:
        return [0]
    from scipy.cluster.hierarchy import fcluster, linkage

    tree = linkage(prints, method="average", metric="cosine")
    labels = fcluster(tree, t=SAME_SPEAKER, criterion="distance")
    if most and len(set(labels)) > most:
        labels = fcluster(tree, t=most, criterion="maxclust")
    labels = np.asarray(labels)
    # Small groups join the nearest big one.
    while True:
        groups, sizes = np.unique(labels, return_counts=True)
        if len(groups) < 2:
            break
        smallest = int(np.argmin(sizes))
        if sizes[smallest] >= max(2, SMALLEST_SHARE * n):
            break
        centres = {g: prints[labels == g].mean(axis=0) for g in groups}
        mine = centres[groups[smallest]]
        nearest = min((g for g in groups if g != groups[smallest]), key=lambda g: np.linalg.norm(centres[g] - mine))
        labels[labels == groups[smallest]] = nearest
    # A lone window between two of another speaker's is almost always that speaker.
    for i in range(1, n - 1):
        if labels[i - 1] == labels[i + 1] != labels[i]:
            labels[i] = labels[i - 1]
    order: dict[int, int] = {}
    for label in labels:
        order.setdefault(int(label), len(order))
    return [order[int(label)] for label in labels]


def speaker_at(windows: list[tuple[float, float]], labels: list[int], t: float) -> int:
    """The speaker of the window whose middle is nearest `t`."""
    import bisect

    if not windows:
        return 0
    middles = [(s + e) / 2 for s, e in windows]
    i = bisect.bisect_left(middles, t)
    if i == 0:
        return labels[0]
    if i == len(middles):
        return labels[-1]
    return labels[i] if middles[i] - t < t - middles[i - 1] else labels[i - 1]


def turns(words: list[tuple[float, float, str]], windows: list[tuple[float, float]], labels: list[int]) -> list[Turn]:
    """The words, (start, end, text), gathered into turns: a new turn wherever the speaker changes."""
    found: list[Turn] = []
    for start, end, text in words:
        who = speaker_at(windows, labels, (start + end) / 2)
        last = found[-1] if found else None
        # A long pause starts a new paragraph even for the same speaker, which keeps long talks readable.
        if last and last.speaker == who and start - last.end < PARAGRAPH_PAUSE:
            last.text += text
            last.end = end
        else:
            found.append(Turn(who, start, end, text))
    for t in found:
        t.text = t.text.strip()
    return [t for t in found if t.text]


PARAGRAPH_PAUSE = 4.0


def diarise(samples, words: list[tuple[float, float, str]], speech: list[tuple[float, float]],
            most: int | None = None) -> tuple[list[Turn], list[tuple[float, float]], list[int]]:
    """Who said which words. Returns the turns, plus the windows and their speakers for anything else that wants
    to know who spoke when. Everyone is one speaker when the model isn't installed."""
    windows = windows_over(speech)
    if not windows or not available():
        return turns(words, [], []), [], []
    labels = cluster(voiceprints(samples, windows), most)
    return turns(words, windows, labels), windows, labels
