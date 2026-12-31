"""How events repeat: Google's rules (RRULE, from RFC 5545) as the few choices the event form offers, and back."""

import re
from datetime import date, datetime, timedelta, timezone

WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
RULES = {
    "daily": {"FREQ": "DAILY"},
    "weekdays": {"FREQ": "WEEKLY", "BYDAY": "MO,TU,WE,TH,FR"},
    "weekly": {"FREQ": "WEEKLY"},
    "fortnightly": {"FREQ": "WEEKLY", "INTERVAL": "2"},
    "monthly": {"FREQ": "MONTHLY"},
    "yearly": {"FREQ": "YEARLY"},
}


class CantShift(ValueError):
    """A rule too particular to move to another day."""


def _parts(line: str) -> dict[str, str]:
    return dict(p.split("=", 1) for p in line.split(":", 1)[1].upper().split(";") if "=" in p)


def _line(parts: dict[str, str]) -> str:
    return "RRULE:" + ";".join(f"{k}={v}" for k, v in parts.items())


def _is_rule(line: str) -> bool:
    return line.upper().startswith("RRULE:")


def last_moment(day: date, all_day: bool, zone) -> str:
    """The end of `day` as a rule's UNTIL: a date for events that are all day, else a time in UTC."""
    if all_day:
        return f"{day:%Y%m%d}"
    return f"{datetime.combine(day, datetime.max.time(), zone).astimezone(timezone.utc):%Y%m%dT%H%M%SZ}"


def rule(choice: str, until: date | None, all_day: bool, zone) -> list[str]:
    """What Google is sent for a choice; empty for never."""
    if choice == "never":
        return []
    return [_line({**RULES[choice], **({"UNTIL": last_moment(until, all_day, zone)} if until else {})})]


def read(recurrence: list[str], start: date, zone) -> dict:
    """The choice a rule amounts to, for an event that first happens on `start`: "custom" for any the form doesn't
    offer, which it can keep but not make."""
    rules = [_parts(x) for x in recurrence if _is_rule(x)]
    if not rules:
        return {"repeat": "never", "until": None}
    parts = rules[0]
    value = parts.pop("UNTIL", None)
    until = _until(value, zone).isoformat() if value else None
    parts.pop("WKST", None)
    if parts.get("INTERVAL") == "1":
        del parts["INTERVAL"]
    # Said of the day it already falls on, these add nothing.
    own = {"WEEKLY": {"BYDAY": WEEKDAYS[start.weekday()]}, "MONTHLY": {"BYMONTHDAY": str(start.day)},
           "YEARLY": {"BYMONTHDAY": str(start.day), "BYMONTH": str(start.month)}}.get(parts.get("FREQ", ""), {})
    parts = {k: ",".join(sorted(v.split(","), key=WEEKDAYS.index)) if k == "BYDAY" and all(d in WEEKDAYS for d in v.split(",")) else v
             for k, v in parts.items() if own.get(k) != v}
    choice = next((name for name, r in RULES.items() if r == parts), "custom") if len(rules) == 1 else "custom"
    return {"repeat": choice, "until": until}


def shifted(recurrence: list[str], old: date, new: date) -> list[str]:
    """The same rule for an event moved from one day to another: Tuesdays become Wednesdays."""
    return [_line(_shift(_parts(x), old, new)) if _is_rule(x) and old != new else x for x in recurrence]


def _shift(parts: dict[str, str], old: date, new: date) -> dict[str, str]:
    by = {k: v for k, v in parts.items() if k.startswith("BY")}
    days = by.get("BYDAY", "").split(",") if by.get("BYDAY") else []
    if parts.get("FREQ") == "WEEKLY" and set(by) <= {"BYDAY"}:
        if all(d in WEEKDAYS for d in days):
            # Every weekday stays every weekday, whichever of them was moved.
            if days and set(days) != set(WEEKDAYS[:5]):
                moved = {(WEEKDAYS.index(d) + (new - old).days) % 7 for d in days}
                parts["BYDAY"] = ",".join(WEEKDAYS[i] for i in sorted(moved))
            return parts
    elif by and parts.get("FREQ") in ("MONTHLY", "YEARLY"):
        if by.get("BYMONTHDAY", str(old.day)) != str(old.day) or by.get("BYMONTH", str(old.month)) != str(old.month) \
                or set(by) - {"BYMONTHDAY", "BYMONTH", "BYDAY"} or len(days) > 1:
            raise CantShift
        if days:
            nth = re.fullmatch(r"(-1|[1-5])([A-Z]{2})", days[0])
            if not nth:
                raise CantShift
            last = nth[1] == "-1" and (new + timedelta(days=7)).month != new.month
            parts["BYDAY"] = f"{-1 if last else (new.day - 1) // 7 + 1}{WEEKDAYS[new.weekday()]}"
        if "BYMONTHDAY" in by:
            parts["BYMONTHDAY"] = str(new.day)
        if "BYMONTH" in by:
            parts["BYMONTH"] = str(new.month)
        return parts
    elif not by:
        return parts
    raise CantShift


def _until(value: str, zone) -> date:
    at = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S" if "T" in value else "%Y%m%d")
    return (at.replace(tzinfo=timezone.utc).astimezone(zone) if "T" in value else at).date()


def retimed(recurrence: list[str], all_day: bool, zone) -> list[str]:
    """The rule with its UNTIL said the way an all-day event, or a timed one, has to say it."""
    out = []
    for x in recurrence:
        parts = _parts(x) if _is_rule(x) else {}
        if "UNTIL" in parts and ("T" in parts["UNTIL"]) == all_day:
            parts["UNTIL"] = last_moment(_until(parts["UNTIL"], zone), all_day, zone)
            x = _line(parts)
        out.append(x)
    return out


def ended_before(recurrence: list[str], start: date | datetime) -> list[str]:
    """The rule, stopping before the time it happens at `start`."""
    until = (f"{(start - timedelta(seconds=1)).astimezone(timezone.utc):%Y%m%dT%H%M%SZ}" if isinstance(start, datetime)
             else f"{start - timedelta(days=1):%Y%m%d}")
    return [_line({**{k: v for k, v in _parts(x).items() if k not in ("COUNT", "UNTIL")}, "UNTIL": until}) if _is_rule(x) else x
            for x in recurrence]


def counts(recurrence: list[str]) -> bool:
    return any("COUNT" in _parts(x) for x in recurrence if _is_rule(x))


def after(recurrence: list[str], done: int) -> list[str]:
    """The rule for the rest of a series, once `done` of a fixed number of times are behind it."""
    out = []
    for x in recurrence:
        # Days left out or added by hand belong to the part of the series they are in.
        if _is_rule(x):
            parts = _parts(x)
            if "COUNT" in parts:
                parts["COUNT"] = str(max(1, int(parts["COUNT"]) - done))
            out.append(_line(parts))
    return out
