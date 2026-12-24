"""A printable box around a circuit board. Everything follows from the board and a few choices,
so changing one number builds all of it again.

The design is a small text file, enclosure.json, that can be read and edited by hand.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .boards import Board, Opening, from_data
from .quantities import neat

LIP = 2.4  # how deep the lid goes into the box
LEDGE = 1.0  # wall that stays around a plug that has to come close
SCREWS = ((2.0, "M2", 1.6), (2.4, "M2", 1.6), (2.9, "M2.5", 2.05), (3.6, "M3", 2.5),
          (4.6, "M4", 3.3))  # hole in the board up to, screw, hole for it in the plastic


@dataclass
class Case:
    """The choices. All in mm."""
    board: Board
    wall: float = 2.0
    floor: float = 2.0
    lid: float = 2.0
    gap: float = 0.5  # between the board and the walls
    room: float = LIP + 0.4  # above the highest part, so the lid's lip stays clear of it
    radius: float = 3.0  # of the upright corners
    stand: float = 0.0  # height the board stands on, 0 for as much as the pins need
    fit: float = 0.2  # between the lid and the box
    vents: bool = False
    extra: tuple[float, float, float] = (0, 0, 0)  # added to length, width and height
    notes: list[str] = field(default_factory=list)

    @property
    def standing(self) -> float:
        return max(self.stand or max(3.0, self.board.below + 1), self.board.below)

    @property
    def board_top(self) -> float:
        return self.floor + self.standing + self.board.thickness

    @property
    def rim(self) -> float:
        """Where the walls end and the lid begins."""
        b = self.board
        highest = max([b.above, *(o.bottom + o.height for o in b.openings)])
        return self.board_top + highest + self.room + self.extra[2]

    @property
    def inside(self) -> tuple[float, float, float, float]:
        """x0, y0, x1, y1 of the hollow, with the board's corner at 0, 0."""
        b, more = self.board, self.extra
        return (-self.gap - more[0] / 2, -self.gap - more[1] / 2,
                b.length + self.gap + more[0] / 2, b.width + self.gap + more[1] / 2)

    @property
    def outside(self) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = self.inside
        return x0 - self.wall, y0 - self.wall, x1 + self.wall, y1 + self.wall

    @property
    def size(self) -> tuple[float, float, float]:
        x0, y0, x1, y1 = self.outside
        return x1 - x0, y1 - y0, self.rim + self.lid

    def problems(self) -> list[str]:
        """What cannot be built, in plain words."""
        b, found = self.board, []
        if min(b.length, b.width) < 5 or max(b.length, b.width) > 400:
            found.append(f"A board of {neat(b.length)} by {neat(b.width)} mm can't be right.")
        if self.wall < 0.8:
            found.append("Walls thinner than 0.8 mm don't print.")
        if self.wall > 20 or self.floor > 20 or self.lid > 20:
            found.append("Walls of more than 20 mm can't be right.")
        if self.gap < 0.1:
            found.append("The board needs at least 0.1 mm of room on each side.")
        for x, y, size in b.holes:
            if not (size / 2 <= x <= b.length - size / 2 and size / 2 <= y <= b.width - size / 2):
                found.append(f"The hole at {neat(x)}, {neat(y)} is not on the board.")
        for o in b.openings:
            long = b.length if o.side in ("front", "back") else b.width
            if not o.width / 2 <= o.along <= long - o.width / 2:
                found.append(f"The {o.name} opening is over the edge of the {o.side} side: its "
                             f"middle is at {neat(o.along)} mm and the side is {neat(long)} mm "
                             "long.")
        for n, o in enumerate(b.openings):
            for other in b.openings[n + 1:]:
                if o.side == other.side and abs(o.along - other.along) < (
                        o.width + other.width) / 2 - 1:
                    found.append(f"The {o.name} and the {other.name} on the {o.side} side are in "
                                 "the same place.")
        return found


def save(case: Case, path: Path) -> None:
    data = {f.name: getattr(case, f.name) for f in fields(case)}
    data["board"] = asdict(case.board)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load(path: Path) -> Case:
    data = json.loads(path.read_text(encoding="utf-8"))
    data["board"] = from_data(data["board"])
    data["extra"] = tuple(data.get("extra", (0, 0, 0)))
    known = {f.name for f in fields(Case)}
    return Case(**{k: v for k, v in data.items() if k in known})


def screw(hole: float) -> tuple[str, float] | None:
    """The screw that fits a hole in the board, and the hole it cuts its thread in."""
    return next(((name, pilot) for up_to, name, pilot in SCREWS if hole <= up_to), None)


# Building. `shapes` is only there in the process that does it.


def _through(shapes, case: Case, o: Opening, more: float = 0.4):
    """The hole in the wall for a connector, and the room for the body of its plug."""
    x0, y0, x1, y1 = case.outside
    ix0, iy0, ix1, iy1 = case.inside
    bottom = case.board_top + o.bottom
    a, b, low, high = (o.along - o.width / 2 - more, o.along + o.width / 2 + more,
                       bottom - more, bottom + o.height + more)
    far = 3.0  # goes in far enough for the edge of the lid too

    def block(a, b, low, high, start, end):
        if o.side == "left":
            return shapes.box(x0 - start, a, low, ix0 + end, b, high)
        if o.side == "right":
            return shapes.box(ix1 - end, a, low, x1 + start, b, high)
        if o.side == "front":
            return shapes.box(a, y0 - start, low, b, iy0 + end, high)
        return shapes.box(a, iy1 - end, low, b, y1 + start, high)
    if o.round:
        middle, across = bottom + o.height / 2, o.width + 2 * more
        if o.side in ("left", "right"):
            start = x0 - 1 if o.side == "left" else ix1 - far
            tool = shapes.cylinder(start, o.along, middle, across, case.wall + far + 1, "x")
        else:
            start = y0 - 1 if o.side == "front" else iy1 - far
            tool = shapes.cylinder(o.along, start, middle, across, case.wall + far + 1, "y")
    else:
        tool = block(a, b, low, high, 1, far)
    if o.plug[0] and case.wall > LEDGE:
        middle = bottom + o.height / 2
        wide, tall = o.plug[0] / 2 + more, o.plug[1] / 2 + more
        tool = shapes.join(tool, block(o.along - wide, o.along + wide, middle - tall,
                                       middle + tall, 1, -LEDGE))
    return tool


def _ridges(shapes, case: Case, thick: float) -> list:
    """Two small ridges along the long sides that click into the walls."""
    x0, y0, x1, y1 = case.inside
    z, more = case.rim - LIP / 2, case.fit
    longer = 0.3 if thick > 1 else 0  # the groove, a little longer than what goes in
    if x1 - x0 >= y1 - y0:
        start, long = x0 + (x1 - x0) * 0.25 - longer, (x1 - x0) * 0.5 + 2 * longer
        return [shapes.cylinder(start, y, z, thick, long, "x") for y in (y0 + more, y1 - more)]
    start, long = y0 + (y1 - y0) * 0.25 - longer, (y1 - y0) * 0.5 + 2 * longer
    return [shapes.cylinder(x, start, z, thick, long, "y") for x in (x0 + more, x1 - more)]


def _rests(case: Case) -> list[tuple[float, float]]:
    """Where a board without screw holes lies: its four corners."""
    b = case.board
    return [(x, y) for x in (0, b.length) for y in (0, b.width)]


def build(shapes, case: Case) -> dict:
    """The box, the lid as it sits, and the board to check them against."""
    b = case.board
    x0, y0, x1, y1 = case.outside
    ix0, iy0, ix1, iy1 = case.inside
    inner = max(case.radius - case.wall, 0.0)
    base = shapes.cut(
        shapes.rounded(x0, y0, 0, x1, y1, case.rim, case.radius),
        shapes.rounded(ix0, iy0, case.floor, ix1, iy1, case.rim + 1, inner))
    under = case.floor + case.standing
    pillars, drills = [], []
    for x, y, size in b.holes:
        found = screw(size)
        name, pilot = found or ("", size * 0.8)
        across = min(max(pilot + 2.4, size + 2), 2 * min(x, y, b.length - x, b.width - y) + 2)
        across = max(across, pilot + 1.6)
        pillars.append(shapes.cylinder(x, y, case.floor - 0.2, across, case.standing + 0.2))
        drills.append(shapes.cylinder(x, y, case.floor + 0.6, pilot, case.standing + 1))
    if not b.holes:
        reach = min(4.0, b.length / 4, b.width / 4)
        for x, y in _rests(case):
            to_x, to_y = (reach if x == 0 else x - reach), (reach if y == 0 else y - reach)
            from_x, from_y = (ix0 - 0.2 if x == 0 else ix1 + 0.2), (
                iy0 - 0.2 if y == 0 else iy1 + 0.2)
            pillars.append(shapes.box(from_x, from_y, case.floor - 0.2, to_x, to_y, under))
    base = shapes.join(base, *pillars)
    tools = [_through(shapes, case, o) for o in b.openings]
    base = shapes.cut(base, *drills, *tools, *_ridges(shapes, case, 1.2))

    f, deep, thin = case.fit, LIP, 1.2
    lip = shapes.cut(
        shapes.rounded(ix0 + f, iy0 + f, case.rim - deep, ix1 - f, iy1 - f, case.rim + 0.2,
                       max(inner - f, 0)),
        shapes.rounded(ix0 + f + thin, iy0 + f + thin, case.rim - deep - 1, ix1 - f - thin,
                       iy1 - f - thin, case.rim + 1, max(inner - f - thin, 0)))
    lid = shapes.join(shapes.rounded(x0, y0, case.rim, x1, y1, case.rim + case.lid, case.radius),
                      lip, *_ridges(shapes, case, 0.9))
    slots = []
    if case.vents:
        wide, count = (ix1 - ix0) * 0.6, int(max(1, (iy1 - iy0 - 12) // 5))
        for n in range(count):
            y = (iy0 + iy1) / 2 + (n - (count - 1) / 2) * 5
            middle = (ix0 + ix1) / 2
            slots.append(shapes.box(middle - wide / 2, y - 1, case.rim - 0.5, middle + wide / 2,
                                    y + 1, case.rim + case.lid + 1))
    lid = shapes.cut(lid, *tools, *slots)

    top = case.board_top
    board = shapes.box(0, 0, under, b.length, b.width, top)
    if b.holes:
        board = shapes.cut(board, *(shapes.cylinder(x, y, under - 1, size, b.thickness + 2)
                                    for x, y, size in b.holes))
    inset = 1.0  # parts seldom reach the very edge
    parts = shapes.box(inset, inset, top, b.length - inset, b.width - inset, top + b.above)
    plugs = [_plug(shapes, case, o) for o in b.openings]
    return {"base": base, "lid": lid, "board": board, "parts": parts, "plugs": plugs}


def _plug(shapes, case: Case, o: Opening):
    """The connector itself, drawn out through the wall, to see that nothing is in its way."""
    x0, y0, x1, y1 = case.outside
    b, z = case.board, case.board_top + o.bottom
    low, high = o.along - o.width / 2, o.along + o.width / 2
    if o.round:
        middle = z + o.height / 2
        if o.side in ("left", "right"):
            start, end = (x0 - 2, 2) if o.side == "left" else (b.length - 2, x1 + 2)
            return shapes.cylinder(start, o.along, middle, o.width, end - start, "x")
        start, end = (y0 - 2, 2) if o.side == "front" else (b.width - 2, y1 + 2)
        return shapes.cylinder(o.along, start, middle, o.width, end - start, "y")
    return {
        "left": lambda: shapes.box(x0 - 2, low, z, 2, high, z + o.height),
        "right": lambda: shapes.box(b.length - 2, low, z, x1 + 2, high, z + o.height),
        "front": lambda: shapes.box(low, y0 - 2, z, high, 2, z + o.height),
        "back": lambda: shapes.box(low, b.width - 2, z, high, y1 + 2, z + o.height),
    }[o.side]()


def _collisions(shapes, case: Case, made: dict) -> list[str]:
    """Which of the real parts are inside a wall, the lid or a pillar, and where."""
    x0, y0, x1, y1 = case.inside
    under, found = case.floor + case.standing, []
    for part in made["real"]:
        a, b, low, c, d, high = shapes.about(part)
        if a > x0 + 2 and b > y0 + 2 and c < x1 - 2 and d < y1 - 2 and low > under - 0.01 and (
                high < case.rim - LIP):
            continue  # nowhere near anything
        hit = shapes.overlap(made["base"], part) + shapes.overlap(made["lid"], part)
        if hit > 0.05:
            found.append(f"{hit:.1f} mm³ in the way at {(a + c) / 2:.0f}, {(b + d) / 2:.0f} mm")
    return found


def check(shapes, case: Case, made: dict) -> list[dict]:
    """Measured on the finished shapes, not on what was asked for."""
    base, lid, board, parts = (made[n] for n in ("base", "lid", "board", "parts"))
    found = []

    def say(what: str, fine: bool, measured: str) -> None:
        found.append({"what": what, "ok": bool(fine), "measured": measured})
    say("Both parts are closed solids", all(
        shapes.sound(s) and shapes.solids(s) == 1 for s in (base, lid)),
        f"{shapes.solids(base)} and {shapes.solids(lid)} solid")
    low = shapes.size(shapes.together([base, lid]))
    real = [low[n + 3] - low[n] for n in range(3)]
    say("The size is as planned", all(abs(r - w) < 0.02 for r, w in zip(real, case.size)),
        " x ".join(f"{r:.1f}" for r in real) + " mm")
    hit = shapes.overlap(base, board) + shapes.overlap(lid, board)
    say("The board goes in", hit < 0.01, f"{hit:.2f} mm³ in the way")
    hit = shapes.overlap(base, parts) + shapes.overlap(lid, parts)
    space = shapes.distance(lid, parts)
    say("The parts on it fit under the lid", hit < 0.01 and space > 0.2,
        f"{space:.1f} mm of room" if hit < 0.01 else f"{hit:.1f} mm³ in the way")
    if made.get("real"):
        bad = _collisions(shapes, case, made)
        say("The real parts touch nothing, going by KiCad's 3D models", not bad,
            f"{len(made['real'])} parts" if not bad else "; ".join(bad[:4]))
    hit = shapes.overlap(base, lid)
    say("The lid closes", hit < 0.01, f"{hit:.2f} mm³ in the way, {case.fit:g} mm of play")
    if made["plugs"]:
        hits = [shapes.overlap(base, p) + shapes.overlap(lid, p) for p in made["plugs"]]
        bad = [o.name for o, h in zip(case.board.openings, hits) if h > 0.01]
        say("Every connector can be reached", not bad,
            f"{len(hits)} openings" if not bad else "in the way: " + ", ".join(bad))
    return found
