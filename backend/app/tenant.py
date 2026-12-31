"""Whose library a request or background job works on.

Each person has their own database and files folder. Requests set the person from their sign-in; the worker and
scheduler step through everyone. Without accounts there is one library, in the data folder itself.
"""

import contextvars
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class User:
    id: str
    email: str
    name: str
    dir: Path
    owner: bool


_current: contextvars.ContextVar[User | None] = contextvars.ContextVar("recall_user", default=None)
_states: dict[tuple[str, str], object] = {}
_states_lock = threading.Lock()
_ready: set[Path] = set()
_ready_lock = threading.Lock()
_setup: list[Callable[[], None]] = []


def current() -> User | None:
    return _current.get()


def key() -> str:
    """Tells people apart in in-memory caches. Empty for the single library."""
    user = _current.get()
    return user.id if user else ""


def data_dir() -> Path:
    from .config import get_settings

    user = _current.get()
    return user.dir if user else get_settings().data_dir


def is_owner() -> bool:
    """The owner gets what the server's own settings connect, such as the email-in mailbox."""
    user = _current.get()
    return user is None or user.owner


def on_first_use(fn: Callable[[], None]) -> None:
    """Run `fn` the first time each library is used in this process: creating its tables and the like."""
    _setup.append(fn)


@contextmanager
def use(user: User | None) -> Iterator[None]:
    token = _current.set(user)
    try:
        _prepare()
        yield
    finally:
        _current.reset(token)


def _prepare() -> None:
    where = data_dir()
    if where in _ready:
        return
    with _ready_lock:
        if where in _ready:
            return
        where.mkdir(parents=True, exist_ok=True)
        for fn in _setup:
            fn()
        _ready.add(where)


def forget_ready() -> None:
    """For tests that swap the data folder."""
    with _ready_lock:
        _ready.clear()
    with _states_lock:
        _states.clear()


def state[T](name: str, factory: Callable[[], T]) -> T:
    """This person's copy of some in-memory state, made by `factory` the first time."""
    k = (key(), name)
    with _states_lock:
        if k not in _states:
            _states[k] = factory()
        return _states[k]  # type: ignore[return-value]


def everyone() -> list[User | None]:
    """Each library on this server: every account's, or the single one."""
    from . import accounts

    return accounts.all_users() if accounts.enabled() else [None]


def bound[**P, R](fn: Callable[P, R]) -> Callable[P, R]:
    """`fn` set to run as the current person, for handing to another thread."""
    ctx = contextvars.copy_context()

    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        return ctx.copy().run(fn, *args, **kwargs)

    return run
