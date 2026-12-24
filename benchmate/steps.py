"""Several steps inside a program or a web page, written in plain words, one line each.

The AI writes them all at once instead of asking to see the window after every single click, which
used to take most of the time.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher

GRAMMAR = ('click NAME, double click NAME, right click NAME, type "TEXT" in FIELD, '
           'type "TEXT" in FIELD and press enter, press ctrl+s, scroll down, wait for NAME')
MOST = 25
KEYS = re.compile(
    r"(?:(?:ctrl|control|alt|shift)\s*\+\s*)*(?:ctrl|control|alt|shift|enter|return|tab|esc"
    r"|space|backspace|delete|del|home|end|up|down|left|right|page ?up|page ?down|f\d{1,2}|.)",
    re.I)
QUOTES = "\"'\u201c\u201d\u2018\u2019`"
_ENTER = r"(?P<enter>[,.]?\s+(?:and\s+|then\s+|and\s+then\s+)?(?:press\s+|hit\s+)?enter)?"
_TYPE = re.compile(
    rf"(?:type|write|enter|fill in|fill|paste|input)\s+(?:the text\s+)?"
    rf"(?:(?P<quote>[\"\u201c`'])(?P<quoted>.*)[\"\u201d`']|(?P<plain>.+?))"
    rf"(?:\s+(?:in|into|to|on|at)\s+(?:the\s+)?(?P<field>[^\"\u201c]+?))?{_ENTER}[.]?",
    re.I | re.S)
_FILL = re.compile(  # fill FIELD with TEXT
    rf"(?:fill in|fill|set)\s+(?:the\s+)?(?P<field>.+?)\s+(?:with|to)\s+"
    rf"[\"\u201c`']?(?P<text>.+?)[\"\u201d`']?{_ENTER}", re.I | re.S)
_CLICK = re.compile(
    r"(?P<how>double[- ]?click|right[- ]?click|click|tap|select|choose|tick|check|open|press|hit)"
    r"(?:\s+on)?\s+(?P<what>.+)", re.I | re.S)
_SCROLL = re.compile(r"scroll\s+(?P<way>down|up)(?:.*?(?P<times>\d+)\s*(?:times|x))?.*", re.I)
_WAIT = re.compile(r"wait(?:\s+(?:for|until|till))?\s*(?P<what>.*)", re.I | re.S)


@dataclass
class Step:
    kind: str  # click, double, right, type, press, scroll, wait
    what: str = ""  # the name or number of what is used, or the keys, or the direction
    text: str = ""
    enter: bool = False
    times: int = 1

    @property
    def number(self) -> int:
        return int(self.what) if re.fullmatch(r"\d{1,3}", self.what) else 0

    def __str__(self) -> str:
        if self.kind == "type":
            where = f" in {self.what}" if self.what else ""
            return f'type "{self.text}"{where}' + (" and press enter" if self.enter else "")
        if self.kind in ("double", "right"):
            return f"{self.kind} click {self.what}"
        if self.kind == "wait":
            return f"wait for {self.what}" if self.what else "wait"
        return f"{self.kind} {self.what}"


def _bare(text: str) -> str:
    text = re.sub(r"[\"\u201c\u201d`]", "", text).strip().strip(QUOTES).strip()
    text = re.sub(r"^(?:item|number|no\.?|#|\[)\s*(\d{1,3})\]?$", r"\1", text, flags=re.I)
    found = re.fullmatch(r"(\d{1,3})[.):]\s+.+", text)  # "7. button: Save"
    return found[1] if found else text


def parse(line) -> Step:
    """Raises ValueError with what is wrong, so the AI can write it better."""
    if isinstance(line, dict):  # small models like to write it this way
        line = _from_parts(line)
    text = re.sub(r"^\s*(?:\d+[.)]|[-*\u2022])\s+", "", str(line)).strip()
    if m := _SCROLL.fullmatch(text):
        return Step("scroll", m["way"].lower(), times=min(int(m["times"] or 1), 10))
    if m := re.fullmatch(
            r"(?:press|hit|use|keys?)\s+(?:the\s+)?(.+?)(?:\s+keys?)?[.]?", text, re.I):
        keys = re.sub(r"\s*\+\s*", "+", _bare(m[1]).lower())
        keys = re.sub(r"\b(ctrl|control|alt|shift)[ -](?:and )?(?=\S)", r"\1+", keys)  # as spoken
        if KEYS.fullmatch(keys) and not keys.isdigit():
            return Step("press", re.sub(r"page (up|down)", r"page\1", keys))
    if m := _WAIT.fullmatch(text):
        what = re.sub(
            r"\s+(?:to\s+)?(?:appears?|loads?|shows?|opens?|is (?:there|visible|loaded))$", "",
            _bare(m["what"]), flags=re.I)
        seconds = re.fullmatch(r"(\d+)\s*(?:s|secs?|seconds?)", what)
        if seconds or re.fullmatch(r"|a (?:moment|second|bit)|(?:the )?page(?: to load)?", what,
                                   re.I):
            return Step("wait", times=min(int(seconds[1]), 60) if seconds else 1)
        return Step("wait", what)
    if m := _FILL.fullmatch(text):
        return Step("type", _bare(m["field"]), m["text"], bool(m["enter"]))
    if m := _TYPE.fullmatch(text):
        words = m["quoted"] if m["quoted"] is not None else m["plain"].strip()
        return Step("type", _bare(m["field"] or ""), words, bool(m["enter"]))
    if m := _CLICK.fullmatch(text):
        how = m["how"].lower()
        kind = "double" if how.startswith("double") else (
            "right" if how.startswith("right") else "click")
        return Step(kind, _bare(m["what"].removesuffix(".")))
    raise ValueError(f"I don't understand the step \"{text[:80]}\". Write each step like one of "
                     f"these: {GRAMMAR}.")


def _from_parts(given: dict) -> str:
    low = {str(k).lower(): v for k, v in given.items()}
    if len(low) == 1 and (one := next(iter(low))) in ("step", "text", "description"):
        return str(low[one])
    for verb in ("click", "press", "scroll", "wait"):
        if verb in low:
            return f"{verb} {low[verb]}"
    action = str(low.get("action") or low.get("type") or low.get("kind") or "")
    what = next((str(low[k]) for k in ("target", "name", "field", "label", "number", "item", "in",
                                       "key", "keys", "direction") if low.get(k)), "")
    words = low.get("text") or low.get("value")
    if words is None and "action" not in low and "type" in low:
        action, words = "type", low["type"]
    if action.lower() in ("type", "fill", "write", "enter", "") and words is not None:
        return f'type "{words}"' + (f" in {what}" if what else "")
    return f"{action} {what}".strip()


def parse_all(lines) -> list[Step]:
    if isinstance(lines, str):
        lines = [line for line in re.split(r"[\n;]+", lines) if line.strip()]
    if len(lines) > MOST:
        raise ValueError(f"At most {MOST} steps at a time.")
    out = []
    for line in lines:
        step = parse(line)
        if step.kind == "press" and step.what in ("enter", "return") and out and (
                out[-1].kind == "type" and not out[-1].enter):
            out[-1].enter = True  # the two belong together
        else:
            out.append(step)
    return out


def do(steps: list[Step], one: Callable[[Step], object], look: Callable[[], str],
       problems: tuple[type[Exception], ...]) -> tuple[str, bool]:
    """Do them in order. What went wrong is told together with what the window shows now, so that
    the AI can go on from there without looking again. Returns that, and whether all worked."""
    done: list[str] = []
    for step in steps:
        try:
            one(step)
        except problems as error:
            before = f"Done: {'; '.join(done)}.\n" if done else ""
            return f"{before}NOT done: {step}. {error}\n\n{look()}", False
        done.append(str(step))
    return (f"Done: {'; '.join(done)}.\n\n" if done else "") + look(), True


# Finding what a name means

# Words for a field without a name
ANY_FIELD = r"(?:text|input|message|document|editor|body|page|content|note|it)s?(?: area)?"
_SORTS = {"button": "button", "link": "link", "tab": "tab", "menu": "menu", "field": "field",
          "box": "field", "bar": "field", "option": "option", "checkbox": "option",
          "check box": "option", "icon": "button", "item": "item"}
_SORT = re.compile(rf"\b({'|'.join(sorted(_SORTS, key=len, reverse=True))})\b", re.I)


def wanted_name(label: str) -> str:
    """"The save button" is called save."""
    bare = plain(_SORT.sub(" ", re.sub(r"\bthe\b", " ", label.lower())))
    return bare or plain(label)


def _kinds(label: str) -> set[str]:
    return {_SORTS[w.lower()] for w in _SORT.findall(label)}


def plain(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


ADDRESS_BAR = re.compile(r"\baddress\b.*\bbar\b")


def writable(items: list) -> list[int]:
    """The fields of the page or document itself, without those of the program around it."""
    return [n for n, i in enumerate(items, 1) if i.kind == "field" and not i.minor
            and not ADDRESS_BAR.search(plain(i.label))]


def not_there(label: str, items: list, field: bool, place: str) -> str:
    """What to say, with the names that would work."""
    names = [items[n - 1].label for n in writable(items)][:6] if field else []
    return f"I don't see \"{label}\" {place}." + (
        f" I can write in: {'; '.join(names)}." if any(names) else "")


def fitting(label: str, items: list, field: bool = False,
            place: str = "") -> tuple[list[int], float]:
    """The numbers of the items that a name such as "save" or "the search box" fits best, and how
    well: 3 the same, 2 the start of it, 1.5 a part of it, below 1 only alike.

    field: something to write in. place: the title of the window, which small models like to give
    instead of a field."""
    wanted, kinds = wanted_name(label), _kinds(label)
    if field:
        kinds = {"field", "seen", "password"}
        if "search" in wanted and "address" not in wanted:
            # A page's own search box is meant before the bar of the browser around it
            inside = [n for n, i in enumerate(items, 1) if i.kind == "field" and not i.minor
                      and re.search(r"^(?!.*\baddress\b).*\b(?:search|find|look)",
                                    plain(i.label))]
            if len(inside) == 1:
                return inside, 3.0
    best, score = _best(wanted, items, kinds)
    if field and score < 0.75 and (re.fullmatch(ANY_FIELD, wanted)
                                   or len(wanted) > 3 and wanted in plain(place)):
        fields = writable(items)
        if len(fields) == 1:
            return fields, 1.0
    if kinds and not field and score < 1.5:  # "the save button" can also be a link
        best, score = _best(wanted, items, None)
    return best, score


def _best(wanted: str, items: list, kinds: set[str] | None) -> tuple[list[int], float]:
    best, score = [], 0.0
    for number, item in enumerate(items, 1):
        if kinds and item.kind not in kinds:
            continue
        name = plain(item.label)
        points = (3 if name == wanted else 2 if name.startswith(wanted) else
                  1.5 if wanted and wanted in name else
                  SequenceMatcher(None, wanted, name).ratio())
        if wanted and points and points >= score:
            best, score = [*best, number] if points == score else [number], points
    return best, score
