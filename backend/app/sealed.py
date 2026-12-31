"""Keeping passwords and sign-ins unreadable in the database.

What is sealed here can only be opened with a key kept outside the database, so a copy of the database alone (a backup, a
snapshot, a file sent to someone for help) opens nobody's mailbox. The key is HARBOUR_SECRET_KEY if that is set, else a
file beside the libraries that only the server's own user can read, made the first time it's needed.
"""

import base64
import hashlib
import os
import threading
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings

_lock = threading.Lock()


class Unreadable(ValueError):
    """Sealed with another key, or damaged."""


def _file() -> Path:
    return get_settings().data_dir / "secret.key"


def _key() -> bytes:
    if given := get_settings().secret_key:
        return base64.urlsafe_b64encode(hashlib.sha256(given.encode()).digest())
    path = _file()
    with _lock:
        try:
            return path.read_bytes().strip()
        except FileNotFoundError:
            pass
        made = Fernet.generate_key()
        path.parent.mkdir(parents=True, exist_ok=True)
        # Only this computer's user may read it, from the moment it exists, and it is whole or not there at all.
        fresh = path.with_suffix(".new")
        fresh.unlink(missing_ok=True)
        with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(made)
            f.flush()
            os.fsync(f.fileno())
        fresh.replace(path)
        return made


def seal(text: str) -> str:
    return Fernet(_key()).encrypt(text.encode()).decode()


def unseal(sealed: str) -> str:
    try:
        return Fernet(_key()).decrypt(sealed.encode()).decode()
    except (InvalidToken, ValueError) as e:
        # Without the reason, which could quote what was sealed.
        raise Unreadable("saved with another key") from e
