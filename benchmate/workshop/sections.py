"""The shape of a bar, for formulas that need what follows from it.

People and AIs say "20 mm wide and 5 mm thick". The formula of a beam wants the second moment of
area, so that is worked out here, and the other way round: how thick the bar has to be.
"""

from __future__ import annotations

import math
import re

from .quantities import Quantity, Unclear, quantity, show

NAMES = {
    "width": r"b|w|width|wide|breadth", "height": r"h|t|height|high|thick|thickness|depth",
    "outer": r"d|dia|diameter|outer(?: diameter)?|outside(?: diameter)?|od",
    "inner": r"inner(?: diameter)?|inside(?: diameter)?|id|bore",
    "wall": r"wall|wall thickness", "side": r"side|square",
}
LENGTH = (1, 0, 0, 0, 0, 0)
GIVEN_BY = "Instead of {}, give the width and the height, or the diameter."


def _follows(formula) -> dict[str, str]:
    """The letters that follow from a shape."""
    kinds = {"second moment": "I", "polar moment": "J", "cross-section": "A",
             "distance from the middle": "y"}
    if "second moment" in formula.name:
        return {}
    return {letter: kind for letter, (what, _) in formula.letters.items()
            for start, kind in kinds.items() if what.startswith(start)}


def hint(formula) -> str:
    letters = " and ".join(_follows(formula))
    return GIVEN_BY.format(letters) if letters else ""


def taken_out(formula, values: dict) -> tuple[dict, dict[str, Quantity], dict[str, Quantity]]:
    """The values without the sizes of the bar, what follows from those, and the sizes."""
    follows, sizes, rest = _follows(formula), {}, {}
    materials = [v for k, v in values.items() if str(k).lower() == "material" and k not in
                 formula.letters]
    for name, given in values.items():
        plain = re.sub(r"[_\s]+", " ", str(name)).strip().lower()
        size = next((k for k, words in NAMES.items() if re.fullmatch(words, plain)), "")
        if size and follows and name not in formula.letters:
            text = f"{given} mm" if re.fullmatch(r"[\d.]+", str(given).strip()) else str(given)
            sizes[size] = quantity(text)
            if sizes[size].dims != LENGTH:
                raise Unclear(f"The {plain} should be a length, and {given} is not.")
        elif plain != "material" or name in formula.letters:
            rest[name] = given
    for letter, (what, _) in formula.letters.items():
        if materials and letter not in rest and re.search(
                r"young|shear modulus|strength|density|expansion", what, re.I):
            rest[letter] = materials[0]
    found = _of(sizes)
    return rest, {letter: found[kind] for letter, kind in follows.items()
                  if kind in found and letter not in rest}, sizes


def _of(sizes: dict[str, Quantity]) -> dict[str, Quantity]:
    at = {k: v.value for k, v in sizes.items()}
    area, fourth = (2, 0, 0, 0, 0, 0), (4, 0, 0, 0, 0, 0)
    if "side" in at:
        at["width"] = at["height"] = at["side"]
    if "outer" in at:
        out = at["outer"]
        into = at.get("inner", out - 2 * at["wall"] if "wall" in at else 0)
        if not 0 <= into < out:
            raise Unclear("The inner diameter has to be smaller than the outer one.")
        second = math.pi * (out**4 - into**4) / 64
        return {"I": Quantity(second, fourth), "J": Quantity(2 * second, fourth),
                "A": Quantity(math.pi * (out**2 - into**2) / 4, area),
                "y": Quantity(out / 2, LENGTH)}
    if "width" in at and "height" in at:
        width, height = at["width"], at["height"]
        return {"I": Quantity(width * height**3 / 12, fourth), "A": Quantity(width * height, area),
                "y": Quantity(height / 2, LENGTH)}
    return {"y": Quantity(at["height"] / 2, LENGTH)} if "height" in at else {}


def as_a_bar(formula, letter: str, answer: Quantity, sizes: dict[str, Quantity]) -> str:
    """What a second moment of area or a cross-section means for the size of a bar."""
    kind, value = _follows(formula).get(letter), answer.value

    def length(metres: float) -> str:
        return show(Quantity(metres, LENGTH), "mm", 3)
    if kind not in ("I", "A") or value <= 0:
        return ""
    if "width" in sizes:
        width = sizes["width"].value
        thick = (12 * value / width) ** (1 / 3) if kind == "I" else value / width
        return f"\nWith a width of {length(width)} it has to be {length(thick)} thick."
    square = (12 * value) ** 0.25 if kind == "I" else value**0.5
    rod = (64 * value / math.pi) ** 0.25 if kind == "I" else (4 * value / math.pi) ** 0.5
    return f"\nThat is a square bar of {length(square)}, or a round rod of {length(rod)}."
