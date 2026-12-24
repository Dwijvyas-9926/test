"""Everyday engineering sums without AI, so they are instant and never invented."""

from __future__ import annotations

import math
import re

# Each unit as (kind, how many of the base unit, offset)
UNITS: dict[str, tuple[str, float, float]] = {}


def _add(kind: str, *units: tuple[str, float]) -> None:
    for names, size in units:
        for name in names.split("|"):
            UNITS[name] = (kind, size, 0.0)


_add("length", ("mm|millimetre|millimeter", 1e-3), ("cm|centimetre|centimeter", 1e-2),
     ("m|metre|meter", 1), ("km|kilometre|kilometer", 1e3), ("inch|in|inches", 0.0254),
     ("foot|feet|ft", 0.3048), ("yard|yd", 0.9144), ("mile|mi", 1609.344),
     ("micron|um|micrometre|micrometer", 1e-6), ("mil|thou", 2.54e-5))
_add("mass", ("mg|milligram", 1e-6), ("g|gram|gm", 1e-3), ("kg|kilo|kilogram", 1),
     ("pound|lb", 0.45359237), ("ounce|oz", 0.028349523125), ("tonne|ton", 1000))
_add("speed", ("m/s|metres per second|meters per second", 1),
     ("km/h|kmph|kph|kilometres per hour|kilometers per hour", 1 / 3.6),
     ("mph|miles per hour", 0.44704), ("knot|kt", 0.514444))
_add("force", ("newton|n", 1), ("kn|kilonewton", 1e3), ("gf|gram force", 9.80665e-3),
     ("kgf|kilogram force", 9.80665), ("lbf|pound force", 4.4482216152605))
_add("torque", ("nm|newton metre|newton meter", 1), ("ncm", 0.01), ("kg cm|kgcm|kg-cm", 0.0980665),
     ("oz in|oz-in", 0.00706155), ("ft lb|ft-lb", 1.3558179483))
_add("pressure", ("pa|pascal", 1), ("kpa|kilopascal", 1e3), ("mpa|megapascal", 1e6),
     ("bar", 1e5), ("psi", 6894.757293), ("atm|atmosphere", 101325), ("mbar|hpa", 100))
_add("energy", ("j|joule", 1), ("kj|kilojoule", 1e3), ("wh|watt hour", 3600),
     ("kwh|kilowatt hour", 3.6e6), ("cal|calorie", 4.184), ("kcal|kilocalorie", 4184))
_add("power", ("w|watt", 1), ("mw|milliwatt", 1e-3), ("kw|kilowatt", 1e3),
     ("hp|horsepower", 745.69987))
_add("volume", ("ml|millilitre|milliliter", 1e-6), ("l|litre|liter", 1e-3), ("cc", 1e-6),
     ("gallon", 3.785411784e-3), ("cup", 2.365882365e-4), ("cubic metre|cubic meter|m3", 1))
_add("angle", ("degree|deg", math.pi / 180), ("radian|rad", 1), ("turn|revolution", 2 * math.pi))
_add("rotation", ("rpm", 2 * math.pi / 60), ("rad/s|radians per second", 1),
     ("hz|hertz", 2 * math.pi))
_add("data", ("byte", 1), ("kb|kilobyte", 1e3), ("mb|megabyte", 1e6), ("gb|gigabyte", 1e9),
     ("tb|terabyte", 1e12), ("kib", 1024), ("mib", 1024 ** 2), ("gib", 1024 ** 3))
_add("time", ("second|sec|s", 1), ("minute|min", 60), ("hour|hr|h", 3600), ("day", 86400),
     ("week", 604800), ("year", 31536000), ("ms|millisecond", 1e-3))
UNITS |= {
    "c": ("heat", 1, 273.15), "celsius": ("heat", 1, 273.15), "centigrade": ("heat", 1, 273.15),
    "f": ("heat", 5 / 9, 459.67 * 5 / 9), "fahrenheit": ("heat", 5 / 9, 459.67 * 5 / 9),
    "k": ("heat", 1, 0), "kelvin": ("heat", 1, 0),
}
CONVERT = re.compile(
    r"(?:convert |what(?:'s| is) |how (?:much|many) is )?(-?[\d.,]+) ?(.+?) (?:in|to|into|as) (.+)",
    re.I)
MANY = re.compile(r"how many (.+?) (?:(?:are |is )?(?:there )?(?:in|per)|is|are) (-?[\d.,]+|an?)"
                  r" ?(.+)", re.I)
QUANTITY = re.compile(
    r"(-?\d+(?:\.\d+)?) ?(k|m|u|µ|milli|micro|kilo)?-? ?(volts?|v|amps?|a|amperes?|ohms?|Ω|watts?|w"
    r"|mah|wh|minutes?|c)\b", re.I)
SIZE = {"k": 1e3, "kilo": 1e3, "m": 1e-3, "milli": 1e-3, "u": 1e-6, "µ": 1e-6, "micro": 1e-6}


def unit(name: str) -> tuple[str, float, float] | None:
    name = re.sub(r"^(degrees? |°)(?=[cfk])", "", name.lower().strip(" ?.")).strip()
    return UNITS.get(name) or UNITS.get(name.removesuffix("s")) or UNITS.get(
        re.sub(r"s\b", "", name))


def neat(value: float) -> str:
    if value and not 1e-4 <= abs(value) < 1e9:
        return f"{value:.4g}"
    text = f"{value:,.4f}" if abs(value) < 100 else f"{value:,.2f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def whole(text: str) -> str:
    """1 1/2 inch is 1.5 inch."""
    def number(m: re.Match) -> str:
        return f"{float(m[1] or 0) + float(m[2]) / float(m[3]):.10g}" if float(m[3]) else m[0]
    return re.sub(r"(?<![\d.,/])(?:(\d+)(?: and | |-))?(\d{1,2})/(\d{1,3})(?![\d/.])"
                  r"(?= ?(?:inch|in\b|\"))", number, text)


def convert(text: str) -> str | None:
    text = whole(text.strip(" ?."))
    if m := MANY.fullmatch(text):
        amount, source, target = 1.0 if m[2] in ("a", "an") else _number(m[2]), m[3], m[1]
    elif m := CONVERT.fullmatch(text):
        amount, source, target = _number(m[1]), m[2], m[3]
    else:
        return None
    old, new = unit(source), unit(target)
    if amount is None or not old or not new or old[0] != new[0]:
        return None
    result = (amount * old[1] + old[2] - new[2]) / new[1]
    return f"{neat(amount)} {source.strip()} is {neat(result)} {target.strip()}."


def _number(text: str) -> float | None:
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def electrical(text: str) -> str | None:
    """Ohm's law, voltage dividers and battery life, from the numbers in the sentence."""
    low = text.lower()
    found: dict[str, list[float]] = {}
    for number, size, name in QUANTITY.findall(low):
        kind = {"v": "V", "a": "A", "o": "R", "ω": "R", "w": "W", "m": "mAh"}.get(name[0], "")
        kind = "mAh" if name == "mah" else "" if name.startswith("min") or name == "wh" else kind
        if kind:
            found.setdefault(kind, []).append(float(number) * SIZE.get(size, 1))
    volts, amps, ohms = (found.get(k, []) for k in ("V", "A", "R"))
    if "divider" in low and len(volts) == 1 and len(ohms) == 2:
        out = volts[0] * ohms[1] / (ohms[0] + ohms[1])
        return (f"{neat(out)} volts across the {neat(ohms[1])} ohm resistor, "
                f"with {neat(volts[0] / sum(ohms) * 1000)} milliamps flowing.")
    if "led" in low.split() and "resistor" in low and len(volts) == 2 and len(amps) == 1:
        value = abs(volts[0] - volts[1]) / amps[0]
        return (f"{neat(value)} ohms. Use the next standard value up. It turns "
                f"{neat(abs(volts[0] - volts[1]) * amps[0] * 1000)} milliwatts into heat.")
    if len(found.get("mAh", [])) == 1 and len(amps) == 1 and re.search(
            r"how long|last|run ?time|flight time|battery life", low):
        minutes = found["mAh"][0] / 1000 / amps[0] * 60
        return (f"About {neat(round(minutes * 0.8, 1))} minutes using 80 percent of the battery, "
                f"or {neat(round(minutes, 1))} until it is empty.")
    if re.search(r"current|amps", low) and len(volts) == len(ohms) == 1:
        return f"{neat(volts[0] / ohms[0] * 1000)} milliamps." if ohms[0] else None
    if re.search(r"voltage|volts|drop", low) and len(amps) == len(ohms) == 1:
        return f"{neat(amps[0] * ohms[0])} volts."
    if "resist" in low and len(volts) == len(amps) == 1 and amps[0]:
        return f"{neat(volts[0] / amps[0])} ohms."
    if "power" in low and len(volts) == len(amps) == 1:
        return f"{neat(volts[0] * amps[0])} watts."
    return None
