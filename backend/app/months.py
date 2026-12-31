"""The names of the months, as people write them."""

MONTH_NAMES = ("january", "february", "march", "april", "may", "june", "july", "august", "september",
               "october", "november", "december")
# Each month's number, by its name in full or shortened.
MONTHS = {name: n for n, full in enumerate(MONTH_NAMES, 1) for name in (full[:3], full)} | {"sept": 9}
