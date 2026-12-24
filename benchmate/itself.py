"""Questions about Benchmate itself. An AI would make these answers up, so they are fixed."""

from __future__ import annotations

import re
from collections.abc import Callable

from . import __version__, helping, rules, update

OWN = r"(?:benchmate|jarvis|yourself|the app|the program|this app|the assistant)"
ASKED: list[tuple[str, str]] = [
    ("who", r"(?:who|what) are you|what(?:'s| is) your name|introduce yourself|tell me about"
            r" yourself|are you (?:an? )?(?:ai|robot|human|jarvis|benchmate)"),
    ("version", r"(?:what|which)(?: version (?:are you|is this|do i have|of (?:you|benchmate) is "
                r"this)|'s your version| is your version)|your version|version"),
    ("update", rf"(?:is there|do you have|are there) (?:an? |any )?(?:new )?(?:updates?|versions?)"
               rf"(?: (?:for|of) (?:you|{OWN}))?|(?:check|look) for (?:an? |new )?updates?"
               rf"|update (?:{OWN})|are you up to date|do you need an update"),
    ("pause", rf"(?:stop|quit|pause) listening(?: to me)?|don't listen(?: to me)?|mute (?:{OWN}|"
              r"the mic|the microphone|my mic|my microphone)|(?:turn|switch) (?:the |your |my )?"
              r"(?:mic|microphone) off|(?:turn|switch) off (?:the |your |my )?(?:mic|microphone)"
              r"|pause the (?:mic|microphone)"),
    ("settings", rf"(?:open|show)(?: me)? (?:your|{OWN}(?:'s)?|the benchmate) settings"
                 r"|(?:where are|change) your settings"),
    ("page", r"(?:open|show)(?: me)? (?:the |your )?(?P<page>help|memory|routines|today)"
             r"(?: page)?"),
    ("voice", r"how (?:do|can) i (?:change|set) (?:your|the) (?:voice|speed)"),
    ("wake", r"how (?:do|can|should) i (?:call|wake) you(?: up)?|what(?:'s| is) (?:your |the )?wake"
             r" (?:word|phrase)|(?:what|which)(?:'s| is) (?:your |the )?(?:keyboard )?shortcut"),
    ("can", r"what (?:can|could) (?:you|i) (?:do|say|ask)(?: you)? (?:with|in|for|about|on) "
            r"(?P<topic>.+)|help(?: me)? (?:with|on|about) (?P<help>[\w ]{2,20})"),
]


def find(brain, text: str) -> Callable[[], str] | None:
    for name, pattern in ASKED:
        match = re.fullmatch(pattern, text, re.I)
        if not match:
            continue
        if name == "can":
            found = helping.about(match["topic"] or match["help"])
            return (lambda: found) if found else None
        if name == "page":
            return lambda: _open(brain, match["page"].lower())
        return {"who": lambda: _who(brain), "version": lambda: f"Benchmate {__version__}.",
                "update": lambda: _update(brain), "pause": lambda: _pause(brain),
                "settings": lambda: _open(brain, "settings"), "voice": lambda: _voices(brain),
                "wake": lambda: _wake(brain)}[name]
    return None


def _called(brain) -> str:
    wake = brain.config.wake_words[0] if brain.config.wake_words else ""
    return wake.title()


def _who(brain) -> str:
    name = re.sub(r"^(?:hey|hi|ok|okay|hello) ", "", _called(brain), flags=re.I)
    own = f"I'm Benchmate, and I listen to {name}" if name and name != "Benchmate" else (
        "I'm Benchmate")
    return (f"{own}. I'm your engineering companion on this laptop: I work your programs and "
            "files, design boxes, check boards and prints, do the sums, and keep track of your "
            "projects. Ask \"what can you do\", or open Help.")


def _update(brain) -> str:
    if rules.off("updates"):
        return f"This is version {__version__}. Your company looks after updates."
    brain.step("asking GitHub")
    try:
        found = update.newest()
    except OSError:
        return f"This is version {__version__}. I can't reach GitHub to look for a newer one."
    if not found:
        return f"This is version {__version__}, the newest."
    brain.emit("update", 0, found)
    return f"Version {found} is ready. Click \"Update to {found}\" at the bottom left."


def _pause(brain) -> str:
    if not brain.pause_listening:
        return "I'm not listening. The voice is off."
    brain.pause_listening()
    keys = brain.config.hotkey
    return ("The microphone is paused. Click \"Resume\" in the window"
            + (f" or press {keys.replace('+', ' + ').title()}" if keys else "") + " to go on.")


def _open(brain, page: str) -> str:
    brain.emit("page", 0, page)
    return "Here it is."


def _voices(brain) -> str:
    from .voice import VOICES
    names = [name for name in VOICES if name != brain.config.voice_name]
    return (f"I'm {brain.config.voice_name} now. Say \"change your voice to {names[0]}\". There "
            f"are also {', '.join(names[1:-1])} and {names[-1]}. For the speed, say \"speak "
            "faster\" or \"speak slower\".")


def _wake(brain) -> str:
    keys = brain.config.hotkey
    said = f"Say \"{_called(brain)}\"" if _called(brain) else "Click \"Talk\""
    return said + (f", or press {keys.replace('+', ' + ').title()}" if keys else "") + "."
