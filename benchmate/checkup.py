"""What "test yourself" does: tries every part on this laptop and says what needs attention.

Nothing is sent, no program is changed, and the clipboard is put back.
"""

from __future__ import annotations

import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import TYPE_CHECKING

from . import clips, models, seeing, stopping, system
from .tools import ToolError, best_match
from .web import WebError

if TYPE_CHECKING:
    from .brain import Brain

PROGRAMS = ("WhatsApp", "Autodesk Fusion", "Bambu Studio", "Arduino IDE", "Claude")


class Skipped(Exception):
    """Not set up, which is fine."""


def _files(brain: Brain) -> str:
    missing = [r for r in brain.policy.roots if not r.is_dir()]
    if missing:
        raise ToolError(f"{missing[0]} is gone. Change the folders in Settings.")
    file = brain.config.output_dir / "check.txt"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("ok", encoding="utf-8")
    file.unlink()
    return f"{len(brain.policy.roots)} folders"


def _hearing(brain: Brain) -> str:
    if not models.ready():
        raise ToolError("The voice is not installed. Get it in Settings.")
    import numpy
    import sounddevice

    device = sounddevice.query_devices(kind="input")["name"]
    sound = sounddevice.rec(16000, samplerate=16000, channels=1, dtype="float32")
    sounddevice.wait()
    if float(numpy.abs(sound).max()) < 1e-5:
        raise ToolError(f"{device} gives only silence. Check that it is not muted, and that "
                        "Windows Settings > Privacy > Microphone lets desktop apps use it.")
    return device


def _speaking(brain: Brain) -> str:
    import sounddevice

    return sounddevice.query_devices(kind="output")["name"]


def _thinking(brain: Brain) -> str:
    began = time.time()
    brain._client().ask("Say hello in three words.")
    took = time.time() - began
    if brain.config.is_local:  # the question pushed out what it had read, so read that again
        brain._client().warm_for = None
        threading.Thread(target=brain.warm_up, daemon=True).start()
    return f"{brain.config.provider} answered in {took:.1f} s"


def _web(brain: Brain) -> str:
    """A real search, because one single site may turn a program away and the rest still works."""
    try:
        return f"online, and a search found {len(brain.web.search('weather today'))} pages"
    except WebError as error:
        try:
            urllib.request.urlopen("https://www.wikipedia.org", timeout=8).close()
        except urllib.error.HTTPError:
            pass  # it said no, but it answered
        except OSError:
            raise ToolError("no connection. Check the Wi-Fi.") from error
        raise ToolError("online, but no search engine answered. Try again in a minute.") from error


def _windows(brain: Brain) -> str:
    return f"{len(system.windows_open())} open windows seen"


def _clipboard(brain: Brain) -> str:
    before = str(clips.read())
    with clips.borrowed("benchmate check"):
        if clips.read().text != "benchmate check":
            raise ToolError("Another program changes the clipboard.")
    if str(clips.read()) != before:
        raise ToolError("It did not come back as it was.")
    return "borrowed and put back"


def _reading(brain: Brain) -> str:
    from PIL import Image, ImageDraw, ImageFont

    picture = Image.new("RGB", (420, 90), "white")
    ImageDraw.Draw(picture).text((20, 20), "Benchmate 2300", "black", ImageFont.load_default(40))
    if "2300" not in " ".join(text for text, _ in seeing.read(picture)):
        raise ToolError("Text in pictures is not read. Add English under Windows Settings > "
                        "Language, with its text recognition.")
    return "reads text in pictures"


def _email(brain: Brain) -> str:
    if not brain.config.email_address:
        raise Skipped("not set up, see Settings")
    return f"{len(brain.mail.unread(days=1))} unread since yesterday"


CHECKS: list[tuple[str, Callable]] = [
    ("Files", _files), ("Hearing", _hearing), ("Speaking", _speaking), ("Thinking", _thinking),
    ("Internet", _web), ("Windows", _windows), ("Clipboard", _clipboard),
    ("Text on screen", _reading), ("Email", _email),
]


def run(brain: Brain) -> str:
    good, bad, off = [], [], []
    for name, check in CHECKS:
        brain.step(f"testing {name.lower()}")
        stopping.check()
        try:
            good.append(f"{name}: {check(brain)}")
        except Skipped as why:
            off.append(f"{name}: {why}")
        except Exception as error:  # the report is the point, whatever breaks
            bad.append(f"{name}: {error or type(error).__name__}")
    try:
        apps = brain.toolbox.apps()
        found = []
        for name in PROGRAMS:
            try:
                found.append(best_match(name, apps)["Name"])
            except ToolError:
                off.append(f"{name}: not installed")
        good.append(f"Programs: {', '.join(found) or 'none of the usual ones'}")
    except Exception as error:
        bad.append(f"Programs: {error}")
    head = "Everything works." if not bad else (
        "One part needs attention." if len(bad) == 1 else f"{len(bad)} parts need attention.")
    for title, lines in (("Needs attention", bad), ("Works", good), ("Not in use", off)):
        if lines:
            head += f"\n\n{title}\n" + "\n".join(f"- {line}" for line in lines)
    return head
