"""The banks Money can read, each behind the same `Provider` (see `base.py`). To add one, write its module here and
list its `PROVIDER` below; the sync, accounts and Money page then treat it like the others."""

from . import enablebanking, monzo, starling
from .base import SERVICE_DOWN, BankError, Provider, Session

PROVIDERS: dict[str, Provider] = {p.key: p for p in (starling.PROVIDER, monzo.PROVIDER, enablebanking.PROVIDER)}


def get(key: str) -> Provider:
    try:
        return PROVIDERS[key]
    except KeyError:
        raise BankError("Harbour doesn't know that bank.", 404) from None


def listed() -> list[dict]:
    """What the Money page needs to offer each bank: its key, name and how it connects. The aggregator is offered
    only once it's set up on the server."""
    return [{"key": p.key, "name": p.name, "connect": p.connect} for p in PROVIDERS.values()
            if p.connect != "aggregator" or enablebanking.configured()]


__all__ = ["PROVIDERS", "SERVICE_DOWN", "BankError", "Provider", "Session", "get", "listed"]
