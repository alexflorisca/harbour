"""The `harbour` command."""

import argparse
from pathlib import Path


def _is_loopback(host: str) -> bool:
    import ipaddress

    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(prog="harbour")
    sub = parser.add_subparsers(dest="cmd", required=True)

    serve = sub.add_parser("serve", help="run the web app, API, MCP endpoint and background worker")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")

    sub.add_parser("mcp", help="run the MCP server over stdio")

    imp = sub.add_parser("import", help="import a folder, .zip or .enex file from disk")
    imp.add_argument("path", type=Path)
    imp.add_argument("--notebook", help="put everything in this notebook")
    imp.add_argument("--flat", action="store_true", help="don't turn sub-folders into notebooks")

    restore = sub.add_parser(
        "restore", help="restore the database and files from the Google Drive backup (stop the server first)")
    restore.add_argument("--force", action="store_true", help="replace an install that already has items")

    demo = sub.add_parser("demo", help="add sample notes to an empty library, to try Harbour out")
    demo.add_argument("--force", action="store_true", help="add them even if the library has items")

    export = sub.add_parser("export", help="write everything as plain files to a zip")
    export.add_argument("path", type=Path)
    export.add_argument("--leave-out", action="append", default=[], metavar="PART",
                        help="a part to leave out, such as journal or finance (may be repeated)")

    args = parser.parse_args()
    {"serve": _serve, "mcp": _mcp, "import": _import, "restore": _restore, "demo": _demo, "export": _export}[args.cmd](args, parser)


# Each command imports what it needs itself, so `harbour --help` and `harbour mcp` don't wait for the rest.


def _serve(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    import uvicorn

    from .config import get_settings
    from .logs import keep_trimmed

    if not get_settings().app_token and not _is_loopback(args.host):
        raise SystemExit(
            f"Refusing to serve on {args.host} without HARBOUR_APP_TOKEN: anyone who can reach this machine "
            "could read and delete everything. Set HARBOUR_APP_TOKEN to a long random string, or use --host 127.0.0.1."
        )
    keep_trimmed()
    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload,
                # Told to stop, it doesn't go on syncing beside the next one for as long as a page stays connected.
                timeout_graceful_shutdown=20)


def _mcp(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from .mcp_server import main as mcp_main

    mcp_main()


def _import(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from .db import init_db
    from .importers import run as runs
    from .importers.archive import Refused
    from .importers.bulk import import_directory, import_jex, import_zip
    from .importers.enex import import_enex

    init_db()
    path: Path = args.path.expanduser()
    ending = path.suffix.lower()
    if not path.is_dir() and ending not in (".enex", ".jex", ".zip", ".bear2bk", ".textpack"):
        parser.error("path must be a folder, or a .zip, .enex, .jex or .bear2bk file")
    run = runs.start(path.name)
    try:
        if path.is_dir():
            result = import_directory(path, args.notebook, folders_as_notebooks=not args.flat, run=run)
        else:
            with open(path, "rb") as f:
                if ending == ".enex":
                    result = import_enex(f, args.notebook or path.stem, run=run)
                elif ending == ".jex":
                    result = import_jex(f, args.notebook, run=run)
                else:
                    result = import_zip(f, args.notebook, folders_as_notebooks=not args.flat, run=run)
    except Refused as e:
        run.failed(str(e), for_good=True)
        parser.exit(1, f"{e}\n")
    except BaseException as e:
        run.failed(str(e) or "It was stopped before it finished.", for_good=True)
        raise
    run.finish()
    print(f"Imported {result['created']} items, skipped {result['skipped']} already present or not notes.")
    print("Files are OCR'd and transcribed by the worker while `harbour serve` is running.")


def _restore(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from .db import init_db
    from .drive_backup import restore as run_restore
    from .in_use import alone

    try:
        with alone():
            init_db()
            result = run_restore(force=args.force)
    except Exception as e:
        parser.exit(1, f"Restore failed: {e}\n")
    print(f"Restored {result['snapshot']} and downloaded {result['files_downloaded']} files.")
    if result["files_failed"]:
        print(f"{result['files_failed']} files could not be downloaded; see the log above.")
    print("The previous database, if any, was kept as recall.before-restore.")


def _demo(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from .db import init_db
    from .demo import seed

    init_db()
    try:
        print(f"Added {seed(force=args.force)} sample notes. They are indexed and filed while `harbour serve` runs.")
    except RuntimeError as e:
        raise SystemExit(str(e)) from None


def _export(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from .db import init_db
    from .export import unknown_parts, write_zip

    if wrong := unknown_parts(args.leave_out):
        parser.error(f"the export has no part called {', '.join(sorted(wrong))}")
    init_db()
    with open(args.path.expanduser(), "wb") as f:
        counts = write_zip(f, args.leave_out)
    print(f"Exported {counts['items']} items and {counts['files']} files to {args.path}.")
    if counts["missing_files"]:
        print(f"{counts['missing_files']} files were missing from storage and left out.")


if __name__ == "__main__":
    main()
