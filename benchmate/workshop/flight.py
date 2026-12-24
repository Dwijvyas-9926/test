"""Sizing a multirotor before buying the parts: hover power, flight time, thrust and battery."""

from __future__ import annotations

import math
import re

from .quantities import Unclear, neat, quantity

AIR, GRAVITY = 1.225, 9.80665
EFFICIENCY = 0.45  # of propeller, motor and controller together, for props of about 5 inches
USABLE = 0.8  # of a battery, so it lives long
ROTORS = {"tricopter": 3, "tri": 3, "quad": 4, "quadcopter": 4, "quadrotor": 4, "drone": 4,
          "hexa": 6, "hexacopter": 6, "hex": 6, "octo": 8, "octocopter": 8, "x8": 8}


def efficiency(inches: float) -> float:
    """Large slow propellers do better than small fast ones."""
    return min(0.62, max(0.35, 0.35 + 0.022 * (inches - 1)))


def hover(grams: float, inches: float, rotors: int = 4) -> float:
    """Watts from the battery."""
    area = rotors * math.pi * (inches * 0.0254 / 2) ** 2
    force = grams / 1000 * GRAVITY
    return math.sqrt(force ** 3 / (2 * AIR * area)) / efficiency(inches)


def about(grams: float, inches: float = 0, rotors: int = 4, cells: int = 0, mah: float = 0,
          thrust: float = 0, current: float = 0, rating: float = 0, first: str = "") -> str:
    """Everything that can be said from what is known. thrust: grams of one motor at full power,
    current: amps of one motor at full power, rating: C of the battery. first: the word that
    starts the line which answers the question."""
    each = grams / rotors
    whole = f"{neat(grams / 1000)} kg" if grams >= 1000 else f"{neat(grams)} g"
    out = [f"{whole} on {rotors} motors: {neat(each, 3)} g of thrust each to hover."]
    if thrust:
        ratio = thrust * rotors / grams
        kind = ("too weak to fly safely. Aim for 2 or more" if ratio < 1.6 else
                "enough for calm filming, not for wind" if ratio < 2.2 else
                "good for normal flying" if ratio < 4 else "lively, for freestyle" if ratio < 8
                else "a racer")
        out.append(f"Thrust to weight: {neat(ratio, 2)} to 1, {kind}. It hovers at about "
                   f"{math.sqrt(1 / ratio) * 100:.0f} percent of the full motor speed.")
    else:
        out.append(f"For thrust to weight of 2 to 1 pick motors with {neat(each * 2, 3)} g each, "
                   f"for freestyle {neat(each * 5, 3)} g.")
    if inches:
        power = hover(grams, inches, rotors)
        text = f"Hovering takes about {neat(power, 2)} W with {neat(inches)} inch propellers"
        if cells:
            text += f", {neat(power / (cells * 3.7), 2)} A at {cells}S"
        out.append(text + ".")
        if cells and mah:
            energy = mah / 1000 * cells * 3.7
            minutes = energy * USABLE / power * 60
            out.append(f"Flight time: about {neat(minutes, 2)} minutes in hover with 80 percent of "
                       f"the {neat(energy, 3)} Wh battery, and {neat(minutes * 0.6, 2)} to "
                       f"{neat(minutes * 0.8, 2)} when flying around.")
    if current and mah:
        need = current * rotors / (mah / 1000)
        text = (f"At full power it draws {neat(current * rotors, 3)} A, so the battery needs "
                f"{need:.0f}C")
        if rating:
            text += (f". Yours has {neat(rating)}C, which is "
                     + ("enough" if rating >= need else "too little"))
        out.append(text + ".")
    elif rating and mah:
        out.append(f"The battery can give {neat(rating * mah / 1000, 3)} A by its label. Count on "
                   "half of that.")
    out.sort(key=lambda line: not (first and line.startswith(first)))
    out.append("These are estimates to choose parts by. Real motors differ by a fifth.")
    return "\n".join(out)


def from_words(text: str) -> str | None:
    """'flight time of a 650 g quad with 5 inch props and a 4s 1500 mah battery'"""
    low = text.lower().replace(",", "")
    if re.search(r"\b\d+ ?(?:kg|g|grams?|kilos?)\b", low) is None:
        return None
    weight = re.search(r"(\d+(?:\.\d+)?) ?(kg|kilos?|kilograms?|g|grams?|gm)\b(?! (?:of )?thrust)",
                       low)
    if not weight:
        return None
    grams = float(weight[1]) * (1000 if weight[2][0] == "k" else 1)

    def number(pattern: str) -> float:
        found = re.search(pattern, low)
        return float(found[1]) if found else 0
    inches = number(r"(\d+(?:\.\d+)?) ?-?(?:inch|inches|in|\")(?![a-z])")
    cells, mah = int(number(r"(\d+) ?s\b")), number(r"(\d+(?:\.\d+)?) ?mah")
    if amp_hours := number(r"(\d+(?:\.\d+)?) ?ah\b"):
        mah = amp_hours * 1000
    if not cells and (volts := number(r"(\d+(?:\.\d+)?) ?v(?:olts?)?\b")):
        cells = round(volts / 3.7)
    rotors = next((n for name, n in ROTORS.items() if re.search(rf"\b{name}\b", low)), 4)
    rotors = int(number(r"(\d) (?:motors|rotors|propellers|props)")) or rotors
    thrust = re.search(r"(\d+(?:\.\d+)?) ?(kg|g|grams?) (?:of )?thrust"
                       r"|thrust (?:of )?(\d+(?:\.\d+)?) ?(kg|g|grams?)", low)
    push = float(thrust[1] or thrust[3]) * (
        1000 if (thrust[2] or thrust[4]).startswith("k") else 1) if thrust else 0
    if not (inches or push):
        return None
    return about(grams, inches, rotors, cells, mah, push,
                 number(r"(\d+(?:\.\d+)?) ?a(?:mps?)?\b(?: (?:each|per motor|max))"),
                 number(r"(\d+) ?c\b"),
                 "Flight" if re.search(r"flight time|how long|air ?time|fly", low) else
                 "Hovering" if "power" in low or "current" in low else
                 "Thrust" if re.search(r"ratio|thrust to weight|throttle", low) else "")


def grams_of(text: str) -> float:
    value = quantity(text)
    if value.dims != (0, 1, 0, 0, 0, 0):
        raise Unclear("That is no weight.")
    return value.value * 1000
