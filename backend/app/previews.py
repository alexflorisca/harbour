"""List previews for notes laid out from a template, such as receipts and recipes."""

import re

EMPTY = "–"
_EMPTY_FIELD = re.compile(rf"^[^\W\d][\w ]{{0,24}} {EMPTY}$")


def laid_out(text: str, headings: set[str], fact_labels: bool = True) -> str:
    """The preview of a note whose layout opens with a line of facts ("Serves 4 · Prep 15 min"), has section
    headings, and shows an unfilled field as "Label –". The empty fields and the headings go, which leaves
    nothing at all for a blank one. Without fact_labels the facts keep only their values ("Tesco · £12.40")."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    facts = [f.strip() for f in lines[0].split(" · ")]
    if all(" " in f for f in facts):
        filled = [f for f in facts if not f.endswith(f" {EMPTY}")]
        if not fact_labels:
            filled = [f.split(" ", 1)[1] for f in filled]
        lines[0] = " · ".join(filled)
    return "\n".join(line for line in lines if line and line not in headings and not _EMPTY_FIELD.match(line))
