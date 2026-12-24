"""KiCad projects: what is on a board and in a schematic, read from the files themselves, and the
checks and exports of KiCad's own command line program."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from math import cos, radians, sin
from pathlib import Path

from .. import stopping
from ..windows import NO_WINDOW
from . import cad
from .boards import CONNECTORS, Board, Opening, opening

TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+)')


class KicadError(ValueError):
    """Why a file or a check gave nothing, in plain words."""


def parse(text: str) -> list:
    """KiCad's files are lists in brackets: (at 10 20) becomes ["at", "10", "20"]."""
    stack: list[list] = [[]]
    for match in TOKEN.finditer(text):
        quoted, bracket, word = match.groups()
        if bracket == "(":
            stack.append([])
        elif bracket == ")":
            if len(stack) < 2:
                raise KicadError("This KiCad file is damaged: a bracket too many.")
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(re.sub(r"\\(.)", r"\1", quoted) if quoted is not None else word)
    if len(stack) != 1 or not stack[0] or not isinstance(stack[0][0], list):
        raise KicadError("This KiCad file is damaged: it ends in the middle.")
    return stack[0][0]


def read(path: Path) -> list:
    try:
        return parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise KicadError(f"{path.name} can't be read: {error}") from error


def all_of(node: list, name: str) -> Iterator[list]:
    return (n for n in node if isinstance(n, list) and n and n[0] == name)


def one(node: list, name: str) -> list:
    return next(all_of(node, name), [])


def _numbers(node: list) -> list[float]:
    found = []
    for item in node[1:]:
        try:
            found.append(float(item))
        except (TypeError, ValueError):
            break
    return found


def prop(node: list, name: str) -> str:
    for p in all_of(node, "property"):
        if len(p) > 2 and str(p[1]).lower() == name.lower():
            return p[2]
    for t in all_of(node, "fp_text"):  # KiCad 7 and older
        if len(t) > 2 and t[1] == name.lower():
            return t[2]
    return ""


# The board


@dataclass
class Placed:
    ref: str
    value: str
    kind: str  # library and footprint
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 on the board
    back: bool
    holes: list[tuple[float, float, float]]


def _arc(start, middle, end, steps=12) -> list[tuple[float, float]]:
    """Points on the arc through three points."""
    (ax, ay), (bx, by), (cx, cy) = start, middle, end
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return [start, end]
    ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay)
          + (cx**2 + cy**2) * (ay - by)) / d
    uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx)
          + (cx**2 + cy**2) * (bx - ax)) / d
    r = ((ax - ux) ** 2 + (ay - uy) ** 2) ** 0.5
    from math import atan2, pi
    a, m, c = (atan2(y - uy, x - ux) for x, y in (start, middle, end))
    turn = (c - a) % (2 * pi)
    if (m - a) % (2 * pi) > turn:
        turn -= 2 * pi
    return [(ux + r * cos(a + turn * n / steps), uy + r * sin(a + turn * n / steps))
            for n in range(steps + 1)]


def _drawn(node: list, prefix: str, layers: set[str]) -> Iterator[tuple[float, float]]:
    """The points of all lines drawn on some layers."""
    for shape in node:
        if not isinstance(shape, list) or not shape or not str(shape[0]).startswith(prefix):
            continue
        if one(shape, "layer")[1:2] and one(shape, "layer")[1] not in layers:
            continue
        if not one(shape, "layer"):
            continue
        kind = shape[0].removeprefix(prefix)
        at = {n: tuple(_numbers(one(shape, n))[:2]) for n in ("start", "mid", "end", "center")}
        if kind == "line" and at["start"] and at["end"]:
            yield from (at["start"], at["end"])
        elif kind == "rect" and at["start"] and at["end"]:
            (x0, y0), (x1, y1) = at["start"], at["end"]
            yield from ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        elif kind == "arc" and at["start"] and at["mid"] and at["end"]:
            yield from _arc(at["start"], at["mid"], at["end"])
        elif kind == "circle" and at["center"] and at["end"]:
            (x, y), (ex, ey) = at["center"], at["end"]
            r = ((x - ex) ** 2 + (y - ey) ** 2) ** 0.5
            yield from ((x - r, y - r), (x + r, y + r))
        elif kind in ("poly", "curve"):
            yield from (tuple(_numbers(p)[:2]) for p in all_of(one(shape, "pts"), "xy"))


def placed(tree: list) -> tuple[list[Placed], tuple[float, float, float, float], float]:
    """Every part, turned so that y goes up from the lower left corner. Also the outline as it is
    in the file, and the thickness."""
    edge = list(_drawn(tree, "gr_", {"Edge.Cuts"}))
    prints = [*all_of(tree, "footprint"), *all_of(tree, "module")]

    def spot(footprint):
        x, y, *turn = [*_numbers(one(footprint, "at")), 0.0, 0.0][:3]
        return x, y, radians(turn[0] if turn else 0)

    def out(footprint, px, py):
        x, y, a = spot(footprint)
        return x + px * cos(a) + py * sin(a), y - px * sin(a) + py * cos(a)
    for f in prints:
        edge += [out(f, *p) for p in _drawn(f, "fp_", {"Edge.Cuts"})]
    if len(edge) < 2:
        raise KicadError("The board has no outline yet. Draw it on the layer Edge.Cuts first.")
    x0, x1 = min(p[0] for p in edge), max(p[0] for p in edge)
    y0, y1 = min(p[1] for p in edge), max(p[1] for p in edge)
    found = []
    for f in prints:
        points = [out(f, *p) for p in _drawn(f, "fp_", {"F.CrtYd", "B.CrtYd"})] or [
            out(f, *p) for p in _drawn(f, "fp_", {"F.Fab", "B.Fab"})]
        holes = []
        for pad in all_of(f, "pad"):
            at = (_numbers(one(pad, "at")) or [0, 0])[:2]
            size = (_numbers(one(pad, "size")) or [0, 0])[:2]
            x, y = out(f, *at)
            points += [(x - size[0] / 2, y - size[1] / 2), (x + size[0] / 2, y + size[1] / 2)]
            drill = _numbers([d for d in one(pad, "drill") if d != "oval"])
            if drill:
                holes.append((round(x - x0, 3), round(y1 - y, 3), drill[0]))
        if not points:
            points = [spot(f)[:2]]
        found.append(Placed(
            prop(f, "Reference"), prop(f, "Value"), str(f[1]) if len(f) > 1 else "",
            (min(p[0] for p in points) - x0, y1 - max(p[1] for p in points),
             max(p[0] for p in points) - x0, y1 - min(p[1] for p in points)),
            "B.Cu" in one(f, "layer")[1:], holes))
    thick = _numbers(one(one(tree, "general"), "thickness")) or [1.6]
    return found, (x0, y0, x1, y1), thick[0]


# What kind of connector a footprint is
PLUGS = (
    ("usb-c", r"usb[_ -]?(?:3\.\d[_ -]?)?(?:type[_ -]?)?c\b|usb_c|type-?c"),
    ("micro usb", r"usb_?micro|micro_?usb"), ("mini usb", r"usb_?mini|mini_?usb"),
    ("usb-b", r"usb_b"), ("usb-a", r"usb_a|usb_?3?_?a_"), ("power jack", r"barrel_?jack|dc_?jack"),
    ("micro hdmi", r"hdmi_(?:micro|d)"), ("hdmi", r"hdmi"),
    ("ethernet", r"rj45|magjack|ethernet"), ("audio jack", r"jack_3\.5|audio_?jack"),
    ("sd card", r"microsd|sd_?card|micro_?sd"), ("jst", r"\bjst"), ("xt60", r"xt60"),
    ("xt30", r"xt30"), ("antenna", r"\bsma\b|_sma_|u\.fl"),
    ("screw terminal", r"terminalblock|screw_?terminal"), ("pin header", r"pinheader|pinsocket"),
)
TALL = (  # how high parts of a kind stand, roughly, in mm
    (r"rj45|magjack", 13.5), (r"barrel_?jack", 11.0), (r"terminalblock", 10.0),
    (r"pinheader", 8.6), (r"pinsocket", 8.5), (r"relay", 15.5), (r"cp_radial_d(\d+)", 0),
    (r"to-220", 19.0), (r"usb_a", 7.2), (r"usb_b", 11.0), (r"dip-", 5.0), (r"\bjst", 7.0),
    (r"xt60", 9.0), (r"xt30", 6.0), (r"crystal|hc49", 4.0), (r"inductor|l_", 5.0),
    (r"module|esp32|rf_", 3.5), (r"usb", 3.3), (r"hdmi", 6.2), (r"button|sw_", 5.0),
)
OUTSIDE = ("usb-c", "micro usb", "mini usb", "usb-b", "usb-a", "power jack", "micro hdmi", "hdmi",
           "ethernet", "audio jack", "sd card", "jst", "xt60", "xt30", "antenna",
           "screw terminal")


def _tall(part: Placed) -> float:
    for pattern, height in TALL:
        if match := re.search(pattern, part.kind, re.I):
            if match.groups():  # a round capacitor is mostly a bit higher than it is wide
                return min(25.0, float(match[1]) * 1.5)
            return height
    return 1.5


def board(path: Path) -> Board:
    """The board of a .kicad_pcb file as a box has to know it."""
    parts, (x0, y0, x1, y1), thick = placed(read(path))
    length, width = round(x1 - x0, 3), round(y1 - y0, 3)
    notes, holes, openings, unknown = [], [], [], []
    for p in parts:
        if re.search(r"mounting_?hole", p.kind, re.I) or re.fullmatch(r"H\d+", p.ref):
            holes += [h for h in p.holes[:1] if h[2] >= 1.8]
            continue
        name = next((n for n, pattern in PLUGS if re.search(pattern, p.kind, re.I)), "")
        bx0, by0, bx1, by1 = p.box
        # How far it is from each side. Negative: it looks out over the edge.
        away = {"left": bx0, "right": length - bx1, "front": by0, "back": width - by1}
        side = min(away, key=away.get)
        if away[side] > 2.5 or name not in OUTSIDE:
            if not name and away[side] < 1 and re.match(r"(?:J|P|CN|CON|X|USB|SW|S|BT)\d", p.ref):
                unknown.append(f"{p.ref} ({side})")
            continue
        along = (bx0 + bx1) / 2 if side in ("front", "back") else (by0 + by1) / 2
        o: Opening = opening(name, side, round(along, 2))
        long = length if side in ("front", "back") else width
        o.along = min(max(o.along, o.width / 2), long - o.width / 2)
        if p.back:
            o.bottom = -thick - o.height
        o.name = f"{name} {p.ref}".strip()
        openings.append(o)
    if openings:
        notes.append("the size of each opening comes from the kind of connector, so compare it "
                     "with yours")
    if unknown:
        notes.append(f"there is no opening for {', '.join(unknown[:5])}"
                     f"{f' and {len(unknown) - 5} more' if len(unknown) > 5 else ''} at the edge, "
                     "because I don't know what it is. Say for example: add a 10 mm hole on the "
                     f"{unknown[0].split('(')[1][:-1]}")
    front = [p for p in parts if not p.back]
    highest = max(front, key=_tall, default=None)
    above = _tall(highest) if highest else 2.0
    if highest:
        notes.append(f"the tallest part is taken as {above:g} mm ({highest.ref or highest.value})")
    through = any(p.holes for p in parts)
    below = max([3.0 if through else 1.0, *(_tall(p) for p in parts if p.back)])
    return Board(path.stem, length, width, thick, above, below, holes, openings, path.name, notes)


def fingerprint(made: Board) -> str:
    """Changes only if something changed that a box around the board has to follow."""
    data = made.as_data()
    data.pop("assumed")
    data.pop("model")
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def measure(made: Board, pcb: Path, out: Path) -> None:
    """Replaces the guessed heights and openings by those of KiCad's 3D models. out: the STEP file
    to write, with the board and all its parts."""
    out.unlink(missing_ok=True)
    _run("pcb", "export", "step", "--force", "--subst-models", "--output", str(out), str(pcb),
         seconds=120)
    if not out.is_file():
        raise KicadError("KiCad wrote no 3D model of the board.")
    told = cad.make("measure", out, out.parent)
    if abs(told["board"][0] - made.length) > 1 or abs(told["board"][1] - made.width) > 1:
        raise KicadError("The 3D model of the board has another size than its outline.")
    parts, _, thick = placed(read(pcb))
    left, real = list(told["parts"]), {}
    for p in parts:
        x0, y0, x1, y1 = (v + d for v, d in zip(p.box, (-0.5, -0.5, 0.5, 0.5)))
        mine = [s for s in left if x0 <= (s[0] + s[3]) / 2 <= x1 and y0 <= (s[1] + s[4]) / 2 <= y1
                and ((s[2] + s[5]) / 2 < -thick / 2) == p.back]
        if mine:
            real[p.ref] = [min(s[n] for s in mine) for n in range(3)] + [
                max(s[n] for s in mine) for n in range(3, 6)]
    if not real:
        raise KicadError("KiCad has no 3D model of any part on this board.")
    loose = [p for p in parts if p.ref not in real and not re.search(
        r"mounting_?hole|fiducial|test_?point|net_?tie|logo|symbol", p.kind, re.I)]
    front = [p for p in loose if not p.back]
    made.above = round(max([box[5] for box in told["parts"]] + [_tall(p) for p in front]), 2)
    made.below = round(max([1.0] + [-thick - box[2] for box in told["parts"]] + [
        _tall(p) for p in loose if p.back]), 2)
    made.model = str(out)
    made.assumed = [a for a in made.assumed if not a.startswith("the tallest part")]
    if loose:
        names = ", ".join(p.ref or p.value for p in loose[:6])
        made.assumed.append(f"KiCad has no 3D model of {names}"
                            f"{f' and {len(loose) - 6} more' if len(loose) > 6 else ''}, so "
                            f"the height there is a guess")
    guessed = False
    for o in made.openings:
        guessed |= not _fitted(o, real.get(o.name.rsplit(" ", 1)[-1]), thick)
    if made.openings and not guessed:
        made.assumed = [a for a in made.assumed if not a.startswith("the size of each opening")]


def _fitted(o: Opening, box: list[float] | None, thick: float) -> bool:
    """Give an opening the size of the real connector. False if that is not known for sure."""
    if not box or o.round:
        return False
    x0, y0, z0, x1, y1, z1 = box
    a, b = (y0, y1) if o.side in ("left", "right") else (x0, x1)
    low = max(z0, 0.0) if z0 < -thick else z0  # pins that go through the board don't count
    wide, high = b - a, z1 - low
    if not (0.5 * o.width < wide < 1.7 * o.width and 0.4 * o.height < high < 1.7 * o.height):
        return False
    o.along, o.width = round((a + b) / 2 + o.moved[0], 2), round(wide, 2)
    o.height, o.bottom = round(high, 2), round(low + o.moved[1], 2)
    return True


# The schematic


@dataclass
class Line:
    """One line of a parts list."""
    refs: list[str]
    value: str
    footprint: str = ""
    number: str = ""  # of the maker or the shop
    count: int = 0  # if there are no references

    @property
    def each(self) -> int:
        return self.count or len(self.refs)


NUMBER_FIELDS = ("MPN", "Manufacturer Part Number", "Manufacturer_Part_Number", "PartNumber",
                 "Part Number", "LCSC", "LCSC Part", "JLCPCB Part", "Mfr. Part #", "Mfr Part")


def parts_list(path: Path) -> list[Line]:
    """The parts in a schematic and all the sheets below it. Parts left out of the list in KiCad,
    and those marked as not fitted, are not in it."""
    found: dict[tuple, dict[str, None]] = {}
    seen = set()

    def look(file: Path, depth=0):
        if file in seen or depth > 20:
            return
        seen.add(file)
        tree = read(file)
        for symbol in all_of(tree, "symbol"):
            if one(symbol, "in_bom")[1:2] == ["no"] or one(symbol, "dnp")[1:2] == ["yes"]:
                continue
            refs = [r[1] for project in all_of(one(symbol, "instances"), "project")
                    for where in all_of(project, "path")
                    for r in all_of(where, "reference") if len(r) > 1]
            refs = [r for r in refs or [prop(symbol, "Reference")]
                    if r and not r.startswith("#")]
            number = next((v for n in NUMBER_FIELDS if (v := prop(symbol, n)) not in ("", "~")),
                          "")
            key = (prop(symbol, "Value"), prop(symbol, "Footprint"), number)
            for ref in refs:
                found.setdefault(key, {})[ref] = None
        for sheet in all_of(tree, "sheet"):
            below = prop(sheet, "Sheetfile") or prop(sheet, "Sheet file")
            if below and (file.parent / below).is_file():
                look(file.parent / below, depth + 1)
    look(path)
    lines = [Line(sorted(refs, key=_natural), *key) for key, refs in found.items()]
    return sorted((line for line in lines if not _nothing(line)), key=lambda n: _natural(n.refs[0]))


def _nothing(line: Line) -> bool:
    """Holes, marks and test points are not bought."""
    return bool(re.search(r"mounting_?hole|fiducial|testpoint|logo", f"{line.footprint} "
                          f"{line.value}", re.I))


def _natural(text: str) -> list:
    return [(0, int(p), "") if p.isdigit() else (1, 0, p.lower())
            for p in re.findall(r"\d+|\D+", text)]


def list_fingerprint(lines: list[Line]) -> str:
    text = json.dumps([[n.refs, n.value, n.footprint, n.number, n.count] for n in lines])
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# What an expert should see before it is switched on

DANGERS = (
    ("mains voltage", r"\bmains\b|\b(?:110|115|120|220|230|240) ?v(?:ac)?\b|\bac_?(?:in|line|live)"
                      r"\b|\bline_?in\b|\bneutral\b|\blive\b|hlk-?\d|irm-?\d\d|triac|bt13\d|moc30"),
    ("a lithium battery", r"\bli-?po\b|\bli-?ion\b|\b18650\b|tp40\d\d|mcp738|bq24|bq25|dw01"
                          r"|\bvbat\b|\bbat\+|battery"),
    ("high current", r"\bxt(?:30|60|90)\b|\besc\b|(?:\b|_)(?:[2-9]\d|1\d\d) ?a\b|shunt|bldc|drv8"),
)


def dangers(text: str) -> list[str]:
    return [name for name, pattern in DANGERS if re.search(pattern, text, re.I)]


# KiCad itself


def program() -> Path:
    """KiCad's command line program, the newest there is."""
    import os
    if found := shutil.which("kicad-cli"):
        return Path(found)
    places = [Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "KiCad",
              Path(os.environ.get("LOCALAPPDATA", "C:/")) / "Programs" / "KiCad"]
    found = [p for place in places for p in place.glob("*/bin/kicad-cli.exe")]
    if not found:
        raise KicadError("KiCad is not installed on this laptop. It is free, from kicad.org.")
    return max(found, key=lambda p: _natural(p.parts[-3]))


def _run(*arguments, seconds: float = 180) -> str:
    try:
        done = stopping.run([str(program()), *map(str, arguments)], seconds,
                            creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise KicadError(f"KiCad took more than {seconds:g} seconds, so I stopped it.") from None
    text = (done.stdout + done.stderr).decode("utf-8", errors="replace")
    if done.returncode:
        last = [line for line in text.splitlines() if line.strip()][-1:]
        raise KicadError(f"KiCad could not do that: {last[0] if last else done.returncode}")
    return text


@dataclass
class Checked:
    """What a rule check of KiCad found."""
    name: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.errors

    def __str__(self) -> str:
        if not self.errors and not self.warnings:
            return f"{self.name}: passed, nothing found."
        said = (f"{self.name}: {'passed' if self.passed else 'NOT passed'}, "
                f"{len(self.errors)} error{'s' * (len(self.errors) != 1)} and "
                f"{len(self.warnings)} warning{'s' * (len(self.warnings) != 1)}.")
        rows = [*_grouped(self.errors, "error"), *_grouped(self.warnings, "warning")]
        more = f"\n- and {len(rows) - 12} more" if len(rows) > 12 else ""
        return said + "".join(f"\n- {row}" for row in rows[:12]) + more


def _grouped(found: list[str], kind: str) -> list[str]:
    return [f"{text}{f' ({count} times)' if count > 1 else ''} [{kind}]"
            for text, count in Counter(found).most_common()]


def _findings(report: dict, *names: str) -> Iterator[dict]:
    for name in names:
        yield from report.get(name) or []
    for sheet in report.get("sheets") or []:
        yield from sheet.get("violations") or []


def _checked(name: str, file: Path, *names: str) -> Checked:
    report = json.loads(file.read_text(encoding="utf-8"))
    found = Checked(name)
    for v in _findings(report, *names):
        if v.get("excluded"):
            continue
        items = [str(i.get("description", "")) for i in v.get("items") or []]
        text = f"{v.get('description', 'problem')}: " + "; ".join(items[:2]) if items else str(
            v.get("description", "problem"))
        (found.errors if v.get("severity") == "error" else found.warnings).append(text[:200])
    return found


def check_board(pcb: Path, folder: Path) -> Checked:
    """The design rule check."""
    out = folder / f"{pcb.stem} design rules.json"
    folder.mkdir(parents=True, exist_ok=True)
    _run("pcb", "drc", "--format", "json", "--severity-all", "--output", out, pcb)
    return _checked("Design rules of the board (DRC)", out, "violations", "unconnected_items",
                    "schematic_parity")


def check_schematic(sch: Path, folder: Path) -> Checked:
    """The electrical rule check."""
    out = folder / f"{sch.stem} electrical rules.json"
    folder.mkdir(parents=True, exist_ok=True)
    _run("sch", "erc", "--format", "json", "--severity-all", "--output", out, sch)
    return _checked("Electrical rules of the schematic (ERC)", out, "violations")


def export(pcb: Path, sch: Path | None, folder: Path) -> list[Path]:
    """What a board house asks for: Gerbers and drill files in a zip, parts list, placement."""
    folder.mkdir(parents=True, exist_ok=True)
    gerbers = folder / "gerbers"
    if gerbers.exists():
        shutil.rmtree(gerbers)
    gerbers.mkdir()
    _run("pcb", "export", "gerbers", "--output", f"{gerbers}/", pcb)
    _run("pcb", "export", "drill", "--output", f"{gerbers}/", pcb)
    files = sorted(p for p in gerbers.iterdir() if p.is_file())
    if not any(p.suffix.lower() == ".drl" for p in files) or len(files) < 4:
        raise KicadError(f"KiCad made only {len(files)} files, so something is missing.")
    zipped = folder / f"{pcb.stem} gerbers.zip"
    with zipfile.ZipFile(zipped, "w", zipfile.ZIP_DEFLATED) as pack:
        for file in files:
            pack.write(file, file.name)
    placement = folder / f"{pcb.stem} placement.csv"
    _run("pcb", "export", "pos", "--format", "csv", "--units", "mm", "--output", placement, pcb)
    return [zipped, placement]


__all__ = ["CONNECTORS", "Board", "board", "parts_list"]
