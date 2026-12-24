"""Real CAD shapes: solids that are added, cut and measured exactly, and written as STEP and STL.

This runs in a process of its own (see cad.py). The kernel is Open CASCADE, the one behind FreeCAD.
"""

from __future__ import annotations

from pathlib import Path

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Transform,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.GC import GC_MakeArcOfCircle
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_ReturnStatus
from OCP.Interface import Interface_Static
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.STEPControl import STEPControl_StepModelType, STEPControl_Writer
from OCP.StlAPI import StlAPI_Writer
from OCP.TopAbs import TopAbs_ShapeEnum
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS_Compound

AXES = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}


def box(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float):
    """From one corner to the other."""
    low = [min(a, b) for a, b in ((x0, x1), (y0, y1), (z0, z1))]
    high = [max(a, b) for a, b in ((x0, x1), (y0, y1), (z0, z1))]
    return BRepPrimAPI_MakeBox(gp_Pnt(*low), gp_Pnt(*high)).Shape()


def cylinder(x: float, y: float, z: float, diameter: float, length: float, axis: str = "z"):
    """From a point, along an axis."""
    place = gp_Ax2(gp_Pnt(x, y, z), gp_Dir(*AXES[axis]))
    return BRepPrimAPI_MakeCylinder(place, diameter / 2, length).Shape()


def rounded(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, radius: float):
    """A box whose four upright corners are round."""
    radius = min(radius, (x1 - x0) / 2 - 0.01, (y1 - y0) / 2 - 0.01)
    if radius < 0.05:
        return box(x0, y0, z0, x1, y1, z1)
    r, s = radius, radius * (1 - 0.5 ** 0.5)

    def at(x, y):
        return gp_Pnt(x, y, z0)
    corners = [  # start of the arc, its middle, its end, going round to the left
        (at(x1 - r, y0), at(x1 - s, y0 + s), at(x1, y0 + r)),
        (at(x1, y1 - r), at(x1 - s, y1 - s), at(x1 - r, y1)),
        (at(x0 + r, y1), at(x0 + s, y1 - s), at(x0, y1 - r)),
        (at(x0, y0 + r), at(x0 + s, y0 + s), at(x0 + r, y0)),
    ]
    wire = BRepBuilderAPI_MakeWire()
    for n, (start, middle, end) in enumerate(corners):
        arc = GC_MakeArcOfCircle(start, middle, end).Value()
        wire.Add(BRepBuilderAPI_MakeEdge(arc).Edge())
        onward = corners[(n + 1) % 4][0]
        if end.Distance(onward) > 1e-6:
            wire.Add(BRepBuilderAPI_MakeEdge(end, onward).Edge())
    face = BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, z1 - z0)).Shape()


def prism(points: list[tuple[float, float]], z0: float, z1: float):
    """Any closed outline, made upright."""
    wire = BRepBuilderAPI_MakeWire()
    spots = [gp_Pnt(x, y, z0) for x, y in points]
    for a, b in zip(spots, [*spots[1:], spots[0]]):
        if a.Distance(b) > 1e-6:
            wire.Add(BRepBuilderAPI_MakeEdge(a, b).Edge())
    face = BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, z1 - z0)).Shape()


def _done(work):
    if not work.IsDone():
        raise ValueError("The shapes could not be combined.")
    return work.Shape()


def join(first, *others):
    for other in others:
        first = _done(BRepAlgoAPI_Fuse(first, other))
    return tidy(first) if others else first


def cut(first, *others):
    for other in others:
        first = _done(BRepAlgoAPI_Cut(first, other))
    return tidy(first) if others else first


def tidy(shape):
    """Faces and edges that go on in a line become one, as if drawn by hand."""
    work = ShapeUpgrade_UnifySameDomain(shape, True, True, False)
    work.Build()
    return work.Shape()


def moved(shape, x: float = 0, y: float = 0, z: float = 0):
    step = gp_Trsf()
    step.SetTranslation(gp_Vec(x, y, z))
    return BRepBuilderAPI_Transform(shape, step, True).Shape()


def turned(shape, degrees: float, axis: str = "x"):
    from math import radians
    step = gp_Trsf()
    step.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(*AXES[axis])), radians(degrees))
    return BRepBuilderAPI_Transform(shape, step, True).Shape()


def together(shapes: list):
    """Several solids in one file, each still its own."""
    whole, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(whole)
    for shape in shapes:
        builder.Add(whole, shape)
    return whole


# Measuring


def size(shape) -> tuple[float, float, float, float, float, float]:
    """The corners of the box around it."""
    around = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, around, False, False)
    return around.Get()


def volume(shape) -> float:
    found = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, found)
    return abs(found.Mass())


def each(shape) -> list:
    """The solids in it, one by one."""
    walk, found = TopExp_Explorer(shape, TopAbs_ShapeEnum.TopAbs_SOLID), []
    while walk.More():
        found.append(walk.Current())
        walk.Next()
    return found


def solids(shape) -> int:
    return len(each(shape))


def about(shape) -> tuple[float, float, float, float, float, float]:
    """Like size, but quick. Round things may come out a little too large."""
    around = Bnd_Box()
    BRepBndLib.Add_s(shape, around, False)
    return around.Get()


def sound(shape) -> bool:
    """No open or crossing faces."""
    return bool(BRepCheck_Analyzer(shape).IsValid())


def overlap(first, second) -> float:
    """How much of the two is in the same place, in mm³."""
    return volume(_done(BRepAlgoAPI_Common(first, second)))


def distance(first, second) -> float:
    return BRepExtrema_DistShapeShape(first, second).Value()


# Files


def step(shape, path: Path, name: str) -> None:
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.product.name", name)
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    writer.Transfer(shape, STEPControl_StepModelType.STEPControl_AsIs)
    if writer.Write(str(path)) != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise OSError(f"{path} could not be written.")


def read_step(path: Path):
    from OCP.STEPControl import STEPControl_Reader
    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise OSError(f"{path} is not a STEP file.")
    reader.TransferRoots()
    return reader.OneShape()


def stl(shape, path: Path, fine: float = 0.05) -> None:
    BRepMesh_IncrementalMesh(shape, fine, False, 0.25, True)
    writer = StlAPI_Writer()
    writer.ASCIIMode = False
    if not writer.Write(shape, str(path)):
        raise OSError(f"{path} could not be written.")
