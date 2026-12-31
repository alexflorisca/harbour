"""Dates in searches and titles: the months and years written in a text, however they are written."""

import re
from datetime import date

from ..months import MONTH_NAMES

_YEAR = r"((?:19|20)\d\d|\d\d)"
# The same separator both times, so a run of numbers ("Sizes 8 10 12") isn't read as a date.
_DMY = re.compile(r"(?<![\d.])(\d{1,2})([./ _-])(\d{1,2})\2" + _YEAR + r"(?![\d.])")
_YMD = re.compile(r"(?<!\d)((?:19|20)\d\d)([-./ _])(\d{1,2})\2(\d{1,2})(?!\d)")
_MONTH_YEAR = re.compile(r"(?<![a-z])([a-z]{3,9})([\s._'’-]{0,3})((?:19|20)\d\d|\d\d)(?!\d)")
_MONTH_RANGE = re.compile(r"(?<![a-z])([a-z]{3,9})\s*(?:-|–|to)\s*([a-z]{3,9})\s+((?:19|20)\d\d)(?!\d)")
# Where a document usually states its own date: "Invoice date: 15 August 2013", "Statement for 1 May - 31 May 2021".
DATE_LEAD = 400


def month_of(word: str) -> str | None:
    """The month a word names, in full or shortened ("dec", "sept")."""
    word = word.lower()
    if len(word) < 3:
        return None
    return next((m for m in MONTH_NAMES if m.startswith(word) or (word == "sept" and m == "september")), None)


def _full_year(year: str) -> str:
    """A two-digit year as four: "17" is 2017, "99" is 1999. Up to twenty years ahead counts as this century,
    for expiry and renewal dates."""
    if len(year) == 4:
        return year
    return ("20" if int(year) <= date.today().year % 100 + 20 else "19") + year


def _months_in(text: str, short_years: bool) -> list[str]:
    found = []
    # "April - September 2020" is dated April as much as September.
    for first, second, year in _MONTH_RANGE.findall(text.lower()):
        if month_of(first) and month_of(second):
            found.append(f"{month_of(first)} {year}")
    for word, gap, year in _MONTH_YEAR.findall(text.lower()):
        month = month_of(word)
        # "DEC17", "Dec-17" and "Dec '17" are a month and year; "May 25" is more often a day.
        if month and (len(year) == 4 or (short_years and (" " not in gap or gap.strip() in ("'", "’")))):
            found.append(f"{month} {_full_year(year)}")
    return found


def date_words(title: str, text: str = "") -> str:
    """Month names and years for the dates in a title, so "hsbc statement december 2022" finds "Hsbc statement
    17.12.22" by keyword and ranks it above other statements. Day-first, as in the UK; a date that only reads
    month-first is swapped. A title with no date falls back to the dates the text opens with."""
    found: dict[str, None] = {}
    for source, short_years in ((title, True), (text[:DATE_LEAD], False)):
        dates = [(int(d), int(m), y, sep) for d, sep, m, y in _DMY.findall(source)]
        dates += [(int(d), int(m), y, sep) for y, sep, m, d in _YMD.findall(source)]
        for day, month, year, sep in dates:
            # Spaced numbers are only a date with a full year: "07 12 34 56" is a phone number.
            if sep == " " and len(year) != 4:
                continue
            if month > 12 and day <= 12:
                day, month = month, day
            if 1 <= month <= 12 and 1 <= day <= 31:
                found[f"{MONTH_NAMES[month - 1]} {_full_year(year)}"] = None
        found.update(dict.fromkeys(_months_in(source, short_years)))
        if found:
            break
    return " ".join(found)
