"""The workbench: one project, linked from end to end. The board decides the box, the box decides
the print file, the schematic decides the shopping list. None of this needs the screen, so it runs
next to other work, and a change stops what it makes useless."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from .. import sheets, stopping, system, windows
from ..policy import Denied
from ..tools import Approval, ToolError, Unclear
from . import asked, boards, cad, enclosure, firmware, kicad, shops, slicer, solids, stock
from .asked import Change, Wish
from .boards import Board
from .enclosure import Case
from .hookup import Hookup
from .linked import Linked, Made
from .monitor import Monitor
from .quantities import neat

if TYPE_CHECKING:
    from ..brain import Brain

PROBLEMS = (cad.CadError, firmware.FirmwareError, kicad.KicadError, slicer.SliceError,
            solids.NoSolid)
CODE = set("""sketch firmware code program arduino platformio file project my the it this that for
    error""".split())
GENERIC = set("""board pcb circuit schematic project kicad my the it this that them error file
    printed design a for""".split())
THE_BOX = re.compile(rf"(?:it|this|that|(?:the |my )?(?:last )?(?:{asked.BOX}|design|lid|print))")
ELECTRONIC = re.compile(r"\b(?:board|pcb|circuit|sensor|controller|module|arduino|esp ?\d+|pico"
                        r"|raspberry|stm32|breakout|shield|receiver|transmitter)\b", re.I)
RECENT = 1800  # seconds in which "make it taller" can only mean the box
JUST_NOW = 300  # "print it" may soon mean the page on the screen again


def _words(text: str) -> set[str]:
    return {re.sub(r"(?<=\w{3})s$", "", w) for w in re.findall(r"[a-z]+|\d+", text.lower())}


class Bench:
    def __init__(self, brain: Brain, home: Path):
        self.brain = brain
        self.linked = Linked(home / "linked.json")
        self.now: tuple[float, Path | None] = (0.0, None)  # the design worked on last
        self.running: dict[Path, object] = {}  # which task works in which folder
        self.wants: dict[Path, dict] = {}  # what still has to be sliced there, and how
        self.locks: dict[Path, threading.Lock] = {}
        self.waiting: tuple[float, Wish | None] = (0.0, None)  # a box whose size was asked for
        self.sketches = home / "sketches.json"  # which board each sketch is for
        self.sketch: tuple[float, Path | None] = (0.0, None)  # the one compiled last
        self.told: set[tuple] = set()
        self.monitor = Monitor(self, home)
        self.hookup = Hookup(self)

    @property
    def stock(self) -> stock.Stock:
        return stock.Stock(self.brain.config.output_dir / "Parts I have.csv")

    # Understanding

    def find(self, text: str) -> Callable[[], str] | None:
        """What to do, or None if this is not certainly about the bench."""
        if wish := self._answer(text):
            return self._run(self.design, wish)
        wish = asked.recognise(text)
        if not wish or wish.do in ("send", "design"):  # "a test sketch for a servo on the ESP32"
            if job := self.hookup.find(text):
                return job
        if not wish:
            return None
        with contextlib.suppress(Unclear), self.brain.only_looking():
            if not self._meant(wish, text):
                return None
        if wish.do in ("listen", "hears", "quiet", "crashed", "send"):
            return self._run(getattr(self.monitor, wish.do), wish)
        return self._run({"stock": self._open_stock}.get(wish.do) or getattr(
            self, wish.do.rstrip("?")), wish)

    def _run(self, job: Callable, wish: Wish) -> Callable[[], str]:
        def run() -> str:
            try:
                return job(wish)
            except PROBLEMS as error:
                raise ToolError(str(error)) from error
            except (ValueError, OSError) as error:
                raise ToolError(str(error)) from error
        return run

    def _answer(self, text: str) -> Wish | None:
        """"60 by 40 mm, USB-C on the left", after the size of a board was asked for."""
        at, wish = self.waiting
        if not wish or time.time() - at > 600:
            return None
        more = asked.features(asked.clean(re.sub(r"^(?:it(?:'s| is)|the board is|about) ", "", text,
                                                 flags=re.I)))
        if not more or not more.board or more.name:
            return None
        more.board.name = wish.name[:1].upper() + wish.name[1:]
        return replace(wish, board=more.board, case=wish.case | more.case, spots=[
            *wish.spots, *more.spots])

    def _meant(self, wish: Wish, text: str) -> bool:
        """Whether there is what this is about. "Make it bigger" may be about anything."""
        if wish.do == "design":
            return bool(wish.board or self._board(wish.name) or ELECTRONIC.search(wish.name))
        if wish.do == "send":  # not a report to the board of the club
            return self.monitor.is_there() and not re.search(
                r"\b(?:file|report|mail|letter|document|photo|picture|message)\b", wish.name, re.I)
        if wish.do == "crashed":
            # "Why does my ESP32 restart" has usual causes. What it said itself is better
            return self.monitor.is_down() or not wish.name and bool(re.search(
                r"\b(?:board|arduino|esp|backtrace|guru|stack)", text, re.I))
        if wish.do == "change":
            named = re.search(rf"\b(?:{asked.BOX}|lid|walls?|vents?|board)\b|{asked.CONNECTOR}",
                              text, re.I)
            return bool(self.current()) and (
                bool(named) or time.time() - self.now[0] < RECENT)
        if wish.do == "slice":
            if THE_BOX.fullmatch(wish.name.lower()):
                return bool(self.current())
            return bool(self._model(wish.name))
        if wish.do == "print" and re.search(r"\b(?:it|this|that)\b|^start", text, re.I):
            return bool(self.current()) and time.time() - self.now[0] < JUST_NOW
        if wish.do in ("undo", "show", "print", "open", "needs"):
            return bool(self.current())
        if wish.do in ("check", "fabricate"):
            return bool(self._file(wish.name, ".kicad_pcb") or self._file(wish.name, ".kicad_sch"))
        if wish.do in ("parts", "cart"):
            return bool(self._file(wish.name, ".kicad_sch"))
        if wish.do in ("outdated", "update"):
            return bool(self.linked.all())
        if wish.do in ("compile", "flash"):
            return bool(self._sketches(wish.name))
        if wish.do == "stock":
            return self.stock.file.exists() or "drawer" in text or "inventory" in text
        if wish.do == "have" or wish.do == "many" and "where" in text.lower():
            return wish.do == "have" or bool(self.stock.find(wish.name))
        if wish.do.endswith("?"):
            return bool(self.stock.items()) and bool(self.stock.find(wish.name))
        return True

    # Finding the files

    def _files(self, ending: str) -> list[Path]:
        roots = self.brain.policy.roots
        found = [Path(p) for p in self.brain.index.ending(ending)]
        if not found:  # saved a moment ago, or the index is not ready
            end = time.monotonic() + 1.5
            for root in roots:
                for folder, inside, files in os.walk(root):
                    inside[:] = [d for d in inside if not d.startswith((".", "node_modules"))]
                    found += [Path(folder) / f for f in files if f.endswith(ending)]
                    if time.monotonic() > end:
                        break
        return [p for p in found if p.is_file() and not re.search(
            r"-backups|_autosave|~|[/\\]older[/\\]", str(p))]

    def _file(self, name: str, ending: str) -> Path | None:
        """The KiCad file that a name means. Without a name, the only one, or the one worked on."""
        wanted = _words(name) - GENERIC
        files = self._files(ending)
        if wanted:
            files = [p for p in files if wanted <= _words(f"{p.stem} {p.parent.name}")]
            best = [p for p in files if wanted == _words(p.stem) - GENERIC]
            files = best or files
        # One project can have several sheets. The one named like the project is the first.
        tops = [p for p in files if p.with_suffix(".kicad_pro").exists()]
        files = tops or files
        if len(files) > 1 and not wanted:
            used = {p for t in self.linked.all() for p in t.needs if p.endswith(ending)}
            files = [p for p in files if str(p) in used] or files
        return self.brain.pick_path(files) if files else None

    def _board(self, name: str) -> Board | None:
        known = boards.known(re.sub(r"\b(?:board|pcb)\b", "", name).strip() or name)
        file = self._file(name, ".kicad_pcb") if _words(name) - GENERIC or not known else None
        if file and (_words(name) - GENERIC or not known):
            made = kicad.board(file)
            made.source = str(file)
            return made
        return known

    def _model(self, name: str) -> Path | None:
        with contextlib.suppress(ToolError, Denied, OSError):
            found = self.brain.filing.things(name, None, tuple(solids.KINDS))
            if len(found) == 1 and found[0].suffix.lower() in solids.KINDS:
                return found[0]
        return None

    def current(self) -> Path | None:
        """The design that "it" and "the box" mean."""
        _, file = self.now
        if file and file.exists():
            return file
        last = self.linked.last("enclosure")
        file = Path(last.folder) / "enclosure.json" if last else None
        return file if file and file.exists() else None

    # Designing

    def design(self, wish: Wish) -> str:
        board = wish.board or self._board(wish.name)
        if not board:
            self.waiting = (time.time(), wish)
            return (f"I have no file of the {wish.name}. How large is it, and what is on its "
                    f"sides? "
                    "Say for example: 60 by 40 mm, 12 mm tall, USB-C on the left.")
        self.waiting = (0.0, None)
        case = Case(board, **{k: v for k, v in wish.case.items() if k != "above"})
        if "above" in wish.case:
            board.above = wish.case["above"]
        for spot in wish.spots:
            board.openings.append(replace(spot.on(board), added=True))
        source = Path(board.source) if board.source.endswith(".kicad_pcb") else None
        name = re.sub(r'[\\/:*?"<>|]+', " ", board.name).strip()
        folder = source.parent / "Enclosure" if source else (
            self.brain.config.output_dir / "Enclosures" / name)
        self.brain.policy.check_change(folder)
        how = {"material": wish.material, "infill": wish.infill} if wish.slice else None
        return self._make(case, folder, how, keep=bool(how))

    def _make(self, case: Case, folder: Path, how: dict | None, before: str = "",
              keep: bool = False) -> str:
        """Build the box, and slice it if that was asked for or was done before."""
        if problems := case.problems():
            raise ToolError(" ".join(problems))
        design = folder / "enclosure.json"
        with self._alone(folder, how):
            folder.mkdir(parents=True, exist_ok=True)
            self._put_away(design)
            enclosure.save(case, design)
            self.now = (time.time(), design)
            self._measure(case.board, folder)
            if problems := case.problems():
                raise ToolError(" ".join(problems))
            enclosure.save(case, design)
            self.brain.step(f"building the enclosure of {case.board.name}")
            made = cad.make("enclosure", design, folder)
            files = [Path(f) for f in made["files"].values()]
            source = Path(case.board.source)
            needs = [design, *([source] if source.suffix == ".kicad_pcb" else [])]
            files.sort(key=lambda f: f.suffix != ".step")
            self.linked.record("enclosure", case.board.name, folder, needs, files,
                               {"was": _sums(files)})
            self.now = (time.time(), design)
            picture = next((f for f in files if f.suffix == ".png"), None)
            if picture and not before:
                self._show(picture)
            out = [before] if before else []
            out += self._told(case, made, bool(before))
            if how is not None:
                out += self._slice_box(design, how)
            out.append(f"Saved {files[0]}")
            return "\n".join(filter(None, out))

    def _measure(self, board: Board, folder: Path) -> None:
        """With KiCad on the laptop, the heights come from its 3D models and are no guesses."""
        pcb = Path(board.source)
        if board.model or pcb.suffix != ".kicad_pcb" or not pcb.exists():
            return
        with contextlib.suppress(kicad.KicadError, cad.CadError):
            kicad.program()
            self.brain.step(f"measuring the parts of {board.name} in KiCad")
            kicad.measure(board, pcb, folder / f"{board.name} with parts.step")

    def _told(self, case: Case, made: dict, again: bool) -> list[str]:
        size = " x ".join(neat(v, 4) for v in made["size"])
        checks, bad = made["checks"], [c for c in made["checks"] if not c["ok"]]
        lead = f"{'Now' if again else f'The enclosure for {case.board.name} is'} {size} mm outside"
        lead += "" if again else f", with {neat(case.wall)} mm walls"
        if bad:
            failed = "; ".join(f"\"{c['what']}\" ({c['measured']})" for c in bad)
            return [f"{lead}. NOT right yet, {len(bad)} of {len(checks)} checks failed: {failed}."]
        fit = next((c["measured"] for c in checks if "fit under" in c["what"]), "")
        out = [f"{lead}. It fits: all {len(checks)} checks on the finished model passed"
               f"{f', with {fit} above the parts' if fit else ''}."]
        assumed = case.board.assumed
        if assumed and not again:
            out.append("Assumed, so compare it with the real board: " + "; ".join(assumed) + ".")
        if case.board.holes and (found := enclosure.screw(case.board.holes[0][2])) and not again:
            out.append(f"Screws: {len(case.board.holes)} x {found[0]}, straight into the plastic.")
        return out

    def _show(self, picture: Path) -> None:
        if windows.can_open(picture):
            with contextlib.suppress(ToolError, OSError):
                self.brain.tool("open_path", {"path": str(picture)})

    def _put_away(self, design: Path) -> None:
        """Keep the design as it was, for "undo the change". Files somebody edited are kept too."""
        folder, last = design.parent, next(
            (t for t in self.linked.all() if t.key == ("enclosure", str(design.parent))), None)
        older = folder / "older"
        stamp = f"{datetime.now():%Y-%m-%d %H.%M.%S}"
        if design.exists():
            older.mkdir(exist_ok=True)
            shutil.copy2(design, older / f"enclosure {stamp}.json")
            for old in sorted(older.glob("enclosure *.json"))[:-30]:
                old.unlink()
        for file, was in (last.how.get("was") or {}).items() if last else ():
            path = Path(file)
            if path.exists() and _sums([path])[file] != was:
                older.mkdir(exist_ok=True)
                shutil.copy2(path, older / f"{path.stem} (yours) {stamp}{path.suffix}")

    @contextlib.contextmanager
    def _alone(self, folder: Path, how: dict | None):
        """Only one job at a time writes into a folder."""
        lock = self.locks.setdefault(folder, threading.Lock())
        while not lock.acquire(timeout=0.05):
            stopping.check()
        task = self.brain._current()
        try:
            self.running[folder] = task
            if how is not None:
                self.wants[folder] = how
            yield
            self.wants.pop(folder, None)
        finally:
            self.running.pop(folder, None)
            lock.release()

    # Changing

    def change(self, wish: Wish) -> str:
        design = self.current()
        if not design:
            raise ToolError("There is no enclosure yet. Say: design an enclosure for my board.")
        folder = design.parent
        other = self.running.get(folder)
        sliced = next((t for t in self.linked.all() if t.key == ("print file", str(folder))), None)
        how = self.wants.get(folder) or (sliced.how if sliced else None)
        if wish.slice:
            how = {"material": wish.material, "infill": wish.infill}
        case = enclosure.load(design)
        old = [round(v, 2) for v in case.size]
        said = [self._apply(case, change) for change in wish.changes]
        if problems := case.problems():
            raise ToolError(" ".join(problems) + " So I left it as it was.")
        if other and other is not self.brain._current():
            other.why = f"{'; '.join(said)}, so I start this again with the new size."
            self.brain.stop(other.id)
        before = f"{'; '.join(said)[:1].upper()}{'; '.join(said)[1:]}."
        if [round(v, 2) for v in case.size] != old:
            before += f" It was {' x '.join(neat(v, 4) for v in old)} mm."
        try:
            return self._make(case, folder, how, before)
        except cad.CadError:
            if older := self._older(folder):  # what cannot be built is not kept
                shutil.copy2(older, design)
            raise

    def _apply(self, case: Case, change: Change) -> str:
        by, board = change.by or 0, case.board
        guess = " (you gave no number)" if change.vague else ""
        if change.what == "size":
            for n, name in enumerate(("length", "width", "height")):
                if change.to in (name, "all"):
                    case.extra = tuple(e + by * (i == n) for i, e in enumerate(case.extra))
            what = {"length": ("longer", "shorter"), "width": ("wider", "narrower"),
                    "height": ("taller", "lower"), "all": ("larger", "smaller")}[change.to]
            return f"{neat(abs(by))} mm {what[by < 0]}{guess}"
        if change.what == "exact":
            n = ("length", "width", "height").index(change.to)
            more = by - case.size[n]
            least = case.size[n] - case.extra[n]
            if by < least - 0.01 and n == 2 or by < least - 2 * case.gap:
                raise ToolError(f"{neat(by)} mm is too small: the board needs a {change.to} of "
                                f"{neat(least, 4)} mm.")
            case.extra = tuple(e + more * (i == n) for i, e in enumerate(case.extra))
            return f"the {change.to} is now {neat(by)} mm"
        if change.what in ("thick", "thicker"):
            new = by if change.what == "thick" else getattr(case, change.to) + by
            setattr(case, change.to, round(new, 2))
            return f"{'the walls are' if change.to == 'wall' else f'the {change.to} is'} now " \
                   f"{neat(new)} mm{guess}"
        if change.what == "corners":
            new = change.by if change.by is not None else max(
                0, case.radius + (-2 if change.to == "less" else 2))
            case.radius = min(new, min(case.size[:2]) / 2 - case.wall - 1)
            return f"the corners have a radius of {neat(case.radius)} mm"
        if change.what == "vents":
            case.vents = change.to != "no"
            return "with vents in the lid" if case.vents else "without vents"
        if change.what == "room":
            if change.to == "above":
                case.extra = (*case.extra[:2], case.extra[2] + by)
            elif change.to == "under":
                case.stand = case.standing + by
            else:
                case.gap += by
            return f"{neat(by)} mm more room {change.to} the board{guess}"
        if change.what == "lid":
            case.fit = round(min(0.6, max(0.05, case.fit + (by if change.to == "looser" else -by))),
                             3)
            return f"the lid has {neat(case.fit)} mm of play now"
        if change.what == "stand":
            case.stand = case.standing + by
            return f"the board stands {neat(by)} mm higher"
        return self._apply_opening(case, board, change, by, guess)

    def _apply_opening(self, case: Case, board: Board, change: Change, by: float,
                       guess: str) -> str:
        spot = change.spot
        if change.what == "add":
            if not spot.side:
                spot.side = self.brain.choose(f"On which side should the {spot.name} go?",
                                              list(boards.SIDES))
            new = replace(spot.on(board), added=True)
            board.openings.append(new)
            return (f"an opening for the {spot.name} on the {spot.side}, "
                    f"{neat(new.along, 3)} mm along that side")
        o = self._opening(board, spot)
        if change.what == "remove":
            board.openings.remove(o)
            return f"without the {o.name} opening"
        if change.what == "wider":
            grow = -by if change.to in ("smaller", "narrower") else by
            if change.to not in ("higher", "taller"):
                o.width += grow
            if change.to not in ("wider", "narrower"):
                o.height += grow
            if o.width < 1 or o.height < 1:
                raise ToolError("Then nothing of the opening would be left.")
            o.plug = tuple(max(p + grow, 0) if p else 0 for p in o.plug)
            return f"the {o.name} opening is {neat(o.width)} x {neat(o.height)} mm{guess}"
        along, up = 0.0, 0.0
        if change.to in ("up", "higher"):
            up = by
        elif change.to in ("down", "lower"):
            up = -by
        else:  # left and right as you look at that side from outside
            right = 1 if o.side in ("front", "right") else -1
            along = by * right if change.to == "right" else -by * right if change.to == "left" \
                else by if change.to == "back" else -by
        o.along, o.bottom = round(o.along + along, 3), round(o.bottom + up, 3)
        o.moved = (o.moved[0] + along, o.moved[1] + up)
        seen = ", seen from outside" if change.to in ("left", "right") else ""
        return f"the {o.name} opening is {neat(by)} mm further {change.to}{seen}{guess}"

    def _opening(self, board: Board, spot: asked.Spot):
        def called(o) -> bool:
            return o.name == spot.name or o.name.startswith(f"{spot.name} ") or (
                spot.name == "usb-a" and "usb" in o.name) or (
                spot.name == "hole" and o.added)
        found = [o for o in board.openings if called(o) and spot.side in ("", o.side)]
        if not found:
            there = ", ".join(f"{o.name} on the {o.side}" for o in board.openings) or "none"
            raise ToolError(f"There is no {spot.name} opening. There is: {there}.")
        if len(found) > 1:
            names = [f"{o.name} on the {o.side}, at {neat(o.along, 3)} mm" for o in found]
            return found[names.index(self.brain.choose("Which one?", names))]
        return found[0]

    def _older(self, folder: Path) -> Path | None:
        return max((folder / "older").glob("enclosure *.json"), default=None)

    def undo(self, wish: Wish) -> str:
        design = self.current()
        older = design and self._older(design.parent)
        if not older:
            raise ToolError("This is the first version of the design.")
        case = enclosure.load(older)
        older.unlink()
        folder = design.parent
        kept = set((folder / "older").glob("enclosure *.json"))
        sliced = next((t for t in self.linked.all() if t.key == ("print file", str(folder))), None)
        said = self._make(case, folder, sliced.how if sliced else None, "Back to the design "
                                                                        "before.")
        for new in set((folder / "older").glob("enclosure *.json")) - kept:
            new.unlink()  # so that the next "undo" goes one further back
        return said

    def show(self, wish: Wish) -> str:
        made = next((t for t in self.linked.all()
                     if t.key == ("enclosure", str(self.current().parent))), None)
        picture = next((f for f in made.files if f.endswith(".png")), None) if made else None
        if not picture or not Path(picture).exists():
            raise ToolError("Its picture is gone. Say \"update the enclosure\".")
        self._show(Path(picture))
        return f"The enclosure of {made.name} is in {made.folder}"

    def open(self, wish: Wish) -> str:
        """The design in Fusion, or its print file in the slicer."""
        made = {t.what: t for t in self.linked.all() if t.folder == str(self.current().parent)}
        files = [Path(f) for t in made.values() for f in t.files if Path(f).exists()]
        slices = re.search(r"bambu|orca|slicer|cura|prusa|creality", wish.place, re.I)
        order = (".3mf", " to print.stl") if slices else (".step",)
        if wish.name.lower() == "lid" and slices:
            order = (" lid.stl",)
        file = next((f for end in order for f in files if f.name.endswith(end)), None)
        if not file:
            raise ToolError("That file is gone. Say \"update the enclosure\".")
        app = "Bambu Studio" if wish.place.lower() in ("the slicer", "slicer") else wish.place
        return self.brain.open_with(file, app)

    def needs(self, wish: Wish) -> str:
        return self.slice(Wish("slice", "it"))

    def print(self, wish: Wish) -> str:
        """Shows the sliced file in the slicer. Starting the printer stays with the user."""
        design, said = self.current(), []
        late = [t for t, _ in self.linked.outdated() if t.folder == str(design.parent)]
        file = next((Path(t.files[0]) for t in self.linked.all() if t.key == (
            "print file", str(design.parent)) and t.files), None)
        if late or not file or not file.exists():
            said.append(self.update(Wish("update")) if late else self.slice(Wish("slice", "it")))
            name = enclosure.load(design).board.name
            file = design.parent / f"{name}.gcode.3mf"
        by = slicer.installed().name
        self.brain.open_with(file, by)
        return "\n".join([*said, f"{file.name} is open in {by}. Look at the plate, check that the "
                          "bed is clear, and press Print there. I never start a printer myself."])

    # The program of a board

    def _sketches(self, name: str) -> list[Path]:
        """The sketches that a name means. Without a name: the one in the Arduino IDE, or the last
        one compiled."""
        files = [p for ending in (".ino", "platformio.ini") for p in self._files(ending)
                 if not {"libraries", "examples", ".pio"} & {x.lower() for x in p.parts}]
        # A sketch can have several files. The one named like its folder is the first
        tops = {p.parent for p in files if p.stem == p.parent.name}
        files = [p for p in files if p.parent not in tops or p.stem == p.parent.name]
        if wanted := _words(name) - CODE:
            files = [p for p in files if wanted <= _words(f"{p.stem} {p.parent.name}")]
            return [p for p in files if wanted == _words(firmware.called(p)) - CODE] or files
        for _, title, _ in system.windows_open():
            if shown := re.match(r"(.+?)(?:\.ino)? (?:\||[-\u2013]) Arduino\b", title):
                if here := [p for p in files if p.stem == shown[1]]:
                    return here
        when, last = self.sketch
        return [last] if last in files and time.time() - when < RECENT else files

    def _for_board(self, sketch: Path, place: str) -> tuple[str, str, str]:
        """The board that a sketch is for, as its name and what the tools call it, and why."""
        if sketch.name == "platformio.ini":
            found = re.search(r"^board *= *(\S+)", firmware.read(sketch), re.M)
            return found[1] if found else "board", "", ""
        known = firmware.boards()
        if not known:
            raise ToolError("No boards are set up in the Arduino IDE. Open Tools > Board > Boards "
                            "Manager there and install yours.")
        kept = self.kept_boards()
        before = kept.get(str(sketch), "").lower()
        names, why = [], ""
        if place and not re.fullmatch(r"com ?\d+|(?:micro)?(?:controller|board)", place):
            names = firmware.meant(place, known)
            if not names:
                raise ToolError(f"No board called {place} is set up in the Arduino IDE. Install it "
                                "there with Tools > Board > Boards Manager.")
        elif kind := firmware.fixed(sketch):
            return next((n for n, k in known.items() if kind.startswith(k)), kind), kind, ""
        elif before and (same := next((n for n in known if n.lower() == before), "")):
            return same, known[same], ""
        else:
            here = {p.board for p in firmware.plugged() if p.board in known}
            hint = firmware.hinted(sketch, known)
            if len(here) == 1:
                names, why = list(here), "the one that is connected"
            elif hint and (names := firmware.meant(hint, known)[:1]):
                why = "assumed from the code. Say \"compile it for\" and the name if it is another"
        if len(names) != 1:
            title = f"Which board is {firmware.called(sketch)} for?"
            likely = names or firmware.common(known)
            if not 1 < len(likely) < 9:
                likely = firmware.meant(self.brain.ask_for(
                    f"{title} Say its name as in the Arduino IDE, such as "
                    f"{next(iter(likely or known))}."), known)
            if not likely:
                raise ToolError("No board with that name is set up in the Arduino IDE.")
            names = [likely[0] if len(likely) == 1 else self.brain.choose(title, likely[:8])]
        self.keep_board(sketch, names[0])
        return names[0], known[names[0]], why

    def kept_boards(self) -> dict[str, str]:
        """Which board each sketch is for, the one of the last sketch at the end."""
        try:
            return json.loads(self.sketches.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def keep_board(self, sketch: Path, name: str) -> None:
        kept = self.kept_boards()
        kept.pop(str(sketch), None)
        self.sketches.parent.mkdir(parents=True, exist_ok=True)
        self.sketches.write_text(json.dumps(kept | {str(sketch): name}, ensure_ascii=False),
                                 encoding="utf-8")

    def _built(self, wish: Wish) -> tuple[firmware.Built, str]:
        found = self._sketches(wish.name)
        sketch = self.brain.pick_path(found) if found else None
        if not sketch:
            raise ToolError("I can't find that sketch in your folders.")
        self.brain.policy.check(sketch)
        name, kind, why = self._for_board(sketch, wish.place)
        self.sketch = (time.time(), sketch)
        self.brain.step(f"compiling {firmware.called(sketch)} for {name}")
        out = self.sketches.parent / "firmware" / hashlib.sha256(
            f"{sketch} {kind}".encode()).hexdigest()[:12]
        return firmware.build(sketch, name, kind, out), why

    def compile(self, wish: Wish) -> str:
        built, why = self._built(wish)
        if built.problems:
            count = len(built.problems)
            more = f"\nThere are {count - 3} more, often because of the first." if count > 3 else ""
            return "\n".join([f"{built.name} does not compile for {built.board}. "
                              f"{'The first mistake' if count > 1 else 'The mistake'}:",
                              *built.problems[:3]]) + more
        return self._sizes(built, why) + " Say \"upload it\" to put it on the board."

    @staticmethod
    def _sizes(built: firmware.Built, why: str = "") -> str:
        said = f"{built.name} compiles for {built.board}{f' ({why})' if why else ''}."
        parts = [f"{used / there:.0%} of the {what}" for (used, there), what in (
            (built.flash, "program memory"), (built.ram, "RAM")) if there]
        if parts:
            said += f" It uses {' and '.join(parts)}."
        if built.ram[1] and built.ram[0] > 0.75 * built.ram[1]:
            said += (" That leaves little RAM for the work itself, so it may restart or act "
                     "strangely. Put long texts into F(\"...\") and make large arrays smaller.")
        return said

    def flash(self, wish: Wish) -> str:
        """Compile it, ask with a click, and put it on the board."""
        built, why = self._built(wish)
        if built.problems:
            raise ToolError(f"{built.name} does not compile, so the board stays as it is.\n"
                            + "\n".join(built.problems[:3]))
        port = self._port(built, wish.place)
        detail = [f"Sketch: {built.sketch}", f"Board: {built.board}{f' ({why})' if why else ''}",
                  f"Port: {port}", "It replaces the program that is on the board now."]
        motors = firmware.drives_motors(built.sketch)
        if motors:
            detail.append("It drives motors. Take the propellers off and keep clear first.")
        if not self.brain.approve(Approval(
                f"Put {built.name} on the {built.board}?", "\n".join(detail), careful=True,
                spoken=f"Put {built.name} on the {built.board}?"
                + (" Take the propellers off first." if motors else ""))):
            return "Left the board as it is."
        listening = self.brain.serial.running and self.brain.serial.port.upper() == port.upper()
        if listening:
            self.brain.serial.stop()
        self.brain.step(f"writing {built.name} to the board on {port}")
        try:
            firmware.upload(built, port)
            self.monitor.put(built, port)
        finally:
            if listening:
                self.brain.serial.start(port)
        return (f"{built.name} is on the {built.board} now. {self._sizes(built).split('. ', 1)[-1]}"
                + (" I go on recording what it says." if listening else
                   " Say \"record the serial output\" to see what it says."))

    def _port(self, built: firmware.Built, place: str) -> str:
        if named := re.fullmatch(r"com ?(\d+)", place):
            return f"COM{named[1]}"
        from .. import serialport
        with contextlib.suppress(firmware.FirmwareError):
            here = firmware.plugged()
            if exact := [p for p in here if p.kind and p.board == built.board]:
                here = exact
            if len(here) == 1:
                return here[0].address
        listed = {p: d for p, d in serialport.ports() if serialport.on_usb(p)}
        if not listed:
            raise ToolError("No board is connected. Plug it in with a cable that also carries "
                            "data. Some cables only charge.")
        if len(listed) == 1:
            return next(iter(listed))
        return self.brain.choose("Which port is the board on?", list(listed.items()))

    def plugged(self, wish: Wish) -> str:
        from .. import serialport
        known = {}
        with contextlib.suppress(firmware.FirmwareError):
            known = {p.address: p.board for p in firmware.plugged()}
        listed = [(p, known.get(p) or d) for p, d in serialport.ports() if serialport.on_usb(p)]
        if not listed:
            return ("No board is connected by USB. If one is plugged in, try another cable: some "
                    "only charge. A board with a CH340 or CP2102 chip may need its driver.")
        return "\n".join(f"{p}: {re.sub(rf' ?[(]{p}[)]', '', name)}" for p, name in listed)

    # Slicing

    def slice(self, wish: Wish) -> str:
        how = {"material": wish.material, "infill": wish.infill}
        if THE_BOX.fullmatch(wish.name.lower()):
            design = self.current()
            if not design:
                raise ToolError("Which file should I slice?")
            with self._alone(design.parent, how):
                return "\n".join(self._slice_box(design, how, True))
        model = self._model(wish.name)
        if not model:
            raise ToolError(f"I can't find a model called {wish.name}.")
        out = model.with_name(f"{model.stem}.gcode.3mf")
        known = [t for t in self.linked.all() if str(out) in t.files]
        if out.exists() and not known:
            out = model.with_name(f"{model.stem} (Benchmate).gcode.3mf")
        with self._alone(model.parent / model.stem, how):
            done = self._cut([model], out, how)
            solid = solids.read(model)
        self.linked.record("print file", model.stem, model.parent / model.stem, [model], [out], how)
        lines = [self._sliced(done)]
        if bad := solid.open_edges():
            lines.append(f"Careful: the surface of the model has holes ({bad} open edges).")
        return "\n".join([*lines, f"Saved {out}"])

    def _slice_box(self, design: Path, how: dict, alone: bool = False) -> list[str]:
        folder, name = design.parent, enclosure.load(design).board.name
        model, out = folder / f"{name} to print.stl", folder / f"{name}.gcode.3mf"
        if not model.exists():
            raise ToolError("The box has to be built first. Say \"update the enclosure\".")
        before = next((t for t in self.linked.all() if t.key == ("print file", str(folder))), None)
        try:
            done = self._cut([model], out, how)
        except slicer.SliceError as error:
            if alone:
                raise
            return [f"Not sliced: {error}"]
        self.linked.record("print file", name, folder, [model], [out], how | {
            "time": done.time, "grams": round(done.grams, 1)})
        was = ""
        if before and before.how.get("time") and not alone:
            was = f" Before it was {before.how['time']} and {neat(before.how['grams'])} g."
        return [self._sliced(done) + was, *([f"Saved {out}"] if alone else [])]

    def _cut(self, models: list[Path], out: Path, how: dict) -> slicer.Sliced:
        self.brain.step("slicing, nothing is printing")
        about = "\n".join(text for _, text in self.brain.memory.facts())
        known = solids.printer(about)
        return slicer.cut(models, out, known[0] if known else "", how.get("material") or "",
                          how.get("infill") or 0)

    def _sliced(self, done: slicer.Sliced) -> str:
        plain = {n: re.sub(r" ?@.*", "", n) for n in (done.filament, done.quality)}
        said = (f"Sliced by {done.by}: {done.time} and {neat(done.grams, 3)} g of "
                f"{plain[done.filament]}, {plain[done.quality]}, {neat(done.infill)}% infill, for "
                f"the {done.printer}{f' and the {done.plate}' if done.plate else ''}. Nothing is "
                f"printing: open the file in {done.by} and press Print there.")
        return said + "".join(f" {done.by} warns: {w}" for w in done.warnings)

    # Boards

    def check(self, wish: Wish) -> str:
        pcb, sch = self._pair(wish.name)
        self.brain.step("KiCad is checking the rules")
        found = self._checks(pcb, sch)
        good = all(f.passed for f in found)
        name = (pcb or sch).stem
        out = [f"{name} passes KiCad's checks." if good else f"{name} is not ready."]
        out += [str(f) for f in found]
        return "\n".join([*out, *self._warnings(sch, pcb)])

    def _pair(self, name: str) -> tuple[Path | None, Path | None]:
        pcb, sch = self._file(name, ".kicad_pcb"), None
        if pcb and pcb.with_suffix(".kicad_sch").exists():
            sch = pcb.with_suffix(".kicad_sch")
        sch = sch or (None if pcb else self._file(name, ".kicad_sch"))
        if not pcb and not sch:
            raise ToolError("I can't find a KiCad board in your folders.")
        return pcb, sch

    def _checks(self, pcb: Path | None, sch: Path | None) -> list[kicad.Checked]:
        folder = (pcb or sch).parent / "Checks"
        self.brain.policy.check_change(folder)
        return [*([kicad.check_schematic(sch, folder)] if sch else []),
                *([kicad.check_board(pcb, folder)] if pcb else [])]

    def _warnings(self, sch: Path | None, pcb: Path | None) -> list[str]:
        text = []
        with contextlib.suppress(kicad.KicadError):
            text += [f"{n.value} {n.footprint} {n.number}" for n in kicad.parts_list(sch)] \
                if sch else []
        with contextlib.suppress(OSError):
            if pcb:
                text += re.findall(r'\(net (?:\d+ )?"([^"]+)"', pcb.read_text(encoding="utf-8"))
        risks = kicad.dangers("\n".join(text))
        out = ["Not checked by KiCad or me: whether each footprint matches its datasheet. Please "
               "look at that yourself."]
        if risks:
            out.insert(0, f"This board seems to have {' and '.join(risks)} on it. Let somebody who "
                          "knows that well look at it before it is switched on.")
        return out

    def fabricate(self, wish: Wish) -> str:
        pcb, sch = self._pair(wish.name)
        if not pcb:
            raise ToolError(f"{sch.name} has no board next to it yet.")
        self.brain.step("KiCad is checking the rules first")
        found = self._checks(pcb, sch)
        if not wish.anyway and not all(f.passed for f in found):
            return "\n".join([f"I made no files for {pcb.stem}, because it has errors. Say "
                              f"\"export "
                              "them anyway\" if you know they are harmless.", *map(str, found)])
        folder = pcb.parent / "Fabrication"
        self.brain.step("exporting the files for the board house")
        files = kicad.export(pcb, sch, folder)
        if sch:
            files.append(self._parts_file(kicad.parts_list(sch), folder / f"{pcb.stem} parts.csv"))
        self.linked.record("board files", pcb.stem, folder, [pcb, *([sch] if sch else [])], files)
        told = [f"Files for the board house are ready: {', '.join(f.name for f in files)}."]
        told += [f"{f.name}: {'passed' if f.passed else 'has errors'}, {len(f.warnings)} warnings."
                 for f in found]
        return "\n".join([*told, *self._warnings(sch, pcb), f"Saved {files[0]}"])

    @staticmethod
    def _parts_file(lines: list[kicad.Line], out: Path) -> Path:
        import csv
        with out.open("w", encoding="utf-8-sig", newline="") as file:
            write = csv.writer(file)
            write.writerow(("Reference", "Value", "Footprint", "Quantity", "Part number"))
            write.writerows((" ".join(n.refs), n.value, n.footprint, n.each, n.number)
                            for n in lines)
        return out

    # Parts

    def _needs(self, wish: Wish) -> tuple[Path, list[stock.Need]]:
        sch = self._file(wish.name, ".kicad_sch")
        if not sch:
            raise ToolError("I can't find a schematic in your folders.")
        lines = kicad.parts_list(sch)
        if not lines:
            raise ToolError(f"{sch.name} has no parts in it.")
        return sch, self.stock.compare(lines, wish.boards)

    def parts(self, wish: Wish) -> str:
        sch, needs = self._needs(wish)
        missing = [n for n in needs if n.missing]
        count = f"{wish.boards} x {sch.stem}" if wish.boards > 1 else sch.stem
        said = f"{count} needs {len(needs)} different parts, {sum(n.need for n in needs)} pieces."
        if not self.stock.items():
            said += (" I don't know yet what is in your drawers. Say for example: I have 20 10k "
                     "0805 resistors.")
        elif not missing:
            return f"{said} You have all of them."
        else:
            said += f" You have {len(needs) - len(missing)} of them. Missing are {len(missing)}:"
        rows = [f"- {n.missing} x {self._called(n.line)}"
                f"{f' (you have {n.have} of {n.need})' if n.have else ''} for "
                f"{', '.join(n.line.refs[:6])}{' ...' if len(n.line.refs) > 6 else ''}"
                for n in missing[:30]]
        return "\n".join([said, *rows, "Say \"prepare a cart\" for prices and shops."])

    @staticmethod
    def _called(line: kicad.Line) -> str:
        size = stock.package(line.footprint)
        return " ".join(w for w in (line.value, "" if size in line.value else size, line.number
                                    if line.number != line.value else "") if w)

    def country(self) -> str:
        """Where to buy. Many laptops in India are set to the United States, so the clock and
        what the user has said count more than that."""
        told = " ".join(fact for _, fact in self.brain.memory.facts()).lower()
        if re.search(r"\b(?:india|indian|rupees?|inr)\b", told):
            return "IN"
        set_to = windows.country()
        india = -time.timezone == 5.5 * 3600
        return "IN" if not set_to or india and set_to in ("US", "GB") else set_to

    def cart(self, wish: Wish) -> str:
        sch, needs = self._needs(wish)
        missing = [n for n in needs if n.missing]
        if not missing:
            return f"Nothing to buy: you have every part for {wish.boards} x {sch.stem}."
        self.brain.step(f"looking up {len(missing)} parts")
        country = self.country()
        found = shops.look_all([n.line for n in missing], self.brain.web, country, self.brain.step)
        home = {"IN": "INR", "US": "USD", "GB": "GBP"}.get(country, "EUR")
        head = ["Part", "Package", "For", "Need", "Have", "Order", "Shop", "Name in the shop",
                "Price", "Currency", "Total", "In stock", "Number in the shop", "Lifecycle",
                "Lead time", "Link", "Checked at"]
        rows, totals, good, links = [head], {}, 0, []
        for need, offers in zip(missing, found, strict=True):
            line, order = need.line, stock.spare(need)
            start = [self._called(line) if line.number else line.value,
                     stock.package(line.footprint), " ".join(line.refs), need.need, need.have]
            best = next((o for o in offers if o.stock == "in stock" and o.currency == home), None) \
                or next(iter(offers), None)
            if not best:
                rows.append([*start, order, "", "not found, please look yourself", "", "", "", "",
                             "", "", "", "", ""])
                continue
            packs = -(-order // best.pack)
            cost = round(best.price * packs, 2)
            links.append(best.url)
            if best.stock == "in stock":
                good += 1
                totals[best.currency] = totals.get(best.currency, 0) + cost
            rows.append([*start, packs * best.pack, best.shop, best.name, best.price, best.currency,
                         cost, best.stock, best.number or "not stated", best.life, "not stated",
                         best.url, best.at])
        name = f"{sch.stem} shopping list" + (f" for {wish.boards}" if wish.boards > 1 else "")
        out = sch.parent / f"{name}.xlsx"
        self.brain.policy.check_change(out)
        if out.exists():  # made new if it is still as I left it. What the user changed stays
            from ..office import free
            was = next((t.how.get("was", {}) for t in self.linked.all() if str(out) in t.files), {})
            try:
                if was != _sums([out]):
                    raise FileExistsError
                out.unlink()
            except OSError:  # also when it is open in Excel
                out = free(out)
        sheets.write(out, rows)
        self.linked.record("shopping list", sch.stem, sch.parent / name, [sch], [out],
                           {"boards": wish.boards, "name": wish.name, "was": _sums([out])})
        money = " and ".join(f"{neat(v, 6)} {k}".strip() for k, v in totals.items())
        said = [f"The cart is prepared and nothing is ordered. {len(missing)} parts are missing, "
                f"and {good} of them are in stock at a shop"
                + (f", for {money} together, without shipping." if good else ".")]
        if len(links) < len(missing):
            said.append(f"{len(missing) - len(links)} I could not find under their exact name. "
                        f"They "
                        "are marked in the list.")
        said.append("Prices and stock are from the pages of the shops, just now. Lead time and "
                    "whether a part is being discontinued were mostly not stated there.")
        if links:
            pages = list(dict.fromkeys(links))[:10]
            self.brain.offer = (time.time(), lambda: self._open_pages(pages))
            said.append(f"Shall I open the {len(pages)} pages, so you can put them in the basket?")
        return "\n".join([*said, f"Saved {out}"])

    def _open_pages(self, pages: list[str]) -> str:
        for page in pages:
            self.brain.web.learn(page)
            self.brain.tool("open_url", {"url": page})
        return f"{len(pages)} pages are open. Ordering is up to you."

    # The drawers

    def add(self, wish: Wish) -> str:
        item = self.stock.change(wish.name, by=wish.count, place=wish.place)
        return f"You have {item.quantity} x {_item(item)} now."

    def have(self, wish: Wish) -> str:
        known = self.stock.find(wish.name)
        item = self.stock.change(wish.name, to=wish.count, place=wish.place)
        return f"Noted: {item.quantity} x {_item(item)}." + (
            "" if known else f" Your parts are in {self.stock.file}")

    def use(self, wish: Wish) -> str:
        item = self.stock.change(wish.name, by=-wish.count)
        return f"{item.quantity} x {_item(item)} left." + (
            " Time to order more." if item.quantity == 0 else "")

    def many(self, wish: Wish) -> str:
        items = self.stock.items()
        found = [items[n] for n in self.stock.find(wish.name)]
        if not found:
            return f"No {wish.name} in your parts list."
        return "\n".join(f"{i.quantity} x {_item(i)}" + (f", in {i.place}" if i.place else "")
                         for i in found[:15])

    def stocked(self) -> str:
        items = self.stock.items()
        return f"{len(items)} kinds of parts, {sum(i.quantity for i in items)} pieces."

    def _open_stock(self, wish: Wish) -> str:
        if not self.stock.file.exists():
            self.stock.save([])
        return f"{self.stocked()}{self.brain.show_made(self.stock.file)}\nSaved {self.stock.file}"

    # What no longer fits

    def outdated(self, wish: Wish) -> str:
        found = self.linked.outdated()
        if not found:
            return "Everything is up to date with the files it was made from."
        rows = [f"- {thing}, because {why} changed{self._difference(thing)}"
                for thing, why in found]
        self.brain.offer = (time.time(), lambda: self.update(wish))
        return "\n".join(["Out of date:", *rows, "Shall I make them again?"])

    def _difference(self, thing: Made) -> str:
        """What is different, in numbers, if that is easy to say."""
        with contextlib.suppress(*PROBLEMS, OSError, ValueError, StopIteration):
            if thing.what == "enclosure":
                source = next(Path(p) for p in thing.needs if p.endswith(".kicad_pcb"))
                case = enclosure.load(Path(thing.folder) / "enclosure.json")
                if said := differences(case.board, kicad.board(source)):
                    return f": {said}"
        return ""

    def update(self, wish: Wish) -> str:
        found = self.linked.outdated()
        if not found:
            return "Everything is up to date already."
        said, done = [], set()
        for thing, _ in found:
            stopping.check()
            if thing.key in done:
                continue
            done.add(thing.key)
            folder = Path(thing.folder)
            try:
                if thing.what == "enclosure":
                    changed = self._difference(thing).removeprefix(": ")
                    case = self._renewed(folder / "enclosure.json", thing)
                    how = next((t.how for t in self.linked.all()
                                if t.key == ("print file", thing.folder)), None)
                    done.add(("print file", thing.folder))
                    said.append(self._make(case, folder, how, f"The board changed: {changed}."
                                           if changed else "Built again."))
                elif thing.what == "print file":
                    if (design := folder / "enclosure.json").exists():
                        with self._alone(folder, thing.how):
                            said += self._slice_box(design, thing.how)
                    else:
                        said.append(self.slice(Wish("slice", str(next(iter(thing.needs))),
                                                    material=thing.how.get("material", ""),
                                                    infill=thing.how.get("infill", 0))))
                elif thing.what == "board files":
                    said.append(self.fabricate(Wish("fabricate", Path(next(iter(
                        thing.needs))).stem)))
                elif thing.what == "shopping list":
                    said.append(self.cart(Wish("cart", Path(next(iter(thing.needs))).stem,
                                               boards=thing.how.get("boards", 1))))
            except (*PROBLEMS, ToolError) as error:
                said.append(f"{str(thing)[:1].upper()}{str(thing)[1:]} is still out of date: "
                            f"{error}")
        return "\n".join(said)

    def _renewed(self, design: Path, thing: Made) -> Case:
        """The box for the board as it is now, with everything the user chose."""
        case = enclosure.load(design)
        source = next((Path(p) for p in thing.needs if p.endswith(".kicad_pcb")), None)
        if not source or not source.exists():
            return case
        new = kicad.board(source)
        new.source = str(source)
        for o in new.openings:
            for old in case.board.openings:
                if old.name == o.name and old.side == o.side and any(old.moved):
                    o.moved = old.moved
                    o.along, o.bottom = o.along + old.moved[0], o.bottom + old.moved[1]
        new.openings += [o for o in case.board.openings if o.added]
        case.board = new
        return case

    def watch(self) -> None:
        """Say it once when a file changed that other things were made from."""
        found = [(t, why) for t, why in self.linked.outdated()
                 if Path(t.folder) not in self.running]
        state = tuple(sorted((t.what, t.folder, *(self.linked._now(p, t.what) for p in t.needs))
                             for t, _ in found))
        if not found or state in self.told:
            return
        self.told.add(state)
        first, why = found[0]
        names = ", ".join(dict.fromkeys(str(t) for t, _ in found[:4]))
        self.brain.offer = (time.time() + 600, lambda: self.update(Wish("update")))
        self.brain.notice(f"{why} changed{self._difference(first)}. Out of date now: {names}. Say "
                          "\"update the project\" to make them again.")


def differences(old: Board, new: Board) -> str:
    """"60 x 40 mm became 65 x 40 mm; the usb-c J1 moved 3 mm"."""
    out = []
    if (old.length, old.width) != (new.length, new.width):
        out.append(f"{neat(old.length, 4)} x {neat(old.width, 4)} mm became "
                   f"{neat(new.length, 4)} x {neat(new.width, 4)} mm")
    if len(old.holes) != len(new.holes):
        out.append(f"{len(new.holes)} screw holes instead of {len(old.holes)}")
    elif sorted(old.holes) != sorted(new.holes):
        out.append("the screw holes moved")
    before = {o.name: o for o in old.openings if not o.added}
    after = {o.name: o for o in new.openings}
    for name, o in after.items():
        if name not in before:
            out.append(f"a new {name} on the {o.side}")
        elif before[name].side != o.side:
            out.append(f"the {name} went to the {o.side} side")
        elif abs(far := o.along - (before[name].along - before[name].moved[0])) > 0.05:
            out.append(f"the {name} moved {neat(abs(far), 3)} mm")
    out += [f"no {name} any more" for name in before if name not in after]
    if old.above != new.above:
        out.append(f"the highest part is {neat(new.above)} mm instead of {neat(old.above)} mm")
    return "; ".join(out)


def _sums(files: list[Path]) -> dict[str, str]:
    return {str(f): hashlib.sha256(f.read_bytes()).hexdigest()[:16] for f in files}


def _item(item: stock.Item) -> str:
    return f"{item.part} {item.package}".strip()
