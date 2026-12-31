"""The handlers of background jobs, by job type."""

import functools
from collections.abc import Callable

from ..db import kv_get, kv_set

HANDLERS: dict[str, Callable] = {}


def handler(job_type: str):
    def register(fn):
        HANDLERS[job_type] = fn
        return fn
    return register


def once_per_version(key: str, version: str):
    """For a handler that brings what is stored up to date with changed rules: it runs once after `version` changes,
    and not again until the next change."""
    def wrap(fn):
        @functools.wraps(fn)
        def run(item_id: str | None, payload: dict) -> None:
            if kv_get(key) != version:
                fn(item_id, payload)
                kv_set(key, version)
        return run
    return wrap
