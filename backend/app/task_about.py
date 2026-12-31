"""What a task is about: the people it names, the organisations it names that write to the user, the emails and notes it
was made from, and the words that say the rest.

"Add Sarah to Northwind" is about Sarah, and about whoever sends mail from northwind.example. Nothing is stored and no AI
is asked: it is worked out from the address book and the mail already here. A match that isn't clear is left out, since
everything built on this says something about the task to the person who wrote it."""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise
from urllib.parse import parse_qs, urlsplit

from . import contacts, entities, gmail_index, heard, mentions, records, renames, tenant, unrelated
from .db import connect, placeholders
from .entities import key_for
from .first_names import FIRST_NAMES
from .unrelated import together

# What is done says little about what it is done to, and nor does "new", so these aren't looked for in an email.
_DOING = frozenset(records.stem(w) for w in """
add arrange ask book bring buy call cancel change chase check choose clean collect compare confirm contact decide do
drop email fill find finish fix follow get give hand install invite join look make message meet move order organise
organize pay phone pick plan post prepare print put read register remove renew reply research return review ring
schedule see sell send set shop sign sort speak start submit switch take talk tell text thank tidy try update visit wait
wash write
another back new old other""".split())
# With one of these the person is who the task is done with; without, as in "buy a present for Sam", they are only named.
_REACHING = re.compile(
    r"\b(?:answer|ask|call|chase|contact|email|follow up|get back to|invite|let|message|phone|remind|reply|respond|ring|"
    r"speak|talk|tell|text|thank|write)\b", re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+(?:[-'’&][^\W_]+)*")
# Words with a capital wherever they stand.
_ALWAYS_CAPITAL = frozenset(
    "i monday tuesday wednesday thursday friday saturday sunday january february march april may june july august "
    "september october november december christmas easter english french german spanish italian".split())
_SAID_LAST = re.compile(r"\s+(?:ltd|limited|plc|llp|inc|uk|team|support|customer services?|customer care|notifications?|no-?reply)\.?$",
                        re.IGNORECASE)
# A name of one word is an organisation's here only when most of what mentions that word is its mail.
_ITS_OWN = 0.5
# How often an everyday word is written without a capital, at least. A name hardly ever is, unless, like "giffgaff", it
# always is.
EVERYDAY = 0.2
_LONGEST_NAME = 3
_MOST_READ = 200
_READ_CHARS = 6000


@dataclass(frozen=True)
class Sender:
    """An organisation that emails the user."""
    name: str
    addresses: list[str]
    #: The addresses at a domain with its name. The rest only call themselves by it.
    own: list[str]


@dataclass(frozen=True)
class About:
    text: str
    people: list[dict] = field(default_factory=list)
    senders: list[Sender] = field(default_factory=list)
    #: Gmail conversations it was made from.
    threads: list[str] = field(default_factory=list)
    #: Notes, files and emails it was made from or names after an @.
    items: list[str] = field(default_factory=list)
    #: Organisations, places and things that notes are about, by entity id. Some are everyday words: see `in_small`.
    topics: list[str] = field(default_factory=list)
    #: What is left that says what it is about.
    words: list[str] = field(default_factory=list)
    #: What the person said doesn't go with it (unrelated.py).
    refused: frozenset[str] = frozenset()

    @property
    def addresses(self) -> list[str]:
        return list(dict.fromkeys(a for one in (*self.senders, *self.people)
                                  for a in (one.addresses if isinstance(one, Sender) else one["emails"])))

    @property
    def reaching(self) -> bool:
        """Whether it is to get in touch with someone it names."""
        return bool(self.people and _REACHING.search(self.text))


@dataclass(frozen=True)
class Email:
    id: str
    item_id: str
    thread_id: str
    subject: str
    #: Who sent it, and whether that is the user.
    address: str
    mine: bool
    sent_at: str
    #: Why it matches: "thread" the task was made from its conversation, "words" it says what the task does, "sender"
    #: it is only from or to an organisation the task names, "person" only from or to someone it names.
    why: str


def about(tasks: list[dict]) -> dict[str, About]:
    """What each task is about, by its id. Tasks as `tasks.list_tasks` gives them."""
    if not tasks:
        return {}
    book, known = contacts.by_name_alone(), contacts.known()
    by_id = {p["id"]: p for p in known} | contacts.by_id()
    topics = [e for e in entities.listed() if e["kind"] != "person"]
    senders = _senders()
    out = {}
    for t, named in zip(tasks, mentions.in_tasks(tasks), strict=True):
        out[t["id"]] = _about(t, named["mentions"], book, by_id, topics, senders)
    return out


def of(task: dict) -> About:
    return about([task])[task["id"]]


def _about(t: dict, named: list[dict], book: dict, by_id: dict[str, dict], topics: list[dict], senders: "_Senders") -> About:
    text = t["text"]
    ids = [i[0] for m in named if (i := parse_qs(urlsplit(m["to"]).query).get("contact")) and m["to"].startswith("/contacts?")]
    people = list({p["id"]: p for i in ids if (p := by_id.get(i))}.values())
    # What someone else wrote on a list they share is about their notes and mail, not the reader's.
    own = not t.get("shared_by")
    refused = unrelated.to(f"task:{t['id']}")
    people = [p for p in people if not unrelated.is_person(p, refused)]
    items = [t["item_id"]] if own and t["item_id"] else []
    if own and "@" in text:
        with connect() as c:
            items += [x for x in renames.of_task(c, t["id"]).values() if not x.startswith((renames.PERSON, "/"))]
    thread = gmail_index.thread_of(t["link"]) if own else None
    threads = [thread] if thread else []
    if items:
        with connect() as c:
            threads += [r[0] for r in c.execute(f"SELECT thread_id FROM gmail_messages WHERE item_id IN ({placeholders(items)})", items)]
    called = _spans(text, book)
    found = _named_senders(text, called, senders)
    left = [w for w in records.keywords(_without(text, [*called, *(span for _, span in found)]))
            if records.stem(w) not in _DOING]
    return About(text, people, [s for s, _ in found if unrelated.org(s.name) not in refused],
                 [x for x in dict.fromkeys(threads) if f"mail:{x}" not in refused],
                 [i for i in dict.fromkeys(items) if f"item:{i}" not in refused],
                 [e["id"] for e in entities.in_text(text, topics) if unrelated.org(e["name"]) not in refused], left, refused)


def in_title(title: str, refused: frozenset[str] = frozenset()) -> About:
    """The organisations an event's title names, and its other words. A title says less than a task, and is as often about
    a place or a person, so a name counts only when it can't well be anything else. The user's own workplace is in many of
    their titles and says nothing about one event."""
    called = _spans(title, contacts.by_name_alone())
    ours = {together(label) for a in contacts.my_addresses() if (label := contacts.domain_label(a))}
    senders = _senders()
    found = [(s, span) for s, span in _named_senders(title, called, senders, any_capital=True)
             if together(s.name) not in ours | _CALLS and _can_be_it(title, span, s, senders)]
    left = [w for w in records.keywords(_without(title, [*called, *(span for _, span in found)])) if records.stem(w) not in _DOING]
    return About(title, senders=[s for s, _ in found if unrelated.org(s.name) not in refused], words=left, refused=refused)


# What a meeting is held on, which isn't who it is with.
_CALLS = {"zoom", "teams", "microsoftteams", "googlemeet", "meet", "skype", "webex", "whatsapp", "facetime", "hangouts", "googlehangouts"}
_GOING = re.compile(r"\b(?:in|to|from|near|around)\s+(?:the\s+)?$", re.IGNORECASE)


def _can_be_it(title: str, span: tuple[int, int], sender: Sender, senders: "_Senders") -> bool:
    """Whether a name found in a title can be the organisation's: not the town in "Weekend in Bath" or an address, or the verb
    in "Set up the tent". It may still be someone's name or part of another's, so what it wrote has to fit too."""
    start, end = span
    if means_only(sender, senders):
        return True
    if any(not w[0].isupper() and not w[0].isdigit() for w in title[start:end].split()) or _GOING.search(title[:start]) \
            or title[:start].rstrip().endswith(","):
        return False
    return " " in sender.name or not EVERYDAY <= in_small(sender.name) < 1


def means_only(sender: Sender, senders: "_Senders | None" = None) -> bool:
    """Whether an organisation's name is hardly ever anything else."""
    return _its_own(together(sender.name), sender.name, set(sender.addresses), senders or _senders())


def _spans(text: str, book: dict) -> list[tuple[int, int]]:
    """Where people are named, so their names aren't read as an organisation's or as words. An address book also has
    "Boiler Man" and the bank, whose names are words here."""
    return [(c.start, c.end) for c in contacts.names_in(text, book)
            if c.in_full or text[c.start:c.end].lower() in heard.FAMILY or text[c.start:c.end].split()[0].lower() in FIRST_NAMES]


def _without(text: str, spans: list[tuple[int, int]]) -> str:
    text = entities.WEB_ADDRESS.sub(lambda m: " " * len(m[0]), text)
    for start, end in spans:
        text = text[:start] + " " * (end - start) + text[end:]
    return text


# ---------- organisations ----------


class _Senders:
    """Everyone who emails the user as an organisation, by its name run together: "britishgas"."""

    def __init__(self) -> None:
        self.made_from: tuple | None = None
        self.by_name: dict[str, tuple[set[str], set[str]]] = {}
        self.its_own: dict[str, bool] = {}


def _senders() -> _Senders:
    """Kept until mail comes in, as reading every sender takes a moment in a large library."""
    kept = tenant.state("task_senders", _Senders)
    with connect() as c:
        now = tuple(c.execute("SELECT count(*), max(sent_at), max(rowid) FROM gmail_messages").fetchone())
        if kept.made_from == now:
            return kept
        rows = c.execute("SELECT address, name, count(*) AS n FROM gmail_addresses WHERE role = 'from' GROUP BY address, name").fetchall()
    fresh, mine = _Senders(), contacts.my_addresses()
    for r in rows:
        address = r["address"]
        if address in mine:
            continue
        if label := contacts.domain_label(address):
            for at in fresh.by_name.setdefault(together(label), (set(), set())):
                at.add(address)
        name = _SAID_LAST.sub("", key_for(r["name"]))
        # Someone writing from a personal address, or under their own name, is a person.
        if label and len(together(name)) >= 3 and "@" not in name and name.split()[0] not in FIRST_NAMES \
                and not _is_theirs(name, address):
            fresh.by_name.setdefault(together(name), (set(), set()))[0].add(address)
    kept.by_name, kept.its_own, kept.made_from = fresh.by_name, {}, now
    return kept


def _is_theirs(name: str, address: str) -> bool:
    """Whether an address is someone's own, by having their whole name in front of the @: "aoife.roe@…"."""
    front, _, domain = address.partition("@")
    parts = re.findall(r"\w+", name)
    return len(parts) > 1 and all(w in front for w in parts) and together(name) not in together(domain)


def _named_senders(text: str, people: list[tuple[int, int]], senders: _Senders,
                   any_capital: bool = False) -> list[tuple[Sender, tuple[int, int]]]:
    """The organisations a text names, with where it does. With `any_capital` a word with one is taken for a name even where
    all have one, such as the first."""
    words = [m for m in _WORD.finditer(_without(text, people))]
    # Capitals say nothing in a task written all in them.
    lower = any(m[0][0].islower() and len(m[0]) > 3 for m in words)
    out, i = [], 0
    while i < len(words):
        for n in range(min(_LONGEST_NAME, len(words) - i), 0, -1):
            run = words[i:i + n]
            start, end = run[0].start(), run[-1].end()
            # Words of one name have only a space between them.
            if any(text[a.end():b.start()].strip(" ") for a, b in pairwise(run)):
                continue
            said = re.sub(r"['’]s$", "", text[start:end])
            name = together(said)
            if len(name) < 3 or name not in senders.by_name or records.stem(name) in _DOING:
                continue
            addresses, own = senders.by_name[name]
            if n == 1 and not (any_capital and said[0].isupper() and said.casefold() not in _ALWAYS_CAPITAL) \
                    and not _is_a_name(text, start, said, lower) and not _its_own(name, said, addresses, senders):
                continue
            out.append((Sender(said, sorted(addresses), sorted(own)), (start, end)))
            i += n
            break
        else:
            i += 1
    return out


def _is_a_name(text: str, start: int, said: str, lower: bool) -> bool:
    """Whether a word is written as a name: with a capital that isn't there for another reason."""
    before = text[:start].rstrip()
    return (lower and said[0].isupper() and bool(before) and before[-1] not in ".!?:"
            and said.casefold() not in _ALWAYS_CAPITAL)


def _its_own(name: str, said: str, addresses: set[str], senders: _Senders) -> bool:
    """Whether a word means an organisation however it's written: "aviva" is hardly ever anything else, while "next" and
    "boots" mostly are."""
    if name in records.STOPWORDS:
        return False
    if name not in senders.its_own:
        who = sorted(addresses)[:500]
        with connect() as c:
            all_, its = c.execute(
                f"""SELECT count(*), coalesce(sum(EXISTS (SELECT 1 FROM gmail_messages g JOIN gmail_addresses a ON a.message_id = g.id
                                                 WHERE g.item_id = i.id AND a.address IN ({placeholders(who)}))), 0)
                    FROM (SELECT rowid FROM items_fts WHERE items_fts MATCH ? LIMIT 2000) f JOIN items i ON i.rowid = f.rowid""",
                (*who, f'"{said.casefold()}"')).fetchone()
        senders.its_own[name] = bool(all_) and its / all_ >= _ITS_OWN and not EVERYDAY <= in_small(said) < 1
    return senders.its_own[name]


def in_small(word: str) -> float:
    """How much of the time a word is written without a capital."""
    with connect() as c:
        texts = c.execute("""SELECT i.title || char(10) || i.body_text || char(10) || substr(untext(i.extracted_text), 1, ?)
                             FROM (SELECT rowid FROM items_fts WHERE items_fts MATCH ? LIMIT 100) f JOIN items i ON i.rowid = f.rowid""",
                          (_READ_CHARS, f'"{word.casefold()}"')).fetchall()
    # Not in the middle of an address.
    whole = re.compile(rf"(?<![\w@./:-]){re.escape(word)}(?![\w@/-]|\.\w)", re.IGNORECASE)
    said = [m for (text,) in texts for m in whole.findall(text or "")]
    return sum(m[0].islower() for m in said) / len(said) if said else 0


# ---------- their mail ----------


def mail(what: About, since: str | None = None, limit: int = 20, until: str | None = None) -> list[Email]:
    """Emails with whoever a task is about, and those of the conversation it was made from, newest first. `since` leaves
    out those sent before then, and `until` those sent after. See `Email.why` for how sure each is."""
    addresses, accounts = what.addresses[:500], gmail_index.accounts()
    if not accounts or not (addresses or what.threads):
        return []
    where = ([f"g.thread_id IN ({placeholders(what.threads)})"] if what.threads else []) + (
        [f"g.id IN (SELECT message_id FROM gmail_addresses WHERE address IN ({placeholders(addresses)}))"] if addresses else [])
    with connect() as c:
        rows = c.execute(
            f"""SELECT g.id, g.item_id, g.thread_id, g.sent_at, i.title, substr(untext(i.extracted_text), 1, {_READ_CHARS}) AS text,
                       (SELECT group_concat(a.role || ' ' || a.address, char(10)) FROM gmail_addresses a WHERE a.message_id = g.id) AS who
                FROM gmail_messages g JOIN items i ON i.id = g.item_id
                WHERE ({' OR '.join(where)}) AND g.account IN ({placeholders(accounts)}) AND i.trashed_at IS NULL AND g.sent_at >= ? AND g.sent_at < ?
                ORDER BY g.sent_at DESC LIMIT ?""",
            (*what.threads, *addresses, *accounts, _in_utc(since), _in_utc(until) or "9999", max(limit, _MOST_READ))).fetchall()
    mine = contacts.my_addresses()
    weight = records.weights(_said(what))
    out = []
    for r in rows:
        if f"mail:{r['thread_id']}" in what.refused:
            continue
        who = dict.fromkeys(w.split(" ", 1)[1] for w in (r["who"] or "").splitlines())
        sender = next((w.split(" ", 1)[1] for w in (r["who"] or "").splitlines() if w.startswith("from ")), "")
        out.append(Email(r["id"], r["item_id"], r["thread_id"], r["title"], sender, sender in mine, r["sent_at"],
                         _why(what, r["thread_id"], set(who), f"{r['title']}\n{_body(r['text'])}", weight)))
    return out[:limit]


def _in_utc(since: str | None) -> str:
    """As Gmail's times are kept, so the two compare as text."""
    if not since:
        return ""
    at = datetime.fromisoformat(since)
    return at.astimezone(UTC).isoformat(timespec="seconds")


def _body(text: str | None) -> str:
    """An email's own words, without the names in its From and To lines."""
    return re.sub(r"\A(?:(?:From|To): .*\n?)+", "", text or "")


def _names(p: dict) -> list[str]:
    """What someone may be called on their own, their first name before any nicknames."""
    return [n for n in dict.fromkeys([p["given"] or p["name"], *(p.get("nicknames") or [])]) if n and "@" not in n]


def _said(what: About) -> list[str]:
    return list(dict.fromkeys([*what.words, *(w for s in what.senders for w in records.keywords(s.name)),
                               *(w for p in what.people for n in _names(p) for w in records.keywords(n))]))


def share(words: list[str], text: str, weight: dict[str, float]) -> float:
    """How much of `words` a text has, by weight. Whole words only, unlike in search, where "car" finds "card"."""
    have = {records.stem(w) for w in re.findall(r"[^\W_]+(?:['’][^\W_]+)?", text.lower())}
    return sum(weight.get(w, 1) for w in words if records.stem(w) in have) / (sum(weight.get(w, 1) for w in words) or 1)


def _why(what: About, thread: str, who: set[str], text: str, weight: dict[str, float]) -> str:
    if thread in what.threads:
        return "thread"
    with_sender = any(who & set(s.addresses) for s in what.senders)
    # Whoever it isn't between is something it can mention: "add Sam to Northwind" is an email from Northwind naming Sam.
    others = [w for s in what.senders if not who & set(s.addresses) for w in records.keywords(s.name)]
    for p in what.people:
        if not who & set(p["emails"]) and (names := _names(p)):
            called = next((n for n in names if share(records.keywords(n), text, {})), names[0])
            others += records.keywords(called)
    words = [*what.words, *others]
    if words and share(words, text, weight) >= records.enough(words) - 1e-9:
        return "words"
    return "sender" if with_sender else "person"


def fit(what: About, thread: str, who: set[str], text: str) -> str:
    """How one email, given its conversation, everyone it is from and to, and its own words, goes with a task: see
    `Email.why`. For an email known to be from or to someone the task is about."""
    return _why(what, thread, who, text, records.weights(_said(what)))
