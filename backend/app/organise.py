"""Use the chosen AI (Claude, ChatGPT, Gemini...) to title, summarise and file items."""

from datetime import date

from . import ai

MAX_INPUT_CHARS = 40_000

SYSTEM = """You organise a personal knowledge base. For each item you get its current title, its text \
(a note, a scanned letter, a document or a voice memo transcript) and the user's existing notebooks.

Return:
- title: a short, specific title a person would search for (e.g. "HMRC tax return reminder, Jan 2025"). \
Keep the current title if it is already descriptive.
- summary: one or two plain sentences on what this is and anything actionable (dates, amounts, deadlines).
- notebook: the best existing notebook name, or a short new name if none fit and the item clearly belongs \
to a broad category (e.g. "Finance", "Health", "Home"). Use null if unsure.
- dates: dates the user needs to act on or attend, on or after today: payment due dates, renewals, \
appointments, deadlines, expiry dates. Each has the date (YYYY-MM-DD) and a short description of what happens \
("Car insurance renews", "Dentist check-up 10:30"). Leave out dates that are only history. Empty list if none."""

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "notebook": {"type": ["string", "null"]},
        "dates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"date": {"type": "string"}, "what": {"type": "string"}},
                "required": ["date", "what"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["title", "summary", "notebook", "dates"],
    "additionalProperties": False,
}


def suggest(title: str, text: str, notebooks: list[str]) -> dict | None:
    content = (
        f"Today: {date.today().isoformat()}\n"
        f"Existing notebooks: {', '.join(notebooks) or '(none)'}\n\n"
        f"Current title: {title or '(none)'}\n\n<item_text>\n{text[:MAX_INPUT_CHARS]}\n</item_text>"
    )
    return ai.ask_json(system=SYSTEM, content=content, schema=SCHEMA, max_tokens=4000)


SUMMARY_SYSTEM = """You summarise an item in a personal knowledge base: a note, a list, a scanned letter or a \
document. Write one or two plain sentences on what it is and anything actionable (dates, amounts, deadlines). \
For a list, say what kind of list it is and name its main entries rather than counting them. \
Reply with the summary alone: no heading, no preamble, no quotes."""


def summarise(title: str, text: str) -> str:
    """A short summary of the item as it reads now."""
    content = f"Title: {title or '(none)'}\n\n<item_text>\n{text[:MAX_INPUT_CHARS]}\n</item_text>"
    response = ai.client().messages.create(
        model=ai.model(), max_tokens=600, system=SUMMARY_SYSTEM, messages=[{"role": "user", "content": content}])
    return "" if response.stop_reason == "refusal" else ai.text_of(response)
