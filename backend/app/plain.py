"""Requests to Quick add that can only mean one thing, read here at once so that nobody waits for an AI:
"add a note that …", "remind me to call the plumber tomorrow", "lunch with Sam on Friday at 1", "add milk to the shopping list".

It is right or it says nothing. The person sees one answer and never a guess that changes, so anything that could be meant
another way, or that an AI would write better, gives None and typed.py asks the AI."""

import re

from . import heard, modules, quickadd, shopping_words, tasks, voice
from .first_names import ALSO_WORDS, FIRST_NAMES

MOST_WORDS = 40

# A new note, and then its words. "Add a note to the garden one", "a note about …" and "a note for Sam" could be other things.
_NOTE = re.compile(
    r"^(?:(?:(?:make|take|create|add|write)(?: me)? (?:a|another)(?: new| quick)? note|new note|note to self)"
    r"(?:\s*[:,-]\s*|\s+(?:to (?:tell|remind) me (?:to|that)|to self(?: to| that)?|to say(?: that)?|saying(?: that)?|that(?: says)?|down(?: that)?)\s*:?\s+"
    r"|\s+(?=\w)(?!(?:to|about|for|in|into|on|onto|with|called|named|titled|of|from|under|and|down|at|by|as)\b))"
    r"|(?:note|write down|jot down|remember) that\s+)(?=\w)", re.IGNORECASE)
_TASK = re.compile(
    r"^(?:remind me to|remember to|don['’]t forget to|i (?:need|have) to|i['’]ve got to|i must|"
    r"(?:add |new )?(?:a )?(?:new )?(?:task|to-?do)(?: to|:))\s+(?=\w)", re.IGNORECASE)
# Things to do that say so by themselves. "Email" would be one to write, "book" an event, and "buy" is for a list.
_TO_DO = re.compile(r"^(?:call|ring|phone|text|pay|fix|mend|clean|return|post|renew|cancel|collect|chase|wash|tidy|hoover|mow|iron|"
                    r"print|check|charge|descale|defrost|sweep)\s+(?P<whom>\w+)", re.IGNORECASE)
_THE = frozenset("the my our a an his her their".split())
_BUYING = re.compile(r"^(?:buy|get|order|pick up|grab)\b", re.IGNORECASE)
_EVENT = re.compile(r"^(?:(?:schedule|add) (?:an? )?(?=\w))?(?:breakfast|brunch|lunch|dinner|supper|coffee|drinks|dentist|doctors?|doctor['’]s|gp|"
                    r"haircut|hairdresser|optician|physio|vet|meeting|appointment)\b", re.IGNORECASE)
# More than one thing, or something that hangs on another.
_JOINED = re.compile(r"[,;:?!()\n]|\.\s|\b(?:and|or|then|but|also|plus|whether|if|when|whenever|once|until|till|unless|before|after|while|because|so|except|"
                     r"instead|not|don['’]t|called)\b", re.IGNORECASE)
# A day or a time that wasn't understood, or something about the task that isn't its words.
_LEFT = re.compile(
    r"\d|\b(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:days?)?\b|\b(?:january|february|april|june|july|august|september|october|"
    r"november|december|today|tonight|tomorrow|yesterday|morning|lunchtime|afternoon|evening|night|noon|midday|midnight|day|week|weekend|month|year|"
    r"hour|minute|fortnight|christmas|easter|every|daily|weekly|monthly|yearly|next|last|later|soon|earlier|asap|urgent|urgently|important|priority|"
    r"twice|times|list|notes?|calendar|diary|journal|habit|trip)s?\b", re.IGNORECASE)
_UNFINISHED = re.compile(r"(?:^|\s)(?:a|an|the|my|to|for|about|from|of|on|in|at|by|with|is|are|was|that|than|as|into|until|since)$", re.IGNORECASE)



def _whole(said: str, words: str) -> bool:
    """Whether `words` are what was said with only its beginning or its end taken off, and nothing was cut from the middle."""
    plain, kept = (" ".join(x.split()).strip(" .,").casefold() for x in (said, words))
    return bool(kept) and (plain.startswith(kept) or plain.endswith(kept)) and not _LEFT.search(kept) and not _UNFINISHED.search(kept)


def _cut(said: str, words: str) -> str:
    """What was taken off: the day and the time."""
    return " ".join(said.split()).casefold().replace(" ".join(words.split()).casefold(), " ")


def _written(text: str) -> str:
    """With "I" and first names as they are written, however they were typed."""
    def name(m: re.Match) -> str:
        word = m[0]
        return word.capitalize() if word in FIRST_NAMES and word not in ALSO_WORDS else word

    return voice.as_sentence(re.sub(r"\bi\b", "I", re.sub(r"\b[a-z]+\b", name, text)))


def _note(asked: str) -> list[dict] | None:
    if not (m := _NOTE.match(asked)):
        return None
    text = asked[m.end():]
    found = quickadd.parse(text)
    # With a day in it, it could be something to do or to go to.
    if found["due"] or found["repeat"] or heard.adds_to_note(asked) or heard.adds_by_title(asked):
        return None
    return [{"type": "note", "text": _written(text)}]


def _task(asked: str) -> list[dict] | None:
    lead = _TASK.match(asked)
    if not lead:
        # "Call mum" and "fix the tap", but not "phone charger broken".
        whom = m["whom"] if (m := _TO_DO.match(asked)) else ""
        if not (whom.lower() in _THE | heard.FAMILY | FIRST_NAMES or whom[:1].isupper()):
            return None
    said = asked[lead.end():] if lead else asked
    if _JOINED.search(said) or _BUYING.match(said):
        return None
    task = voice._task(said)
    words = task["text"]
    if not _whole(re.sub(r"\s*#[\w-]+", "", said), words) or len(words.split()) < 2:
        return None
    # "A table for Friday" is for that day, not due on it, and the morning would be left out.
    cut = _cut(said, words)
    if re.search(r"\b(?:for|from|until|till|since|of)\b", cut) or (not task["time"] and re.search(r"morning|noon|evening|night", cut)):
        return None
    # "Every other week" doesn't say when it starts.
    if task["repeat"] and not re.search(r"day\b|\bweekdays\b", cut):
        return None
    # It may be one there is already, to be moved.
    alike = heard.title_words(words)
    if any(alike == heard.title_words(t["text"]) for t in tasks.list_tasks()):
        return None
    return [{**task, "text": _written(words)}]


def _event(asked: str) -> list[dict] | None:
    if not _EVENT.match(asked):
        return None
    calendar = next((m.spoken for m in modules.on() if m.spoken and m.spoken.kind == "event"), None)
    said = re.sub(r"^(?:schedule|add) (?:an? )?", "", asked, flags=re.IGNORECASE)
    found = calendar.read(f"schedule {said}") if calendar else []
    if len(found) != 1 or not found[0]["at"] or not quickadd.parse(said)["due"]:
        return None
    title = found[0]["text"]
    who = re.sub(r"\bwith\b.*", "", title, flags=re.IGNORECASE)
    if not _whole(said, title) or _JOINED.search(who) or re.search(r"[,;:?!()]|\.\s|\b(?:at|in|from|then|but|for)\b", title, re.IGNORECASE):
        return None
    return [voice.module_action(calendar, {**found[0], "text": _written(title)})]


def read(text: str) -> list[dict] | None:
    """The actions in a request that can only mean one thing. None when it might not."""
    if shopping_words.JOTTED.match(text):
        return voice.plan(text)
    text = text.strip(" .")
    if len(text.split()) > MOST_WORDS or "?" in text or "\n" in text or len(voice.requests(text)) != 1:
        return None
    asked = voice.asked_for(text)
    if (to_buy := shopping_words.read(asked)) and not any(_LEFT.search(re.sub(r"\d+", "", t)) for t in to_buy[1]):
        return voice.plan(text)
    found = _note(asked) or _task(asked) or _event(asked)
    return voice.with_people(found) if found else None
