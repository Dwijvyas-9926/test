"""Talking about what Benchmate keeps for the user: the to-do list, reminders, notes, routines, the
project log, what it was told to remember, and what it did.

There are a hundred ways to ask for each, and none of them should need an AI. So this knows the
things and the ways to ask, instead of every sentence.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timedelta

from .companion import said
from .tools import Approval

MY = r"(?:(?:all )?(?:of )?(?:my |the |your |our )?)"
KEPT = {
    "list": r"(?:to-?do'?s?|to do'?s?|task|tasks)(?: list)?|list|things to do|open tasks",
    "reminders": r"reminders?|alarms?",
    "timers": r"timers?",
    "notes": r"notes?",
    "routines": r"routines?|scheduled(?: (?:tasks?|jobs?|things?))?|schedules?|automations?",
    "memories": r"memor(?:y|ies)|facts",
    "log": r"(?:project |lab )?(?:log|logbook|journal|lab book)",
}
WHAT = "|".join(f"(?P<{name}>{words})" for name, words in KEPT.items())
NOW = (r"(?: (?:now|today|for today|for me|please|again|at the moment|right now|so far|left|set"
       r"|still open|pending|do i have|are there|coming up))*")
SHOW = re.compile("|".join(rf"(?:{shape})" for shape in (
    rf"(?:show|list|read|see|check|display|tell|give|say)(?: me)?(?: out)? {MY}(?:{{what}}){NOW}",
    rf"(?:what|which|how many)(?:'s|'re| is| are| all is)?(?: still)?(?: there)?(?: on| in)? "
    rf"{MY}(?:{{what}}){NOW}",
    rf"(?:is|are) there (?:any(?:thing)?|something)(?: still| left)*(?: on| in)? ?{MY}"
    rf"(?:{{what}}){NOW}",
    rf"(?:do|have) i (?:have |got )?(?:any(?:thing)?|something)(?: still| left)*(?: on| in)? ?{MY}"
    rf"(?:{{what}}){NOW}",
    r"(?:my )?(?:{what})",
)).replace("{what}", "@").replace("@", WHAT, 1).replace("@", "|".join(
    f"(?:{words})" for words in KEPT.values())), re.I)
# Which of them it was, where the shape that matched is not the first one
KIND = {name: re.compile(rf"\b(?:{words}){NOW}$", re.I) for name, words in KEPT.items()}

TODAY = re.compile(
    r"what (?:do|should|must) i (?:(?:still|also|really) )*(?:have to |need to |got to )?do"
    r"(?: today| now| next| tomorrow)?|what(?:'s| is) (?:left|due|planned|the plan"
    r"|coming up|next|on)(?: to do| for)? ?(?:today|tomorrow|this week)?"
    r"|what(?:'s| is) (?:my|the) (?:plan|day)"
    r"(?: for| like)? ?(?:today|tomorrow)?|how(?:'s| is| does) my day (?:look(?:ing)?|like)"
    r"(?: like)?(?: today)?|(?:show|tell)(?: me)? (?:my|the) (?:day|plan|agenda)(?: for today)?"
    r"|my (?:day|agenda|plan)", re.I)
NEXT = re.compile(r"(?:what|when)(?:'s| is) (?:my |the )?next (?:reminder|alarm)"
                  r"|when (?:will|do) you remind me(?: next)?", re.I)
LEFT = re.compile(r"(?:how (?:much time|long|much)(?: time)?(?: is| does)?(?: there)? ?"
                  r"(?:left|remaining|to go)?(?: on| in| for| until| till)? ?(?:my |the )?timer"
                  r"(?: is| has)?(?: done| over| left| up)?|how (?:much time|long) is left"
                  r"|(?:what(?:'s| is) )?(?:the )?time left"
                  r"(?: on (?:my |the )?timer)?|how is (?:my |the )?timer(?: doing)?)", re.I)
KNOW = re.compile(r"what (?:do|did) you (?:know|remember|learn)(?: (?:about|of) (?P<about>.+))?"
                  r"|what (?:have|did) (?:you|i) (?:learned|learnt|remembered|tell you|told you)"
                  r"(?: about (?P<of>.+))?(?: to remember)?", re.I)
FORGET = re.compile(r"forget (?:that |about )?(?P<what>(?:i|my|the|a|an|we|our|ravi|\w+'s)? ?.+)"
                    r"|(?:don't|do not) remember (?:that )?(?P<not>.+?)(?: any ?more)?", re.I)
DROP = re.compile(
    r"(?:cancel|delete|remove|drop|clear|stop|turn off|switch off|erase|empty) "
    r"(?P<every>all |every |everything (?:on|in|from) )?(?:of )?(?:my |the |that |this |those )?"
    r"(?P<last>last |latest |next )?(?:(?P<before>.+?) )??"
    rf"(?P<kind>{'|'.join(f'(?:{w})' for w in KEPT.values())})"
    r"(?: (?:to|about|for|at|that says|called|saying|of) (?P<which>.+))?", re.I)
MY_LIST = r"(?: (?:on |from |in )?(?:my |the )(?:list|to-?dos?|tasks))?"
DONE = re.compile(
    r"(?:mark|tick|check|cross|set|put) (?P<a>.+?) (?:off|(?:as |to )?(?:done|complete|completed"
    rf"|finished)){MY_LIST}"
    rf"|(?:tick|check|cross) off (?P<b>.+?){MY_LIST}|(?P<c>.+?) (?:is|are|has been|have been) "
    r"(?:done|finished|complete|completed)(?: now)?"
    r"|i(?:'ve| have)? (?:already |just |now )*(?:finished|completed|done|did) (?P<d>.+)"
    r"|i(?:'ve| have)? (?:already |just |now )*"
    r"(?P<e>\w+(?:ed|t|ne|de|ew) .+)", re.I)
DID = re.compile(r"what (?:did|have) (?:you|we) (?:do|done|work(?:ed)? on) (?P<when>yesterday|today"
                 r"|this morning|this week|last week|(?:on |last )?(?:mon|tues|wednes|thurs|fri"
                 r"|satur|sun)day)", re.I)
IDID = re.compile(r"what did i (?:do|work on)(?: on)? (?P<when>(?:on |last )?(?:mon|tues|wednes"
                  r"|thurs|fri|satur|sun)day)", re.I)
LOG = r"(?:(?:project |lab )?(?:log|logbook|journal|lab book|diary))"
LOGGED = re.compile(
    rf"(?:what did i (?:log|write (?:in|down in) (?:my|the) {LOG})|(?:what(?:'s| is| was) in|show"
    rf"(?: me)?|read(?: me)?) (?:my|the) {LOG})(?: (?:from|for|of|on))? (?P<when>today|yesterday"
    r"|(?:on |last )?(?:mon|tues|wednes|thurs|fri|satur|sun)day)", re.I)
OPEN_LOG = re.compile(rf"open (?:my|the) {LOG}(?: file)?", re.I)
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
EMPTY = {"list": "Your list is clear.", "reminders": "No reminders are set.",
         "timers": "No timer is running.", "notes": "You have no notes yet.",
         "routines": "Nothing is scheduled, and you have no routines yet.",
         "memories": "You haven't told me anything to remember yet."}


def find(brain, text: str) -> Callable[[], str] | None:
    """What to do for a sentence about these things. None if it is about something else."""
    text = re.sub(r"^(?:so|and|ok|okay|hey|well) ", "", text.strip(" .!?"), flags=re.I)
    if NEXT.fullmatch(text):
        return lambda: _next(brain)
    if LEFT.fullmatch(text):
        return lambda: _time_left(brain)
    if TODAY.fullmatch(text):
        return lambda: day(brain, "tomorrow" in text.lower())
    if match := DID.fullmatch(text) or IDID.fullmatch(text):
        return _did(brain, match["when"].lower(), bool(IDID.fullmatch(text)))
    if match := LOGGED.fullmatch(text):
        return lambda: _logged(brain, match["when"].lower())
    if OPEN_LOG.fullmatch(text):
        return lambda: _open_log(brain)
    if match := KNOW.fullmatch(text):
        return lambda: _known(brain, match["about"] or match["of"] or "")
    if SHOW.fullmatch(text):
        kind = next(k for k, words in KIND.items() if words.search(text))
        return (lambda: _log(brain)) if kind == "log" else lambda: shown(brain, kind)
    if match := DROP.fullmatch(text):
        return _drop(brain, match)
    if match := FORGET.fullmatch(text):
        return _forget(brain, match["what"] or match["not"])
    if match := DONE.fullmatch(text):
        return _done(brain, next(v for v in match.groupdict().values() if v),
                     bool(match["c"] or match["e"]))
    return None


# Looking


def rows(brain, kind: str) -> list[tuple[int, str]]:
    """Everything of one kind: its number, and how it is said."""
    mine = brain.companion
    if kind == "list":
        return [(n, t) for n, t, _ in mine.todos()]
    if kind in ("reminders", "timers"):
        return [(n, t if kind == "timers" else f"{t}, {said(datetime.fromtimestamp(at))}")
                for n, at, t in mine.reminders() if _is_timer(t) == (kind == "timers")]
    if kind == "notes":
        return [(n, t) for n, t, _ in mine.notes()]
    if kind == "memories":
        return brain.memory.facts()
    return [(n, f"{request}, at {at}") for n, at, _, request in brain.store.rows(
        "SELECT id, at, days, request FROM jobs ORDER BY at")]


def _is_timer(text: str) -> bool:
    return bool(re.fullmatch(r"Your .+ timer is done\.", text))


def shown(brain, kind: str) -> str:
    if kind == "list":
        return brain.companion.describe_todos()
    if kind == "timers":
        return _time_left(brain)
    if kind == "routines":
        jobs, names = brain.schedule.describe(), brain.routine_names()
        parts = [] if jobs.startswith("Nothing") else [jobs]
        if names:
            parts.append("Routines you can start by name: " + ", ".join(names) + ".")
        return "\n".join(parts) or EMPTY[kind]
    found = rows(brain, kind)
    if kind == "notes":
        found = [(n, f"{t} ({datetime.fromtimestamp(at):%d %b})")
                 for n, t, at in brain.companion.notes(limit=12)]
    if kind == "reminders":
        found += [(n, f"{t.removeprefix('Your ').removesuffix(' is done.')}, "
                      f"{_length_left(at)} left") for n, at, t in brain.companion.reminders()
                  if _is_timer(t)]
    return "\n".join(f"- {text}" for _, text in found) or EMPTY[kind]


def _length_left(at: float) -> str:
    seconds = max(0, round(at - datetime.now().timestamp()))
    if seconds < 90:
        return f"{seconds} seconds"
    minutes = round(seconds / 60)
    return f"{minutes} minutes" if minutes < 90 else f"{minutes // 60} h {minutes % 60} min"


def _time_left(brain) -> str:
    left = [(at, text) for _, at, text in brain.companion.reminders() if _is_timer(text)]
    if len(left) == 1:
        return f"{_length_left(left[0][0])} left."
    return "\n".join(f"- {text.removeprefix('Your ').removesuffix(' is done.')}: "
                     f"{_length_left(at)} left" for at, text in left) or EMPTY["timers"]


def _next(brain) -> str:
    found = rows(brain, "reminders")
    return f"{found[0][1]}." if found else EMPTY["reminders"]


def day(brain, tomorrow: bool = False) -> str:
    """What is on for a day: what has a time first, then what has none."""
    date = (datetime.now() + timedelta(days=tomorrow)).date()
    name = "tomorrow" if tomorrow else "today"
    timed, late, open_ones = [], [], []
    for _, at, text in brain.companion.reminders():
        when = datetime.fromtimestamp(at)
        if when.date() == date and not _is_timer(text):
            timed.append((when, text))
    for _, text, due in brain.companion.todos():
        when = datetime.fromtimestamp(due) if due else None
        if when and when < datetime.now():
            late.append(text)
        elif when and when.date() == date:
            timed.append((when, text))
        elif not when:
            open_ones.append(text)
    for _, at, days, request in brain.store.rows("SELECT id, at, days, request FROM jobs"):
        when = datetime.combine(date, datetime.strptime(at, "%H:%M").time())
        if DAYS[date.weekday()][:3] in days.split(",") and when > datetime.now():
            timed.append((when, f"I'll do this for you: {request}"))
    out = [f"- {when:%H:%M} {text}" for when, text in sorted(timed)]
    out += [f"- {text} (overdue)" for text in late]
    if open_ones:
        out.append(("Also on your list: " if out else "On your list: ") + ", ".join(open_ones[:8])
                   + (f" and {len(open_ones) - 8} more." if len(open_ones) > 8 else "."))
    return "\n".join(out) or f"Nothing is planned for {name}."


def _known(brain, about: str) -> str:
    about = re.sub(r"^(?:my|the) ", "", about.strip().lower())
    facts = [text for _, text in brain.memory.facts()]
    if about not in ("", "me", "myself", "us"):
        facts = [f for f in facts if _stems(about) & _stems(f)]
        links = brain.links.describe(about) if brain.links.known(about) else ""
        return "\n".join([*(f"- {f}" for f in facts), *([links] if links else [])]) or (
            f"I don't know anything about {about} yet.")
    return "\n".join(f"- {f}" for f in facts) or EMPTY["memories"]


def _lab(brain) -> str:
    return brain.project("").folder.name if brain.projects else "Lab"


def _logged(brain, when: str) -> str:
    day, name = datetime.now(), _lab(brain)
    if when != "today":
        word = when.split()[-1]
        day -= timedelta(days=1 if word == "yesterday" else (
            day.weekday() - DAYS.index(word)) % 7 or 7)
    return brain.journal.day(name, day) or f"Nothing is in the {name} journal for {when}."


def _open_log(brain) -> str:
    path = brain.journal.path(_lab(brain))
    if not path.exists():
        return "The journal is empty. Say \"log\" and what you did to start it."
    brain.open_there(path)
    return "Here is your journal."


def _log(brain) -> str:
    name = _lab(brain)
    written = brain.journal.read(name).strip()
    if not written:
        return f"The {name} log is empty. Say \"log\" and what you did to start it."
    lines = [re.sub(r"[*#]+ ?", "", line).strip() for line in written.splitlines()]
    return "\n".join(line for line in lines if line)[-1500:]


def _did(brain, when: str, mine: bool) -> Callable[[], str]:
    now = datetime.now()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = now
    word = when.split()[-1]
    if when == "yesterday":
        start, end = start - timedelta(days=1), start
    elif word in DAYS:
        back = (now.weekday() - DAYS.index(word)) % 7 or 7
        start = start - timedelta(days=back)
        end = start + timedelta(days=1)
        if mine:
            return lambda: brain.day_recap(back)
    elif word == "week":
        start -= timedelta(days=now.weekday() + 7 * (when == "last week"))
        end = start + timedelta(days=7)

    def job() -> str:
        found = brain.store.rows("SELECT request, time FROM history WHERE time>=? AND time<? "
                                 "ORDER BY id", start.timestamp(), end.timestamp())
        lines = [f"- {datetime.fromtimestamp(at):{'%a ' if word == 'week' else ''}%H:%M} "
                 f"{' '.join(asked.split())[:90]}" for asked, at in found]
        more = [f"{len(lines) - 12} earlier ones, then:"] if len(lines) > 12 else []
        return "\n".join(more + lines[-12:]) or "Nothing is recorded for that time."
    return job


# Changing


def _stems(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {re.sub(r"(?:ing|ed|es|s|e|t)$", "", w)[:6] if len(w) > 3 else w for w in words} - {
        "the", "a", "an", "my", "to", "that", "is", "i", "of", "for", "it", "and", "in", "on"}


def _fitting(found: list[tuple[int, str]], said_words: str) -> list[tuple[int, str]]:
    wanted = _stems(said_words)
    scored = [(len(wanted & _stems(text)), (n, text)) for n, text in found]
    most = max((s for s, _ in scored), default=0)
    return [row for s, row in scored if s == most and s >= max(1, len(wanted) * 0.6)]


TABLE = {"list": "todos", "reminders": "reminders", "timers": "reminders", "notes": "notes",
         "routines": "jobs", "memories": "facts"}
ONE = {"list": "to-do", "reminders": "reminder", "timers": "timer", "notes": "note",
       "routines": "scheduled task", "memories": "memory"}


def _remove(brain, kind: str, gone: list[tuple[int, str]]) -> str:
    for number, _ in gone:
        brain.store.run(f"DELETE FROM {TABLE[kind]} WHERE id=?", number)
    return f"Removed: {gone[0][1]}." if len(gone) == 1 else f"Removed all {len(gone)}."


def _drop(brain, match) -> Callable[[], str] | None:
    word = match["kind"].lower()
    kind = next(k for k, words in KEPT.items() if re.fullmatch(words, word))
    which = match["which"] or match["before"] or ""
    if kind == "log" or kind == "list" and word == "list" and which or re.search(
            r"\b(?:from|in|on|into|off|of)$", match["before"] or "", re.I):
        return None  # "delete the parts list" and "remove hello from notes" are about files
    everything = bool(match["every"]) or not which and not match["last"] and (
        word.endswith("s") or kind == "list")

    def job() -> str:
        found = rows(brain, kind)
        if not found:
            return EMPTY[kind]
        if match["last"]:
            by_time = kind in ("reminders", "timers", "routines") or match["last"][:4] == "next"
            return _remove(brain, kind, [found[0] if by_time or kind == "notes" else found[-1]])
        if which:
            fits = _fitting(found, which)
            if not fits:
                return f"There is no {ONE[kind]} like that. These are there:\n{shown(brain, kind)}"
            if len(fits) > 1:
                name = brain.choose(f"Which {ONE[kind]}?", [text for _, text in fits])
                fits = [row for row in fits if row[1] == name][:1]
            return _remove(brain, kind, fits)
        if len(found) == 1:
            return _remove(brain, kind, found)
        if not everything:
            name = brain.choose(f"Which {ONE[kind]}?", [text for _, text in found])
            return _remove(brain, kind, [row for row in found if row[1] == name][:1])
        listed = "\n".join(text for _, text in found[:12])
        title = f"Delete all {len(found)} {ONE[kind]}s?".replace("ys?", "ies?")
        if not brain.approve(Approval(title, listed, careful=True)):
            return "All right, they stay."
        return _remove(brain, kind, found)
    return job


def _forget(brain, what: str) -> Callable[[], str] | None:
    """Only if something like it is remembered. "Forget it" means something else."""
    fits = _fitting(brain.memory.facts(), what) if len(_stems(what)) > 0 else []
    if not fits or what.lower() in ("it", "that", "this", "me"):
        return None

    def job() -> str:
        chosen = fits
        if len(fits) > 1:
            name = brain.choose("Which one?", [text for _, text in fits])
            chosen = [row for row in fits if row[1] == name][:1]
        return "Forgotten: " + _remove(brain, "memories", chosen).removeprefix("Removed: ")
    return job


def _done(brain, what: str, loosely: bool) -> Callable[[], str] | None:
    """Tick something off, if it is on the list. "I ordered the propellers" is "order propellers",
    but only if every word of what is on the list was said."""
    todos = rows(brain, "list")
    heard = _stems(what)
    fits = [row for row in todos if _stems(row[1]) and _stems(row[1]) <= heard] if loosely else (
        _fitting(todos, what))
    if len(fits) != 1:
        return None
    return lambda: brain.companion.finish_todo(str(fits[0][0]))
