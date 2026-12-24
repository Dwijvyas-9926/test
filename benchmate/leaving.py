"""What leaves the laptop: what can, with the settings as they are, and what did."""

from __future__ import annotations

import contextlib
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from .config import Config

KEEP_DAYS = 14
MOST = 200  # pieces remembered for a day


class Leaving:
    def __init__(self, file: Path):
        self.file = file
        self.days: dict[str, dict] = {}
        with contextlib.suppress(OSError, ValueError):
            self.days = json.loads(file.read_text(encoding="utf-8"))

    def note(self, to: str, what: str, letters: int) -> None:
        """to: who got it. what: in a few words, never the text itself."""
        today = self.days.setdefault(f"{datetime.now():%Y-%m-%d}", {})
        one = today.setdefault(to, {"letters": 0, "what": []})
        one["letters"] += letters
        if what not in one["what"] and len(one["what"]) < MOST:
            one["what"].append(what)
        for old in sorted(self.days)[:-KEEP_DAYS]:
            del self.days[old]
        with contextlib.suppress(OSError):  # no disk space
            self.file.write_text(json.dumps(self.days, ensure_ascii=False), encoding="utf-8")

    def today(self) -> str:
        there = self.days.get(f"{datetime.now():%Y-%m-%d}")
        if not there:
            return "Today I have sent nothing to an AI on the internet."
        lines = []
        for to, one in there.items():
            lines.append(f"Today {to} got {one['letters']:,} letters of text:")
            lines += [f"- {what}" for what in one["what"][-12:]]
            if len(one["what"]) > 12:
                lines.append(f"- and {len(one['what']) - 12} more")
        return "\n".join(lines)


def host(config: Config) -> str:
    """The AI's name for the user, or nothing if it runs on the laptop."""
    if config.is_local and urlsplit(config.base_url).hostname in ("localhost", "127.0.0.1"):
        return ""
    names = {"groq": "Groq", "openrouter": "OpenRouter", "claude": "Anthropic"}
    return names.get(config.provider) or urlsplit(config.base_url).hostname or "the AI"


def rules(config: Config) -> list[tuple[str, str]]:
    """Each kind of thing, and where it goes with these settings."""
    ai = host(config)
    found = [
        ("Your voice", "Stays here. It is turned into text on this laptop and the sound is not "
                       "kept."),
        ("Pictures of the screen", "Stay here. Text in them is read on this laptop."),
    ]
    if ai:
        found += [
            ("What you ask", f"Goes to {ai}, except for instant commands."),
            ("Files, mail and web pages", f"The text I read to answer you goes to {ai}. Files I "
                                          "don't need are never sent."),
            ("The window I work in", f"Its buttons and text go to {ai} while I work in it."),
        ]
    else:
        found.append(("What you ask, files and windows", "Stay here. The AI runs on this laptop."))
    if config.web:
        found.append(("Web searches", "The words I search for go to DuckDuckGo, Brave or Bing, and "
                                      "a page I open sees a normal visit."))
        found.append(("Weather", "Only when you ask: the name of the town goes to Open-Meteo."))
    if config.email_address:
        found.append(("Email", "Only to and from your own mail server."))
    found.append(("Messages", "Only what you approve with a click, to the person shown."))
    found.append(("Updates", "Once a day I ask GitHub if there is a newer version. Nothing about "
                             "you goes along."))
    found.append(("Passwords and keys", "In the Windows password store, never in a file."))
    return found


def describe(config: Config, leaving: Leaving) -> str:
    return "\n".join(f"{what}: {where}" for what, where in rules(config)) + "\n\n" + leaving.today()
