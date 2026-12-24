"""Slices with the slicer that is installed, without its window, and reads what it worked out.

Nothing here can start a printer. The result is a file, and printing it is a click in the slicer.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import stopping
from ..windows import NO_WINDOW

PLACES = (("Bambu Studio", "Bambu Studio/bambu-studio.exe", "BambuStudio"),
          ("OrcaSlicer", "OrcaSlicer/orca-slicer.exe", "OrcaSlicer"))
NICK = {"x1c": "x1 carbon", "x1 carbon": "x1 carbon", "ender-3": "ender-3", "ender 3": "ender-3"}


class SliceError(ValueError):
    """Why there is no print file, in plain words."""

# The build plates by the name the slicer gives them, and where a filament keeps its heat for them
PLATES = {"Textured PEI Plate": "textured_plate_temp", "High Temp Plate": "hot_plate_temp",
          "Engineering Plate": "eng_plate_temp", "Cool Plate": "cool_plate_temp"}


@dataclass
class Slicer:
    name: str
    program: Path
    settings: Path  # where it keeps the choices of the user

    @property
    def profiles(self) -> Path:
        return self.program.parent / "resources" / "profiles"

    def chosen(self) -> dict:
        """The printer, quality and filament that were last chosen in its window."""
        try:
            text = (self.settings / f"{self.settings.name}.conf").read_text(encoding="utf-8")
            data = json.JSONDecoder().raw_decode(text.lstrip())[0]
        except (OSError, ValueError):
            return {}
        presets = data.get("presets") if isinstance(data, dict) else None
        if not isinstance(presets, dict):
            return {}
        many = presets.get("filaments") or [""]
        return {"filament": many[0] if isinstance(many, list) else many} | presets


@dataclass
class Sliced:
    file: Path
    seconds: float
    grams: float
    printer: str
    quality: str
    filament: str
    by: str
    infill: float = 0
    plate: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def time(self) -> str:
        hours, minutes = divmod(max(1, round(self.seconds / 60)), 60)
        return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def installed() -> Slicer:
    for name, path, folder in PLACES:
        for root in ("ProgramFiles", "LOCALAPPDATA"):
            base = Path(os.environ.get(root, "C:/Program Files"))
            for program in (base / path, base / "Programs" / path):
                if program.is_file():
                    return Slicer(name, program, Path(os.environ.get("APPDATA", "")) / folder)
    raise SliceError("I need Bambu Studio or OrcaSlicer to slice, and neither is installed in its "
                     "usual place.")


def _words(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9.+]+", " ", text.lower()).split())


def _presets(slicer: Slicer, kind: str) -> dict[str, Path]:
    """All presets by name. Those the user made come last, so they win."""
    found = {p.stem: p for p in sorted(slicer.profiles.glob(f"*/{kind}/**/*.json"))}
    return found | {p.stem: p for p in sorted(slicer.settings.glob(f"user/*/{kind}/**/*.json"))}


def whole(name: str, presets: dict[str, Path], depth: int = 0) -> dict:
    """A preset with everything it builds upon. The command line does not add that itself: it
    slices with wrong speeds and reports success."""
    if name not in presets:
        raise SliceError(f"The slicer has no preset called {name}.")
    if depth > 20:
        raise SliceError(f"The preset {name} builds upon itself.")
    own = json.loads(presets[name].read_text(encoding="utf-8"))
    made: dict = {}
    if own.get("inherits"):
        made |= whole(own["inherits"], presets, depth + 1)
    parts = own.get("include") or []
    for part in [parts] if isinstance(parts, str) else parts:
        made |= {k: v for k, v in whole(part, presets, depth + 1).items()
                 if k not in ("name", "type", "from", "instantiation", "setting_id")}
    return made | {k: v for k, v in own.items() if k not in ("inherits", "include")}


def machine(slicer: Slicer, printer: str, presets: dict[str, Path]) -> str:
    """The preset for a printer, with the usual 0.4 nozzle. Without a name, the one chosen in the
    slicer."""
    if not printer:
        name = slicer.chosen().get("machine", "")
        if name in presets:
            return name
        raise SliceError("Which printer do you have? Say for example: my printer is a Bambu A1.")
    asked = _words(printer).removeprefix("bambu lab ").removeprefix("bambu ")
    asked = NICK.get(asked, asked)
    nozzle = [n for n in presets if re.search(r"\b0\.4 nozzle$", n)]
    exact = [n for n in nozzle if _words(n).removesuffix(" 0.4 nozzle") in
             (asked, f"bambu lab {asked}", f"creality {asked}", f"prusa {asked}")]
    close = exact or [n for n in nozzle if re.search(rf"\b{re.escape(asked)}\b", _words(n))]
    if not close:
        raise SliceError(f"{slicer.name} has no preset for the printer \"{printer}\".")
    return min(close, key=len)


def _fits(name: str, presets: dict[str, Path], printer: str) -> bool:
    try:
        allowed = whole(name, presets).get("compatible_printers") or []
    except (SliceError, ValueError, OSError):
        return False
    return printer in allowed


def _filament(material: str, printer: str, slicer: Slicer, presets: dict[str, Path],
              default: str) -> str:
    chosen = slicer.chosen().get("filament", "")
    if not material:
        return chosen if chosen in presets and _fits(chosen, presets, printer) else default
    if re.search(rf"\b{re.escape(material)}\b", default, re.I):
        return default
    named = [n for n in presets if re.search(rf"\b{re.escape(material)}\b", n, re.I)
             and "@base" not in n]
    named.sort(key=lambda n: (not n.startswith("Generic"), len(n)))
    for name in named[:60]:
        if _fits(name, presets, printer):
            return name
    raise SliceError(f"{slicer.name} has no {material.upper()} preset for the {printer}.")


def _plate(device: dict, stuff: dict) -> str:
    """The build plate decides the bed temperature. Without a word about it, the slicer takes the
    smooth cold one, which is wrong for most printers and refuses PETG."""
    def heat(name: str) -> float:
        given = stuff.get(PLATES[name], 0)
        return float((given[0] if isinstance(given, list) else given) or 0)
    usual = str(device.get("default_bed_type") or "Textured PEI Plate")
    if usual not in PLATES or heat(usual):
        return usual
    return next((name for name in PLATES if heat(name)), usual)


def cut(models: list[Path], out: Path, printer: str = "", material: str = "", infill: float = 0,
        supports: bool | None = None, slicer: Slicer | None = None) -> Sliced:
    """Slice the models onto one plate. out: the .gcode.3mf to write."""
    slicer = slicer or installed()
    machines = _presets(slicer, "machine")
    name = machine(slicer, printer, machines)
    device = whole(name, machines)
    processes, filaments = _presets(slicer, "process"), _presets(slicer, "filament")
    quality = slicer.chosen().get("process", "") if not printer or (
        slicer.chosen().get("machine") == name) else ""
    if quality not in processes or not _fits(quality, processes, name):
        quality = str(device.get("default_print_profile", ""))
    default = device.get("default_filament_profile") or [""]
    filament = _filament(material, name, slicer, filaments,
                         default[0] if isinstance(default, list) else default)
    process, stuff = whole(quality, processes), whole(filament, filaments)
    plate = _plate(device, stuff)
    process["curr_bed_type"] = plate
    if infill:
        process["sparse_infill_density"] = f"{infill:g}%"
    if supports is not None:
        process["enable_support"] = "1" if supports else "0"
    with tempfile.TemporaryDirectory(prefix="benchmate-slice-") as place:
        room = Path(place)
        for file, data in (("machine", device), ("process", process), ("filament", stuff)):
            (room / f"{file}.json").write_text(json.dumps(data | {"from": "system"}),
                                               encoding="utf-8")
        copies = []
        for n, model in enumerate(models, 1):  # its command line stumbles over some letters
            copies.append(room / f"model{n}{model.suffix.lower()}")
            copies[-1].write_bytes(model.read_bytes())
        try:
            done = stopping.run(
                [str(slicer.program), "--slice", "0", "--debug", "1", "--arrange", "1",
                 "--load-settings", f"{room / 'machine.json'};{room / 'process.json'}",
                 "--load-filaments", str(room / "filament.json"), "--outputdir", str(room),
                 "--export-3mf", "plate.gcode.3mf", *map(str, copies)],
                600, cwd=room, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise SliceError("Slicing took more than ten minutes, so I stopped it.") from None
        except OSError as error:
            raise SliceError(f"{slicer.name} did not start: {error.strerror}.") from None
        made = _result(room, out, done.returncode, name, quality, filament, slicer)
        made.plate = plate
        return made


def _result(room: Path, out: Path, code: int, printer: str, quality: str, filament: str,
            slicer: Slicer) -> Sliced:
    """What the slicer says about its work. A file alone is no proof."""
    try:
        told = json.loads((room / "result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise SliceError(f"{slicer.name} stopped without a result (code {code}).") from None
    plates = told.get("sliced_plates") or []
    if told.get("return_code") or not plates:
        raise SliceError(f"{slicer.name} could not slice it: "
                         f"{told.get('error_string') or 'no reason given'}")
    seconds = sum(p.get("total_predication") or 0 for p in plates)
    grams = sum(f.get("total_used_g") or 0 for p in plates for f in p.get("filaments") or [])
    if seconds <= 0 or grams <= 0:
        raise SliceError(f"{slicer.name} gave no time or weight, so I don't trust the file.")
    made = room / "plate.gcode.3mf"
    if not made.is_file():
        raise SliceError(f"{slicer.name} wrote no print file.")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(made.read_bytes())
    warnings = [w for p in plates if (w := str(p.get("warning_message") or "").strip())]
    if len(plates) > 1:
        warnings.append(f"It needs {len(plates)} plates.")
    return Sliced(out, seconds, grams, printer, quality, filament, slicer.name,
                  float(told.get("sparse_infill_density") or 0), warnings=warnings)
