"""See what a change does to what Harbour links together, on a real library, before it is merged.

What goes with a task, an event, a person and a payment is worked out by rules (task_about.py, task_needs.py, related.py,
Money's receipts.py). Made-up tests can't say what a new rule loses in a library with years of mail in it, so this
compares two versions of the code on one copy of the library:

    .venv/bin/python scripts/match_check.py --against origin/main [--names]

It copies the library to a private temporary folder, without the sign-ins, runs that version of the code and then this
one on the copy, says what is no longer shown and what newly is, and deletes the copy. The library is only read, and
nothing is sent anywhere. It prints numbers; --names prints titles too, for whoever's library it is and never for a pull
request.

It exits with 1 when something shows that the person said doesn't belong (unrelated.py), or when a receipt they chose
is no longer with its payment. Something lost is not always wrong: look at each one.

The library is the one in HARBOUR_DATA_DIR, by default data/. To try a branch where Harbour runs without changing what
runs, check the branch out somewhere else with `git worktree add`, and run its copy of this script."""

import argparse
import importlib
import inspect
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve()
# The code to run, which is another version's when this is called for the first half of a comparison.
CODE = Path(os.environ.get("MATCH_CHECK_CODE") or HERE.parent.parent)
sys.path.insert(0, str(CODE))

MOST_EVENTS = 400
# There are few events to come, so those of the last while are looked at too.
PAST_DAYS = 730
MOST_PEOPLE = 150


# ---------- what is shown ----------


def shown() -> dict[str, dict]:
    """What each task, event, person and payment shows, as {key: {"name", "shows": {key: name}, "wrong": [key]}}. `wrong`
    are those that shouldn't be there, by what the person said."""
    out = {}
    for read in (_tasks, _events, _people, _payments):
        out |= read()
    return out


def _entry(name: str, shows: dict[str, str], refused: set[str] = frozenset()) -> dict:
    return {"name": name, "shows": shows, "wrong": sorted(refused & {k for s in shows for k in _kept_as(s)})}


def _kept_as(key: str) -> list[str]:
    try:
        from app import unrelated
    except ImportError:
        return [key]
    return unrelated.kept_as(key)


def _refused(key: str) -> set[str]:
    try:
        from app import unrelated
    except ImportError:
        return set()
    return set(unrelated.to(unrelated.kept_as(key)))


def _notes(notes: list[dict]) -> dict[str, str]:
    return {f"item:{n['id']}": n["title"] for n in notes}


def _emails(emails: list[dict]) -> dict[str, str]:
    from app import gmail_index

    return {f"mail:{gmail_index.thread_of(e['link'])}": e["title"] for e in emails}


def _named(kind: str, rows: list[dict], name: str = "name") -> dict[str, str]:
    return {f"{kind}:{r['id']}": r[name] for r in rows}


def _tasks() -> dict[str, dict]:
    from app import gmail_index, task_needs, tasks

    out = {}
    for t in tasks.list_tasks():
        n = task_needs.needs(t)
        files = {f"file:{gmail_index.thread_of(f['link'])}/{f['title']}": f["title"] for f in n["files"]}
        organisations = {f"org:{o['name']}": o["name"] for o in n["organisations"]}
        key = f"task:{t['id']}"
        out[key] = _entry(t["text"], _named("person", n["people"]) | organisations | _emails(n["emails"]) | files
                          | _notes(n["notes"]), _refused(key))
    return out


def _events() -> dict[str, dict]:
    from app import gmail_index, related
    from app.db import connect

    with connect() as c:
        rows = c.execute("SELECT id, title, guests, start FROM calendar_events WHERE start >= ? ORDER BY start DESC",
                         ((date.today() - timedelta(days=PAST_DAYS)).isoformat(),)).fetchall()
    # One time of each that repeats.
    rows = list({(r["title"], r["guests"]): r for r in rows}.values())[:MOST_EVENTS]
    # Older versions don't ask which event it is, or when.
    asks = inspect.signature(related.with_event).parameters
    out = {}
    for r in rows:
        series = r["id"].rsplit("_", 1)[0] if "_" in r["id"] else None
        found = related.with_event(r["title"], r["guests"].split(), series, None, **{k: v for k, v in (("event_id", r["id"]), ("start", r["start"])) if k in asks})
        mail = found["mail"] or {}
        organisations = {f"org:{o['name']}": o["name"] for o in found.get("organisations") or []}
        addresses = {f"mail with:{a}": a for a in mail.get("addresses") or []}
        files = {f"file:{gmail_index.thread_of(f['link'])}/{f['title']}": f["title"] for f in found.get("files") or []}
        key = f"event:{r['id']}"
        out[key] = _entry(r["title"], _named("person", found["named"]) | _named("task", found["tasks"], "text")
                          | organisations | addresses | _emails(found.get("emails") or []) | files | _notes(found["notes"]),
                          _refused(key))
    return out


def _people() -> dict[str, dict]:
    from app import contacts, related

    known = sorted(contacts.known(), key=lambda p: (-min(p["sent"], p["received"]), -p["received"], p["id"]))[:MOST_PEOPLE]
    out = {}
    for p in known:
        if found := related.with_person(p["id"]):
            key = f"person:{p['id']}"
            out[key] = _entry(p["name"], _named("event", found["events"], "title") | _named("task", found["tasks"], "text")
                              | _notes(found["notes"]), _refused(key))
    return out


def _payments() -> dict[str, dict]:
    """Money's payments and their receipts, when there is Money."""
    from app import modules
    from app.db import connect

    if "finance" not in modules.names():
        return {}
    receipts = importlib.import_module("app.modules.finance.backend.receipts")
    with connect() as c:
        rows = [dict(r) for r in c.execute("SELECT id, description, receipt_id FROM fin_transactions")]
        kept = {r["id"] for r in receipts.purchases(c)}
    out = {}
    for t in receipts.attach(rows):
        found, chosen = t["receipt"], t["receipt_id"]
        one = _entry(t["description"], {f"item:{found['id']}": found["title"]} if found else {})
        if chosen is not None and (chosen == "" or chosen in kept) and (found["id"] if found else "") != chosen:
            one["wrong"] = ["receipt"]
        out[f"payment:{t['id']}"] = one
    return out


# ---------- comparing ----------


def compare(before: dict, now: dict, names: bool = False) -> int:
    """Prints what changed. Returns how many things are shown that shouldn't be."""
    kinds = [k for k in ("task", "event", "person", "payment") if any(key.startswith(f"{k}:") for key in now)]
    for kind in kinds:
        ours = [k for k in now if k.startswith(f"{kind}:")]
        lost, gained, changed = Counter(), Counter(), []
        for k in ours:
            was, is_ = before.get(k, {}).get("shows", {}), now[k]["shows"]
            gone, new = [s for s in was if s not in is_], [s for s in is_ if s not in was]
            lost.update(s.split(":")[0] for s in gone)
            gained.update(s.split(":")[0] for s in new)
            if gone or new:
                changed.append((k, [was[s] for s in gone], [is_[s] for s in new]))
        empty = sum(not now[k]["shows"] for k in ours)
        print(f"{kind}: {len(ours)}, {sum(len(now[k]['shows']) for k in ours)} things shown, nothing with {empty}. "
              f"{len(changed)} changed. Lost {_counts(lost)}. Gained {_counts(gained)}.")
        emptied = sum(bool(before.get(k, {}).get("shows")) and not now[k]["shows"] for k in ours)
        if emptied:
            print(f"  {emptied} had something and now have nothing.")
        for k, gone, new in changed if names else ():
            print(f"  {now[k]['name']}")
            for sign, titles in (("-", gone), ("+", new)):
                for title in titles:
                    print(f"    {sign} {title}")
    wrong = {k: e["wrong"] for k, e in now.items() if e["wrong"]}
    if wrong:
        print(f"WRONG: {len(wrong)} show something the person said doesn't belong, or lost the receipt they chose.")
        for k in wrong if names else ():
            print(f"  {now[k]['name']}: {', '.join(wrong[k])}")
    return len(wrong)


def _counts(c: Counter) -> str:
    return ", ".join(f"{n} {kind}" for kind, n in c.most_common()) or "nothing"


# ---------- on a copy ----------


def copy_library(source: Path, to: Path) -> None:
    """The library's database, whole, less the keys to anything outside it."""
    from app import drive_backup

    to.mkdir(mode=0o700, parents=True)
    old = sqlite3.connect(f"file:{source / 'recall.db'}?mode=ro", uri=True)
    new = sqlite3.connect(to / "recall.db")
    try:
        old.backup(new)
        # What Google allowed decides whose mail is shown, so that stays without what signs in.
        allowed = [(key, json.dumps({"scopes": json.loads(value).get("scopes") or []})) for key, value in
                   new.execute("SELECT key, value FROM kv WHERE key LIKE 'gdrive_credentials%'").fetchall() if value]
        drive_backup.forget_secrets(new)
        new.executemany("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", allowed)
        new.commit()
    finally:
        new.close()
        old.close()


def _run(code: Path, library: Path, out: Path) -> dict:
    subprocess.run([sys.executable, str(HERE), "--write", str(out)], check=True, cwd=code,
                   env={**os.environ, "HARBOUR_DATA_DIR": str(library), "MATCH_CHECK_CODE": str(code), "HARBOUR_AI": "off"})
    return json.loads(out.read_text())


def against(ref: str, names: bool) -> int:
    source = Path(os.environ.get("HARBOUR_DATA_DIR") or HERE.parent.parent / "data")
    repo = HERE.parents[2]
    work = Path(tempfile.mkdtemp(prefix="harbour-match-"))
    other = work / "code"
    try:
        copy_library(source, work / "library")
        subprocess.run(["git", "worktree", "add", "--quiet", "--detach", str(other), ref], check=True, cwd=repo)
        # The older code first: the newer one may add to the database.
        before = _run(other / "backend", work / "library", work / "before.json")
        now = _run(HERE.parent.parent, work / "library", work / "now.json")
        return compare(before, now, names)
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(other)], cwd=repo, capture_output=True)
        shutil.rmtree(work, ignore_errors=True)


def _nothing_outside(*_, **__):
    raise OSError("match_check doesn't use the network")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--against", metavar="VERSION", help="the version to compare with, such as origin/main")
    parser.add_argument("--names", action="store_true", help="print titles as well as numbers")
    parser.add_argument("--write", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.write:
        socket.socket.connect = socket.create_connection = _nothing_outside
        from app.db import init_db

        init_db()
        args.write.write_text(json.dumps(shown()))
    elif args.against:
        sys.exit(1 if against(args.against, args.names) else 0)
    else:
        parser.error("say which version to compare with: --against origin/main")


if __name__ == "__main__":
    main()
