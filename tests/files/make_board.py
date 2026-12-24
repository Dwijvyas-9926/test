"""Writes the sample KiCad project of the tests: a small sensor board, 60 x 40 mm.

    python tests/files/make_board.py FOLDER [LENGTH]
"""

import sys
import uuid
from pathlib import Path

NETS = {"GND": 1, "+3V3": 2, "VBUS": 3, "SDA": 4, "SCL": 5}
SMD, THROUGH = '"F.Cu" "F.Mask" "F.Paste"', '"*.Cu" "*.Mask"'
LAYERS = """0 F.Cu signal|2 B.Cu signal|9 F.Adhes user|11 B.Adhes user|13 F.Paste user
|15 B.Paste user
|5 F.SilkS user|7 B.SilkS user|1 F.Mask user|3 B.Mask user|17 Dwgs.User user|19 Cmts.User user
|21 Eco1.User user|23 Eco2.User user|25 Edge.Cuts user|27 Margin user|31 F.CrtYd user
|29 B.CrtYd user|35 F.Fab user|33 B.Fab user"""
R, C = "Resistor_SMD:R_0805_2012Metric", "Capacitor_SMD:C_0805_2012Metric"
USB = "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal"
SOT, HEADER = "Package_TO_SOT_SMD:SOT-223-3_TabPin2", (
    "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical")
LGA = "Package_LGA:Bosch_LGA-8_2.5x2.5mm_P0.65mm_ClockwisePinNumbering"
FONT = "(effects (font (size 1.27 1.27)))"
HIDDEN = "(effects (font (size 1.27 1.27)) (hide yes))"
X, Y, WIDTH = 100.0, 80.0, 40.0


class Sheet:
    def __init__(self):
        self.count = 0

    def id(self) -> str:
        self.count += 1
        return str(uuid.UUID(int=0xBE4C00000000400080000000000000 << 8 | self.count))

    def pad(self, number, x, y, w, h, net="", kind="smd", drill=0.0, layers=SMD, shape="rect"):
        hole = f" (drill {drill})" if drill else ""
        wire = f' (net {NETS[net]} "{net}")' if net else ""
        return (f'  (pad "{number}" {kind} {shape} (at {x} {y}) (size {w} {h}){hole} '
                f'(layers {layers}){wire} (uuid "{self.id()}"))')

    def footprint(self, name, ref, value, x, y, turn, yard, pads, attr="smd", hide=""):
        x0, y0, x1, y1 = yard
        font = "(effects (font (size 1 1) (thickness 0.15)))"
        return "\n".join([
            f'(footprint "{name}" (layer "F.Cu") (uuid "{self.id()}") (at {X + x} {Y + y} {turn})',
            f'  (property "Reference" "{ref}" (at 0 {y0 - 1} {turn}) (layer "F.SilkS"){hide} '
            f'(uuid "{self.id()}") {font})',
            f'  (property "Value" "{value}" (at 0 {y1 + 1} {turn}) (layer "F.Fab") '
            f'(uuid "{self.id()}") {font})',
            f"  (attr {attr})",
            f"  (fp_rect (start {x0} {y0}) (end {x1} {y1}) (stroke (width 0.05) (type solid)) "
            f'(fill no) (layer "F.CrtYd") (uuid "{self.id()}"))', *pads, ")"])

    def edge(self, kind, *points):
        names = ("start", "end") if kind == "line" else ("start", "mid", "end")
        text = " ".join(f"({n} {round(x, 4)} {round(y, 4)})" for n, (x, y) in zip(names, points))
        return (f"(gr_{kind} {text} (stroke (width 0.1) (type default)) (layer \"Edge.Cuts\") "
                f'(uuid "{self.id()}"))')

    def symbol(self, root, lib, ref, value, footprint, x, y, number="", fitted=True):
        more = f'\n  (property "MPN" "{number}" (at {x} {y} 0) {HIDDEN})' if number else ""
        return "\n".join([
            f'(symbol (lib_id "Device:{lib}") (at {x} {y} 0) (unit 1) (exclude_from_sim no)',
            f"  (in_bom yes) (on_board yes) (dnp {'no' if fitted else 'yes'}) "
            f'(uuid "{self.id()}")',
            f'  (property "Reference" "{ref}" (at {x} {y - 5} 0) {FONT})',
            f'  (property "Value" "{value}" (at {x} {y + 5} 0) {FONT})',
            f'  (property "Footprint" "{footprint}" (at {x} {y} 0) {HIDDEN}){more}',
            f'  (pin "1" (uuid "{self.id()}")) (pin "2" (uuid "{self.id()}"))',
            f'  (instances (project "sensor_board" (path "/{root}" (reference "{ref}") (unit 1))))',
            ")"])


def board(length: float) -> str:
    s = Sheet()
    two = [(R, "R1", "10k", 30, 12, "+3V3", "SDA"), (R, "R2", "10k", 30, 16, "+3V3", "SCL"),
           (R, "R3", "5.1k", 12, 28, "VBUS", "GND"), (C, "C1", "100nF", 34, 24, "+3V3", "GND"),
           (C, "C2", "10uF", 24, 20, "+3V3", "GND")]
    corners = ((3.5, 3.5), (length - 3.5, 3.5), (length - 3.5, 36.5), (3.5, 36.5))
    parts = [s.footprint(
        "MountingHole:MountingHole_3.2mm_M3", f"H{n}", "MountingHole", x, y, 0,
        (-3.45, -3.45, 3.45, 3.45),
        [s.pad("", 0, 0, 3.2, 3.2, "", "np_thru_hole", 3.2, THROUGH, "circle")],
        "exclude_from_pos_files exclude_from_bom", " (hide yes)")
        for n, (x, y) in enumerate(corners, 1)]
    parts += [
        s.footprint(USB, "J1", "USB_C", 3.7, 20, 270, (-5.3, -4.8, 5.3, 3.7), [
            s.pad("A1", -3.2, -3.7, 0.6, 1.1, "GND"), s.pad("A4", -2.4, -3.7, 0.6, 1.1, "VBUS"),
            s.pad("B1", 3.2, -3.7, 0.6, 1.1, "GND"), s.pad("B4", 2.4, -3.7, 0.6, 1.1, "VBUS")]),
        s.footprint(SOT, "U2", "AMS1117-3.3", 18, 12, 0, (-4.4, -3.6, 4.4, 3.6), [
            s.pad("1", -3.15, 2.3, 2, 1.5, "GND"), s.pad("2", -3.15, 0, 2, 1.5, "+3V3"),
            s.pad("3", -3.15, -2.3, 2, 1.5, "VBUS")]),
        s.footprint(LGA, "U1", "BME280", 40, 20, 0, (-1.75, -1.75, 1.75, 1.75), [
            s.pad("1", -0.98, -0.8, 0.5, 0.35, "GND"), s.pad("3", 0.98, -0.8, 0.5, 0.35, "SDA"),
            s.pad("4", 0.98, 0.8, 0.5, 0.35, "SCL"), s.pad("8", -0.98, 0.8, 0.5, 0.35, "+3V3")]),
        s.footprint(HEADER, "J2", "I2C", length - 8, 16, 0, (-1.8, -1.8, 1.8, 9.4), [
            s.pad(str(n + 1), 0, round(2.54 * n, 2), 1.7, 1.7, net, "thru_hole", 1.0, THROUGH)
            for n, net in enumerate(("GND", "+3V3", "SDA", "SCL"))], "through_hole")]
    parts += [s.footprint(name, ref, value, x, y, 0, (-1.7, -0.95, 1.7, 0.95), [
        s.pad("1", -0.93, 0, 1.0, 1.4, a), s.pad("2", 0.93, 0, 1.0, 1.4, b)])
        for name, ref, value, x, y, a, b in two]
    x0, y0, x1, y1, r = X, Y, X + length, Y + WIDTH, 2.0
    k = r * (1 - 2**-0.5)
    edges = [
        s.edge("line", (x0 + r, y0), (x1 - r, y0)), s.edge("line", (x1, y0 + r), (x1, y1 - r)),
        s.edge("line", (x1 - r, y1), (x0 + r, y1)), s.edge("line", (x0, y1 - r), (x0, y0 + r)),
        s.edge("arc", (x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r)),
        s.edge("arc", (x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1)),
        s.edge("arc", (x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r)),
        s.edge("arc", (x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0))]
    layers = "\n".join('  ({} "{}" {})'.format(*line.split())
                       for line in LAYERS.replace("\n", "").split("|"))
    nets = "\n".join(f'(net {n} "{name}")' for name, n in {"": 0, **NETS}.items())
    return "\n".join([
        '(kicad_pcb (version 20241229) (generator "pcbnew") (generator_version "9.0")',
        "(general (thickness 1.6) (legacy_teardrops no))", '(paper "A4")', "(layers", layers, ")",
        "(setup (pad_to_mask_clearance 0))", nets, *parts, *edges, ")", ""])


def schematic() -> str:
    s = Sheet()
    root = s.id()

    def library(name):
        pins = " ".join(
            f'(pin passive line (at {x} 0 {turn}) (length 1.27) (name "~" {FONT}) '
            f'(number "{n}" {FONT}))' for n, x, turn in ((1, -3.81, 0), (2, 3.81, 180)))
        return "\n".join([
            f'  (symbol "Device:{name}" (pin_numbers (hide yes)) (pin_names (offset 0))',
            "    (exclude_from_sim no) (in_bom yes) (on_board yes)",
            f'    (property "Reference" "{name}" (at 0 2 0) {FONT})',
            f'    (property "Value" "{name}" (at 0 -2 0) {FONT})',
            f'    (property "Footprint" "" (at 0 0 0) {HIDDEN})',
            f'    (property "Datasheet" "" (at 0 0 0) {HIDDEN})',
            f'    (symbol "{name}_1_1" {pins}))'])
    parts = [
        s.symbol(root, "R", "R1", "10k", R, 50, 50), s.symbol(root, "R", "R2", "10k", R, 50, 70),
        s.symbol(root, "R", "R3", "5.1k", R, 50, 90), s.symbol(root, "C", "C1", "100nF", C, 90, 50),
        s.symbol(root, "C", "C2", "10uF", C, 90, 70),
        s.symbol(root, "R", "U1", "BME280", LGA, 130, 50, "BME280"),
        s.symbol(root, "R", "U2", "AMS1117-3.3", SOT, 130, 70),
        s.symbol(root, "R", "J1", "USB_C", USB, 130, 90, "USB4105-GF-A"),
        s.symbol(root, "R", "J2", "I2C", HEADER, 130, 110),
        s.symbol(root, "R", "R9", "0R", R, 50, 110, fitted=False)]
    return "\n".join([
        '(kicad_sch (version 20250114) (generator "eeschema") (generator_version "9.0")',
        f'(uuid "{root}")', '(paper "A4")', "(lib_symbols", library("R"), library("C"), ")", *parts,
        '(sheet_instances (path "/" (page "1")))', "(embedded_fonts no)", ")", ""])


def write(folder: Path, length: float = 60.0) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sensor_board.kicad_pcb").write_text(board(length), encoding="utf-8")
    (folder / "sensor_board.kicad_sch").write_text(schematic(), encoding="utf-8")
    (folder / "sensor_board.kicad_pro").write_text(
        '{"meta": {"filename": "sensor_board.kicad_pro", "version": 3}}\n', encoding="utf-8")


if __name__ == "__main__":
    write(Path(sys.argv[1]), *map(float, sys.argv[2:3]))
