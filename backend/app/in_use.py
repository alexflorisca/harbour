"""Whether a server has the library open. Replacing the database under one would lose what it saves meanwhile, and could
damage the database."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager

from .config import get_settings

if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class _Overlapped(ctypes.Structure):
        _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p), ("Offset", wintypes.DWORD),
                    ("OffsetHigh", wintypes.DWORD), ("hEvent", wintypes.HANDLE)]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.LockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                     ctypes.POINTER(_Overlapped)]

    def _lock(f, alone: bool) -> None:
        fail_at_once, exclusive, taken = 1, 2, 33
        if not _kernel32.LockFileEx(msvcrt.get_osfhandle(f.fileno()), fail_at_once | (exclusive if alone else 0), 0, 1, 0,
                                    ctypes.byref(_Overlapped())):
            error = ctypes.get_last_error()
            if error == taken:
                raise BlockingIOError
            raise ctypes.WinError(error)
else:
    import fcntl

    def _lock(f, alone: bool) -> None:
        fcntl.flock(f, (fcntl.LOCK_EX if alone else fcntl.LOCK_SH) | fcntl.LOCK_NB)


@contextmanager
def _locked(alone: bool, refusal: str) -> Iterator[None]:
    folder = get_settings().data_dir
    folder.mkdir(parents=True, exist_ok=True)
    # The lock goes with the process, so one that was killed doesn't leave the library looking open.
    with open(folder / "in-use.lock", "a") as f:
        try:
            _lock(f, alone)
        except BlockingIOError:
            raise RuntimeError(refusal) from None
        yield


def serving():
    return _locked(False, "a backup is being restored; start Harbour again when that is done")


def alone():
    return _locked(True, "Harbour is running. Stop it first, so nothing it saves meanwhile is lost.")
