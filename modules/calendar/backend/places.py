"""Where a booking takes someone, read from its wording: "Flight to Lisbon (TP 1363)", "London Gatwick to Porto",
"your stay in Leeds", "Casa do Rio is confirmed". A guess that isn't clearly a place is no answer at all."""

import re

WORD = r"[A-ZÀ-ÖØ-Þ][^\W\d_]{0,40}(?:[’'.-][^\W\d_]{1,40}){0,4}\.?"
JOIN = r"(?:de|do|da|del|della|di|la|le|les|los|las|el|al|upon|on|sur|the|am|an|der)"
PLACE = rf"(?:The )?{WORD}(?:[ ](?:{JOIN}[ ]){{0,2}}{WORD}){{0,3}}"
CODE = r"(?:\s*\([A-Z]{3}\))?"

FROM_TO = re.compile(rf"\b[Ff]rom:?\s+({PLACE}){CODE}\s+to:?\s+({PLACE})")
WITH_CODES = re.compile(rf"({PLACE})\s*\([A-Z]{{3}}\)\s*(?:to|-|–|—|→|>)\s*({PLACE})\s*\([A-Z]{{3}}\)")
TO = re.compile(rf"\b(?:[Ff]lights?|[Tt]rains?|[Tt]rip|[Jj]ourney|[Tt]ravel(?:ling)?|[Ff]ly(?:ing)?|[Tt]ickets?|[Hh]oliday)\s+to\s+({PLACE})")
PAIR = re.compile(rf"({PLACE}){CODE}\s+(?:to|→)\s+({PLACE})")
IN = re.compile(rf"\b(?:[Hh]otels?|[Ss]tay(?:ing)?|[Aa]partment|[Rr]eservation|[Bb]ooking|[Nn]ights?|[Tt]rip|[Hh]ome)\s+in\s+({PLACE})")
AT = re.compile(rf"\b(?:[Ss]tay(?:ing)?|[Rr]eservation|[Bb]ooking|[Cc]heck[- ]?in|[Nn]ights?)\s+(?:is confirmed\s+)?at\s+({PLACE})")

# What an airport or station adds to its city's name.
STOP = re.compile(r"\b(?:Heathrow|Gatwick|Stansted|Luton|(?<=London )City|Southend|Airport|International|Intl|Terminal|Station|Central|"
                  r"Euston|Paddington|Waterloo|Victoria|Marylebone|Liverpool Street|King[’']?s Cross|St\.? Pancras|"
                  r"Temple Meads|Piccadilly|New Street|Gare)\b.*$")
LABEL = re.compile(r"^(?:Outbound|Inbound|Return|Depart(?:s|ing|ure)?|Arriv(?:es|ing|al)|Leav(?:es|ing)|Direct)\b[ :]*")
NOT_PLACES = re.compile(r"^(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b|"
                        r"^(?:Your|You|Our|We|The|This|That|My|Booking|Flights?|Hotels?|Trains?|Home|Check|Adult|Ticket|Order|"
                        r"Confirmation|Reservation|Gate|Seat|Us|It|Manage|View|Please|Thanks?|Thank|Dear|Hi|Hello)\b")


def tidy(name: str) -> str:
    """A place without its airport or station: "London Gatwick" as "London". '' for a word that isn't a place."""
    name = LABEL.sub("", " ".join(name.split())).strip(" .-’'")
    short = STOP.sub("", name).strip(" .-") or name
    return "" if NOT_PLACES.match(short) or len(short) < 3 else short


def _pair(m: re.Match | None) -> tuple[str, str] | None:
    if not m:
        return None
    a, b = tidy(m[1]), tidy(m[2])
    return (a, b) if a and b and not same(a, b) else None


def _first(rx: re.Pattern, text: str) -> str:
    return next((p for m in rx.finditer(text) if (p := tidy(m[1]))), "")


def journey(title: str, text: str = "") -> tuple[str, str]:
    """Where a flight or train leaves from and goes to, '' for either that isn't said. The title is trusted more
    than the text, where only wording that must be a journey counts."""
    for source, patterns in ((title, (FROM_TO, WITH_CODES)), (text, (WITH_CODES, FROM_TO))):
        for rx in patterns:
            for m in rx.finditer(source):
                if found := _pair(m):
                    return found
    if to := _first(TO, title):
        return "", to
    return _pair(PAIR.search(title)) or ("", _first(TO, text))


def stay(title: str, text: str = "") -> tuple[str, str]:
    """The town a stay is in and the name of the place itself, '' for either that isn't said."""
    town = _first(IN, title) or _first(IN, text)
    name = next((" ".join(m[1].split()) for source in (title, text) for m in AT.finditer(source)
                 if not NOT_PLACES.match(m[1])), "")
    return town, name.rstrip(".")


def same(a: str, b: str) -> bool:
    """Whether two names are the same place: "London" and "London Gatwick"."""
    a, b = a.casefold().split(), b.casefold().split()
    n = min(len(a), len(b))
    return bool(n) and a[:n] == b[:n]
