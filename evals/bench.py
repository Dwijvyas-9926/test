"""The workbench with the real KiCad and the real Bambu Studio, on Windows.

    python evals/bench.py [slice] [kicad]
"""

import contextlib
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "files")]
place = Path(tempfile.mkdtemp(prefix="bench-"))
os.environ["BENCHMATE_HOME"] = str(place / "data")

import make_board  # noqa: E402

from benchmate import system  # noqa: E402
from benchmate.brain import Brain  # noqa: E402
from benchmate.config import Config  # noqa: E402
from benchmate.workshop import cad, enclosure, kicad, slicer  # noqa: E402

failed = []


def say(fine: bool, what: str, began: float, more: str = "") -> None:
    print(f"{'PASS' if fine else 'FAIL'}  {time.monotonic() - began:5.1f}s  {what}", flush=True)
    if more:
        print("      " + more.replace("\n", "\n      ")[:1800], flush=True)
    if not fine:
        failed.append(what)


def ask(brain, text: str, *wanted: str) -> str:
    began, seen = time.monotonic(), len(brain.events)
    task = brain.submit(text)
    task.thread.join(400)
    replies = [v for k, v in brain.events[seen:] if k in ("reply", "error")]
    said = replies[-1] if replies else "(nothing)"
    say(all(w in said for w in wanted), text, began, said)
    return said


def slicing(brain, project: Path) -> None:
    """A box out of a board, sliced by the real slicer, and changed."""
    ask(brain, "design an enclosure for my sensor board and slice it", "65 x 45 x",
        "all 6 checks", "Sliced by Bambu Studio", "g of Bambu PLA Basic", "Textured PEI Plate")
    ask(brain, "make it 5 mm taller", "Before it was", "Sliced by Bambu Studio")
    ask(brain, "slice it in PETG with 30% infill", "PETG", "30% infill")
    ask(brain, "what is out of date", "up to date")
    make_board.write(project, 70)
    ask(brain, "what is out of date", "60 x 40 mm became 70 x 40 mm")
    ask(brain, "yes", "75 x 45 x", "Sliced by Bambu Studio")
    began, file = time.monotonic(), project / "Enclosure" / "sensor_board.gcode.3mf"
    with zipfile.ZipFile(file) as pack:
        code = pack.read("Metadata/plate_1.gcode").decode("utf-8", "replace")
    say("G1 " in code and len(code) > 100_000, "the print file holds real instructions", began,
        f"{len(code) // 1000} kB of G-code")
    heat = [line for line in code.splitlines() if re.match(
        r"; (?:curr_bed_type|textured_plate_temp\w*) =|M1[49]0 ", line)][:8]
    say(any("Textured PEI Plate" in h for h in heat), "the bed is heated for the plate", began,
        " | ".join(heat))
    ask(brain, "print it", "is open in Bambu Studio", "press Print there")
    began = time.monotonic()
    for _ in range(60):
        if any("bambu" in w[2].lower() for w in system.windows_open()):
            break
        time.sleep(1)
    say(any("bambu" in w[2].lower() for w in system.windows_open()), "Bambu Studio is on the "
        "screen", began, str([w[1:] for w in system.windows_open()]))
    for printer, material in (("Bambu Lab P1S", ""), ("Bambu Lab A1 mini", "PETG"),
                              ("Bambu Lab X1C", "ABS")):
        began = time.monotonic()
        try:
            done = slicer.cut([project / "Enclosure" / "sensor_board lid.stl"],
                              place / f"{printer}.gcode.3mf", printer, material)
            say(printer.split()[-1] in done.printer or "Carbon" in done.printer,
                f"slice for the {printer} {material}", began, f"{done}")
        except slicer.SliceError as error:
            say(False, f"slice for the {printer} {material}", began, str(error))


def boards(brain, project: Path) -> None:
    """The rule checks and the exports, and every sample board that comes with KiCad."""
    said = ask(brain, "check my sensor board", "Design rules of the board (DRC)",
               "Electrical rules of the schematic (ERC)")
    ask(brain, "export the gerbers", *(["I made no files"] if "not ready" in said else ["zip"]))
    ask(brain, "export the gerbers for my sensor board anyway", "gerbers.zip", "placement.csv")
    began = time.monotonic()
    with zipfile.ZipFile(project / "Fabrication" / "sensor_board gerbers.zip") as pack:
        names = sorted(pack.namelist())
        sizes = [i.file_size for i in pack.infolist()]
    say(len(names) > 6 and min(sizes) > 0 and any(n.endswith(".drl") for n in names),
        "the zip holds copper, mask, outline and drill files", began, ", ".join(names))
    share = kicad.program().parents[1] / "share" / "kicad"
    read = built = listed = real = 0
    files = sorted(share.rglob("*.kicad_pcb"))
    began = time.monotonic()
    slow = 0.0
    for file in files:
        try:
            board = kicad.board(file)
            read += 1
            start = time.monotonic()
            with contextlib.suppress(kicad.KicadError, cad.CadError):
                (place / "models").mkdir(exist_ok=True)
                kicad.measure(board, file, place / "models" / f"{file.stem}.step")
            spent = time.monotonic() - start
            slow = max(slow, spent)
            real += bool(board.model)
        except kicad.KicadError as error:
            print(f"      {file.name}: {error}")
            continue
        case = enclosure.Case(board)
        if problems := case.problems():
            print(f"      {file.name}: {board.length:g} x {board.width:g}, "
                  f"{' '.join(problems)[:200]}")
            continue
        folder = place / "samples" / file.stem
        folder.mkdir(parents=True, exist_ok=True)
        enclosure.save(case, folder / "enclosure.json")
        try:
            made = cad.make("enclosure", folder / "enclosure.json", folder)
            bad = [c for c in made["checks"] if not c["ok"]]
            built += not bad
            openings = ", ".join(f"{o.name} {o.side}" for o in board.openings[:6])
            print(f"      {file.name}: {board.length:g} x {board.width:g} mm, {len(board.holes)} "
                  f"holes, {openings or 'no connectors'}. {bad or 'fits'}. Measured: "
                  f"{bool(board.model)}, {spent:.1f} s, {board.above:g} mm high. "
                  f"{'; '.join(board.assumed)}"[:700], flush=True)
        except cad.CadError as error:
            print(f"      {file.name}: {error}", flush=True)
    say(read >= len(files) - 2, f"{read} of {len(files)} sample boards of KiCad are read", began)
    print(f"      {real} of {read} were measured from 3D models, at most {slow:.1f} s", flush=True)
    say(built >= read * 0.8, f"a box that passes every check for {built} of them", began)
    began, sheets = time.monotonic(), sorted(share.rglob("*.kicad_sch"))
    for file in sheets:
        try:
            kicad.parts_list(file)
            listed += 1
        except kicad.KicadError as error:
            print(f"      {file.name}: {error}")
    say(listed >= len(sheets) - 2, f"{listed} of {len(sheets)} schematics are read", began)
    good = 0
    began = time.monotonic()
    tops = [f for f in sheets if f.with_suffix(".kicad_pro").exists() and "demos" in f.parts][:8]
    for file in tops:
        try:
            found = kicad.check_schematic(file, place / "checks")
            print(f"      {file.name}: {str(found).splitlines()[0]}", flush=True)
            good += 1
        except kicad.KicadError as error:
            print(f"      {file.name}: {error}")
    say(good == len(tops), f"{good} of {len(tops)} schematics were checked", began)


def main() -> None:
    documents = place / "Documents"
    project = documents / "Sensor"
    make_board.write(project)
    brain = Brain(Config(folders=[str(documents)]), lambda kind, task, value: brain.events.append(
        (kind, value)) if kind != "step" else None)
    brain.events = []
    brain.bench._show = lambda picture: None
    brain.memory.remember("My printer is a Bambu Lab A1")
    wanted = sys.argv[1:] or ["slice", "kicad"]
    try:
        if "slice" in wanted:
            slicing(brain, project)
        if "kicad" in wanted:
            boards(brain, project)
    finally:
        brain.close()
        shutil.rmtree(place, ignore_errors=True)
    print(f"\n{len(failed)} failed" if failed else "\nEverything passed.")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
