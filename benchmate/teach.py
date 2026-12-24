"""Watch me: the user does a job once, and Benchmate can repeat it.

Clicks are remembered by the name of what was clicked and not by position, so the job still works
when a window has moved. Password fields are never recorded.
"""

from __future__ import annotations

import ctypes
import re
import threading
import time

from .desktop import OFF_LIMITS, USABLE, lasting_name
from .windows import _require_windows

BUTTON, CONTROL, SHIFT, ALT, ENTER = 0x01, 0x11, 0x10, 0x12, 0x0D
LETTERS = [*range(0x30, 0x3A), *range(0x41, 0x5B)]
# Never written down, whatever the program calls the field
PRIVATE = re.compile(r"pass|pin\b|otp|code|cvv|card|account|secret|token|key\b|user ?name", re.I)
FIELDS = ("EditControl", "DocumentControl", "ComboBoxControl")


class Teacher:
    def __init__(self):
        self.steps: list[tuple[str, dict]] = []
        self.skipped: list[str] = []
        self._thread: threading.Thread | None = None
        self._done = threading.Event()
        self._field = None  # (control, program, label, text before)

    @property
    def watching(self) -> bool:
        return self._thread is not None

    def start(self) -> None:
        _require_windows()
        self.steps, self.skipped, self._field = [], [], None
        self._done.clear()
        self._thread = threading.Thread(target=self._watch, daemon=True, name="teacher")
        self._thread.start()

    def stop(self) -> list[tuple[str, dict]]:
        self._done.set()
        if self._thread:
            self._thread.join(10)
        self._thread = None
        return self.steps

    def _watch(self) -> None:
        import uiautomation as ui

        user32 = ctypes.windll.user32
        user32.GetAsyncKeyState.restype = ctypes.c_short

        def down(key: int) -> bool:
            return user32.GetAsyncKeyState(key) < 0

        with ui.UIAutomationInitializerInThread():
            held: set[int] = {k for k in (BUTTON, ENTER, *LETTERS) if down(k)}
            while not self._done.is_set():
                for key in (BUTTON, ENTER, *LETTERS):
                    if not down(key):
                        held.discard(key)
                    elif key not in held:
                        held.add(key)
                        try:
                            if key == BUTTON:
                                self._clicked(ui)
                            else:
                                self._pressed(ui, key, down)
                        except Exception:  # the window closed while we looked at it
                            continue
                time.sleep(0.012)
            self._typed()

    def _clicked(self, ui) -> None:
        self._typed()
        control = ui.ControlFromCursor()
        for _ in range(4):  # the icon or text inside a button counts as the button
            if control is None or control.ControlTypeName in USABLE and control.Name:
                break
            control = control.GetParentControl()
        program = self._program(control)
        if not program:
            return
        name = " ".join((control.Name or "").split())[:80]
        if control.ControlTypeName in FIELDS:
            hidden = control.IsPassword or PRIVATE.search(f"{name} {control.AutomationId}")
            if not hidden:
                self._field = (control, program, name or control.AutomationId or "text",
                               _value(control))
            return
        if control.ControlTypeName in USABLE and name:
            if USABLE[control.ControlTypeName] == "item":
                name = lasting_name(control, name)
            self._add(program, "click", name)
        else:
            self.skipped.append(name or "a place without a name")

    def _pressed(self, ui, key: int, down) -> None:
        parts = [n for n, k in (("ctrl", CONTROL), ("alt", ALT), ("shift", SHIFT)) if down(k)]
        if key == ENTER:
            parts.append("enter")
        elif "ctrl" in parts or "alt" in parts:
            parts.append(chr(key).lower())
        else:
            return  # ordinary typing is read from the field afterwards
        control = ui.GetFocusedControl()
        if program := self._program(control):
            if key == ENTER:
                self._typed(control)
            self._add(program, "keys", "+".join(parts))

    def _typed(self, control=None) -> None:
        field, self._field = self._field, None
        if field:
            text = _value(field[0])
            if text and text != field[3]:
                self._add(field[1], "type", field[2], text)

    def _program(self, control) -> str:
        if control is None:
            return ""
        import psutil

        name = psutil.Process(control.ProcessId).name().lower().removesuffix(".exe")
        if name in OFF_LIMITS or name in ("pythonw", "python"):
            return ""
        return name

    def _add(self, program: str, action: str, label: str, text: str = "") -> None:
        step = {"program": program, "action": action, "label": label}
        if text:
            step["text"] = text[:4000]
        self.steps.append(("app_step", step))


def _value(control) -> str:
    try:
        pattern = control.GetValuePattern()
        return pattern.Value if pattern else ""
    except Exception:
        return ""


def describe(steps: list[tuple[str, dict]]) -> str:
    words = {"click": "click", "keys": "press", "type": "type into"}
    out = []
    for _, step in steps:
        line = f"{words[step['action']]} {step['label']}"
        if step.get("text"):
            line += f': "{step["text"][:60]}"'
        out.append(f"{len(out) + 1}. {line} ({step['program']})")
    return "\n".join(out)
