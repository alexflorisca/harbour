"""Reading an unsubscribe page: whether it says you've been unsubscribed, and if not, what to fill in and press.

Lists ask in a handful of ways, whichever service sends their mail:

- one button ("Unsubscribe", "Yes, unsubscribe me", "Confirm")
- your email address and a button
- a choice, such as "this list" or "everything", or a tick beside "Unsubscribe from all"
- a preference centre: one ticked box or switch for each kind of mail, and a Save button
- a list of newsletters to tick to leave
- a link to press rather than a form
- a question about why, before or after leaving

Only the list the email came from is left. "Unsubscribe from all" is never pressed, and where a page has several
lists and doesn't say which one this is, it is for the person to finish.

This only decides. `unsubscribe` carries a plan out by sending the form itself, and `browser` by pressing the same
things in a real page, for pages that need their scripts. Nothing here signs in, solves a captcha, or presses anything
that isn't about leaving.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

MAX_HTML = 1_500_000
# What `browser` marks a page's controls with: a number to find each by, and whether it can't be seen.
REF = "data-harbour-ref"
HIDDEN = "data-harbour-hidden"

LEAVE = re.compile(
    r"un-?subscri|opt(?:ing|ed)?[\s_-]?(?:me[\s_-])?out\b|\bremove (?:me|my)|\bstop (?:receiving|sending|all|these|getting|e-?mail)"
    r"|\bleave (?:this|the|our|all)\b.{0,20}\blist|\bno longer (?:want|wish)|\btake me off|\bcancel (?:my |all |this |the )?(?:e-?mail )?subscription"
    r"|(?:don['’]?t|do not) (?:want|wish|send|e-?mail|contact)\b"
    r"|abmeld|abbestell|\baustrag|d[ée]sabonn|d[ée]sinscri|\bdar(?:me|se)? de baja|desuscri|cancelar (?:la |mi |a |minha )?(?:suscrip|subscri|inscri|assinatura)"
    r"|disiscri|annulla(?:re)? (?:l['’])?(?:la )?iscrizion|cancellami|uitschrij|afmeld|descadastr|dezabon|avregistrer|avprenumer"
    r"|avmeld|wypisz|odhl[aá]s|leiratkoz|отпис|відпис|配信停止|配信を停止|購読(?:を)?解除|登録(?:を)?解除|退订|取消订阅|退訂|取消訂閱|수신\s?거부|구독\s?취소"
    r"|abonelikten", re.IGNORECASE)
# Staying, coming back, or something else altogether.
STAY = re.compile(
    r"\bre-?subscri|\bsubscribe\b(?<!nsubscribe)(?<!n-subscribe)|\bsign (?:me )?up|\bkeep\b|\bstay\b|\bremain|never ?mind|\bgo back|\bback to|\bpause|\bsnooze|\blog ?(?:in|out)\b"
    r"|\bsign (?:in|out)\b|\bsearch\b|\bundo\b|\bfewer\b|\bless\b|(?:don['’]?t|do not) unsubscribe|\bchanged my mind|\bcontinue (?:receiving|shopping)"
    r"|\bcancel$|\bmistake|\baccident|\bdelete my (?:account|data)|\bexport\b|\bdownload\b", re.IGNORECASE)
ALL = re.compile(r"\ball\b|\bevery|\bany\b|\bentirely|\bcompletely|\balle[ns]?\b|\btou(?:s|t|tes)\b|\btod[oa]s\b|\btutt[ie]\b|\ballt?a\b|すべて|全部|所有|전체|\bвсе", re.IGNORECASE)
NOTHING = re.compile(r"^\W*(?:none|never|nothing|no e-?mails?|off|0)\b", re.IGNORECASE)
GO = re.compile(
    r"^\W*(?:yes|ok(?:ay)?|confirm|submit|save|update|continue|proceed|send|done|apply|next|go|ja|oui|s[ií]|sim)\b|\bconfirm|\bsave\b"
    r"|\bupdate\b.{0,30}(?:preference|subscription|profile|setting)|best[äa]tig|speicher|absenden|enregistrer|valider|envoyer|guardar"
    r"|enviar|conferma|salva|invia|bevestig|opslaan|verzend|bekr[äæe]ft|spara\b|lagre|potwierd|zapisz|подтверд|сохран"
    r"|確認|確定|保存|送信|确认|提交|확인|저장", re.IGNORECASE)
JOIN = re.compile(r"\bsign[\s_-]?up|\bjoin\b|\bregister|(?<!n)(?<!n-)\bsubscribe\b|\bnewsletter[\s_-]?(?:form|sign)", re.IGNORECASE)
# "Tick the newsletters you want to leave", where a tick means leaving rather than staying.
PICK_TO_LEAVE = re.compile(
    r"\b(?:select|choose|tick|check|pick|which)\b[^.!?]{0,80}(?:unsubscribe|remove|stop|opt[\s-]?out|leave|no longer|not (?:want|wish))",
    re.IGNORECASE)
AGREE = re.compile(r"\b(?:i (?:confirm|understand|agree|am sure)|terms|privacy policy|yes,? i)\b", re.IGNORECASE)
HELP = re.compile(r"\bhow\b|\bhelp\b|\bpolicy\b|\blearn\b|\bfaq", re.IGNORECASE)
YES, NO = re.compile(r"^\W*(?:yes|ja|oui|s[ií]|sim)\b", re.IGNORECASE), re.compile(r"^\W*(?:no|nein|non|n[ãa]o|nee)\b", re.IGNORECASE)
EMAIL_FIELD = re.compile(r"e-?mail|correo|courriel|メール|邮箱|郵件|이메일", re.IGNORECASE)
WHY = re.compile(r"\bwhy\b|\breason|\bfeedback|\bcomment|\btell us\b|\bgrund\b|\braison\b|\bmotivo\b", re.IGNORECASE)

# Sentences that mean it's done.
DONE = re.compile(
    r"(?:you(?:['’]ve| have)?(?: been| are| were)?|(?:has|have) been|(?:is|are|was|were))(?: (?:now|already|successfully|just|both))*"
    r" (?:un-?subscribed|opted[\s-]out|removed from)"
    r"|successfully (?:un-?subscribed|opted[\s-]out|removed)|un-?subscribed success|(?:un-?subscri(?:be|ption)|opt[\s-]?out)(?: request)?(?: (?:was|is|has been))? (?:success|confirmed|complete|processed|received)"
    r"|un-?subscribe confirmation|\bno longer (?:subscribed|on (?:this|our|the) (?:mailing )?list)|\bnot (?:currently )?subscribed\b"
    r"|(?:you['’]ll|you will|we['’]ll|we will|you) (?:now )?(?:no longer|not|never) (?:receive|get|be (?:sent|e-?mailed)|e-?mail|send|contact)[^.!?]{0,80}(?:any ?more|again|from now on)"
    r"|(?:erfolgreich|wurden?)\b[^.!?]{0,60}\b(?:abgemeldet|ausgetragen)|\b(?:êtes|avez été|a été|est)\b[^.!?]{0,40}\b(?:désabonné|désinscrit)|\bte has dado de baja|\bse ha dado de baja"
    r"|\bsuscripción (?:ha sido )?cancelada|\biscrizione (?:è stata )?annullata|\bdisiscrizione (?:è )?(?:avvenuta|completata)|\bbent (?:nu )?(?:uitgeschreven|afgemeld)"
    r"|\binscrição (?:foi )?cancelada|\bdu är (?:nu )?avregistrerad|\bdu er (?:nu |nå )?(?:afmeldt|avmeldt)|\bzostałe?a?ś? wypisan|вы (?:успешно )?отписа"
    r"|配信(?:を)?停止(?:しました|いたしました|が完了)|購読(?:を)?解除(?:しました|されました)|(?:已|成功)(?:取消订阅|退订|取消訂閱|退訂)|수신\s?거부(?:가|되었)",
    re.IGNORECASE)
# What the same words mean when they're a promise or a question rather than news.
NOT_YET = re.compile(r"\b(?:once|after|when|until|if|before|whether|unless|to be|would like|want|wish|will be|won['’]t be|cannot|can['’]t|could ?n[o'’]t|not yet)\b[^.!?]{0,60}$",
                     re.IGNORECASE)
# Enough on its own only straight after a form asking to leave has been sent.
DONE_AFTER = re.compile(
    r"\b(?:preferences?|settings?|subscriptions?|profile|choices?|changes?|request)\b[^.!?]{0,40}\b(?:saved|updated|received|processed|submitted|recorded|successful)"
    r"|\bsuccess(?:ful(?:ly)?)?\b|\bno longer (?:receive|get|be)\b|\b(?:won['’]t|will not) (?:receive|get|be|hear|e-?mail|send)|sorry to see you go|sorry you['’]re leaving"
    r"|\byou['’]re all set\b|\byou['’]re unsubscribed|\ball done\b|\bgespeichert|\benregistré|\bguardad[oa]|\bsalvat[oa]|\bopgeslagen", re.IGNORECASE)
WRONG = re.compile(r"\binvalid|\bexpired|not found|\btry again|went wrong|\ban error\b|\berror:|could ?n[o'’]t|\bunable to|\bfailed\b|\bplease enter|\bis required|\bcaptcha", re.IGNORECASE)


@dataclass
class Plan:
    """What to do on a page. Controls are the page's own elements."""
    form: Tag | None = None
    fill: list[tuple[Tag, str]] = field(default_factory=list)
    tick: list[tuple[Tag, bool]] = field(default_factory=list)
    choose: list[tuple[Tag, str]] = field(default_factory=list)
    press: Tag | None = None
    link: str | None = None
    score: int = 0

    def key(self) -> tuple:
        """The same for the same thing on the same page, to notice going round in circles."""
        def name(el: Tag | None) -> str:
            return "" if el is None else f"{el.name} {el.get('name') or ''} {el.get('id') or ''} {el.get('value') or ''} {_words(el)[:60]}"

        return (self.link, name(self.press), (self.form.get("action") if self.form else None),
                tuple(name(e) for e, _ in [*self.fill, *self.tick, *self.choose]))


def parse(html: str) -> BeautifulSoup:
    soup = BeautifulSoup(html[:MAX_HTML], "lxml")
    for el in soup(["script", "style", "noscript", "template", "svg"]):
        el.decompose()
    return soup


def _words(el: Tag | None) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ")).strip() if el is not None else ""


def _hidden(el: Tag) -> bool:
    if el.has_attr(HIDDEN):
        return True
    for x in [el, *el.parents]:
        if not isinstance(x, Tag) or x.name in ("body", "html", "[document]"):
            break
        style = (x.get("style") or "").replace(" ", "").lower()
        if x.has_attr("hidden") or "display:none" in style or "visibility:hidden" in style:
            return True
    return False


def text_of(soup: BeautifulSoup) -> str:
    """What the page says, less what it's hiding: many pages carry their "you've been unsubscribed" from the start."""
    out = []
    for s in soup.find_all(string=True):
        if s.strip() and type(s).__name__ == "NavigableString" and not _hidden(s.parent):
            out.append(s.strip())
    return re.sub(r"\s+", " ", " ".join(out))


def says_done(soup: BeautifulSoup, sent: bool = False) -> bool:
    """Whether the page says you're off the list. `sent` is after a form was sent, when less will do."""
    text = text_of(soup)
    for m in DONE.finditer(text):
        if not NOT_YET.search(text[max(0, m.start() - 80):m.start()]):
            return True
    return bool(sent and DONE_AFTER.search(text) and not WRONG.search(text))


def refresh_to(soup: BeautifulSoup, url: str) -> str | None:
    """Where a page sends you on to by itself (a meta refresh), if it does."""
    for meta in soup.find_all("meta"):
        if (meta.get("http-equiv") or "").lower() == "refresh":
            m = re.search(r"url\s*=\s*['\"]?([^'\">]+)", meta.get("content") or "", re.IGNORECASE)
            if m and urljoin(url, m[1].strip()) != url:
                return urljoin(url, m[1].strip())
    return None


def _label(el: Tag) -> str:
    """What a box, switch or option is for, in the page's words."""
    root = next((p for p in reversed(list(el.parents)) if isinstance(p, Tag)), el)
    said = [el.get("aria-label") or ""]
    for i in (el.get("aria-labelledby") or "").split():
        said.append(_words(root.find(id=i)))
    if el.get("id"):
        said.append(_words(root.find("label", attrs={"for": el["id"]})))
    said.append(_words(el.find_parent("label")))
    if not any(said):
        # No label: the words around it, as far out as it is still the only control.
        for p in list(el.parents)[:4]:
            if len([c for c in p.find_all(["input", "select", "textarea", "button"]) if c.get("type") != "hidden"]) > 1:
                break
            if _words(p):
                said.append(_words(p))
                break
        else:
            said.append("")
        if not any(said):
            after = el.next_sibling
            while after is not None and not str(after).strip():
                after = after.next_sibling
            said.append(_words(after) if isinstance(after, Tag) else str(after or "").strip())
    return re.sub(r"\s+", " ", " ".join(s for s in said if s)).strip()


def _said(el: Tag) -> str:
    """What a button says."""
    if el.name == "input":
        return (el.get("value") or el.get("alt") or el.get("aria-label") or "").strip()
    return _words(el) or (el.get("aria-label") or el.get("title") or "").strip()


def _on(el: Tag) -> bool:
    return el.has_attr("checked") or el.get("aria-checked") == "true" or el.get("aria-pressed") == "true"


def _needed(el: Tag) -> bool:
    return el.has_attr("required") or el.get("aria-required") == "true"


def _kind(el: Tag) -> str:
    if el.name == "input":
        return (el.get("type") or "text").lower()
    if el.name == "button":
        return "switch" if el.get("role") in ("switch", "checkbox") else (el.get("type") or "submit").lower()
    if el.get("role") in ("switch", "checkbox"):
        return "switch"
    return el.name


def _leaves(text: str) -> bool:
    return bool(LEAVE.search(text)) and not STAY.search(text)


def _controls(box: Tag) -> list[Tag]:
    return [el for el in box.find_all(lambda t: t.name in ("input", "select", "textarea", "button") or
                                      t.get("role") in ("button", "switch", "checkbox"))
            # A greyed-out button often waits for a box to be ticked.
            if _kind(el) != "hidden" and (not el.has_attr("disabled") or _kind(el) in ("submit", "button"))]


def _seen(el: Tag, root: Tag) -> bool:
    if not _hidden(el):
        return True
    # A styled box or switch hides the real one and shows its label.
    if _kind(el) in ("checkbox", "radio"):
        label = el.find_parent("label") or (root.find("label", attrs={"for": el["id"]}) if el.get("id") else None)
        return label is not None and not _hidden(label)
    return False


def _pick_radios(radios: list[Tag], question: str) -> tuple[Tag | None, bool]:
    """Which of a group of options to choose, and whether choosing it is what leaves the list."""
    best, best_score = None, 0
    for r in radios:
        said = _label(r)
        score = 0
        if _leaves(said) or NOTHING.search(said):
            score = 0 if ALL.search(said) else 2
        elif len(radios) == 2 and (YES if LEAVE.search(question) and not STAY.search(question) else NO).search(said) \
                and any(YES.search(_label(x)) for x in radios) and any(NO.search(_label(x)) for x in radios):
            score = 2
        if score > best_score:
            best, best_score = r, score
    if best is not None:
        return best, True
    if (any(_needed(r) for r in radios) or WHY.search(question)) and not any(_on(r) for r in radios):
        # A question that has to be answered, such as why: the vaguest answer, which asks for nothing more.
        plain = [r for r in radios if not re.search(r"\bother\b", _label(r), re.IGNORECASE)] or radios
        return plain[0], False
    return None, False


def _plan_form(box: Tag, page_leaves: bool, email: str, whole: bool,
               begun: bool = False) -> Plan | None:
    """How to leave with one form (or, when `whole`, with a page whose controls aren't in a form)."""
    controls = [c for c in _controls(box) if not whole or c.find_parent("form") is None]
    seen = [c for c in controls if _seen(c, box)]
    if any(_kind(c) == "password" for c in seen):
        return None  # a sign-in form
    # What the form says about itself. A page's loose controls have only the page to go by.
    words = "" if whole else " ".join([_words(box), box.get("action") or "", box.get("id") or "", box.get("name") or "",
                                       " ".join(box.get("class") or [])])
    own = bool(LEAVE.search(words))
    if not whole and (box.get("role") == "search" or (JOIN.search(words) and not own)):
        return None
    plan = Plan(form=None if whole else box)

    buttons = [c for c in seen if _kind(c) in ("submit", "button", "image") or (c.get("role") == "button" and _kind(c) != "switch")]
    leave = [b for b in buttons if _leaves(_said(b)) and not ALL.search(_said(b))]
    go = [b for b in buttons if GO.search(_said(b)) and not STAY.search(_said(b)) and b not in leave]
    if leave:
        plan.press = leave[0]
    elif go:
        plan.press = go[0]

    boxes = _plan_boxes(plan, box, seen, has_leave_button=bool(leave))
    if boxes is None:
        return None
    ticked, unticked, undecided = boxes
    picked = _plan_radios(plan, box, seen)
    chosen = _plan_selects(plan, seen)
    changed = begun or ticked or unticked or picked or chosen
    asked_email = _plan_fields(plan, seen, email)
    if asked_email is None:
        return None

    if leave:
        plan.score = 90
    elif plan.press is not None and changed:
        plan.score = 70 if unticked or begun else 85
    elif plan.press is not None and (own or page_leaves) and not undecided \
            and not (WHY.search(words) and not own and not asked_email):
        plan.score = 60
    elif changed and not buttons and any(_kind(c) == "switch" for c, _ in plan.tick):
        plan.score = 50  # switches that save themselves
    elif not whole and own and not buttons and (asked_email or not seen):
        plan.score = 40  # a form sent by the page's script, or by pressing Enter
    else:
        return None
    return plan


def _plan_boxes(plan: Plan, box: Tag, seen: list[Tag],
                has_leave_button: bool) -> tuple[bool, bool, bool] | None:
    """Which boxes and switches to change. Returns whether ticking them leaves, whether unticking them does, and
    whether there are boxes that aren't about leaving or agreeing to something. None when they are for several lists,
    with nothing to say which is the one to leave."""
    boxes = [(c, _label(c)) for c in seen if _kind(c) in ("checkbox", "switch")]
    leaving = [(c, asks) for c, asks in boxes if _leaves(asks)]
    wanted = [(c, asks) for c, asks in leaving if not ALL.search(asks)]
    rest = [(c, asks) for c, asks in boxes if not _leaves(asks)]
    others = [(c, asks) for c, asks in rest if not AGREE.search(asks)]

    def tick(which: list[tuple[Tag, str]]) -> None:
        plan.tick += [(c, True) for c, _ in which if not _on(c)]

    tick([(c, asks) for c, asks in rest if AGREE.search(asks)])
    if wanted:
        if not any(_on(c) for c, _ in wanted):
            if len(wanted) > 1:
                return None
            tick(wanted)
        return True, False, bool(others)
    pick = bool(PICK_TO_LEAVE.search(_words(box)))
    if pick or (has_leave_button and not any(_on(c) for c, _ in others)):
        lists = [(c, asks) for c, asks in others if not STAY.search(asks)]
        if not any(_on(c) for c, _ in lists):
            if len(lists) > 1:
                return None
            tick(lists)
        return pick and bool(others), False, bool(others)
    # A preference centre: a tick means staying. Reasons for leaving are not kinds of mail.
    on = [] if has_leave_button else [c for c, _ in others if _on(c)]
    if len(on) > 1:
        return None
    plan.tick += [(c, False) for c in on]
    return False, bool(on), bool(others)


def _plan_radios(plan: Plan, box: Tag, seen: list[Tag]) -> bool:
    """Which option to choose in each group. Returns whether choosing one is what leaves."""
    groups: dict[str, list[Tag]] = {}
    for c in seen:
        if _kind(c) == "radio":
            groups.setdefault(c.get("name") or "", []).append(c)
    changed = False
    for radios in groups.values():
        choice, leaves = _pick_radios(radios, _words(_around(radios, box))[:400])
        if choice is not None:
            if not _on(choice):
                plan.tick.append((choice, True))
            changed = changed or leaves
    return changed


def _around(radios: list[Tag], box: Tag) -> Tag:
    """The part of the page that holds a group of options and the question they answer."""
    for p in radios[0].parents:
        if all(p in r.parents for r in radios):
            return p if _words(p) != " ".join(_words(r.find_parent("label")) for r in radios) else (p.parent or p)
    return radios[0].find_parent("fieldset") or box


def _plan_selects(plan: Plan, seen: list[Tag]) -> bool:
    """What to choose in each drop-down. Returns whether choosing it is what leaves."""
    changed = False
    for c in seen:
        if c.name != "select":
            continue
        options = [(o.get("value", _words(o)), _words(o), o) for o in c.find_all("option")]
        off = next((v for v, said, _ in options if (_leaves(said) and not ALL.search(said)) or NOTHING.search(said)), None)
        if off is not None and not WHY.search(_label(c)):
            plan.choose.append((c, off))
            changed = True
        elif _needed(c) and not any(o.has_attr("selected") and v for v, _, o in options):
            real = [v for v, _, _ in options if v]
            if real:
                plan.choose.append((c, real[-1]))
    return changed


def _plan_fields(plan: Plan, seen: list[Tag], email: str) -> bool | None:
    """What to type. Returns whether the form asks for an email address, or None when it wants something Harbour
    doesn't know."""
    asked_email = False
    for c in seen:
        kind = _kind(c)
        if kind not in ("text", "email", "textarea", "tel", "number", "url"):
            continue
        hint = " ".join([c.get("name") or "", c.get("id") or "", c.get("placeholder") or "", c.get("autocomplete") or "", _label(c)])
        value = (c.get("value") or "").strip()
        if kind == "email" or (kind == "text" and EMAIL_FIELD.search(hint)):
            asked_email = True
            if "@" not in value and not c.has_attr("readonly"):
                plan.fill.append((c, email))
        elif _needed(c) and not (value or _words(c)):
            if kind != "textarea" and not WHY.search(hint):
                return None
            plan.fill.append((c, "No longer needed"))
    return asked_email


def plan(soup: BeautifulSoup, url: str, email: str, visited: set[str] | frozenset = frozenset(),
         begun: bool = False) -> Plan | None:
    """The best way to leave from this page, or None if there's nothing to press. `begun` is when some of its boxes have been changed and it only needs saving."""
    heads = " ".join(_words(h) for h in soup.find_all(["title", "h1", "h2", "h3"]))
    parts = urlsplit(url)
    page_leaves = bool(LEAVE.search(heads) or LEAVE.search(parts.path + "?" + parts.query) or LEAVE.search(text_of(soup)[:1500]))
    found = [_plan_form(f, page_leaves, email, whole=False, begun=begun) for f in soup.find_all("form")]
    if soup.body is not None:
        found.append(_plan_form(soup.body, page_leaves, email, whole=True, begun=begun))
    for a in soup.find_all("a", href=True):
        said = _said(a)
        href = urljoin(url, a["href"].strip())
        if a["href"].strip().startswith("#") or a["href"].lower().startswith("javascript:"):
            href = ""
        if len(said) > 80 or _hidden(a) or (href and (href in visited or not href.startswith(("https://", "http://")))):
            continue
        if HELP.search(said) or STAY.search(said) or ALL.search(said):
            continue
        around = _words(a.parent)[:200] if re.search(r"^\W*(?:click )?here\W*$", said, re.IGNORECASE) else ""
        if _leaves(said) or _leaves(around):
            score = 50
        elif page_leaves and re.search(r"^\W*(?:yes|confirm)\b", said, re.IGNORECASE):
            score = 45
        else:
            continue
        found.append(Plan(press=a, link=href or None, score=score))
    return max((p for p in found if p), key=lambda p: p.score, default=None)


def submission(p: Plan, url: str) -> tuple[str, str, dict[str, list[str]]] | None:
    """The request a browser would send for this plan: method, address and fields. None when only the page's own
    scripts know what to do."""
    if p.link:
        return "GET", p.link, {}
    if p.form is None:
        return None
    ticks = {id(el): on for el, on in p.tick}
    values = {id(el): v for el, v in [*p.fill, *p.choose]}
    chosen = {el.get("name") for el, on in p.tick if on and _kind(el) == "radio"}
    data: dict[str, list[str]] = {}
    for el in p.form.find_all(["input", "select", "textarea", "button"]):
        name, kind = el.get("name"), _kind(el)
        if not name or (el.has_attr("disabled") and el is not p.press) or kind in ("reset", "file"):
            continue
        if kind in ("submit", "button", "image", "switch"):
            if el is p.press:
                data.setdefault(name, []).append(el.get("value") or "")
        elif kind in ("checkbox", "radio"):
            on = ticks.get(id(el), _on(el) and not (kind == "radio" and name in chosen))
            if on:
                data.setdefault(name, []).append(el.get("value") or "on")
        elif el.name == "select":
            picked = [o.get("value", _words(o)) for o in el.find_all("option") if o.has_attr("selected")]
            first = el.find("option")
            value = values.get(id(el)) or (picked[0] if picked else first.get("value", _words(first)) if first else "")
            data.setdefault(name, []).append(value)
        else:
            data.setdefault(name, []).append(values.get(id(el), el.get("value") or (_words(el) if el.name == "textarea" else "")))
    press = p.press
    method = (press.get("formmethod") if press is not None else None) or p.form.get("method") or "get"
    action = (press.get("formaction") if press is not None else None) or p.form.get("action") or ""
    if action.strip().lower().startswith("javascript:"):
        return None
    return ("POST" if method.lower() == "post" else "GET"), urljoin(url, action.strip()) if action.strip() else url, data


MAX_HTML = 1_000_000
MOST_LINKS = 1000
MOST_PLACES = 100


def links_in(html: str, settings: bool = True) -> list[str]:
    """The unsubscribe links in an email's own text, best first. Without `settings`, only those that say they
    unsubscribe, not those to the page where emails are chosen."""
    found: list[tuple[int, str]] = []
    around: dict[int, bool] = {}

    def leaves_around(a: Tag) -> bool:
        """Whether the words before a link say so. Asked once for all the links in one place, and of only so many places."""
        if id(a.parent) not in around:
            around[id(a.parent)] = len(around) < MOST_PLACES and _leaves(_words(a.parent)[-300:])
        return around[id(a.parent)]

    # The way out is at the end.
    for a in parse(html[-MAX_HTML:]).find_all("a", href=True)[-MOST_LINKS:]:
        href, said = a["href"].strip(), _said(a)
        if not href.lower().startswith(("https://", "http://")) or HELP.search(said):
            continue
        if _leaves(said):
            found.append((2, href))
        elif len(said) <= 30 and re.search(r"\b(?:here|link)\b", said, re.IGNORECASE) and leaves_around(a):
            found.append((1, href))
        elif settings and re.search(r"(?:manage|update|email|change).{0,20}(?:preferences|subscriptions?|settings)", said, re.IGNORECASE):
            found.append((0, href))
    return list(dict.fromkeys(h for _, h in sorted(found, key=lambda f: -f[0])))[:3]
