import re
from datetime import date, datetime
from pathlib import Path

from app.dates import written_date

ROOT = Path(__file__).resolve().parents[2]


def test_days_have_no_zero_in_front():
    assert written_date(date(2027, 3, 4), "%A %-d %B %Y") == "Thursday 4 March 2027"
    assert written_date(datetime(2027, 3, 14, 9, 5), "%-d %b, %H:%M") == "14 Mar, 09:05"


def test_no_date_is_written_in_a_way_windows_cannot():
    """%-d works in strftime and f-strings on a Mac and Linux, and raises an error on Windows."""
    bad = re.compile(r"\{[^{}\n]*:[^{}'\"\n]*%-[a-zA-Z]|strftime\([^)\n]*%-[a-zA-Z]")
    files = [p for folder in ("backend/app", "modules") for p in (ROOT / folder).rglob("*.py")
             if "node_modules" not in p.parts and p.name != "dates.py"]
    found = [f"{p.relative_to(ROOT)}:{n}" for p in files
             for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if bad.search(line)]
    assert not found
