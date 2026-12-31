"""Turn a spoken request into tasks and notes for the person to confirm.

A planner splits what was said into drafts: each a task, written as quick-add text ("call John tomorrow #work"), or a
note. The quick-add rules then read dates, repeats, lists and priorities from each task, the same way typed tasks
are read. Planners are swappable: add one to PLANNERS and name it in the voice_commands setting.
"""

import html
import logging
import re
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal, TypedDict

from . import contacts, heard, items, modules, quickadd, shopping, shopping_words, tasks, tenant, titles
from .config import get_settings
from .db import transaction
from .spoken import Spoken

log = logging.getLogger(__name__)

MAX_INPUT_CHARS = 2000
MAX_ACTIONS = 20
# A scanned page can hold more than a spoken command; this many are saved at once.
MAX_SAVE = 50


class Draft(TypedDict):
    type: Literal["task", "note"]
    text: str


Planner = Callable[[str], list[Draft]]


# ---------- the rules ----------

POLITE = re.compile(
    r"^(?:(?:hey|ok|okay|hi)\s+(?:harbou?r|recall)\b[\s,]*)?"
    r"(?:(?:please|(?:can|could|would|will) (?:you|we|i)|let's|i(?: want|'d like| would like)(?: you)? to)\s+)*"
    r"(?:(?:please)\s+)?",
    re.IGNORECASE,
)
TASK_LEAD = re.compile(
    r"^(?:remind me (?:to|that i need to|that i have to|about)|remember to|don't forget to|i need to|i have to|"
    r"i've got to|i must|i should|add (?:a )?(?:task|to-?do)(?: to)?|(?:new )?(?:task|to-?do)\s*:?)\s+",
    re.IGNORECASE,
)
NOTE_LEAD = re.compile(
    r"^(?:(?:make|take|create|add|write)(?: me)? (?:a|another)(?: new| quick)? note\b(?! to (?!self\b|say\b))"
    r"(?: to self| down)?(?: that says| to say| saying)?(?: that\b)?|"
    r"(?:new )?note\b(?: to self| down)?(?: that\b)?|write down(?: that)?\b|remember that\b|jot down(?: that)?\b)[\s:,.]*",
    re.IGNORECASE,
)
# "add milk, eggs and bread to the shopping list"
LIST_ADD = re.compile(
    r"^(?:add|put)\s+(?P<things>.+?)\s+(?:to|on(?:to)?)\s+(?:(?:the|my|our)\s+)?(?P<list>[\w -]+?)\s+list$", re.IGNORECASE
)
# How a request begins, where it can't be mistaken for part of something else being said.
REQUESTS = (
    r"remind me\b|remember to\b|don't forget to\b|"
    r"(?:make|take|create|add|write) (?:a|another)(?: new| quick)? (?:note|task|to-?do|reminder)\b|"
    r"(?:note|write|jot) down\b|note that\b|(?:add|put)\s+[^.;!?]+?\s+(?:to|on(?:to)?)\s+(?:the|my)\s+[\w -]+?\s+list\b|"
    + heard.STARTS + "|" + shopping_words.STARTS
)
# The request itself with nothing in it, which the model sometimes gives as a task of its own: "add a note".
BARE_REQUEST = re.compile(
    r"^(?:(?:make|take|create|add|write|set|start)\s+)?(?:me\s+)?(?:(?:a|an|another|the)\s+)?(?:new\s+|quick\s+)?"
    r"(?:notes?|tasks?|to-?dos?|reminders?)(?:\s+(?:to say|saying|that|down))?$",
    re.IGNORECASE,
)
SPLIT = re.compile(r"(?:[.;!?]+\s+|\s+(?:and then|and also|also|oh and|plus)\s+|,\s*and\s+(?=remind|add|note|i need))",
                   re.IGNORECASE)


def _hashtag(name: str) -> str:
    return "#" + re.sub(r"\s+", "-", name.strip().lower())


def _list_items(part: str) -> list[Draft] | None:
    """"add milk and eggs to the shopping list" as one task per thing on that list, or None for other phrasings."""
    if not (m := LIST_ADD.match(part.strip(" ,.?!"))):
        return None
    things = re.split(r",\s*|\s+and\s+", m["things"])
    return [{"type": "task", "text": f"{t.strip()} {_hashtag(m['list'])}"} for t in things if t.strip()]


def rule_drafts(text: str) -> list[Draft]:
    """The backup planner: common phrasings, a sentence or clause at a time. Anything unrecognised is a task."""
    drafts: list[Draft] = []
    for part in SPLIT.split(text):
        part = POLITE.sub("", part.strip(" ,.")).strip()
        if not part:
            continue
        if (listed := _list_items(part)) is not None:
            drafts += listed
        elif m := NOTE_LEAD.match(part):
            drafts.append({"type": "note", "text": part[m.end():]})
        else:
            drafts.append({"type": "task", "text": TASK_LEAD.sub("", part)})
    return [d for d in drafts if d["text"].strip()]


# ---------- the local model ----------

PROMPT = (
    "You turn what someone said to their notes app into actions. Reply with one action per line and nothing else.\n"
    "TASK: something to do, as a short to-do. Keep any day, date, time or repeat words (\"tomorrow\", \"friday\", "
    "\"every monday\", \"at 3pm\"). If it goes on a named list, end with #list-name.\n"
    "NOTE: something to remember or write down that isn't a to-do, in a full sentence.\n"
    "Several things to buy or add to a list are one TASK each. Leave out greetings, filler and requests to the app "
    "itself (\"can you\", \"remind me to\"). Don't add anything that wasn't said."
)
EXAMPLES = [
    ("can you remind me to call John tomorrow", "TASK: call John tomorrow"),
    ("add milk eggs and bread to my shopping list", "TASK: milk #shopping\nTASK: eggs #shopping\nTASK: bread #shopping"),
    (
        "I need to book the dentist next week. Oh and make a note that the spare key is under the blue pot",
        "TASK: book the dentist next week\nNOTE: The spare key is under the blue pot.",
    ),
    ("remind me to put the bins out every tuesday evening and pay the gas bill on friday",
     "TASK: put the bins out every tuesday evening\nTASK: pay the gas bill on friday"),
    ("let's get some apples and nuts and let's go to the gym on saturday",
     "TASK: apples\nTASK: nuts\nTASK: go to the gym on saturday"),
    ("idea for the garden plant tulips along the fence in the autumn",
     "NOTE: Idea for the garden: plant tulips along the fence in the autumn."),
]
LINE = re.compile(r"^\s*[-*\d.)]*\s*(TASK|NOTE)\s*:\s*(.+?)\s*$", re.IGNORECASE)


def model_name() -> str:
    return get_settings().voice_model or get_settings().title_model


def model_drafts(text: str) -> list[Draft]:
    """The local model's reading. Empty when its reply has no usable lines."""
    messages = [{"role": "system", "content": PROMPT}]
    for said, reply in EXAMPLES:
        messages += [{"role": "user", "content": said}, {"role": "assistant", "content": reply}]
    fixed = len(messages)
    messages.append({"role": "user", "content": text})
    # About as long as what was said: a reply that runs on is chat, not actions, and only costs time.
    reply = titles.generate(messages, max_new_tokens=min(300, 24 + 3 * len(text.split())), model_name=model_name(),
                            fixed=fixed)
    drafts: list[Draft] = []
    for line in reply.splitlines():
        if not (m := LINE.match(line)):
            continue
        if m[1].upper() == "NOTE":
            drafts.append({"type": "note", "text": m[2]})
        elif not BARE_REQUEST.match(POLITE.sub("", m[2]).strip(" .!:")):
            # The model sometimes passes "add X to the Y list" through as it was said.
            drafts += _list_items(m[2]) or [{"type": "task", "text": m[2]}]
    return drafts


def local_drafts(text: str) -> list[Draft]:
    try:
        if drafts := model_drafts(text):
            return drafts
        log.warning("voice command model gave no actions; using the rules")
    except Exception:
        log.exception("voice command model failed; using the rules")
    return rule_drafts(text)


PLANNERS: dict[str, Planner] = {"local": local_drafts, "rules": rule_drafts}


def available() -> bool:
    return get_settings().voice_commands in PLANNERS


_primed: set[str] = set()
_priming = threading.Lock()


def warm() -> None:
    """Get the model ready while the person starts speaking: loaded, and through one plan. The first plan after
    loading takes about four times as long as the rest, as it reads the instructions and examples and sets up
    the GPU."""
    name = model_name()
    if get_settings().voice_commands != "local" or (name in _primed and titles.loaded(name)):
        return

    def prime() -> None:
        if not _priming.acquire(blocking=False):
            return
        try:
            # Loading can fail for a moment, as when the server's other models import the same library at startup.
            for attempt in range(3):
                try:
                    model_drafts("buy milk")
                    _primed.add(name)
                    return
                except Exception:
                    if attempt == 2:
                        log.exception("couldn't get the voice command model ready")
                    time.sleep(2)
        finally:
            _priming.release()

    threading.Thread(target=prime, name="recall-warm-voice", daemon=True).start()


# ---------- planning and saving ----------


def as_sentence(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text[:1].upper() + text[1:]


def _spoken() -> list[Spoken]:
    return [m.spoken for m in modules.on() if m.spoken]


def kinds() -> list[dict]:
    """What the words of an action can be kept as, for the person to choose from when it was taken for the wrong one."""
    return [{"kind": "task", "label": "Task"}, {"kind": "note", "label": "Note"},
            *({"kind": s.kind, "label": s.label} for s in _spoken() if s.dictated)]


@lru_cache(maxsize=16)
def _patterns(more: tuple[str, ...]) -> tuple[re.Pattern, re.Pattern]:
    """What a request begins with, and where one starts partway through what was said: everything up to there belongs
    to the one before."""
    starts = "|".join([REQUESTS, *more])
    return (
        re.compile(rf"(?:{starts})", re.IGNORECASE),
        re.compile(r"(?:[.;!?,]+\s+(?:(?:oh|and|then|also|plus)\s+)*|\s+(?:(?:oh|and|then|also|plus)\s+)+)"
                   rf"(?=(?:please\s+|(?:can|could) (?:you|we)\s+)?(?:{starts}))", re.IGNORECASE),
    )


def _request_patterns() -> tuple[re.Pattern, re.Pattern]:
    return _patterns(tuple(s.starts for s in _spoken() if s.starts))


def asked_for(request: str) -> str:
    """A request without its "please" and "can you"."""
    return POLITE.sub("", request.strip(" ,.") + " ").strip()


def requests(text: str) -> list[str]:
    """What was asked for, a request at a time."""
    return [r for r in _request_patterns()[1].split(text) if asked_for(r)]


def _starts_request(sentence: str) -> bool:
    return _request_patterns()[0].match(asked_for(re.sub(r"^(?:(?:oh|and|then|also|plus)\s+)+", "", sentence.strip(), flags=re.I))) is not None


# This many words without a request among them are someone thinking aloud, not giving orders.
TALKING_WORDS = 60


def just_talking(text: str) -> bool:
    if len(text.split()) < TALKING_WORDS:
        return False
    begins, partway = _request_patterns()
    first = asked_for(text)
    return not (begins.match(first) or TASK_LEAD.match(first) or partway.search(text))


def _plainly(request: str, titles_said: dict[str, str]) -> list[dict] | None:
    """The actions in a request that says outright what it is for, such as a journal entry or a note. Its words are kept as
    they were said, however much they sound like something to do. None leaves it to the planner."""
    asked = POLITE.sub("", request.strip(" ,") + " ").strip()
    if found := _by_module(heard.unmark(asked, titles_said)):
        return found
    if to_buy := shopping_words.read(asked):
        name = shopping.called(to_buy[0])
        return [{**_task(heard.unmark(t, titles_said)), "list": name} for t in to_buy[1]]
    if (added := heard.adds_to_note(asked)) and (added.text or added.note or added.called):
        return [{**added.action(), "text": as_sentence(heard.unmark(added.text, titles_said)), "dictated": added.goes_on}]
    if m := NOTE_LEAD.match(asked):
        return [{"type": "note", "text": as_sentence(heard.unmark(asked[m.end():], titles_said)), "dictated": True}]
    return _by_title(asked, titles_said)


def _by_module(asked: str) -> list[dict]:
    for s in _spoken():
        if found := s.read(asked):
            return [{**module_action(s, a), "dictated": s.dictated} for a in found]
    return []


def module_action(s: Spoken, found: dict) -> dict:
    return {"type": "module", "kind": s.kind, "label": s.label, **found, "text": as_sentence(found["text"])}


def _by_title(asked: str, titles_said: dict[str, str]) -> list[dict] | None:
    """The actions in a request that names a list or a note by its title alone."""
    if (m := LIST_ADD.match(asked.strip(" ,.?!"))) and heard.task_list(m["list"]):
        return None
    if not (found := heard.adds_by_title(asked)):
        return None
    where, which, what = found
    what = heard.unmark(what, titles_said)
    if where == "list":
        things = re.split(r",\s*(?:and\s+)?|\s+and\s+", what)
        return [_task(f"{t.strip()} {_hashtag(which)}") for t in things if t.strip()]
    added = heard.Added(as_sentence(what), which["title"], which, [which], False)
    return [added.action()]


def _task(text: str) -> dict:
    parsed = quickadd.parse(text)
    if parsed["list"]:
        parsed["list"] = heard.task_list(parsed["list"]) or parsed["list"]
    return {"type": "task", **parsed, "text": as_sentence(parsed["text"])}


def _one_at_a_time(request: str) -> list[str]:
    """A request, with one that is all in its first sentence ("add seeds to my garden note.") apart from what follows."""
    first, *rest = SENTENCES.split(request.strip(), maxsplit=1)
    asked = asked_for(first)
    if rest and (shopping_words.read(asked) or ((added := heard.adds_to_note(asked)) and not added.goes_on)):
        return [first, *_one_at_a_time(rest[0])]
    return [request]


def _pieces(text: str) -> list[str]:
    """Text in pieces that a planner can take, split between sentences where it can be."""
    pieces = [""]
    for sentence in SENTENCES.split(text):
        if pieces[-1] and len(pieces[-1]) + len(sentence) >= MAX_INPUT_CHARS:
            pieces.append("")
        pieces[-1] = f"{pieces[-1]} {sentence}".strip()
    return [p[i:i + MAX_INPUT_CHARS] for p in pieces for i in range(0, len(p), MAX_INPUT_CHARS)]


def _planned(text: str) -> list[dict]:
    actions = []
    planner = PLANNERS[get_settings().voice_commands]
    for d in [d for piece in _pieces(text) for d in planner(piece)]:
        if d["type"] == "note":
            actions.append({"type": "note", "text": as_sentence(d["text"])})
            continue
        if (task := _task(d["text"]))["text"]:
            actions.append(task)
    return actions


def _sentences(text: str) -> list[str]:
    """What was said a sentence at a time, without splitting a note's title that has a full stop in it."""
    marked, said = heard.mark_titles(text)
    return [heard.unmark(s, said) for s in SENTENCES.split(marked)]


def _read(text: str) -> list[dict]:
    """The actions in what was said. A `dictated` one takes in what is said next, so it may still be empty."""
    if just_talking(text):
        return [{"type": "note", "text": as_sentence(text), "dictated": True}]
    text, titles_said = heard.mark_titles(text)
    actions: list[dict] = []
    rest: list[str] = []

    def plan_rest() -> None:
        if rest:
            actions.extend(_planned(heard.unmark(". ".join(rest), titles_said)))
            rest.clear()

    for request in [r for part in _request_patterns()[1].split(text) for r in _one_at_a_time(part)]:
        # "can you" on its own, cut off from the request it leads into.
        if not asked_for(request):
            continue
        if (found := _plainly(request, titles_said)) is None:
            rest.append(request.strip(" ,."))
        else:
            plan_rest()
            actions += found
    plan_rest()
    return actions


def _shown(actions: list[dict]) -> list[dict]:
    return [{k: v for k, v in a.items() if k != "dictated"} for a in actions if a["text"]][:MAX_ACTIONS]


def with_people(actions: list[dict]) -> list[dict]:
    """The actions with the people they call by first name written in full, so a task or an event can be found from the
    person. `people` says who they were taken to be. A journal entry stays as it was said."""
    if not actions:
        return actions
    kinds = {s.kind for m in modules.on() for s in (m.spoken, *m.typed) if s and s.names_people}
    try:
        book = contacts.by_name_alone()
        done = []
        for a in actions:
            if a["type"] == "module" and a["kind"] not in kinds:
                done.append(a)
                continue
            text, people = heard.with_people(a["text"], book)
            done.append({**a, "text": text, "people": people} if people else a)
        return done
    except Exception:
        log.exception("couldn't match the people in a spoken command")
        return actions


def plan(text: str) -> list[dict]:
    """The actions in what was said, for the person to check. Each is
    {"type": "task", "text", "due", "time", "repeat", "list", "priority"}, {"type": "note", "text"}, or a module's:
    {"type": "module", "kind", "label", "text", "detail"?, ...}. A note to add to one there is also has "into" (its id and
    title, or None when none was found), and "options", others it could be. "people" is as in `heard.with_people`."""
    text = re.sub(r"[^\S\n]{2,}", " ", text.strip())
    return with_people(_shown(_read(text))) if text and available() else []


def choices() -> dict:
    """What the person can change an action to when it was taken for the wrong thing."""
    return {"kinds": kinds(), "notes": heard.recent_notes()}


# ---------- questions and requests ----------

_ASKS_ME = r"(?:what|when|where|who|whose|how|which|why|if|whether|about|of)\b"
_TO_ADD = re.compile(
    rf"^(?:remind me\b(?!\s+{_ASKS_ME})|remember to\b|don't forget to\b|(?:note|jot) down\b|note that\b|"
    r"(?:make|take|create|add) (?:a|another)(?: new| quick)? (?:note|task|to-?do|reminder)\b"
    # Something to be written from what is there, which is the AI's to do.
    r"(?!s?\s+(?:summari[sz]ing|listing|comparing|of (?:all|every|the)|with (?:a|the) (?:summary|list))\b))", re.IGNORECASE)
_ABOUT_WITH_A_DAY = re.compile(r"^remind me about\b", re.IGNORECASE)
_QUESTION = re.compile(
    r"^(?:(?:and|so|ok|okay|hey)[\s,]+)?(?:"
    r"(?:what|when|where|who|why|how|which)(?:'s|'re|'d|\s+(?:is|are|was|were|did|do|does|has|have|had|will|would|can|could|should))\b|"
    r"what (?:time|day|date|else|kind)\b|how (?:much|many|long|often|far|old|big)\b|"
    r"(?:is|are|was|were|does|did|has|will|should)\s+(?:i|we|it|he|she|they|there|the|my|our|any|anyone|that|this)\b|"
    r"(?:do|have|am|can|could)\s+i\b|(?:do|have)\s+(?:we|they|you)\b|"
    r"(?:(?:can|could) you\s+)?(?:tell|remind) me\s+(?:what|when|where|who|how|which|why|if|whether)\b)", re.IGNORECASE)
_ASKING = re.compile(r"^(?:what|when|where|who|whose|why|how|which|is|are|was|were|does|did|do|has|have|will|should|am)\b", re.IGNORECASE)


def is_question(text: str) -> bool:
    """Whether all that was said is one question, for Ask to answer rather than something to save."""
    text = text.strip()
    if len(text.split()) >= TALKING_WORDS or _request_patterns()[1].search(text) or len(SENTENCES.split(text)) > 1:
        return False
    return bool(_QUESTION.match(text) or (text.endswith("?") and _ASKING.match(text)))


def asks_to_add(text: str) -> bool:
    """Whether something typed or spoken to Ask plainly asks for something to be added or done rather than answered: "remind
    me to call Sam on Friday". When in doubt it is a question."""
    asked = asked_for(text.strip().rstrip("?!. "))
    if not asked or not available() or is_question(text) or just_talking(text):
        return False
    marked, said = heard.mark_titles(asked)
    return bool(_TO_ADD.match(asked) or shopping_words.read(asked) or LIST_ADD.match(asked) or heard.adds_to_note(marked) or _by_module(asked) or _by_title(marked, said)
                or (_ABOUT_WITH_A_DAY.match(asked) and quickadd.parse(asked)["due"]))


def apply(actions: list[dict]) -> dict:
    """Saves confirmed actions. Returns the created {"tasks": [...], "notes": [...]}, the notes added to under "added", the kind and label of what modules
    saved under "others", with the address to "open" to carry on, and the text of any that couldn't be saved, under "failed". Each is saved on its own, so one that fails doesn't undo the others, and
    the person is told which to add again rather than resending them all."""
    made: dict[str, list] = {"tasks": [], "notes": [], "added": [], "others": [], "failed": []}
    for a in actions[:MAX_SAVE]:
        text = str(a.get("text") or "").strip()
        if not text:
            continue
        try:
            _apply_one(a, text, made)
        except Exception:
            log.exception("couldn't save a spoken %s", a.get("type"))
            made["failed"].append(text)
    return made


def _apply_one(a: dict, text: str, made: dict) -> None:
    from . import typed, worker

    if a.get("type") == "note" and (into := a.get("into")):
        item = items.get_item(str(into["id"]))
        if item["trashed_at"] or item["source"] in ("gmail", "drive"):
            raise ValueError("that note can't be added to")
        item = items.append(item["id"], lambda body: heard.written_in(body, text))
        made["added"].append({"id": item["id"], "title": item["title"]})
        try:
            worker.note_saved(item)
        except Exception:
            log.exception("couldn't queue organising for a note added to by speaking")
    elif a.get("type") == "note":
        body = "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n") if p.strip())
        with transaction() as c:
            item_id = items.create_item(c, kind="note", title=str(a.get("title") or "")[:200], body_html=body)
        item = items.get_item(item_id)
        made["notes"].append(item)
        # Saved by now: a title or tags that can't be queued mustn't make it look unsaved.
        try:
            worker.note_saved(item)
        except Exception:
            log.exception("couldn't queue organising for a spoken note")
    elif a.get("type") == "task":
        made["tasks"].append(tasks.add(text, a.get("due"), a.get("list"), a.get("item_id"), repeat=a.get("repeat"),
                                       priority=a.get("priority"), time=a.get("time"), link=a.get("link"),
                                       link_title=a.get("link_title")))
    elif a.get("type") == "module":
        does = typed.saver(a.get("kind")) or next(s for s in _spoken() if s.kind == a.get("kind"))
        opens = does.save({**a, "text": text})
        # Not what was written: a journal entry stays in the journal.
        made["others"].append({"kind": does.kind, "label": does.label, **({"open": opens} if opens else {})})


# ---------- acting on speech while it is still going on ----------

# A stop this long may end a sentence. Only a finished sentence is acted on, so a stop mid-sentence costs a pass of
# the speech model and nothing else.
PAUSE_SECONDS = 0.2
# A stop this long ends what was said even if Whisper didn't hear the sentence finish.
LONG_PAUSE_SECONDS = 1.2
# Someone talking on without stopping: after this much speech, finished sentences this far from the end are
# acted on anyway, at most once per RUN_ON_EVERY of new speech.
RUN_ON_SECONDS = 6.0
RUN_ON_EVERY = 2.0
SETTLE_SECONDS = 1.0
SENTENCE_END = re.compile(r"[.!?][\"'”’)]*$")
SENTENCES = re.compile(r"(?<=[.!?])\s+")
LIVE_FOR_SECONDS = 600
# The app sends audio a few times a second, so this long without any means it has gone.
IDLE_SECONDS = 30
FINAL_WAIT_SECONDS = 30
HOLD_JOBS_SECONDS = 15
# Recordings kept per person: someone records one at a time, so a new one drops the oldest.
MAX_LIVE = 2
# Recordings followed at once, across everyone. The speech model reads one at a time anyway.
MAX_FOLLOWING = 8
_following = threading.BoundedSemaphore(MAX_FOLLOWING)
_slots_lock = threading.Lock()
# Threads still running per person, counting recordings dropped but not yet stopped.
_running: dict[str, int] = {}


# The planner's instructions and examples are English, so commands are too.
LANGUAGE = "en"
# Whisper is given the end of what was already heard, so a sentence split from the last one is still read in context.
CONTEXT_CHARS = 200


class Busy(Exception):
    """Too many recordings are being followed at once."""


class OutOfStep(Exception):
    """The app sent audio from further on than the server has, so the server lost some (after a restart, say)."""


@dataclass
class _Live:
    user: tenant.User | None
    # Whether to look for tasks and notes in what is said, or only write it down.
    planning: bool = True
    # Names the speech model is told to expect.
    names: str = ""
    # Guards everything below; the speech and text models run outside it, so the app's sends are never kept waiting.
    lock: threading.Lock = field(default_factory=threading.Lock)
    # The recording, stitched together from the pieces the app sends.
    audio: bytearray = field(default_factory=bytearray)
    # Seconds of audio already acted on; each pass reads only what follows.
    done_until: float = 0.0
    heard: list[str] = field(default_factory=list)
    pending: str = ""
    # Sentences heard and waiting for the planner, which runs alongside the speech model.
    todo: queue.Queue = field(default_factory=queue.Queue)
    unplanned: int = 0
    actions: list[dict] = field(default_factory=list)
    final: bool = False
    # Set when the recording is dropped, so its thread stops.
    dropped: bool = False
    # One of the MAX_FOLLOWING places, held with one of its person's until its thread stops. It is given back to
    # the semaphore it was taken from.
    slot: threading.BoundedSemaphore | None = None
    used: float = field(default_factory=time.monotonic)
    wake: threading.Event = field(default_factory=threading.Event)
    finished: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


def _session(session_id: str, planning: bool) -> _Live:
    sessions: dict[str, _Live] = tenant.state("voice_live", dict)
    now = time.monotonic()
    for k in [k for k, s in sessions.items() if now - s.used > LIVE_FOR_SECONDS]:
        _drop(sessions.pop(k))
    if session_id not in sessions:
        while len(sessions) >= MAX_LIVE:
            _drop(sessions.pop(min(sessions, key=lambda k: sessions[k].used)))
        sessions[session_id] = _Live(tenant.current(), planning)
    sessions[session_id].used = now
    return sessions[session_id]


def _drop(live: _Live) -> None:
    live.dropped = True
    live.wake.set()


def _take_slot(live: _Live) -> None:
    who = live.user.id if live.user else ""
    with _slots_lock:
        places = _following
        if _running.get(who, 0) >= MAX_LIVE or not places.acquire(blocking=False):
            raise Busy
        _running[who] = _running.get(who, 0) + 1
        live.slot = places


def _free_slot(live: _Live) -> None:
    who = live.user.id if live.user else ""
    with _slots_lock:
        if live.slot:
            live.slot.release()
            live.slot = None
            _running[who] -= 1


def _state(live: _Live) -> dict:
    return {"text": " ".join([*live.heard, live.pending]).strip(), "actions": _shown(live.actions),
            "planning": live.unplanned > 0, "received": len(live.audio)}


def listen(session_id: str, piece: bytes, start: int, final: bool = False, planning: bool = True) -> dict:
    """Takes the next piece of the recording, which begins `start` bytes in, and returns at once what has been
    heard so far and the actions in it. A thread per recording follows the audio: when the speaker stops between
    sentences, it transcribes what they said and plans each sentence, so actions show up while they talk. The
    final call waits for the rest to be planned. Without `planning` the words are only written down, as for a spoken question."""
    from . import worker as jobs

    # Background jobs wait while someone speaks, and a little longer in case they carry on.
    jobs.worker.hold(0 if final else HOLD_JOBS_SECONDS, tenant.key())
    live = _session(session_id, planning)
    with live.lock:
        if start > len(live.audio):
            raise OutOfStep
        # A piece sent again, after its answer was lost, overlaps what is already here.
        live.audio += piece[len(live.audio) - start:]
        live.final = live.final or final
        if live.thread is None or not live.thread.is_alive():
            _take_slot(live)
            live.finished.clear()
            live.thread = threading.Thread(target=_follow, args=(live,), name="recall-voice", daemon=True)
            try:
                live.thread.start()
            except Exception:
                _free_slot(live)
                raise
    live.wake.set()
    if not final:
        with live.lock:
            return _state(live)
    live.finished.wait(FINAL_WAIT_SECONDS)
    tenant.state("voice_live", dict).pop(session_id, None)
    with live.lock:
        live.pending = ""
        # Each sentence was read on its own as it was said. Now it's clear whether they were one long thought.
        said = " ".join(live.heard)
        if live.planning and all(a["type"] != "module" for a in live.actions) and just_talking(said):
            live.actions = [{"type": "note", "text": as_sentence(said)}]
        state = _state(live)
    return {**state, "actions": with_people(state["actions"])}


def _follow(live: _Live) -> None:
    planner = threading.Thread(target=_plan_each, args=(live,), name="recall-voice-plan", daemon=True)
    try:
        planner.start()
        with tenant.use(live.user):
            tried = None
            live.names = heard.hints()
            while True:
                live.wake.wait(timeout=1)
                live.wake.clear()
                with live.lock:
                    final, audio, idle = live.final, bytes(live.audio), time.monotonic() - live.used
                if live.dropped or (not final and idle > IDLE_SECONDS):
                    return
                if audio:
                    tried = _pass(live, audio, final, tried)
                if final:
                    return
    except Exception:
        log.exception("live voice command failed")
    finally:
        live.todo.put(None)
        if planner.is_alive() and not live.dropped:
            planner.join(FINAL_WAIT_SECONDS)
        _free_slot(live)
        live.finished.set()


def _plan_each(live: _Live) -> None:
    with tenant.use(live.user):
        while (sentence := live.todo.get()) is not None and not live.dropped:
            carries_on = found = None
            try:
                # Only this thread changes the actions, so what was last stays last.
                last = live.actions[-1] if live.actions else None
                if last and last.get("dictated") and not _starts_request(sentence):
                    carries_on = {**last, "text": as_sentence(f"{last['text']} {sentence}")}
                else:
                    found = _read(sentence)
            except Exception:
                log.exception("planning a spoken sentence failed")
            with live.lock:
                if carries_on:
                    live.actions[-1] = carries_on
                live.actions += found or []
                live.unplanned -= 1


def _worth_reading(offset: float, spoken: list, gaps: list[tuple[float, float]], length: float) -> tuple | None:
    """Why the audio so far is worth reading: a stop in the speech, or someone who has talked for a while without
    one. None to wait for more. The answer is the same until there is something new to read."""
    speech_end = spoken[-1][1]
    if gaps:
        return "pause", offset, round(gaps[-1][0], 1), length - speech_end >= LONG_PAUSE_SECONDS
    if speech_end - spoken[0][0] >= RUN_ON_SECONDS:
        return "run on", offset, int(speech_end // RUN_ON_EVERY)
    return None


def _pass(live: _Live, audio: bytes, final: bool, tried: tuple | None) -> tuple | None:
    """One look at the audio not yet acted on. Returns what it looked at, so the same audio isn't read twice."""
    from .extract import SAMPLE_RATE, decode_bytes, segments, speech

    offset = live.done_until
    rest = decode_bytes(audio)[int(offset * SAMPLE_RATE):]
    length = len(rest) / SAMPLE_RATE
    spoken = speech(rest, min_silence_ms=150)
    if not spoken:
        if length > 2:
            # Nothing said: skip the quiet, keeping the last second in case a word is starting.
            live.done_until = offset + length - 1
        return tried
    # Each stop is visible at the end of the audio only briefly, so look for them all through what hasn't been
    # acted on, including any missed while the speech model was busy.
    speech_end = spoken[-1][1]
    gaps = [(a[1], b[0]) for a, b in zip(spoken, spoken[1:]) if b[0] - a[1] >= PAUSE_SECONDS]
    if length - speech_end >= PAUSE_SECONDS:
        gaps.append((speech_end, length))
    look = ("final",) if final else _worth_reading(offset, spoken, gaps, length)
    if not look or look == tried or live.dropped:
        return tried

    # On a stop, only the audio up to the middle of it: Whisper ends speech cut off mid-sentence with a full stop
    # too, and its times for where sentences end are loose.
    cut = sum(gaps[-1]) / 2 if look[0] == "pause" else length
    started = time.monotonic()
    pieces = segments(rest[:int(cut * SAMPLE_RATE)], context=f"{live.names} {' '.join(live.heard)[-CONTEXT_CHARS:]}".strip(), language=LANGUAGE)
    heard_in = time.monotonic() - started
    if look[0] == "final" or (look[0] == "pause" and look[3]):
        done = len(pieces)
    else:
        over = length - SETTLE_SECONDS if look[0] == "run on" else cut + 1
        done = max((i + 1 for i, p in enumerate(pieces) if SENTENCE_END.search(p[2]) and p[1] <= over), default=0)
    text = " ".join(t for _, _, t in pieces[:done])
    with live.lock:
        live.pending = " ".join(t for _, _, t in pieces[done:])
        if not text:
            return look
        live.heard.append(text)
        # One sentence at a time: given several, the planner tends to drop one.
        for sentence in _sentences(text) if live.planning else []:
            live.unplanned += 1
            live.todo.put(sentence)
        if done < len(pieces):
            # Halfway into the gap before the next sentence, so the next pass doesn't clip its first word.
            live.done_until = offset + (pieces[done - 1][1] + pieces[done][0]) / 2
        else:
            live.done_until = offset + cut
    log.info("voice: transcribed %.1fs of audio in %.2fs", length, heard_in)
    return look
