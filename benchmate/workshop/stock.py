"""The parts the user has. One table, "Parts I have.csv", that Excel opens and anybody can edit."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from .kicad import Line

HEAD = ("Part", "Package", "Quantity", "Place", "Note")
SIZES = r"01005|0201|0402|0603|0805|1206|1210|1812|2010|2512"
SCALE = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0, "r": 1.0,
         "k": 1e3, "meg": 1e6, "g": 1e9}


@dataclass
class Item:
    part: str
    package: str = ""
    quantity: int = 0
    place: str = ""
    note: str = ""


@dataclass
class Need:
    """A line of a parts list, next to what is there."""
    line: Line
    need: int
    have: int
    item: str = ""  # what it is called in the table

    @property
    def missing(self) -> int:
        return max(0, self.need - self.have)


def value(text: str) -> tuple[str, float] | None:
    """The kind and size of a resistor, capacitor or inductor: 10k, 4k7, 100nF, 0.1 uF, 10 µH."""
    text = re.sub(r"(?<=\d),(?=\d)", ".", text.strip().lower().replace("ohms", "ohm"))
    text = re.sub(r"\b(?:smd|resistors?|res|capacitors?|caps?|inductors?|ceramic|x[57]r|c0g|np0"
                  rf"|{SIZES}|[\d.]+ ?v|[\d/.]+ ?w)\b", " ", text).strip()
    text = " ".join(text.split())
    if m := re.fullmatch(r"(\d{1,3})(p|n|u|µ|μ)(\d{1,2})f?", text):  # 4u7
        return "C", float(f"{float(f'{m[1]}.{m[3]}') * SCALE[m[2]]:.6g}")
    if m := re.fullmatch(r"(\d+)(k|m|r|meg)(\d+)(?: ?(?:ohm|ω|ω))?", text):  # 4k7
        scale = 1e6 if m[2] in ("m", "meg") else SCALE[m[2]]
        return "R", round(float(f"{m[1]}.{m[3]}") * scale, 9)
    m = re.fullmatch(r"([\d.]+) ?(p|n|u|µ|μ|m|meg|k|g|r|)(?:ico|ano|icro|illi)? ?"
                     r"(f|farads?|h|henr(?:y|ies)|ohm|ω|ω|)", text)
    if not m or m[1].count(".") > 1 or m[1] == ".":
        return None
    number, prefix, unit = float(m[1]), m[2], m[3]
    if unit[:1] == "f":
        return "C", float(f"{number * SCALE[prefix]:.6g}")
    if unit[:1] == "h":
        return "L", float(f"{number * SCALE[prefix]:.6g}")
    if not unit and prefix in ("p", "n", "u", "µ", "μ"):
        return "C", float(f"{number * SCALE[prefix]:.6g}")
    if not unit and not prefix:
        return None
    return "R", float(f"{number * (1e6 if prefix == 'm' else SCALE[prefix]):.6g}")


def package(text: str) -> str:
    """0805 out of Resistor_SMD:R_0805_2012Metric, SOT-23 out of Package_TO_SOT_SMD:SOT-23."""
    if m := re.search(rf"(?<!\d)({SIZES})(?!\d)", text):
        return m[1]
    if m := re.search(r"\b(SOT-?\d+(?:-\d+)?|SOIC-?\d+|TSSOP-?\d+|QFN-?\d+|DIP-?\d+|TO-?\d+"
                      r"|LQFP-?\d+|QFP-?\d+|SOD-?\d+)", text.replace("_", " "), re.I):
        return m[1].upper()
    return ""


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def same(part: str, pack: str, line: Line) -> bool:
    """Whether something in the drawer is what a parts list asks for."""
    wanted = package(line.footprint)
    if pack and wanted and _plain(pack) != _plain(wanted):
        return False
    a, b = value(part), value(line.value)
    if a and b:
        kind = {"R": "R", "C": "C", "L": "L"}.get(re.match(r"[A-Z]*", (line.refs or [""])[0])[0])
        if kind and b[0] != kind and b[0] == "R":
            b = (kind, b[1])
        return a == b
    if a or b:
        return False
    # "BME280 sensors" is a BME280. A BME280 module is not the bare chip.
    mine = {_plain(part), _plain(re.sub(r"\b(?:sensor|chip|ic|regulator|transistor|diode"
                                        r"|connector|driver)s?\b", "", part, flags=re.I))} - {""}
    asked = {_plain(line.value), _plain(line.number)} - {""}
    if mine & asked:
        return True
    # "ESP32-S3-WROOM-1" is what "ESP32-S3-WROOM-1-N8R8" is called for short, not the other way
    return any(len(m) >= 5 and a.startswith(m) for m in mine for a in asked)


class Stock:
    def __init__(self, file: Path):
        self.file = file

    def items(self) -> list[Item]:
        try:
            text = self.file.read_text(encoding="utf-8-sig")
        except OSError:
            return []
        rows = csv.DictReader(text.splitlines(), delimiter=";" if text.split("\n")[0].count(";")
                              > text.split("\n")[0].count(",") else ",")
        found = []
        for row in rows:
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()
                   if isinstance(v, str)}
            part = row.get("part") or row.get("name") or row.get("value") or ""
            number = re.search(r"\d+", row.get("quantity") or row.get("qty") or "0")
            if part:
                found.append(Item(part, row.get("package", ""), int(number[0]) if number else 0,
                                  row.get("place", ""), row.get("note", "")))
        return found

    def save(self, items: list[Item]) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with self.file.open("w", encoding="utf-8-sig", newline="") as out:
            write = csv.writer(out)
            write.writerow(HEAD)
            write.writerows((i.part, i.package, i.quantity, i.place, i.note) for i in items)

    def find(self, name: str) -> list[int]:
        """The rows that a spoken name means: "10k resistors", "esp32", "M3 screws"."""
        items, pack = self.items(), package(name)
        name = re.sub(rf"\b(?:{SIZES})\b", "", name)
        wanted, plain = value(name), _plain(_single(name))
        rows = [n for n, i in enumerate(items) if not pack or _plain(i.package) in ("", pack)]
        if wanted:
            return [n for n in rows if value(items[n].part) == wanted]
        exact = [n for n in rows if _plain(_single(items[n].part)) == plain]
        return exact or [n for n in rows if plain and len(plain) > 2
                         and plain in _plain(items[n].part)]

    def change(self, name: str, by: int = 0, to: int | None = None, place: str = "") -> Item:
        """More or fewer of something. What is new gets a row of its own."""
        items, rows = self.items(), self.find(name)
        if len(rows) > 1:
            which = ", ".join(f"{items[n].part} {items[n].package}".strip() for n in rows[:5])
            raise ValueError(f"Several parts fit \"{name}\": {which}. Say which one.")
        if rows:
            item = items[rows[0]]
        elif by < 0:
            raise ValueError(f"There is no \"{name}\" in your parts.")
        else:
            pack = package(name)
            item = Item(" ".join(re.sub(rf"\b{pack}\b", "", name).split()) if pack else name, pack)
            items.append(item)
        item.quantity = max(0, item.quantity + by if to is None else to)
        item.place = place or item.place
        self.save(items)
        return item

    def compare(self, lines: list[Line], boards: int = 1) -> list[Need]:
        items = self.items()
        left = [i.quantity for i in items]
        found = []
        for line in lines:
            need, have, names = line.each * boards, 0, []
            for n, item in enumerate(items):
                if left[n] and have < need and same(item.part, item.package, line):
                    taken = min(left[n], need - have)
                    left[n] -= taken  # the same drawer is not counted for two lines
                    have += taken
                    names.append(item.part)
            found.append(Need(line, need, have, ", ".join(dict.fromkeys(names))))
        return found


def _single(name: str) -> str:
    """Without the plural, so "props" finds "prop"."""
    return re.sub(r"(?<=[a-z]{3})s\b", "", name.strip().lower())


def spare(need: Need) -> int:
    """How many to order. Small parts get lost and cost next to nothing, so a few more."""
    if not need.missing:
        return 0
    small = value(need.line.value) or package(need.line.footprint) in SIZES.split("|")
    return max(need.missing + 2, -(-need.missing * 11 // 10)) if small else need.missing
