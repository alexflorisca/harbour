"""Test setup shared by the core's tests and each module's. Pytest loads it as a plugin (see pyproject.toml)."""

import os
import tempfile
import time
from contextlib import closing
from pathlib import Path

# Tests start from the single library with no token; ones that need accounts or a token turn them on themselves.
# This keeps the owner and token in .env out of them.
os.environ["HARBOUR_OWNER_EMAIL"] = ""
os.environ["HARBOUR_APP_TOKEN"] = ""
# No photo searches on the web for the notebooks tests make; tests of notebook photos stand in for the search.
# A test that forgets to set its own data folder must never open the real library in backend/data.
_scratch = tempfile.TemporaryDirectory(prefix="harbour-tests-")
os.environ["HARBOUR_DATA_DIR"] = _scratch.name

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _embed_edits_at_once(monkeypatch):
    """Edited notes wait before re-embedding; tests that check search after an edit shouldn't have to."""
    from app import items

    monkeypatch.setattr(items, "EDIT_EMBED_DELAY_SECONDS", 0)


@pytest.fixture(autouse=True, scope="module")
def _fresh_settings():
    """Settings read by the last file's tests, its data folder among them, aren't the next file's."""
    from app.config import get_settings

    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _empty_library(request, tmp_path_factory):
    """Each test starts from an empty library, so none leans on, or trips over, what an earlier one left. Where a
    file's tests share one `client`, as starting the app is slow, its data is cleared between them."""
    found = request.node._fixtureinfo.name2fixturedefs.get("client")
    if found and found[-1].scope == "module":
        request.getfixturevalue("client")
        empty_library(tmp_path_factory.getbasetemp())


def empty_library(within: Path) -> None:
    """Deletes everything in the current library, which must be inside `within`: never a real one."""
    from app import embeddings
    from app.config import get_settings
    from app.db import _connect
    from app.search.vocabulary import vocabulary

    path = get_settings().db_path.resolve()
    if not path.is_relative_to(within.resolve()):
        raise RuntimeError(f"refusing to empty {path}: it isn't a test's library")
    if not path.exists():
        return
    with closing(_connect()) as c:
        # Work the last test left running would write into this one.
        deadline = time.time() + 30
        c.execute("DELETE FROM jobs WHERE status = 'pending'")
        while c.execute("SELECT 1 FROM jobs WHERE status = 'running'").fetchone() and time.time() < deadline:
            time.sleep(0.02)
        keep = {"library_version", "entities_version"}
        tables = [r[0] for r in c.execute("SELECT name FROM pragma_table_list WHERE schema = 'main' "
                                          "AND type IN ('table', 'virtual') AND name NOT LIKE 'sqlite_%'")]
        c.execute("PRAGMA foreign_keys = OFF")
        c.execute("BEGIN IMMEDIATE")
        for table in tables:
            if table not in keep:
                c.execute(f'DELETE FROM "{table}"')
        c.execute("COMMIT")
    embeddings.invalidate()
    vocabulary().reset()
