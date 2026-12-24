"""One thing, done once at a later time: "shut down at 11 pm", "mute the sound in 20 minutes"."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime

from .companion import DO, parse_when, said
from .tools import Approval

# What can wait. Words to write, look up or send are not here: a time in them belongs to them.
ORDERS = re.compile(
    r"(?:open|close|shut|restart|reboot|sleep|hibernate|put|lock|mute|unmute|turn|switch|play"
    r"|pause|stop|resume|dim|run|start|go to sleep|make it|set (?:the )?(?:volume|brightness)"
    r"|volume|brightness|dark mode|light mode|next song)\b", re.I)
NOT = re.compile(r"\b(?:timer|alarm|remind\w*|stopwatch|meeting|search|google|type|write|send|say"
                 r"|saying|every|message|mail|e-?mail|calendar|call|schedule|laps?)\b", re.I)
TIMER = re.compile(r"(?:set|start|put on|turn on) (?:a |the )?(?P<what>sleep|shut ?down) ?timer"
                   r" (?:for|in|to|of) (?P<when>.+)", re.I)
POWER = re.compile(r"(?P<off>shut ?down|turn off|power off|switch off)|(?P<again>restart|reboot)"
                   r"|(?P<sleep>sleep|hibernate|go to sleep|put .+ to sleep)", re.I)
LAPTOP = r"(?: (?:the |my |this )?(?:laptop|computer|pc|system|machine))?"
CALLED = {"shut down": "shut down the laptop", "restart": "restart the laptop",
          "sleep": "put the laptop to sleep"}


def split(text: str, now: datetime | None = None) -> tuple[datetime, str] | None:
    """The time and the rest. The time has to stand at the very beginning or the very end."""
    words = text.replace(",", " ").split()
    for size in range(min(8, len(words) - 1), 1, -1):
        for when, what in ((words[-size:], words[:-size]), (words[:size], words[size:])):
            if when[0].lower() not in ("in", "after", "at", "tonight", "tomorrow", "on"):
                continue
            found = parse_when(" ".join(when), now)
            if found and not found[1].strip(" ."):
                return found[0], " ".join(what)
    return None


def find(brain, text: str, known: Callable) -> Callable[[], str] | None:
    """known: finds out whether something is a command. Anything else is left to the AI."""
    if m := TIMER.fullmatch(text):
        when = parse_when(f"in {m['when']}")
        what = "sleep" if m["what"].lower() == "sleep" else "shut down"
        return (lambda: _plan(brain, when[0], what)) if when and not when[1].strip(" .") else None
    if not re.search(r"\d|\ban?\b|\bnoon\b|\bmidnight\b|\bhalf\b", text) or NOT.search(text):
        return None
    if not (found := split(text)):
        return None
    when, what = found
    if not ORDERS.match(what):
        return None
    if power := power_of(what):
        return lambda: _plan(brain, when, power)
    return (lambda: _plan(brain, when, what)) if known(brain, what) else None


def power_of(what: str) -> str:
    match = re.fullmatch(POWER.pattern.replace("|(?P", LAPTOP + "|(?P") + LAPTOP, what, re.I)
    return "" if not match else "shut down" if match["off"] else "restart" if match["again"] else (
        "sleep")


def _plan(brain, when: datetime, what: str) -> str:
    name = CALLED.get(what, what)
    if what in ("shut down", "restart") and not brain.approve(Approval(
            f"{name[:1].upper()}{name[1:]} {said(when)}?",
            "I tell you a minute before. Programs with unsaved work may ask you to save it, or "
            "lose it.", always_ask=True)):
        return "All right, it stays on."
    brain.store.run("INSERT INTO reminders(at, text) VALUES (?,?)", when.timestamp(), DO + what)
    stop = "stay awake" if what == "sleep" else "cancel shutdown" if what in CALLED else (
        f"cancel the reminder to {' '.join(what.split()[:2])}")
    return f"I'll {name} {said(when)}. Say \"{stop}\" to stop it."


def cancel(brain) -> list[str]:
    """Nothing planned about the laptop itself happens any more. Returns what it was."""
    gone = [(n, text.removeprefix(DO)) for n, _, text in brain.companion.reminders()
            if text.startswith(DO) and text.removeprefix(DO) in CALLED]
    for number, _ in gone:
        brain.companion.cancel_reminder(number)
    return [what for _, what in gone]
