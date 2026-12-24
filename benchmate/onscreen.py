"""Requests about what the screen shows that need no AI: "in Chrome click Downloads", "open the
second result", "type drone frames in the search bar", "find torque on this page"."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from urllib.parse import urlsplit

from . import stopping, system
from .steps import Step, parse
from .system import ControlError
from .tools import ToolError

NUMBERS = {"first": 1, "1st": 1, "top": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3,
           "fourth": 4, "4th": 4, "fifth": 5, "5th": 5, "sixth": 6, "6th": 6, "seventh": 7,
           "7th": 7, "eighth": 8, "8th": 8, "last": -1}
NTH = "|".join(NUMBERS)
DOING = (r"(?:(?:double|right|left)[- ]?click|click|tap|press|hit|type|fill|scroll|select|choose"
         r"|enter|wait)")
FIELD = (r"(?:the |this |that )?(?P<field>(?:[\w-]+ ){0,2}(?:bar|box|field|input))")
OF_SITES = re.compile(  # pages of a search engine itself, not what it found
    r"(?:^|\.)(?:google|bing|duckduckgo|yahoo|youtube|gstatic|microsoft|live)\.")


class Unfinished(ToolError):
    """A command got stuck on the way. The AI can look at the screen and go on from there."""


def results(items: list, address: str, kind: str = "result") -> list:
    """The links of a page that a person would count: what a search found, or its videos."""
    host, seen, out = (urlsplit(address if "//" in address else f"//{address}").hostname or "",
                       set(), [])
    for item in items:
        if item.kind != "link" or len(item.label) < 3 or item.minor:
            continue
        goes = urlsplit(item.goes)
        there = goes.hostname or ""
        if kind == "video":
            good = re.search(r"/watch|/shorts/|/video|youtu\.be/", item.goes)
        else:
            good = "/ck/a" in goes.path or "/url" == goes.path or there and there != host and (
                not OF_SITES.search(there))
        where = item.goes.split("&")[0]
        if good and where not in seen:
            seen.add(where)
            out.append(item)
    return out


def _called(items: list, names: list[str]):
    """The link or button with the first of these names that is there."""
    return next((i for name in names for i in items if i.label.lower() == name
                 and i.kind in ("link", "button", "tab", "item")), None)


def nth(brain, m) -> Callable[[], str]:
    """'open the second result', 'play the first video'"""
    number, kind = NUMBERS[m["nth"].lower()], m["kind"].lower()

    def run():
        desk = brain.desktop
        desk.use_front()
        found, end = [], time.monotonic() + 5
        called = [f"{m['nth']} {kind}".lower()]  # there may be a button really called that
        if kind == "page":
            called += [f"page {number}", str(number)] if number > 0 else ["last"]
        by_name = _called(desk.items(), called) or (
            _called(desk.everything(), called) if kind == "page" else None)
        if by_name:
            desk.do(Step("click", by_name.label), by_name)
            return f"Clicked {by_name.label}."
        if kind == "page":
            raise Unfinished(f"I see no way to the {m['nth']} page here.")
        while not found:  # the page may still be on its way
            items = desk.items()
            found = results(items, desk.address(), "video" if "video" in kind else "result")
            links = [i for i in items if i.kind == "link" and not i.minor]
            if found or links and "link" in kind:
                break
            # A page that is there and shows no results will not show any later
            if time.monotonic() > (end - 3.5 if len(links) > 5 else end):
                break
            stopping.sleep(0.3)
            desk.read()
        if not found and "video" not in kind:
            found = [i for i in links if len(i.label) > 2]
        try:
            wanted = found[number - 1 if number > 0 else number]
        except IndexError:
            raise Unfinished(f"I see no {m['nth']} {kind} on this page.") from None
        desk.do(Step("click", wanted.label), wanted)
        return f"Opened {wanted.label[:70]}."
    return run


def in_app(brain, m) -> Callable[[], str] | None:
    """'in chrome click downloads', 'open notepad and press ctrl s then type hello'"""
    lines = re.split(rf"(?:,| and| then)+ (?={DOING}\b)", m["steps"])
    try:
        steps = [parse(line) for line in lines]
    except ValueError:
        return None
    if len(steps) == 1 and steps[0].kind == "type" and not re.search(
            r"\b(?:search|address|name|bar|box|field|url)\b", steps[0].what):
        return None  # writing in a program has its own way
    name = re.sub(r"^(?:the|my) | (?:app|application|window|browser|program)$", "", m["app"],
                  flags=re.I)
    if not _known(brain, name):
        return None

    def run():
        try:
            done = brain.tool("use_app", {"name": name, "steps": [str(s) for s in steps]})
        except ToolError as error:
            if "said no" in str(error):
                raise
            raise Unfinished(str(error)) from error
        return done.partition("\n")[0]
    return run


def _known(brain, name: str) -> bool:
    try:
        return bool(system.find_window(name))
    except ControlError:
        pass
    try:
        with brain.only_looking():
            return bool(brain.toolbox.plan("start_app", {"name": name}))
    except (ToolError, OSError):
        return False


def type_in(brain, m) -> Callable[[], str] | None:
    """'type drone frames in the search bar and press enter'"""
    if re.match(r"(?:my|our|his|her|their|this|that|it|them|what)\b", m["text"], re.I):
        return None  # "my address" is not what should be written there
    field = re.sub(r"\b(?:chrome|edge|firefox|brave|google|browser)\s", "", m["field"])

    def run():
        brain.desktop.use_front()
        do(brain, Step("type", field, m["text"], bool(m["enter"])))
        return f"Typed \"{m['text'][:60]}\" in the {field}."
    return run


def find_here(brain, m) -> Callable[[], str]:
    """'find torque on this page'"""
    def run():
        brain.desktop.use_front(look=False)
        brain.desktop.press("ctrl+f", look=False)
        brain.desktop.write_here(m["text"])
        brain.desktop.press("enter", look=False)
        return f"Looking for \"{m['text']}\" on this page."
    return run


def turn(brain, m) -> Callable[[], str]:
    """'next page', of a website or a document"""
    word = m[1].lower()
    called = re.compile({"next": r"next(?: page)?|older(?: posts)?|more results", "previous":
                         r"prev(?:ious)?(?: page)?|newer(?: posts)?"}[word] + r"\W*", re.I)

    def run():
        desk = brain.desktop
        desk.use_front()
        for button in desk.items():
            if button.kind in ("link", "button") and not button.minor and (
                    called.fullmatch(button.label.strip(" <>\u00ab\u00bb\u2039\u203a"))):
                desk.do(Step("click", button.label), button)
                return f"The {word} page."
        desk.press("pagedown" if word == "next" else "pageup", look=False)
        return f"The {word} page."
    return run


def tab(brain, m) -> Callable[[], str]:
    """'go to the second tab'"""
    number = NUMBERS[m["nth"].lower()]

    def run():
        brain.desktop.use_front(look=False)
        brain.desktop.press(f"ctrl+{number if number > 0 else 9}", look=False)
        return f"The {m['nth'].lower()} tab."
    return run


def do(brain, step: Step) -> None:
    try:
        brain.desktop.do(step, brain.desktop.target(step, 1.5))
    except ControlError as error:
        if isinstance(error, system.Several):
            raise
        raise Unfinished(str(error)) from error


PATTERNS = (
    (rf"(?:open|click|play|go to|show|select|tap|start)(?: on)? (?:the )?(?P<nth>{NTH})"
     r" (?P<kind>(?:search |google |youtube )?(?:result|link|video|website|site|page|article))"
     r"(?: (?:on|in) (?:the |this )?(?:page|list|google|youtube|results?))?", nth),
    (rf"(?:go to|open|switch to|show)(?: the)? (?P<nth>{NTH}) tab", tab),
    (r"(?:go to |open |show |click |turn to )?(?:the )?(next|previous) page", turn),
    (rf"(?:in|on|inside|within|open|go to|switch to|start) (?P<app>[\w+ .-]{{2,40}}?)"
     rf"(?:,| and| then)* (?P<steps>{DOING}\b.+)", in_app),
    (rf"(?:type|write|enter|put|fill in|search)(?: for)? (?P<text>.+?) (?:in|into|on) {FIELD}"
     r"(?P<enter>(?:,| and| then)* (?:press|hit|click)(?: on)?(?: the)? (?:enter|search|go|return)"
     r"(?: key| button)?)?", type_in),
    (r"(?:find|search(?: for)?|look for|highlight)(?: the word)? (?P<text>.+?) (?:on|in) (?:this"
     r"|the|current) (?:web ?)?(?:page|document|pdf|site|website)", find_here),
)
