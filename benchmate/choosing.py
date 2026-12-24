"""When something the user said can mean several things, Benchmate asks which one.

A Choice waits for the user, as an approval does. It can be answered with a click, by voice
("Kumar", "the second one") or by typing.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from difflib import SequenceMatcher

LEFT = "Okay, I left it."
ORDER = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")
COUNT = ("one", "two", "three", "four", "five", "six", "seven", "eight")
FILLER = re.compile(r"\b(the|one|number|option|choice|please|i mean|i meant|it'?s|its|that|with"
                    r"|from|in|a|an|my|and|folder|file|no)\b")
MOST = 8  # more than this is a list to read, not a question


@dataclass(frozen=True)
class Option:
    label: str
    detail: str = ""  # tells two with the same name apart


class Choice:
    """A question with options, or an open one if there are none."""

    def __init__(self, title: str, options: list[Option], task_id: int, remember: bool = False):
        self.title, self.options, self.task_id = title, options, task_id
        self.remember = remember  # offer to always mean this one
        self.answered = threading.Event()
        self.picked: int | None = None
        self.text = ""
        self.always = False
        self.nobody = False  # there is no screen to ask on

    def pick(self, number: int, always: bool = False) -> None:
        if 0 <= number < len(self.options):
            self.picked, self.always = number, bool(always and self.remember)
            self.answered.set()

    def say(self, text: str) -> bool:
        """An answer in words. False if it does not settle the question."""
        if self.options:
            found = which(text, self.options)
            if found is None:
                return False
            self.picked = found
        else:
            self.text = text.strip()
        self.answered.set()
        return True

    def answer(self, approved: bool, always: bool = False) -> None:
        """Only for "none of these", so that every open question can be closed in the same way."""
        self.answered.set()

    @property
    def spoken(self) -> str:
        if not self.options:
            return self.title
        if len(self.options) > 4:
            return f"{self.title} I found {len(self.options)}. They are on the screen."
        same = len({o.label for o in self.options}) < len(self.options)
        names = [o.detail if same and o.detail else o.label for o in self.options]
        return f"{self.title} " + " ".join(
            f"{COUNT[i].capitalize()}, {name}." for i, name in enumerate(names))


def named(person: str) -> str:
    """A name as it is written, also if it was typed in small letters."""
    return " ".join(w[:1].upper() + w[1:] for w in person.split())


def which(text: str, options: list[Option]) -> int | None:
    """The option an answer means, or None if it fits none or more than one."""
    said = _plain(text)
    exact = [i for i, o in enumerate(options) if _plain(o.label) == said]
    if len(exact) == 1:
        return exact[0]
    for i in range(len(options)):
        if re.fullmatch(rf"(?:(?:no )?(?:the|number|option|choice|take|use) )*"
                        rf"(?:{ORDER[i % 8]}|{COUNT[i % 8]}|{i + 1})(?: one| option)?(?: please)?",
                        said):
            return i
    if re.fullmatch(r"(?:the )?last(?: one)?", said):
        return len(options) - 1
    words = set(FILLER.sub(" ", said).split())
    if not words:
        return None
    for part in (lambda o: o.label, lambda o: f"{o.label} {o.detail}"):
        fits = [i for i, o in enumerate(options) if words <= set(_plain(part(o)).split())]
        if len(fits) == 1:
            return fits[0]
    if fits:
        return None
    # Heard not quite right: compare with what sets each option apart from the others
    shared = set.intersection(*(set(_plain(f"{o.label} {o.detail}").split()) for o in options))
    rest = " ".join(w for w in said.split() if w in words - shared) or said
    scored = sorted(((max((SequenceMatcher(None, rest, w).ratio() for w in _own(o, shared)),
                          default=0), i) for i, o in enumerate(options)), reverse=True)
    if scored[0][0] >= 0.72 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.12):
        return scored[0][1]
    return None


def _own(option: Option, shared: set[str]) -> list[str]:
    words = [w for w in _plain(f"{option.label} {option.detail}").split() if w not in shared]
    return [*words, " ".join(words)]


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower().replace("_", " ")))
