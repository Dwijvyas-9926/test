"""From "how do I connect an MPU6050 to an ESP32" to a sketch on the board that tries it."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from ..tools import ToolError
from . import firmware, testsketch, wiring
from .spoken import normal
from .wiring import Wiring

if TYPE_CHECKING:
    from .bench import Bench

RECENT = 1800  # seconds in which "draw it" means the wiring
BASIS = "Basis: the usual pins of this board and its parts. Check the print on yours."
IN_THE_IDE = {"Arduino Uno": "uno", "Arduino Nano": "nano", "Arduino Mega": "mega",
              "ESP32": "esp32", "ESP32-S3": "esp32 s3", "ESP32-C3": "esp32 c3",
              "ESP8266": "esp8266", "Raspberry Pi Pico": "pico"}


class Hookup:
    def __init__(self, bench: Bench):
        self.bench, self.brain = bench, bench.brain
        self.last: tuple[float, Wiring | None] = (0.0, None)

    def find(self, text: str) -> Callable[[], str] | None:
        """What to do, or None if this is not certainly about connecting parts."""
        low = normal(text)
        if len(low) > 200 or not (found := wiring.find(low)):
            return None
        parts, board = found
        code, picture = wiring.SKETCH.search(low), wiring.DRAW.search(low)
        connect = wiring.ASKED.search(low)
        if parts and (connect or code):
            if not board and "arduino" in low.split():
                board = wiring.UNO
        elif not parts and (code or picture) and time.time() - self.last[0] < RECENT:
            parts, board = self.last[1].parts, board or self.last[1].board
        else:
            return None

        def run() -> str:
            try:
                plan = Wiring(board or self._board(), parts)
            except wiring.NoRoom as error:
                raise ToolError(str(error)) from error
            self.last = (time.time(), plan)
            if code:
                return self.write(plan)
            return self.draw(plan) if picture else f"{plan.told()}\n{BASIS}"
        return run

    def _board(self) -> wiring.Board:
        """The one that the user told me about, or has worked with. Otherwise they are asked."""
        facts = " ".join(text for _, text in self.brain.memory.facts())
        kept = " ".join(list(self.bench.kept_boards().values())[-1:])
        named = {b.name: b for b in wiring.BOARDS.values()}
        for said in (normal(facts), normal(kept)):
            here = {b.name for m in wiring.BOARD.finditer(said)
                    for words, b in wiring.BOARDS.items() if re.fullmatch(words, m[0])}
            if len(here) == 1:
                return named[here.pop()]
        return named[self.brain.choose("Which board do you connect it to?", list(named))]

    def draw(self, plan: Wiring) -> str:
        name = re.sub(r"[^\w -]", "", f"{plan.name} on {plan.board.name}")[:80]
        path = self.brain.config.output_dir / "Wiring" / f"{name}.png"
        wiring.draw(plan, path)
        self.brain.just_made(path)
        return f"{self.brain.show_made(path)}\nSaved {path}"

    def write(self, plan: Wiring) -> str:
        code = testsketch.write(plan)
        if not code:
            library = plan.parts[0].library
            raise ToolError(f"I have no ready test for the {plan.name}." + (
                f" The library {library} has examples: in the Arduino IDE under File > Examples."
                if library and not library.startswith("none") else ""))
        path = self._place(plan)
        path.parent.mkdir(parents=True)
        path.write_text(code, encoding="utf-8")
        self.bench.sketch = (time.time(), path)
        self.bench.keep_board(path, firmware.USUAL[IN_THE_IDE[plan.board.name]])
        self.brain.just_made(path)
        left = [p.name for p in plan.parts if not p.test]
        return "\n".join(filter(None, (
            f"The sketch {path.stem} tries {plan.name} on the {plan.board.name} and says on the "
            "serial port whether it works. It needs no library.",
            f"Not in it: {', '.join(left)}." if left else "", *plan.cares(),
            "Say \"compile it\", \"upload it\", and then \"what does the board say\".",
            f"Saved {path}")))

    def _place(self, plan: Wiring) -> Path:
        """In the sketchbook, where the Arduino IDE looks. Nothing there is replaced."""
        roots = self.brain.policy.roots
        documents = next((r for r in roots if r.name.lower() == "documents" and r.is_dir()),
                         self.brain.config.output_dir)
        name = re.sub(r"\W+", "_", "_".join(p.name.split(" (")[0] for p in plan.parts)).strip("_")
        name = f"{name[:40].strip('_')}_test"
        number = 1
        while (folder := documents / "Arduino" / (name if number == 1 else f"{name}_{number}")
               ).exists():
            number += 1
        return folder / f"{folder.name}.ino"
