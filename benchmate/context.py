"""What was just done, so that a request can lean on it: "send it to Ravi", "do the same with the
budget", "continue", "what did you just do". Kept with the history, so it survives a restart."""

from __future__ import annotations

import re
import time
from datetime import datetime

from .store import Store

# Words that point back at something. Without one, the AI is not told what happened before.
POINTS_BACK = re.compile(
    r"\b(?:it|its|that|this|these|those|them|they|him|her|same|again|also|too|as well|instead"
    r"|continue|finish|go on|carry on|before|earlier|previous(?:ly)?|last|just|other|another one"
    r"|the (?:file|document|doc|report|sheet|spreadsheet|presentation|slides|pdf|picture|photo"
    r"|screenshot|folder|message|answer|result|page|text|design|model))\b", re.I)
PRIVATE = re.compile(r"\b(?:message|msg|whats ?app|text|tell|reply|e-?mails?|mail|inbox|password"
                     r"|pin|bank|cop(?:y|ied)|paste|clipboard)\b", re.I)
FAILED = "Not done: "
ABOUT_ITSELF = ("You asked \"", "These were the last ones:", "Nothing right now.", "Nothing yet.",
                "You are in ")  # answers about what was done are not one more thing that was done


class Context:
    def __init__(self, store: Store):
        self.store = store

    def lately(self, count: int = 3, seconds: float = 1800) -> list[tuple[str, str, float]]:
        """(request, reply, time) of the last requests, the oldest first."""
        rows = self.store.rows(
            "SELECT request, reply, time FROM history WHERE time>=? ORDER BY id DESC LIMIT 60",
            time.time() - seconds)
        return [r for r in rows if not r[1].startswith(ABOUT_ITSELF)][:count][::-1]

    def for_ai(self, request: str, private: bool = True) -> list[str]:
        """The last requests and what came of them, if this one points back at something.
        private: messages, mail and copied text may be told too."""
        if not POINTS_BACK.search(request):
            return []
        rows = [r for r in self.lately() if private or not PRIVATE.search(r[0])]
        if not rows:
            return []
        said = [f"at {datetime.fromtimestamp(at):%H:%M} they asked \"{_short(asked, 120)}\" "
                f"and the result was \"{_short(reply, 200)}\"" for asked, reply, at in rows]
        return ["Just before this, " + "; then ".join(said)]

    def last(self) -> str:
        """The answer to "what did you just do"."""
        rows = self.lately(1, 30 * 86400)
        if not rows:
            return "Nothing yet."
        asked, reply, at = rows[0]
        when = "" if time.time() - at < 3600 else f"{_when(at)}: "
        return f"{when}You asked \"{_short(asked, 100)}\". {_short(reply, 300)}"

    def today(self, count: int = 8) -> str:
        """The answer to "what have you done"."""
        start = datetime.now().replace(hour=0, minute=0, second=0).timestamp()
        rows = self.lately(count, time.time() - start) or self.lately(count, 30 * 86400)
        if not rows:
            return "Nothing yet."
        return "\n".join(["These were the last ones:"] + [
            f"- {_when(at)}, {_short(asked, 80)}"
            + (" (not done)" if reply.startswith(FAILED) else "") for asked, reply, at in rows])


def _short(text: str, most: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + "..."


def _when(at: float) -> str:
    then = datetime.fromtimestamp(at)
    return f"{then:%H:%M}" if then.date() == datetime.now().date() else f"{then:%A %H:%M}"
