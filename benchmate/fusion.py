"""Talks to the small add-in that runs inside Autodesk Fusion (fusion_addin/BenchmateBridge.py)."""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from .system import ControlError

FORMATS = ("step", "stl", "3mf", "f3d", "iges", "sat")
NAME = "BenchmateBridge"


class Fusion:
    def __init__(self, home: Path, output: Path, start: Callable[[], None],
                 step: Callable[[str], None] = lambda text: None,
                 choose: Callable[[str, list], int] | None = None):
        self.folder, self.output = home / "fusion", output
        self.start_program, self.step, self.choose = start, step, choose
        self._meant: dict[str, tuple[str, float]] = {}  # so that one job asks only once
        self._lock = threading.Lock()

    @staticmethod
    def addins() -> Path:
        return (Path(os.environ.get("APPDATA", "")) / "Autodesk" / "Autodesk Fusion 360" / "API"
                / "AddIns")

    def install(self) -> bool:
        """Put the add-in in place. True if it was not there yet."""
        source, target = Path(__file__).with_name("fusion_addin"), self.addins() / NAME
        if not self.addins().parent.is_dir():
            raise ControlError("Autodesk Fusion was not found. Open it once, then ask again.")
        new = not target.exists()
        target.mkdir(parents=True, exist_ok=True)
        for file in source.glob(f"{NAME}.*"):
            shutil.copy2(file, target / file.name)
        return new

    def alive(self) -> bool:
        try:
            return time.time() - (self.folder / "alive").stat().st_mtime < 5
        except OSError:
            return False

    def _ready(self, stopped: Callable[[], bool]) -> None:
        if self.alive():
            return
        new = self.install()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.step("starting Fusion")
        self.start_program()
        for _ in range(240):  # Fusion takes its time
            if self.alive():
                return
            if stopped():
                raise ControlError("Stopped.")
            time.sleep(0.5)
        raise ControlError(
            "Fusion has not loaded Benchmate's add-in yet. "
            + ("Close and reopen Fusion once" if new else "In Fusion, open Utilities > Add-Ins and "
               f"run {NAME}") + ", then ask me again."
        )

    def _ask(self, request: dict, stopped: Callable[[], bool], seconds: float = 180):
        name = request.get("design", "").lower()
        if name in self._meant and time.time() - self._meant[name][1] < 600:
            request["exact"] = self._meant[name][0]
        answer = self._send(request, stopped, seconds)
        if isinstance(answer, dict) and (several := answer.get("several")):
            if not self.choose:
                raise ControlError("Which one? " + ", ".join(s[0] for s in several))
            picked = self.choose(f"Which {request['design']}?", [(s[0], s[1]) for s in several])
            self._meant[name] = several[picked][2], time.time()
            answer = self._send(request | {"exact": several[picked][2]}, stopped, seconds)
        return answer

    def _send(self, request: dict, stopped: Callable[[], bool], seconds: float):
        with self._lock:
            self._ready(stopped)
            request["id"] = uuid.uuid4().hex
            answer_file = self.folder / "answer.json"
            answer_file.unlink(missing_ok=True)
            part = self.folder / "request.part"
            part.write_text(json.dumps(request), encoding="utf-8")
            part.replace(self.folder / "request.json")
            end = time.time() + seconds
            while time.time() < end and not stopped():
                if answer_file.exists():
                    answer = json.loads(answer_file.read_text(encoding="utf-8"))
                    if answer["id"] == request["id"]:
                        if not answer["ok"]:
                            raise ControlError(answer["result"])
                        return answer["result"]
                time.sleep(0.2)
            raise ControlError("Fusion did not answer. It may be showing a dialog.")

    def _path(self, design: str, ending: str) -> Path:
        name = re.sub(r"[^\w -]+", "", design).strip() or "design"
        folder = self.output / "Fusion"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{name} {datetime.now():%Y-%m-%d %H%M%S}.{ending}"

    def export(self, design: str, ending: str, stopped=lambda: False) -> Path:
        ending = {"stp": "step", "igs": "iges"}.get(ending.lower(), ending.lower())
        if ending not in FORMATS:
            raise ControlError(f"I can export {', '.join(FORMATS)}.")
        path = self._path(design, ending)
        self._ask({"action": "export", "design": design, "path": str(path)}, stopped)
        if not path.exists():
            raise ControlError("Fusion reported success, but the file is not there.")
        return path

    def picture(self, design: str, stopped=lambda: False) -> Path:
        path = self._path(design, "png")
        self._ask({"action": "picture", "design": design, "path": str(path)}, stopped)
        return path

    def open_designs(self, stopped=lambda: False) -> list[str]:
        return self._ask({"action": "list"}, stopped)
