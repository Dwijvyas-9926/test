"""Builds 3D parts in a process of its own, so that Stop and a crash of the CAD kernel are harmless.

    python -m benchmate.workshop.cad enclosure.json FOLDER     prints what was measured, as JSON
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from .. import stopping
from ..windows import NO_WINDOW

COLOURS = {"base": (188, 196, 204), "lid": (226, 180, 92), "board": (74, 140, 96),
           "part": (188, 196, 204), "parts": (92, 98, 106)}


class CadError(ValueError):
    """Why it could not be built, in plain words."""


def make(kind: str, design: Path, folder: Path) -> dict:
    """Build a design file. Returns the files, the checks and the sizes."""
    try:
        done = stopping.run(
            [sys.executable, "-m", "benchmate.workshop.cad", kind, str(design), str(folder)], 180,
            cwd=Path(__file__).parents[2], creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise CadError("Building it took more than three minutes, so I stopped.") from None
    lines = done.stdout.decode("utf-8", errors="replace").strip().splitlines()
    if done.returncode or not lines:
        why = done.stderr.decode("utf-8", errors="replace").strip().splitlines()
        if any("No module named 'OCP" in line for line in why):
            raise CadError("The CAD part of Benchmate is missing. Please install Benchmate again.")
        raise CadError(why[-1].split(": ", 1)[-1] if why else "The CAD kernel stopped.")
    return json.loads(lines[-1])


def _model(file: Path) -> tuple[list, tuple]:
    """The parts of a board and the board itself, from a STEP file: the solids other than the
    board, and the corners of the board."""
    from . import shapes
    found = [(s, shapes.about(s)) for s in shapes.each(shapes.read_step(file))]
    if not found:
        raise CadError("There are no solids in the 3D model of the board.")
    board, _ = max(found, key=lambda f: (f[1][3] - f[1][0]) * (f[1][4] - f[1][1]))
    return [s for s, _ in found if s is not board], shapes.size(board)


def _measure(file: Path, folder: Path) -> dict:
    """Where the real parts of a board are. From its lower left corner, and from its top."""
    from . import shapes
    parts, (x0, y0, z0, x1, y1, z1) = _model(file)
    end, corners = time.monotonic() + 40, []
    for part in parts:  # the exact way takes long for a part with many curves
        found = (shapes.size if time.monotonic() < end else shapes.about)(part)
        corners.append([round(v - o, 3) for v, o in zip(found, (x0, y0, z1) * 2)])
    return {"board": [round(v, 3) for v in (x1 - x0, y1 - y0, z1 - z0)], "parts": corners}


def _real_parts(case) -> list:
    """The real parts, where they are in the box."""
    from . import shapes
    if not case.board.model or not Path(case.board.model).is_file():
        return []
    parts, (x0, y0, _, _, _, z1) = _model(Path(case.board.model))
    return [shapes.moved(p, -x0, -y0, case.board_top - z1) for p in parts]


def _enclosure(design: Path, folder: Path) -> dict:
    from . import enclosure, render, shapes, solids
    case = enclosure.load(design)
    made = enclosure.build(shapes, case)
    made["real"] = _real_parts(case)
    checks = enclosure.check(shapes, case, made)
    name, files = case.board.name, {}

    def out(what: str, kind: str) -> Path:
        files[what] = str(folder / f"{name} {what}.{kind}")
        return Path(files[what])
    shapes.step(shapes.together([made["base"], made["lid"]]), out("enclosure", "step"),
                f"{name} enclosure")
    # Lying as they are printed: the box as it stands, the lid upside down next to it
    x0, y0, x1, y1 = case.outside
    base = shapes.moved(made["base"], -x0, -y0)
    lid = shapes.moved(shapes.turned(made["lid"], 180, "x"), -x0, 2 * y1 - 2 * y0 + 6 + y0,
                       case.rim + case.lid)
    shapes.stl(base, out("box", "stl"))
    shapes.stl(shapes.moved(lid, 0, -(y1 - y0) - 6), out("lid", "stl"))
    shapes.stl(shapes.together([base, lid]), out("to print", "stl"))

    def corners(shape, file="x"):
        path = folder / f".{file}.stl"
        shapes.stl(shape, path, 0.1)
        try:
            return solids.read(path).corners
        finally:
            path.unlink()
    parts = {n: corners(made[n]) for n in ("base", "lid", "board")}
    on_it = [corners(shapes.together(made["real"]), "parts")] if made["real"] else []
    if on_it and len(on_it[0]) > 90_000:  # too much to draw in a second
        on_it = []
    sides = [o.side for o in case.board.openings] or ["front"]
    busy = max(("left", "right", "front", "back"), key=sides.count)
    turn = {"left": -58, "right": 58, "front": -28, "back": 152}[busy]
    tall = case.size[2]
    open_ = render.draw([render.Part(parts["base"], COLOURS["base"]),
                         render.Part(parts["board"], COLOURS["board"], tall * 0.9),
                         *(render.Part(p, COLOURS["parts"], tall * 0.9) for p in on_it),
                         render.Part(parts["lid"], COLOURS["lid"], tall * 1.5)], 760, 620, turn)
    closed = render.draw([render.Part(parts["base"], COLOURS["base"]),
                          render.Part(parts["lid"], COLOURS["lid"])], 760, 620, turn, 18)
    size = " x ".join(f"{v:.1f}" for v in case.size)
    fine = sum(c["ok"] for c in checks)
    render.sheet([(open_, "Open, with the board"), (closed, "Closed")], f"{name} enclosure", [
        f"Outside {size} mm. Walls {case.wall:g} mm. Fit checks: {fine} of {len(checks)} passed.",
    ]).save(out("enclosure picture", "png"))
    return {
        "files": files, "checks": checks, "size": [round(v, 2) for v in case.size],
        "volume": round(shapes.volume(made["base"]) + shapes.volume(made["lid"]), 1),
    }


KINDS = {"enclosure": _enclosure, "measure": _measure}


def main() -> None:
    kind, design, folder = sys.argv[1:4]
    Path(folder).mkdir(parents=True, exist_ok=True)
    print(json.dumps(KINDS[kind](Path(design), Path(folder))))


if __name__ == "__main__":
    main()
