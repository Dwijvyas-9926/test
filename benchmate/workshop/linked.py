"""What was made from what. When a board, a drawing or a parts list changes, everything that was
made from it is out of date, and so is what was made from that."""

from __future__ import annotations

import contextlib
import hashlib
import json
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class Made:
    what: str  # enclosure, print file, board files, shopping list
    name: str
    folder: str
    needs: dict[str, str]  # the files it was made from, and what they were like then
    files: list[str] = field(default_factory=list)
    how: dict = field(default_factory=dict)  # to make it again in the same way
    at: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return self.what, self.folder

    def __str__(self) -> str:
        return f"the {self.what} of {self.name}"


def looks(path: Path, what: str) -> str:
    """What matters of a file for a thing made from it. Empty if it is gone or unreadable."""
    from . import kicad
    if not path.is_file():
        return ""
    try:
        if what == "enclosure" and path.suffix == ".kicad_pcb":
            return kicad.fingerprint(kicad.board(path))
        if what == "shopping list" and path.suffix == ".kicad_sch":
            return kicad.list_fingerprint(kicad.parts_list(path))
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except (OSError, kicad.KicadError):
        return ""


class Linked:
    def __init__(self, file: Path):
        self.file = file
        self._lock = threading.Lock()
        self._seen: dict[tuple[str, str], tuple[float, str]] = {}  # file times, to look rarely

    def all(self) -> list[Made]:
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
            return [Made(**d) for d in data]
        except (OSError, ValueError, TypeError):
            return []

    def _write(self, things: list[Made]) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        new = self.file.with_suffix(".new")
        new.write_text(json.dumps([asdict(t) for t in things], indent=1, ensure_ascii=False),
                       encoding="utf-8")
        new.replace(self.file)

    def record(self, what: str, name: str, folder: Path, needs: list[Path], files: list[Path],
               how: dict | None = None) -> Made:
        made = Made(what, name, str(folder), {str(p): looks(p, what) for p in needs},
                    [str(f) for f in files], how or {}, f"{datetime.now():%Y-%m-%d %H:%M:%S}")
        with self._lock:
            self._write([*(t for t in self.all() if t.key != made.key), made])
        return made

    def forget(self, made: Made) -> None:
        with self._lock:
            self._write([t for t in self.all() if t.key != made.key])

    def last(self, what: str) -> Made | None:
        """The one worked on last, if its files are still there."""
        found = [t for t in self.all() if t.what == what and all(
            Path(f).exists() for f in t.files[:1])]
        return max(found, key=lambda t: t.at, default=None)

    def made_from(self, made: Made) -> list[Made]:
        """What was made from the files of something, directly or by way of something else."""
        out, files = [], set(made.files)
        for _ in range(5):
            more = [t for t in self.all() if t not in out and t.key != made.key
                    and files & set(t.needs)]
            if not more:
                break
            out += more
            files |= {f for t in more for f in t.files}
        return out

    def _now(self, path: str, what: str) -> str:
        with contextlib.suppress(OSError):
            stamp = Path(path).stat().st_mtime
            seen = self._seen.get((path, what))
            if seen and seen[0] == stamp:
                return seen[1]
            found = looks(Path(path), what)
            self._seen[path, what] = (stamp, found)
            return found
        return ""

    def outdated(self) -> list[tuple[Made, str]]:
        """What no longer fits what it was made from, and why. In the order to make them again."""
        found: list[tuple[Made, str]] = []
        for thing in self.all():
            if not Path(thing.folder).is_dir():
                continue
            for path, before in thing.needs.items():
                now = self._now(path, thing.what)
                if now and now != before:
                    found.append((thing, Path(path).name))
                    break
        for thing, why in list(found):
            for later in self.made_from(thing):
                if all(later.key != t.key for t, _ in found):
                    found.append((later, why))
        # What another one needs comes before it
        rank = {"enclosure": 0, "board files": 0, "print file": 1, "shopping list": 1}
        return sorted(found, key=lambda pair: rank.get(pair[0].what, 2))
