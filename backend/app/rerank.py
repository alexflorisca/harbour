"""Reorders the top search results with a small cross-encoder, which reads the query and each result together.

Rank fusion knows that a result matched, not how well it answers: a 300-page book contains every word of a
question, and outranks the one-page note that is the answer. The cross-encoder is about 90 MB and scores six
results in about twenty milliseconds."""

import logging
import threading
import time

from . import idle
from .config import get_settings
from .hf import local_first
from .weights import aligned

log = logging.getLogger(__name__)

_lock = threading.Lock()
_model = None
_failed = False
# The list refetches the same search when the window regains focus or a note is saved.
_cache: dict[tuple, list[float]] = {}


def available() -> bool:
    s = get_settings()
    return s.semantic != "off" and s.rerank != "off" and not _failed


def _free() -> bool:
    global _model
    loaded, _model = _model is not None, None
    return loaded


def _load():
    global _model, _failed
    idle.used("reranking model", _free, _lock)
    if _model is None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        from . import mlx_bert

        name = get_settings().rerank_model
        device = "mlx" if mlx_bert.usable() else "mps" if torch.backends.mps.is_available() else "cpu"
        log.info("loading reranking model %s on %s", name, device)
        try:
            tokenizer = local_first(AutoTokenizer.from_pretrained, name)
            model = local_first(AutoModelForSequenceClassification.from_pretrained, name)
        except Exception:
            # Offline on first run, say. Search works without it; the next start tries again.
            _failed = True
            raise
        if device == "mlx":
            _model = (tokenizer, mlx_bert.Bert(model, classifier=True), device)
            return _model
        model = aligned(model).to(device)
        if device == "mps":
            model = model.half()
        model.eval()
        _model = (tokenizer, model, device)
    return _model


def warm() -> None:
    try:
        scores("warm", ["warm up"] * 2)
    except Exception:
        log.exception("couldn't load the reranking model; results keep their fused order")


def loaded() -> bool:
    return _model is not None


_last_wake = 0.0


def wake() -> None:
    """Run the model once off the request, as embeddings.wake does: an idle GPU takes several times as long."""
    global _last_wake
    if time.monotonic() - _last_wake < 2 or not available():
        return
    _last_wake = time.monotonic()
    # A fresh query each time, so the answer doesn't come from the cache.
    threading.Thread(target=lambda: scores(f"wake {_last_wake}", ["wake"] * 6), name="recall-wake-rerank", daemon=True).start()


def scores(query: str, texts: list[str]) -> list[float]:
    """How well each text answers the query; higher is better."""
    key = (query, tuple(texts))
    if (cached := _cache.get(key)) is not None:
        return cached
    with _lock:
        tokenizer, model, device = _load()
        # One fixed length, so the GPU doesn't compile a new kernel for each batch's longest text.
        batch = tokenizer([query] * len(texts), texts, padding="max_length", truncation=True, max_length=160,
                          return_tensors="np" if device == "mlx" else "pt")
        if device == "mlx":
            out = model.score(batch["input_ids"], batch["attention_mask"], batch.get("token_type_ids")).tolist()
        else:
            import torch

            with torch.no_grad():
                out = model(**batch.to(device)).logits.squeeze(-1).float().cpu().tolist()
        if len(_cache) >= 64:
            _cache.pop(next(iter(_cache)), None)
        _cache[key] = out
    return out
