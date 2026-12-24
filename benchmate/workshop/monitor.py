"""Listening to a board: what it says on its serial port, why it crashed and in which line, and
sending it something. Recording and reading change nothing on the board."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING

from .. import serialport
from ..tools import Approval, ToolError
from . import crashes, firmware

if TYPE_CHECKING:
    from .asked import Wish
    from .bench import Bench

WAIT = 4.0  # seconds for the first words of a board
SPEED = re.compile(r"\b(?:Serial|USBSerial)\d?\s*\.\s*begin\s*\(\s*(\d{4,7})|^monitor_speed\s*=\s*"
                   r"(\d{4,7})", re.M)


def data_folders() -> list[Path]:
    """Where the Arduino IDE and PlatformIO keep their compilers."""
    own = os.environ.get("ARDUINO_DIRECTORIES_DATA")
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return [*([Path(own) / "packages"] if own else []), local / "Arduino15" / "packages",
            Path.home() / ".arduino15" / "packages", Path.home() / ".platformio" / "packages"]


class Monitor:
    def __init__(self, bench: Bench, home: Path):
        self.bench, self.brain = bench, bench.brain
        self.file = home / "on_boards.json"  # which program I put on the board at which port

    # Which program runs there

    def put(self, built: firmware.Built, port: str) -> None:
        kept = self._kept()
        kept[port.upper()] = [str(built.sketch), str(built.folder)]
        self.file.write_text(json.dumps(kept), encoding="utf-8")

    def _kept(self) -> dict:
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _program(self) -> tuple[Path | None, Path | None]:
        """The sketch on the board that is being listened to, and the folder of its program."""
        port = self.brain.serial.port.upper()
        kept = self._kept().get(port) or next(reversed(self._kept().values()), None)
        if not kept:
            return self.bench.sketch[1], None
        return Path(kept[0]), Path(kept[1])

    def _speed(self) -> int:
        sketch, _ = self._program()
        found = SPEED.search(firmware.read(sketch)) if sketch and sketch.is_file() else None
        return int(found[1] or found[2]) if found else 115200

    # Listening

    def listen(self, wish: Wish) -> str:
        serial = self.brain.serial
        if serial.running:
            return f"I'm already recording {serial.port}. Say \"what does the board say\"."
        port = self._port(wish.place)
        speed = wish.count if wish.count > 1000 else self._speed()
        said = self.brain.start_serial(port, speed)
        if not serial.running:
            raise ToolError(said)
        return (f"Recording {port} at {speed} baud. I tell you when it crashes. Say \"what does "
                "the board say\", or \"stop recording\".")

    def _port(self, place: str = "") -> str:
        if named := re.search(r"com ?(\d+)", place, re.I):
            return f"COM{named[1]}"
        listed = {p: d for p, d in serialport.ports() if serialport.on_usb(p)}
        if not listed:
            raise ToolError("No board is connected. Plug it in with a cable that also carries "
                            "data. Some cables only charge.")
        if len(listed) == 1:
            return next(iter(listed))
        return self.brain.choose("Which port is the board on?", list(listed.items()))

    def is_there(self) -> bool:
        return self.brain.serial.running or any(
            serialport.on_usb(p) for p, _ in serialport.ports())

    def quiet(self, wish: Wish) -> str:
        return self.brain.serial.stop()

    def hears(self, wish: Wish) -> str:
        """The last lines. Listens first if nobody did yet."""
        serial, begun = self.brain.serial, ""
        lines = self.brain.serial_tail()
        if not serial.running and not lines:
            port, speed = self._port(wish.place), self._speed()
            begun = self.brain.start_serial(port, speed)
            if not serial.running:
                raise ToolError(begun)
            self.brain.step(f"listening to {port}")
            end = time.monotonic() + WAIT
            while time.monotonic() < end and len(serial.recent) < 12 and not self.brain.stopped():
                time.sleep(0.1)
            lines = list(serial.recent)
        if not lines:
            return (f"{serial.port} says nothing yet. I go on listening. Press its RESET button, "
                    "and check that the sketch has Serial.begin().")
        if garbled(lines):
            return (f"That is unreadable, so the speed is wrong. I listened at {serial.baud} baud. "
                    "Set the number that is in Serial.begin() of its sketch: say \"record the "
                    "serial output at 9600 baud\".")
        shown = "\n".join(lines[-12:])
        if crash := crashes.read(lines):
            return f"{self._explained(crash)}\n\nIts last lines:\n{shown}"
        return shown

    # Crashes

    def is_down(self) -> bool:
        """Whether what a board said lately has a crash in it."""
        return bool(crashes.read(self.brain.serial_tail()))

    def crashed(self, wish: Wish) -> str:
        lines = self.brain.serial_tail()
        if not lines:
            raise ToolError("I did not hear the board. Say \"record the serial output\", let it "
                            "crash again, and ask me once more.")
        crash = crashes.read(lines)
        if not crash:
            return ("There is no crash in what it said lately. Its last lines:\n"
                    + "\n".join(lines[-6:]))
        return self._explained(crash)

    def _explained(self, crash: crashes.Crash) -> str:
        """With the line, if the program on the board is the one that I compiled."""
        sketch, folder = self._program()
        elf = crashes.program(folder) if folder and folder.is_dir() else None
        frames, unchanged, note = [], True, ""
        if crash.places and not elf:
            note = ("I can name the line of a crash when I put the program on the board. Say "
                    "\"upload it\".")
        elif crash.places:
            same = crashes.is_same(crash, elf)
            tool = crashes.finder(elf, data_folders())
            if same is False:
                note = (f"The board runs another program than the {firmware.called(sketch)} that I "
                        "compiled last, so I can't name the line. Say \"upload it\", and I can "
                        "the next time.")
            elif tool:
                self.brain.step("looking up the line")
                frames = crashes.where(elf, crash.places, tool)
                unchanged = sketch.is_file() and sketch.stat().st_mtime <= elf.stat().st_mtime
                if frames and not unchanged:
                    note = "The sketch was changed since, so the line may have moved."
        said = [crashes.told(crash, frames, sketch, unchanged), note,
                "Basis: the board's own message" + (
                    f", and {firmware.called(sketch)} as it was compiled" if frames else "") + "."]
        return "\n".join(part for part in said if part)

    # Talking to it

    def send(self, wish: Wish) -> str:
        """A word can start a motor or a heater, so it takes a click."""
        serial = self.brain.serial
        if not serial.running:
            self.listen(wish)
        if not self.brain.approve(Approval(
                f"Send \"{wish.name}\" to the board on {serial.port}?",
                "It does what its program does with that. Keep clear of motors and heaters.",
                careful=True)):
            return "Nothing was sent."
        before = len(serial.recent)
        serial.send(wish.name)
        end = time.monotonic() + 2
        while time.monotonic() < end and len(serial.recent) <= before and not (
                self.brain.stopped()):
            time.sleep(0.05)
        time.sleep(0.2)
        answer = list(serial.recent)[before:][-6:]
        return "Sent." + (" It says:\n" + "\n".join(answer) if answer else "")


def garbled(lines: list[str]) -> bool:
    text = "".join(lines[-20:])
    odd = sum(1 for c in text if c == "\ufffd" or ord(c) < 32 and c not in "\t\r\n\x1b")
    return len(text) > 10 and odd / len(text) > 0.2
