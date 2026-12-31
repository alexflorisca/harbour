"""Plain one-line logs, without the libraries' progress chatter, and a log file that doesn't grow without end."""

import logging
import os
import stat
import sys
import threading

if sys.platform != "win32":
    import fcntl

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# Libraries that log every page read, model download check or HTTP call at INFO.
QUIET = ("docling", "docling_core", "docling_ibm_models", "httpx", "httpx2", "httpcore", "huggingface_hub", "urllib3",
         "sentence_transformers", "transformers", "PIL", "mcp", "rapidocr", "easyocr")
MAX_BYTES = 20 * 1024**2
KEEP_BYTES = 5 * 1024**2


class _Failures(logging.Filter):
    """Keeps only requests that failed: successful ones are most of the traffic and say nothing new."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        status = args[4] if isinstance(args, tuple) and len(args) == 5 else None
        return not (isinstance(status, int) and status < 400)


def setup() -> None:
    # force: the MCP library puts its own boxed console handler on the root logger when it's imported.
    logging.basicConfig(level=logging.INFO, format=FORMAT, force=True)
    # Progress bars for model loading, written to the log as unreadable runs of carriage returns.
    os.environ.setdefault("TQDM_DISABLE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    for name in QUIET:
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").addFilter(_Failures())


def trim(fd: int = 1) -> bool:
    """Cuts the log the server writes to down to its last few MB once it passes MAX_BYTES. Only when it is a
    file opened for appending, as launchd and shell redirection with >> open it, so writes carry on at the new end."""
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size <= MAX_BYTES:
            return False
        if not fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_APPEND:
            return False
        # The server's output is usually opened write-only, so the end is read through the file's path.
        with open(_path(fd), "rb") as f:
            f.seek(info.st_size - KEEP_BYTES)
            tail = f.read(KEEP_BYTES)
        tail = tail[tail.find(b"\n") + 1:]
        os.ftruncate(fd, 0)
        os.write(fd, b"(earlier log lines removed to keep this file small)\n" + tail)
        return True
    except OSError:
        return False


def _path(fd: int) -> str:
    if hasattr(fcntl, "F_GETPATH"):
        return fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0").decode()
    return os.readlink(f"/proc/self/fd/{fd}")


def keep_trimmed(every_seconds: int = 3600) -> None:
    if sys.platform == "win32":
        return  # service.ps1 starts a new log there: Windows won't cut one that is open.

    def run() -> None:
        while True:
            trim(1)
            if not os.path.samefile("/dev/fd/1", "/dev/fd/2"):
                trim(2)
            stop.wait(every_seconds)

    stop = threading.Event()
    threading.Thread(target=run, name="recall-log-trim", daemon=True).start()
