"""What Harbour never sends off this computer: passwords, PINs and keys, bank and card numbers, identity documents.

Two rules, used wherever text goes to an AI elsewhere (`ai.elsewhere()`) or to an agent over MCP:

- `withheld`: the item looks like it holds a password, PIN, key or identity document, so none of it is sent.
- `masked`: card, account and identity numbers, dates of birth and the like are cut out of text that is sent.

Work Harbour does by itself skips an item that fails either rule (`sensitive`). `ai.client()` masks every message as
a last check, so a feature that forgets these is still covered. Patterns can miss things: they are a safety net, not a promise.
"""

import re
from collections.abc import Callable

CUT = "[private]"

_I = re.IGNORECASE

# ---------- titles ----------

_TITLE = re.compile(
    r"pass ?(?:words?|codes?|phrases?|keys?)\b|\bpins?\b|\blog ?ins?\b(?! (?:system|form|page|screen|flow|button|with))|\bsign-?in details"
    r"|credentials|\bsecret (?:keys?|codes?|words?|questions?|answers?)|private key|\bssh\b|\bapi ?keys?\b|licen[cs]e key"
    r"|(?:seed|recovery|backup) phrase|\b(?:auth|access|api) tokens?\b"
    r"|\b(?:recovery|back-?up|security|access|door|entry|alarm|gate|safe|lock(?:er)?|key ?[pl]ad|wi-?fi|2fa|mfa|otp|unlock"
    r"|activation|authentication|verification) (?:code|key|phrase|number)s?\b|\bcode access\b"
    r"|key ?[pl]ad|(?:lock|safe) combination|combination (?:lock|code)|passport|national insurance|\bni (?:number|letter)"
    r"|social security|\bssn\b|driv(?:ing|er'?s) licen[cs]e|\bnhs number|\bid(?:entity)? card|residence permit"
    r"|(?:birth|death|marriage|dbs|naturali[sz]ation) certificate|\bvisa (?:cop|appl|form)|medical records?"
    r"|(?:card|account|bank|sort code|tax|utr|reference) (?:number|details|info)"
    r"|sort code|\butr\b|\biban\b|\bcvv\b"
    r"|passwor[dt]|kennwort|mots? de passe|contraseñas?|wachtwoord|\bsenhas?\b|\bparol[ae]\b", _I)

# ---------- secrets written in text ----------

# Possessive (`*+`), so that a long run of spaces is read once. Between a label and its value: `Password: x`, `"password" => "x"`, `**PIN** - x`.
_SEP = r"[\"'\]*_ \t)]*+(?:=>|[:=]|(?<=[ \t])[–-][ \t])[\"'*_\s]*+"
# What follows "password:" when no password is given, and "password is".
_BLANK = (r"(?!(?:not|required?|optional|incorrect|invalid|none|null|nil|true|false|undefined|string|str|text|varchar|https?)\b"
          r"|[*•.…_x-]+(?:\s|$)|[<{$(\[])")
_NOT_A_VALUE = (
    r"(?!(?:not|required?|optional|needed|safe|secure|about|the|an?|your?|my|our|incorrect|correct|wrong|invalid|valid|expired|expiring|too|being"
    r"|now|only|never|always|also|no|none|null|nil|true|false|undefined|string|str|text|varchar|stored|set|been|case|sent|reset|changed"
    r"|forgotten|lost|missing|to|in|on|at|for|and|or|as|with|https?)\b|[*•.…_x-]+(?:\s|$)|[<{$(\[])")
_WORD_LABEL = (
    r"pass ?(?:word|code|phrase|wd|wort)s?|\bpwd?|(?<!st )(?<!nd )(?<!rd )(?<!th )\bpass(?=[ \t]*[:=])|kennwort|mot de passe|contraseña|wachtwoord|\bsenha|\bparol[aă]"
    r"|memorable (?:word|name|place|date|information)|mother'?s maiden name|security (?:answer|question)|secret (?:word|answer|question)"
    r"|(?:seed|recovery|backup|mnemonic|secret)[ _-]?phrase")
_KEY_LABEL = (
    r"(?:secret|private|recovery|api|access|encryption|master|licen[cs]e|product|activation|wi-?fi|network|wpa2?|client|consumer|signing)"
    r"[ _-]?(?:access[ _-]?)?(?:key|secret)s?|(?:access|auth|secret|bearer|refresh|api|personal access|bot)[ _-]?token|client[ _-]?secret")
_CODE_LABEL = (
    r"\bpin(?: ?(?:code|number|no\.?))?|(?:activation|authentication|verification|security|access|entry|door|alarm|gate|safe|lock(?:er)?|key ?pad"
    r"|recovery|backup|unlock|one[- ]time|login|sign-?in|2fa|otp|puk|voicemail) (?:pass)?(?:code|number|pin|combination)s?|confirmation code"
    r"|\botp|\bpuk|\bcvv2?|\bcvc2?|\bcsc")
# A pattern is only tried on text with one of its cues in it: looking for a word is far quicker.
_WORD_CUES = ("pass", "pw", "wort", "mot de", "contrase", "wachtwoord", "senha", "parol", "memorable", "maiden", "security", "secret", "phrase")
_KEY_CUES = ("key", "secret", "token")
_CODE_CUES = ("pin", "code", "number", "combination", "otp", "puk", "cvv", "cvc", "csc")
_LOGIN = r"(?:user ?names?|user ?id|log ?in(?: id)?|e-?mail)"
_MIXED = r"(?=\S{0,200}\d)(?=\S{0,200}[A-Za-z])"

_SECRETS = [(re.compile(p, f), tuple(cues)) for p, f, *cues in [
    # Whole blocks and formats that are a key whatever is said about them.
    (r"(?P<v>-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----(?:.*?-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|.*))", re.DOTALL, "private key"),
    (r"(?P<v>PuTTY-User-Key-File.*)", re.DOTALL, "putty"),
    (r"(?P<v>\b(?:ssh-(?:rsa|dss|ed25519)|ecdsa-sha2-nistp\d+) AAAA[\w+/=]+)", 0, " aaaa"),
    (r"\b(?P<v>(?:AKIA|ASIA|ABIA|ACCA)[A-Z0-9]{16})\b", 0),
    (r"\b(?P<v>gh[pousr]_\w{30,}|github_pat_\w{30,}|glpat-[\w-]{20,}|npm_\w{30,}|pypi-[\w-]{40,}|hf_\w{30,}|dop_v1_\w{40,})", 0),
    (r"\b(?P<v>sk-[\w-]{20,}|xai-\w{30,}|gsk_\w{30,}|[srp]k_(?:live|test)_\w{16,}|rk_live_\w{16,}|whsec_\w{20,})", 0),
    (r"\b(?P<v>xox[abeoprs]-[\w-]{10,}|xapp-[\w-]{20,}|AIza[\w-]{35}|ya29\.[\w-]{20,}|GOCSPX-[\w-]{20,}|EAA[A-Za-z0-9]{30,})", 0),
    (r"\b(?P<v>SG\.[\w-]{16,}\.[\w-]{16,}|key-[0-9a-f]{32}|SK[0-9a-f]{32}|\d{8,10}:AA[\w-]{33})", 0),
    (r"\b(?P<v>eyJ[\w-]{8,4000}\.eyJ[\w-]{8,8000}\.[\w-]+)", 0),
    (r"(?P<v>AGE-SECRET-KEY-1\w+|\b[xyz]prv[A-Za-z0-9]{50,}|\b[5KL][1-9A-HJ-NP-Za-km-z]{50,51}\b)", 0),
    (r"(?P<v>otpauth://\S+|WIFI:(?=[^\n]{0,200}\bP:)\S+)", 0),
    (r"\b[a-z][a-z0-9+.-]{0,20}://[^\s:/@]*:(?P<v>[^\s/@]{3,})@", _I, "://"),
    (r"\bauthorization\s*[:=]\s*[\"']?(?:bearer|basic|token)\s+(?P<v>[\w.~+/=-]{8,})", _I, "authorization"),
    # A label, then the value.
    (rf"(?:{_WORD_LABEL})(?: (?:for|to|on) [^\n:=]{{1,40}})?{_SEP}{_BLANK}(?P<v>[^\s\"']{{3,}}(?:[^\n]*)?)", _I, *_WORD_CUES),
    (rf"(?:{_KEY_LABEL}){_SEP}{_BLANK}(?P<v>[^\s\"',;]{{6,}})", _I, *_KEY_CUES),
    (rf"(?:{_CODE_LABEL}){_SEP}{_BLANK}(?P<v>(?=\S{{0,200}}\d)[^\s\"',;]{{3,}}(?:[ -]\d{{2,}})*)", _I, *_CODE_CUES),
    (rf"(?:{_WORD_LABEL}|{_KEY_LABEL}|{_CODE_LABEL}) (?:is|was)(?: now)?(?::\s*+|[ \t]++)[\"'“]?{_NOT_A_VALUE}(?P<v>(?=\S{{0,200}}[\d!@#$%^&*])\S{{3,}})", _I, *_WORD_CUES, *_KEY_CUES,
     *_CODE_CUES),
    (rf"(?:{_WORD_LABEL}) (?:is|was)(?: now)?:?[ \t]+(?P<v>[\"'“][^\"'”\n]{{3,40}}[\"'”]|[^\s.]{{4,}}[.!]?(?=\s*$))", _I | re.MULTILINE, *_WORD_CUES),
    # A label with nothing between it and a value that can only be one. "pw" after a number is rent by the week.
    (rf"(?i:{_CODE_LABEL})s?[ \t]+(?P<v>\d{{4,}}|[A-Z0-9-]*\d[A-Z0-9-]{{3,}})\b", 0, *_CODE_CUES),
    (r"\b(?i:pin(?: code| number| no\.?)?)[ \t]+(?P<v>\d{4,8})\b", 0, "pin"),
    (rf"(?<!\d )\b(?:pw|pwd|password|passcode|passwd)[ \t]+{_MIXED}(?P<v>\S{{5,}})", _I, "pw", "pass"),
    (rf"^[^\w\n]*+(?:{_WORD_LABEL}|{_CODE_LABEL})[^\w\n]*+\n\s*+{_BLANK}(?P<v>(?=\S{{0,200}}[\d!@#$%^&*])\S{{4,40}})[ \t]*$", _I | re.MULTILINE, *_WORD_CUES, *_CODE_CUES),
    # A login and its password with neither called one.
    (rf"\b{_LOGIN}[ \t]*[:=][ \t]*[^\s,/|]++[\s,/|]++(?!https?:|\+?\d+\b){_MIXED}(?P<v>[^\s:/]{{6,40}})(?=\s|$)", _I, "user", "log", "mail"),
    (r"\b[\w.+-]{1,64}@[\w-]{1,64}\.[\w.-]{1,64}[ \t]*(?:[/|,:]|\n)[ \t]*(?P<v>(?=\S{0,40}[a-z])(?=\S{0,40}[A-Z])(?=\S{0,40}\d)[^\s:/@.]{7,40})[ \t]*$", re.MULTILINE, "@"),
]]

# ---------- bank, card and identity details ----------

_DATE = (r"(?:\d{1,4}(?:st|nd|rd|th)?[ ./-](?:\d{1,2}|[a-z]{3,9})[ ,./-]{1,2}\d{2,4}|[a-z]{3,9} \d{1,2}(?:st|nd|rd|th)?,? \d{4})")
_ID_LABEL = (
    r"passport|driv(?:ing|er'?s?) licen[cs]e|licen[cs]e holder|national insurance|\bnino?\b|social security|\bssn|\bsin\b|\bnhs|medicare|medicaid"
    r"|health insurance|tax(?:payer)?(?: (?:id|identification|reference|file))?|\butr|unique taxpayer reference|\btin\b|\bitin|\btfn"
    r"|national id(?:entity)?|id(?:entity)? card|identity|residence permit|\bbrp|\bvisa|\besta|aadhaar|\bdni|\bnie\b|\bbsn|\bcnp|codice fiscale"
    r"|government gateway(?: user)?(?: id)?")
_ACCOUNT_LABEL = (r"\b(?:bank )?(?:account|acct|a/c|acc)|\bcard|\brouting|\baba|\bbsb|\btransit|\bbuilding society(?: roll)?|\broll|\bmandate"
                  r"|\bpolicy|\bcustomer|\bmember(?:ship)?")
_ACCOUNT_CUES = ("acc", "a/c", "card", "rout", "aba", "bsb", "transit", "roll", "mandate", "policy", "customer", "member")
_ID_CUES = ("passport", "licen", "insurance", "nino", "ni ", "ssn", "social", "sin", "nhs", "medica", "tax", "utr", "tin", "tfn", "identi", "national id", "id card",
            "permit", "brp", "visa", "esta", "aadhaar", "dni", "nie", "bsn", "cnp", "codice", "gateway")
_NUMBER_WORD = r"(?:[ \t]*(?:numbers?|num|nos?\b\.?|nr\.?|id|ref(?:erence)?\.?|#))"


def _luhn(value: str) -> bool:
    digits = [int(d) for d in value if d.isdigit()]
    doubled = [d if i % 2 == 0 else d * 2 - 9 * (d > 4) for i, d in enumerate(reversed(digits))]
    return 13 <= len(digits) <= 19 and len(set(digits)) > 1 and sum(doubled) % 10 == 0


def _iban(value: str) -> bool:
    code = re.sub(r"\s", "", value)
    return 15 <= len(code) <= 34 and int("".join(str(int(ch, 36)) for ch in code[4:] + code[:4])) % 97 == 1


def _always(_value: str) -> bool:
    return True


_Pattern = tuple[re.Pattern, Callable[[str], bool], tuple[str, ...]]
_DETAILS: list[_Pattern] = [
    (re.compile(r"(?<![\w.])(?P<v>[2-6]\d{3}(?:[ -]?\d{2,6}){2,4})(?![\w])"), _luhn, ()),
    (re.compile(r"\b(?P<v>[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?)\b"), _iban, ()),
    (re.compile(r"\bsort[ -]?code\W{0,8}(?:is )?(?P<v>\d{2}[ –-]?\d{2}[ –-]?\d{2})\b", _I), _always, ("sort",)),
    (re.compile(r"\b(?P<v>\d{2}[ –-]\d{2}[ –-]\d{2}[\s,/|]{1,4}(?:(?:account|a/?c)[^\d\n]{0,12})?\d{8})\b", _I), _always, ()),
    (re.compile(r"\b(?i:swift|bic)(?:[ /]*(?i:code|bic))?\W{1,5}(?P<v>[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b"), _always, ("swift", "bic")),
    (re.compile(rf"(?:{_ACCOUNT_LABEL}){_NUMBER_WORD}?\W{{0,8}}(?:is )?(?P<v>[A-Z]{{0,3}}\d(?:[ -]?\d){{5,}})", _I), _always, _ACCOUNT_CUES),
    (re.compile(r"\b(?P<v>(?!BG|GB|NK|KN|TN|NT|ZZ)[A-CEGHJ-PR-TW-Z]{2}(?: ?\d{2}){3} ?[A-D])\b"), _always, ()),
    (re.compile(r"(?<![\d-])(?P<v>(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4})(?![\d-])"), _always, ()),
    (re.compile(rf"(?:{_ID_LABEL})(?:{_NUMBER_WORD}{{1,2}}\W{{0,8}}(?:is )?|[ \t]*[:#][ \t]*)"
                r"(?P<v>(?!(?:19|20)\d\d\b)(?=[A-Z0-9 -]{0,40}\d[ -]?\d[ -]?\d)[A-Z0-9]{2,40}(?:[ -]?[A-Z0-9]{0,40}\d[A-Z0-9]{0,40})+)", _I), _always, _ID_CUES),
    (re.compile(r"\bpassport[ \t]+(?P<v>[A-Z]{0,2}\d{6,9})\b", _I), _always, ("passport",)),
    # A form's labels can all come before its answers.
    (re.compile(rf"\bdate of birth\b[^\d]{{0,80}}(?P<v>{_DATE})", _I), _always, ("date of birth",)),
    (re.compile(rf"(?:date of birth|birth ?date|\bd\.?o\.?b\b\.?|\bborn(?: on)?)\W{{0,8}}(?:is )?(?P<v>{_DATE})", _I), _always, ("birth", "dob", "d.o", "born")),
    # The lines at the foot of a passport or identity card.
    (re.compile(r"^[ \t]*(?P<v>(?=[A-Z0-9< ]*<<)[A-Z0-9< ]{25,})[ \t]*$", re.MULTILINE), _always, ("<<",)),
    # Signed links let in anyone who has them.
    (re.compile(r"[?&](?:[\w-]*(?:token|secret|password|passwd|signature|apikey|api_key|access_key)|sig|auth|pwd)=(?P<v>[^\s&#\"'<>]{6,})", _I), _always, ("=",)),
]


def _tried(cues: tuple[str, ...], low: str) -> bool:
    return not cues or any(c in low for c in cues)


def withheld(title: str | None, text: str | None = "") -> bool:
    """Whether the item looks like it holds a password, PIN, key or identity document, so none of it may be sent."""
    whole = f"{title or ''}\n{text or ''}"
    low = whole.lower()
    return bool(_TITLE.search(title or "")) or any(p.search(whole) for p, cues in _SECRETS if _tried(cues, low))


def sensitive(title: str | None, text: str | None = "") -> bool:
    """Whether there is anything private in the item at all. Work nobody asked for leaves such items alone."""
    if withheld(title, text):
        return True
    whole = f"{title or ''}\n{text or ''}"
    low = whole.lower()
    return any(real(m["v"]) for p, real, cues in _DETAILS if _tried(cues, low) for m in p.finditer(whole))


def masked(text: str, whole: str = "") -> str:
    """The text with secrets, bank, card and identity numbers and dates of birth cut out. When it is a part of an
    item, `whole` is all of it: a number is often labelled once, then repeated on its own."""
    found: set[str] = set()

    def cut(m: re.Match) -> str:
        if len(m["v"]) >= 6 and any(ch.isdigit() for ch in m["v"]):
            found.add(m["v"])
        return _cut(m)

    for one in (whole, text):
        low = one.lower()
        for pattern, real, cues in [*_DETAILS, *((p, _always, cues) for p, cues in _SECRETS)]:
            if _tried(cues, low):
                one = pattern.sub(lambda m, real=real: cut(m) if real(m["v"]) else m[0], one)
    for value in sorted(found, key=len, reverse=True):
        one = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", CUT, one)
    return one


def _cut(m: re.Match) -> str:
    start, end = m.start("v") - m.start(), m.end("v") - m.start()
    return m[0] if m["v"] == CUT else m[0][:start] + CUT + m[0][end:]


class Guard:
    """An AI client that masks what is sent through it. Pictures can't be masked: callers check those themselves."""

    def __init__(self, client) -> None:
        self.messages = _Messages(client.messages)
        self.beta = _Beta(client)


class _Beta:
    def __init__(self, client) -> None:
        self.messages = _Messages(client.beta.messages)


class _Messages:
    def __init__(self, inner) -> None:
        self._inner = inner

    def create(self, *, messages: list[dict], **kwargs):
        return self._inner.create(messages=_masked_messages(messages), **kwargs)

    def stream(self, *, messages: list[dict], **kwargs):
        return self._inner.stream(messages=_masked_messages(messages), **kwargs)


def _masked_messages(messages: list[dict]) -> list[dict]:
    def content(c):
        if isinstance(c, str):
            return masked(c)
        return [{**b, "text": masked(b["text"])} if b.get("type") == "text" else b for b in c]

    return [{**m, "content": content(m["content"])} for m in messages]
