"""Writing dates for people."""

from datetime import date


def written_date(when: date, how: str) -> str:
    """`when` in a strftime format, where %-d is the day without a zero in front. Windows has no code for that."""
    return when.strftime(how.replace("%-d", str(when.day)))
