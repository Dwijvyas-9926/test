"""Tell me when it's done: watches a program, a download or a file so the user does not have to."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path

DONE = re.compile(
    r"\b(100 ?%|completed?|done|finished|success(?:ful(?:ly)?)?|slic(?:ing|ed) complete"
    r"|done (?:uploading|compiling)|hard resetting|build succeeded)\b", re.I)
BAD = re.compile(r"\b(failed|error|aborted|cancell?ed|not enough|timed out)\b", re.I)
PERCENT = re.compile(r"\b(\d{1,3})(?:\.\d+)? ?%")
UNFINISHED = {".crdownload", ".part", ".partial", ".download", ".opdownload"}


def downloads(folders: list[Path]) -> set[Path]:
    return {p for f in folders if f.is_dir() for p in f.iterdir()
            if p.suffix.lower() in UNFINISHED}


class Watch:
    """Decides from what a window says, looked at every few seconds, whether its job is over."""

    def __init__(self, text: str):
        self.before = self._lines(text)
        self.percent = self._percent(text)
        self.changes = self.missing = 0
        self.last, self.last_change = text, time.time()

    @staticmethod
    def _lines(text: str) -> set[str]:
        return {" ".join(line.split()) for line in text.splitlines() if line.strip()}

    @staticmethod
    def _percent(text: str) -> int | None:
        found = [int(p) for p in PERCENT.findall(text) if int(p) < 100]
        return max(found) if found else None

    def look(self, text: str | None) -> str:
        """'' while it is still going, otherwise what happened."""
        if text is None:
            return "The window closed."
        if not text.strip():  # minimised, so there is nothing to see right now
            return ""
        if text != self.last:
            self.changes += 1
            self.last, self.last_change = text, time.time()
        for line in self._lines(text) - self.before:
            if BAD.search(line) and not re.search(r"\b0 errors?\b", line, re.I):
                return f"It stopped with a problem: {line[:160]}"
        for line in self._lines(text) - self.before:
            if DONE.search(line):
                return f"It's done: {line[:160]}"
        now = self._percent(text)
        self.missing = self.missing + 1 if self.percent is not None and now is None else 0
        if self.missing >= 3:
            return "The progress is gone, so it looks finished."
        self.percent = now if now is not None else self.percent
        if self.percent is None and self.changes >= 3 and time.time() - self.last_change > 90:
            return "Nothing has moved for a minute and a half, so it looks finished."
        return ""


def wait(look: Callable[[], str], closing, every: float = 3, hours: float = 8) -> str:
    end = time.time() + hours * 3600
    while time.time() < end and not closing.wait(every):
        if result := look():
            return result
    return ""
