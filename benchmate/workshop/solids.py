"""Looks at a 3D file before it is printed: size, weight, cost, holes in the surface, overhangs and
which way up it prints best. Reads STL, 3MF and OBJ."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import numpy as np
from lxml import etree

from . import tables
from .quantities import neat

KINDS = {".stl", ".3mf", ".obj"}
MOST = 600_000_000  # bytes
# Printers by name: width, depth, height in mm
PRINTERS = {
    "a1 mini": (180, 180, 180), "a1": (256, 256, 256), "p1s": (256, 256, 256),
    "p1p": (256, 256, 256), "x1c": (256, 256, 256), "x1 carbon": (256, 256, 256),
    "h2d": (325, 320, 325), "ender 3": (220, 220, 250), "ender-3": (220, 220, 250),
    "prusa mk4": (250, 210, 220), "mk4": (250, 210, 220), "mk3": (250, 210, 210),
    "prusa mini": (180, 180, 180), "k1": (220, 220, 250), "k1 max": (300, 300, 300),
    "kobra 2": (220, 220, 250), "neptune 4": (225, 225, 265), "cr-10": (300, 300, 400),
}
SIDES = {"as it is": (0, 0, -1), "upside down": (0, 0, 1), "on its left side": (-1, 0, 0),
         "on its right side": (1, 0, 0), "on its front": (0, -1, 0), "on its back": (0, 1, 0)}


class NoSolid(ValueError):
    """The file cannot be read. The message says why."""


@dataclass
class Solid:
    name: str
    corners: np.ndarray  # triangles as n x 3 x 3, in mm
    notes: list[str] = field(default_factory=list)

    def __post_init__(self):
        a, b, c = (self.corners[:, i] for i in range(3))
        cross = np.cross(b - a, c - a)
        length = np.linalg.norm(cross, axis=1)
        self.areas = length / 2
        self.normals = cross / np.where(length > 0, length, 1)[:, None]
        self.volume = float(abs(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6)
        self.size = self.corners.reshape(-1, 3).max(0) - self.corners.reshape(-1, 3).min(0)

    @cached_property
    def faces(self) -> np.ndarray:
        """The triangles as numbers of corners, so that those which touch share a number."""
        points = np.round(self.corners.reshape(-1, 3) * 10_000).astype(np.int64).astype(np.uint64)
        with np.errstate(over="ignore"):  # one number for each point is far quicker to compare
            mixed = (points * np.array([0x9E3779B97F4A7C15, 0xC2B2AE3D27D4EB4F,
                                        0x165667B19E3779F9], dtype=np.uint64)).sum(1)
        return np.unique(mixed, return_inverse=True)[1].reshape(-1, 3)

    def open_edges(self) -> int:
        """Edges that do not belong to two triangles. A solid without holes has none."""
        number = self.faces
        number = number[(number[:, 0] != number[:, 1]) & (number[:, 1] != number[:, 2])
                        & (number[:, 2] != number[:, 0])]
        edges = np.sort(np.concatenate([number[:, [0, 1]], number[:, [1, 2]], number[:, [2, 0]]]),
                        axis=1).astype(np.int64)
        _, times = np.unique(edges[:, 0] * (int(number.max(initial=0)) + 1) + edges[:, 1],
                             return_counts=True)
        return int((times % 2 == 1).sum())

    def pieces(self) -> int:
        """How many bodies that do not touch are in it."""
        ends = np.concatenate([self.faces[:, :2], self.faces[:, 1:]])
        label = np.arange(int(ends.max(initial=0)) + 1)
        while len(ends):  # join the groups on both ends of each edge until none is left to join
            pair = label[ends]
            ends, pair = ends[pair[:, 0] != pair[:, 1]], pair[pair[:, 0] != pair[:, 1]]
            np.minimum.at(label, pair.max(axis=1), pair.min(axis=1))
            while (label != (low := label[label])).any():
                label = low
        return len(np.unique(label))

    def standing(self, down: tuple[int, int, int]) -> tuple[float, float, float]:
        """With this side on the bed: area that needs support, area on the bed, height. In mm."""
        away = self.normals @ np.array(down, dtype=float)  # 1 looks straight down
        heights = self.corners @ np.array(down, dtype=float)
        ground = heights.max()
        lies = heights.min(axis=1) > ground - 0.05
        on_bed = float(self.areas[(away > 0.99) & lies].sum())
        steep = float((self.areas * away)[(away > 0.72) & ~lies].sum())  # flatter than 45 degrees
        return steep, on_bed, float(ground - heights.min())


def read(path: Path) -> Solid:
    path = Path(path)
    if path.suffix.lower() not in KINDS:
        raise NoSolid(f"I can check STL, 3MF and OBJ files, and {path.name} is something else. "
                      "Export it as one of those first.")
    if path.stat().st_size > MOST:
        raise NoSolid(f"{path.name} is too large to check.")
    try:
        corners = {".stl": _stl, ".3mf": _3mf, ".obj": _obj}[path.suffix.lower()](path)
    except (ValueError, KeyError, IndexError, OSError, zipfile.BadZipFile,
            etree.XMLSyntaxError) as error:
        if isinstance(error, NoSolid):
            raise
        raise NoSolid(f"{path.name} is damaged or not a real {path.suffix[1:].upper()} file."
                      ) from error
    if not len(corners):
        raise NoSolid(f"There is nothing in {path.name}.")
    if not np.isfinite(corners).all():
        raise NoSolid(f"{path.name} is damaged: some of its points are nowhere.")
    solid = Solid(path.name, corners.astype(float))
    longest = solid.size.max()
    if longest < 1:
        solid.notes.append(f"It is only {neat(float(longest), 2)} mm long. It was probably drawn "
                           "in metres or inches. Export it in millimetres, or scale it.")
    elif longest > 3000:
        solid.notes.append(f"It is {neat(float(longest) / 1000, 2)} metres long. Check the units "
                           "of the export.")
    return solid


def _stl(path: Path) -> np.ndarray:
    data = path.read_bytes()
    count = int.from_bytes(data[80:84], "little") if len(data) >= 84 else 0
    if count and len(data) >= 84 + 50 * count and len(data) < 84 + 50 * count + 4096:
        kind = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("more", "<u2")])
        return np.frombuffer(data, kind, count, 84)["corners"]
    found = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)
    if not found or len(found) % 3:
        raise ValueError("no triangles")
    return np.array(found, dtype=float).reshape(-1, 3, 3)


def _3mf(path: Path) -> np.ndarray:
    out, scale = [], 1.0
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
    with zipfile.ZipFile(path) as archive:
        if sum(i.file_size for i in archive.infolist()) > MOST * 3:
            raise NoSolid(f"{path.name} is too large to check.")
        meshes, root = {}, None
        for name in archive.namelist():
            if not name.lower().endswith(".model"):
                continue
            tree = etree.fromstring(archive.read(name), parser)
            if name.lower().endswith("3dmodel.model"):
                root = tree
                scale = {"micron": 1e-3, "centimeter": 10, "inch": 25.4, "foot": 304.8,
                         "meter": 1000}.get(tree.get("unit", ""), 1.0)
            for thing in tree.iterfind(".//{*}object"):
                points = np.array([[float(v.get(k)) for k in "xyz"]
                                   for v in thing.iterfind("{*}mesh/{*}vertices/{*}vertex")])
                faces = np.array([[int(t.get(k)) for k in ("v1", "v2", "v3")]
                                  for t in thing.iterfind("{*}mesh/{*}triangles/{*}triangle")],
                                 dtype=int)
                parts = [(c.get("objectid"), c.get("transform")) for c in
                         thing.iterfind("{*}components/{*}component")]
                meshes.setdefault(thing.get("id"), []).append(
                    (points[faces] if len(faces) else None, parts))

    def collect(number: str, moves: list[str | None], depth: int = 0) -> None:
        for mesh, parts in meshes.get(number, []):
            if mesh is not None:
                for move in reversed(moves):
                    mesh = _moved(mesh, move)
                out.append(mesh)
            if depth < 8:
                for other, move in parts:
                    collect(other, [*moves, move], depth + 1)
    items = [] if root is None else root.findall("{*}build/{*}item")
    for item in items:
        collect(item.get("objectid"), [item.get("transform")])
    if not out:
        out = [m for some in meshes.values() for m, _ in some if m is not None]
    return np.concatenate(out) * scale if out else np.empty((0, 3, 3))


def _moved(mesh: np.ndarray, move: str | None) -> np.ndarray:
    if not move:
        return mesh
    numbers = np.array([float(n) for n in move.split()]).reshape(4, 3)
    return mesh @ numbers[:3] + numbers[3]


def _obj(path: Path) -> np.ndarray:
    points, faces = [], []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if parts[:1] == ["v"]:
            points.append([float(p) for p in parts[1:4]])
        elif parts[:1] == ["f"]:
            at = [int(p.split("/")[0]) for p in parts[1:]]
            at = [i - 1 if i > 0 else len(points) + i for i in at]
            faces += [(at[0], at[i], at[i + 1]) for i in range(1, len(at) - 1)]
    return np.array(points)[np.array(faces, dtype=int)] if faces else np.empty((0, 3, 3))


def printer(name: str) -> tuple[str, tuple[int, int, int]] | None:
    low = name.lower()
    for known in sorted(PRINTERS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(known)}\b", low):
            return known, PRINTERS[known]
    return None


def weight(solid: Solid, density: float, infill: float = 15, walls: float = 1.2) -> float:
    """Grams of a usual print: solid walls, and an inside that is mostly air."""
    shell = min(float(solid.areas.sum()) * walls, solid.volume)
    return (shell + (solid.volume - shell) * infill / 100) * density / 1000


def report(path: Path, material: str = "pla", machine: str = "", infill: float = 15,
           price: float = 0, money: str = "") -> str:
    """What to know before printing it. price: for one kilogram of filament."""
    solid = read(path)
    made_of = tables.material(material) or tables.material("pla")
    x, y, z = (neat(float(v), 4) for v in solid.size)
    called = made_of.name.upper() if len(made_of.name) < 5 else made_of.name
    out = [f"{solid.name}: {x} x {y} x {z} mm"]
    grams = weight(solid, made_of.density, infill)
    full = solid.volume * made_of.density / 1000
    metres = grams / made_of.density / (np.pi * 0.0875 ** 2) / 100
    text = (f"Weight in {called}: about {neat(grams, 2)} g with {infill:g} percent infill, "
            f"{neat(full, 2)} g solid. That is {neat(float(metres), 2)} m of filament")
    if price:
        text += f" for about {neat(grams / 1000 * price, 2)} {money}".rstrip()
    if grams > 0.05:
        out.append(text + ".")
    out += solid.notes
    bad = solid.open_edges()
    out.append(f"The surface has holes: {bad} open edges. Repair it in the slicer or export it "
               "again, or parts of it may be missing." if bad else "The surface is closed.")
    if (count := solid.pieces()) > 1:
        out.append(f"It holds {count} separate bodies.")
    if machine and (found := printer(machine)):
        name, bed = found
        out.append(_fits(solid, name, bed))
    out.append(_best_side(solid))
    return "\n".join(out)


def verdict(said: str) -> str:
    """The answer to "can I print it", from what the check found."""
    if "It is too large" in said:
        return "Not in one piece: it is too large for the printer."
    if "surface has holes" in said:
        return "Not yet: the model has holes in its surface."
    if "only when it is laid" in said or "only diagonally" in said:
        return "Yes, but not the way it lies now."
    if "need support" in said.split("Better lay it")[0]:
        return ("Yes, but turn it first." if "Better lay it" in said else "Yes, with supports.")
    return "Yes, it can be printed."


def _fits(solid: Solid, name: str, bed: tuple[int, int, int]) -> str:
    name = name.upper() if len(name) < 4 else name.title()
    size = sorted(solid.size[:2])
    if size[0] <= min(bed[:2]) and size[1] <= max(bed[:2]) and solid.size[2] <= bed[2]:
        return f"It fits the {name} ({bed[0]} x {bed[1]} x {bed[2]} mm)."
    if (np.sort(solid.size) <= np.sort(bed)).all():
        return f"It fits the {name} only when it is laid on another side."
    if solid.size[0] ** 2 + solid.size[1] ** 2 <= 0 or size[1] <= 1.3 * min(bed[:2]) and (
            size[0] + size[1] <= 1.41 * min(bed[:2])) and solid.size[2] <= bed[2]:
        return f"It fits the {name} only diagonally."
    part = min(bed[i] / float(v) for i, v in enumerate(solid.size)) * 100
    return (f"It is too large for the {name} ({bed[0]} x {bed[1]} x {bed[2]} mm). At "
            f"{part:.0f} percent, or cut in parts, it would fit.")


def _best_side(solid: Solid) -> str:
    ways = {name: solid.standing(down) for name, down in SIDES.items()}
    whole = float(solid.areas.sum())

    def badness(way: tuple[float, float, float]) -> float:
        support, on_bed, height = way
        # A side that hardly touches the bed falls over. A low part prints faster and is stronger.
        return support / whole + 0.15 * height / float(solid.size.max()) + (
            0.5 if on_bed < min(100, 0.02 * whole) else 0)
    now = ways["as it is"]
    best = min(ways, key=lambda n: (round(badness(ways[n]), 2), n != "as it is"))
    parts = []
    if now[1] < min(100, 0.02 * whole):
        parts.append(f"only {neat(now[1], 2)} mm² of it touch the bed")
    if now[0] > 0.01 * whole:
        parts.append(f"{neat(now[0] / 100, 2)} cm² hang in the air and need support")
    text = "As it is, " + (" and ".join(parts) if parts else "it prints without support")
    if best == "as it is" or badness(now) - badness(ways[best]) < 0.05:
        return text + ". No other side is clearly better." if parts else text + "."
    support, _, height = ways[best]
    return (f"{text}. Better lay it {best}: " + (
        f"{neat(support / 100, 2)} cm² need support" if support > 0.01 * whole
        else "no support needed") + f", {neat(height, 3)} mm high.")


def scaled(path: Path, factor: float, out: Path) -> None:
    """A copy in another size, as a binary STL."""
    write(read(path).corners * factor, out)


def write(corners: np.ndarray, out: Path) -> None:
    kind = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("more", "<u2")])
    data = np.zeros(len(corners), kind)
    data["corners"] = corners
    a, b, c = (corners[:, i] for i in range(3))
    cross = np.cross(b - a, c - a)
    length = np.linalg.norm(cross, axis=1)
    data["normal"] = cross / np.where(length > 0, length, 1)[:, None]
    with open(out, "xb") as file:
        file.write(b"Made by Benchmate".ljust(80) + len(corners).to_bytes(4, "little")
                   + data.tobytes())


def box(x: float, y: float, z: float) -> np.ndarray:
    """The triangles of a simple block."""
    p = np.array([[i, j, k] for i in (0, x) for j in (0, y) for k in (0, z)], dtype=float)
    faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7),
             (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    return p[np.array(faces)]
