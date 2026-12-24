"""Calculates with units: "5 kg * 9.81 m/s^2 * 200 mm in Nm" is 9.81 newton metres.

Every number carries its dimensions, so adding volts to grams is refused instead of answered.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

# metre, kilogram, second, ampere, kelvin, mole
Dims = tuple[float, float, float, float, float, float]
NONE: Dims = (0, 0, 0, 0, 0, 0)


class Unclear(ValueError):
    """It cannot be worked out. The message says why."""


def _dims(m=0, kg=0, s=0, a=0, k=0, mol=0) -> Dims:
    return (m, kg, s, a, k, mol)


LENGTH, MASS, TIME, CURRENT, HEAT = _dims(1), _dims(0, 1), _dims(0, 0, 1), _dims(0, 0, 0, 1), (
    _dims(0, 0, 0, 0, 1))
AREA, VOLUME, SPEED = _dims(2), _dims(3), _dims(1, 0, -1)
FORCE, PRESSURE, ENERGY = _dims(1, 1, -2), _dims(-1, 1, -2), _dims(2, 1, -2)
POWER, VOLTAGE, OHM = _dims(2, 1, -3), _dims(2, 1, -3, -1), _dims(2, 1, -3, -2)
CHARGE, FARAD, HENRY = _dims(0, 0, 1, 1), _dims(-2, -1, 4, 2), _dims(2, 1, -2, -2)
RATE, DENSITY = _dims(0, 0, -1), _dims(-3, 1)

# These take a prefix such as k or m. Capitals count here: MPa is not mPa.
PREFIXED = {
    "m": (1, LENGTH), "g": (1e-3, MASS), "s": (1, TIME), "A": (1, CURRENT), "K": (1, HEAT),
    "N": (1, FORCE), "Pa": (1, PRESSURE), "J": (1, ENERGY), "W": (1, POWER), "V": (1, VOLTAGE),
    "Ω": (1, OHM), "ohm": (1, OHM), "F": (1, FARAD), "H": (1, HENRY), "Hz": (1, RATE),
    "C": (1, CHARGE), "L": (1e-3, VOLUME), "l": (1e-3, VOLUME), "bar": (1e5, PRESSURE),
    "Wh": (3600, ENERGY), "Ah": (3600, CHARGE), "eV": (1.602176634e-19, ENERGY),
    "T": (1, _dims(0, 1, -2, -1)), "Nm": (1, ENERGY), "rad": (1, NONE), "cal": (4.184, ENERGY),
    "gf": (9.80665e-3, FORCE), "mol": (1, _dims(0, 0, 0, 0, 0, 1)), "VA": (1, POWER),
}
PREFIXES = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "c": 1e-2,
            "d": 1e-1, "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}
INCH, POUND = 0.0254, 0.45359237
PLAIN: dict[str, tuple[float, Dims]] = {
    "in": (INCH, LENGTH), "inch": (INCH, LENGTH), "inches": (INCH, LENGTH), '"': (INCH, LENGTH),
    "ft": (0.3048, LENGTH), "foot": (0.3048, LENGTH), "feet": (0.3048, LENGTH),
    "yd": (0.9144, LENGTH), "yard": (0.9144, LENGTH), "mile": (1609.344, LENGTH),
    "mil": (INCH / 1000, LENGTH), "thou": (INCH / 1000, LENGTH), "micron": (1e-6, LENGTH),
    "lb": (POUND, MASS), "lbs": (POUND, MASS), "pound": (POUND, MASS), "oz": (POUND / 16, MASS),
    "ounce": (POUND / 16, MASS), "tonne": (1000, MASS), "ton": (1000, MASS), "gm": (1e-3, MASS),
    "kilo": (1, MASS), "min": (60, TIME), "minute": (60, TIME), "h": (3600, TIME),
    "hr": (3600, TIME), "hour": (3600, TIME), "day": (86400, TIME), "sec": (1, TIME),
    "second": (1, TIME), "metre": (1, LENGTH), "meter": (1, LENGTH), "gram": (1e-3, MASS),
    "millimetre": (1e-3, LENGTH), "millimeter": (1e-3, LENGTH), "centimetre": (1e-2, LENGTH),
    "centimeter": (1e-2, LENGTH), "kilometre": (1000, LENGTH), "kilometer": (1000, LENGTH),
    "kilogram": (1, MASS), "milligram": (1e-6, MASS), "millisecond": (1e-3, TIME),
    "newton": (1, FORCE), "kilonewton": (1000, FORCE), "pascal": (1, PRESSURE),
    "kilopascal": (1e3, PRESSURE), "megapascal": (1e6, PRESSURE), "gigapascal": (1e9, PRESSURE),
    "joule": (1, ENERGY), "kilojoule": (1e3, ENERGY), "watt": (1, POWER),
    "kilowatt": (1e3, POWER), "milliwatt": (1e-3, POWER), "volt": (1, VOLTAGE),
    "millivolt": (1e-3, VOLTAGE), "kilovolt": (1e3, VOLTAGE), "amp": (1, CURRENT),
    "ampere": (1, CURRENT), "milliamp": (1e-3, CURRENT), "microamp": (1e-6, CURRENT),
    "kiloohm": (1e3, OHM), "kilohm": (1e3, OHM), "megaohm": (1e6, OHM), "megohm": (1e6, OHM),
    "farad": (1, FARAD), "microfarad": (1e-6, FARAD), "nanofarad": (1e-9, FARAD),
    "picofarad": (1e-12, FARAD), "henry": (1, HENRY), "millihenry": (1e-3, HENRY),
    "microhenry": (1e-6, HENRY), "hertz": (1, RATE), "kilohertz": (1e3, RATE),
    "megahertz": (1e6, RATE), "litre": (1e-3, VOLUME), "liter": (1e-3, VOLUME),
    "millilitre": (1e-6, VOLUME), "milliliter": (1e-6, VOLUME), "cc": (1e-6, VOLUME),
    "gallon": (3.785411784e-3, VOLUME), "kelvin": (1, HEAT),
    "kgf": (9.80665, FORCE), "lbf": (4.4482216152605, FORCE), "psi": (6894.757293, PRESSURE),
    "atm": (101325, PRESSURE), "hp": (745.69987, POWER), "horsepower": (745.69987, POWER),
    "kmh": (1 / 3.6, SPEED), "kmph": (1 / 3.6, SPEED), "kph": (1 / 3.6, SPEED),
    "mph": (0.44704, SPEED), "knot": (0.514444, SPEED), "rpm": (2 * math.pi / 60, RATE),
    "rps": (2 * math.pi, RATE), "deg": (math.pi / 180, NONE), "°": (math.pi / 180, NONE),
    "degree": (math.pi / 180, NONE), "radian": (1, NONE), "turn": (2 * math.pi, NONE),
    "%": (0.01, NONE), "percent": (0.01, NONE), "rev": (2 * math.pi, NONE),
    "kv": (2 * math.pi / 60 / 1, _dims(-2, -1, 2, 1)),  # rpm per volt, of a motor
}
CONSTANTS: dict[str, tuple[float, Dims, str]] = {
    "pi": (math.pi, NONE, "π"), "π": (math.pi, NONE, "π"), "e": (math.e, NONE, "e"),
    "g0": (9.80665, _dims(1, 0, -2), "9.81 m/s²"),
    "gravity": (9.80665, _dims(1, 0, -2), "9.81 m/s²"),
}
FUNCTIONS = {
    "sqrt": None, "root": None, "abs": abs, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan, "ln": math.log, "log": math.log10,
    "log10": math.log10, "exp": math.exp,
}
# How answers are shown: the first unit in which the number is 1 or more, else the last one
SHOWN: list[tuple[Dims, tuple[str, ...]]] = [
    (LENGTH, ("km", "m", "mm", "µm")), (AREA, ("m²", "cm²", "mm²")),
    (VOLUME, ("m³", "L", "cm³", "mm³")), (MASS, ("tonne", "kg", "g", "mg")),
    (TIME, ("day", "hour", "min", "s", "ms", "µs", "ns")), (SPEED, ("m/s", "mm/s")),
    (_dims(1, 0, -2), ("m/s²",)), (FORCE, ("kN", "N", "mN")),
    (PRESSURE, ("GPa", "MPa", "kPa", "Pa")), (ENERGY, ("MJ", "kJ", "J", "mJ")),
    (POWER, ("kW", "W", "mW", "µW")), (VOLTAGE, ("kV", "V", "mV", "µV")),
    (CURRENT, ("A", "mA", "µA", "nA")), (OHM, ("MΩ", "kΩ", "Ω", "mΩ")),
    (FARAD, ("F", "mF", "µF", "nF", "pF")), (HENRY, ("H", "mH", "µH", "nH")),
    (RATE, ("GHz", "MHz", "kHz", "Hz")), (CHARGE, ("Ah", "mAh", "C")), (HEAT, ("K",)),
    (DENSITY, ("g/cm³", "kg/m³")), (_dims(4), ("cm⁴", "mm⁴")), (_dims(0, 1, -2), ("N/mm", "N/m")),
    (_dims(3, 0, -1), ("L/s", "mL/s", "mm³/s")), (_dims(1, 1, -3, 0, -1), ("W/m/K",)),
]
UP = str.maketrans("0123456789-.", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻·")
DOWN = {c: d for d, c in zip("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻", strict=True)}


@dataclass(frozen=True)
class Quantity:
    value: float  # in the base units
    dims: Dims = NONE

    def __add__(self, other: Quantity) -> Quantity:
        self.same(other, "add")
        return Quantity(self.value + other.value, self.dims)

    def __sub__(self, other: Quantity) -> Quantity:
        self.same(other, "subtract")
        return Quantity(self.value - other.value, self.dims)

    def __mul__(self, other: Quantity) -> Quantity:
        return Quantity(self.value * other.value, _sum(self.dims, other.dims))

    def __truediv__(self, other: Quantity) -> Quantity:
        if not other.value:
            raise Unclear("That divides by zero.")
        return Quantity(self.value / other.value, _sum(self.dims, other.dims, -1))

    def power(self, other: Quantity) -> Quantity:
        if other.dims != NONE:
            raise Unclear("A power has to be a plain number.")
        try:
            value = self.value ** other.value
        except (OverflowError, ZeroDivisionError) as error:
            raise Unclear("That number is too large.") from error
        if isinstance(value, complex):
            raise Unclear("That would be the root of a negative number.")
        return Quantity(value, tuple(round(d * other.value, 6) for d in self.dims))

    def same(self, other: Quantity, what: str = "compare") -> None:
        if self.dims != other.dims:
            raise Unclear(f"I can't {what} {kind(self.dims)} and {kind(other.dims)}.")


def _sum(one: Dims, other: Dims, sign: int = 1) -> Dims:
    return tuple(a + sign * b for a, b in zip(one, other, strict=True))


def kind(dims: Dims) -> str:
    names = {
        LENGTH: "a length", AREA: "an area", VOLUME: "a volume", MASS: "a mass", TIME: "a time",
        SPEED: "a speed", FORCE: "a force", PRESSURE: "a pressure", ENERGY: "an energy or torque",
        POWER: "a power", VOLTAGE: "a voltage", CURRENT: "a current", OHM: "a resistance",
        FARAD: "a capacitance", HENRY: "an inductance", RATE: "a frequency", HEAT: "a temperature",
        CHARGE: "a charge", DENSITY: "a density", NONE: "a plain number",
    }
    return names.get(dims) or f"something in {base(dims)}"


def base(dims: Dims) -> str:
    parts = [n + (_up(d) if d != 1 else "")
             for n, d in zip(("m", "kg", "s", "A", "K", "mol"), dims, strict=True) if d]
    return "·".join(parts)


def _up(power: float) -> str:
    return f"{power:g}".translate(UP)


def unit(name: str) -> tuple[float, Dims] | None:
    """One unit without a power, such as mm or kN. None if it is not one."""
    if name in PREFIXED:
        return PREFIXED[name]
    if name in PLAIN:
        return PLAIN[name]
    if name[:1] in PREFIXES and name[1:] in PREFIXED and name[1:] not in ("rad", "cal"):
        size, dims = PREFIXED[name[1:]]
        return PREFIXES[name[0]] * size, dims
    if (match := re.fullmatch(r"([a-zµ]{1,3})([234])", name)):
        single = unit(match[1])  # mm2 and cm3, as they are typed
        if single and single[1] in (LENGTH, TIME):
            power = int(match[2])
            return single[0] ** power, tuple(d * power for d in single[1])
    low = name.lower()
    # As it is written after speaking, or by someone in a hurry
    hurried = {
        "mpa": "MPa", "gpa": "GPa", "kpa": "kPa", "pa": "Pa", "n": "N", "kn": "kN", "v": "V",
        "mv": "mV", "a": "A", "ma": "mA", "ua": "µA", "w": "W", "kw": "kW", "mw": "mW", "j": "J",
        "kj": "kJ", "hz": "Hz", "khz": "kHz", "mhz": "MHz", "ghz": "GHz", "mah": "mAh", "ah": "Ah",
        "wh": "Wh", "kwh": "kWh", "uf": "µF", "nf": "nF", "pf": "pF", "uh": "µH", "mh": "mH",
        "nm": "Nm", "ncm": "cNm", "ohms": "ohm", "kohm": "kohm", "ml": "mL", "kg": "kg",
        "mm": "mm", "cm": "cm", "km": "km", "um": "µm", "litres": "L", "k": "K",
    }
    if low in hurried and hurried[low] != name:
        return unit(hurried[low])
    single = low[:-1] if low.endswith("s") and len(low) > 3 else low
    return PLAIN.get(low) or PLAIN.get(single)


TOKEN = re.compile(
    r"\s*(?:(?P<number>(?:\d[\d,]*\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"
    r"|(?P<up>[⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)|(?P<name>[A-Za-zµμΩπ°%\"][A-Za-zµμΩρησεωτα]*(?:_?[A-Za-z0-9]+)*)"
    r"|(?P<sign>\*\*|[-+*/^()×÷·⋅√,−]))")


class _Reader:
    """5 kg * (3 + 2) / 200 mm. A unit belongs to the number before it: 10 N / 5 mm divides by
    five millimetres."""

    def __init__(self, text: str, known: dict[str, Quantity] | None = None):
        self.known, self.tokens, at = known or {}, [], 0
        text = text.strip()
        while at < len(text):
            match = TOKEN.match(text, at)
            if not match or match.end() == at:
                raise Unclear(f"I can't read \"{text[at:at + 20].strip()}\" in that.")
            self.tokens.append((match.lastgroup, match[match.lastgroup]))
            at = match.end()
        self.at = 0

    def peek(self, ahead: int = 0) -> tuple[str, str]:
        at = self.at + ahead
        return self.tokens[at] if at < len(self.tokens) else ("end", "")

    def take(self, *signs: str) -> str:
        kind_, text = self.peek()
        if kind_ == "sign" and text in signs:
            self.at += 1
            return text
        return ""

    def everything(self) -> Quantity:
        if not self.tokens:
            raise Unclear("There is nothing to work out.")
        value = self.sum()
        if self.peek()[0] != "end":
            raise Unclear(f"I don't know what \"{self.peek()[1]}\" is.")
        return value

    def sum(self) -> Quantity:
        value = self.product()
        while sign := self.take("+", "-", "−"):
            other = self.product()
            value = value + other if sign == "+" else value - other
        return value

    def product(self) -> Quantity:
        value = self.power()
        while True:
            if sign := self.take("*", "×", "·", "⋅", "/", "÷"):
                other = self.power()
                value = value / other if sign in "/÷" else value * other
            elif self.peek()[0] in ("name", "number") or self.peek()[1] in ("(", "√"):
                if self.peek()[1] == "x" and "x" not in self.known:  # 30 mm x 40 mm
                    self.at += 1
                value = value * self.power()  # 2(3 + 4), 2 pi
            else:
                return value

    def power(self) -> Quantity:
        if self.take("-", "−"):
            return Quantity(-1) * self.power()
        self.take("+")
        value = self.atom()
        return self.raised(value)

    def raised(self, value: Quantity) -> Quantity:
        if self.take("^", "**"):
            minus = bool(self.take("-", "−"))
            exponent = self.atom(plain=True)
            return value.power(Quantity(-exponent.value if minus else exponent.value,
                                        exponent.dims))
        if self.peek()[0] == "up":
            return value.power(Quantity(self.small()))
        return value

    def small(self) -> float:
        text = "".join(DOWN[c] for c in self.peek()[1])
        self.at += 1
        return float(text)

    def atom(self, plain: bool = False) -> Quantity:
        kind_, text = self.peek()
        if self.take("√"):
            return self.atom().power(Quantity(0.5))
        if self.take("("):
            value = self.sum()
            if not self.take(")"):
                raise Unclear("A bracket is not closed.")
            return value if plain else self.with_unit(value)
        self.at += 1
        if kind_ == "number":
            value = Quantity(float(text.replace(",", "")))
            return value if plain else self.with_unit(value)
        if kind_ == "name":
            if text in self.known:
                return self.known[text]
            if text.lower() in FUNCTIONS and self.peek()[1] == "(":
                return self.function(text.lower())
            if text in CONSTANTS or text.lower() in CONSTANTS and len(text) > 1:
                constant = CONSTANTS.get(text) or CONSTANTS[text.lower()]
                return Quantity(constant[0], constant[1])
            if found := unit(text):  # "N/mm^2" without a number
                return self.raised(Quantity(*found))
        raise Unclear(
            f"I don't know what \"{text}\" is." if text else "Something is missing there.")

    def function(self, name: str) -> Quantity:
        self.take("(")
        value = self.sum()
        if not self.take(")"):
            raise Unclear("A bracket is not closed.")
        if name in ("sqrt", "root"):
            return value.power(Quantity(0.5))
        if value.dims != NONE and name != "abs":
            raise Unclear(f"{name} needs a plain number or an angle.")
        try:
            return Quantity(FUNCTIONS[name](value.value), value.dims)
        except (ValueError, OverflowError) as error:
            raise Unclear(f"{name} of {value.value:g} does not exist.") from error

    def with_unit(self, value: Quantity) -> Quantity:
        """The units right after a number: 5 N/mm^2, 9.81 m/s², 3 kg m."""
        first, divide = True, False
        while True:
            start = self.at
            if not first:
                if self.peek()[0] == "sign" and self.peek()[1] in ("/", "*", "·", "⋅"):
                    divide = self.peek()[1] == "/"
                    self.at += 1
                elif self.peek()[0] != "name":
                    return value
                else:
                    divide = False
            kind_, text = self.peek()
            is_unit = kind_ == "name" and text != "x" and text not in self.known and (
                text not in CONSTANTS) and (first or self.peek(1)[1] != "(")
            size = unit(text) if is_unit else None
            if size is None:
                self.at = start
                return value
            self.at += 1
            this = self.raised(Quantity(*size))
            value = value / this if divide else value * this
            first = False


def quantity(text: str, known: dict[str, Quantity] | None = None) -> Quantity:
    """The value of a sum with units. Raises Unclear if it is not one."""
    return _Reader(text, known).everything()


def celsius(text: str) -> float | None:
    """25 °C as 25. A temperature is not a sum, as it does not begin at zero."""
    match = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*(?:°\s*|degrees? )?(?:c|celsius)\s*", text, re.I)
    return float(match[1]) if match else None


def neat(value: float, digits: int = 4) -> str:
    """0.6400001 as 0.64, and 1234567 as 1,234,567."""
    if value == 0 or not math.isfinite(value):
        return "0" if value == 0 else str(value)
    size = math.floor(math.log10(abs(value)))
    if size >= 7 or size < -4:
        number, power = f"{value:.{digits - 1}e}".split("e")
        number = number.rstrip("0").rstrip(".") if "." in number else number
        return f"{number}×10{_up(int(power))}"
    text = f"{value:,.{max(0, digits - 1 - size)}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def show(value: Quantity, into: str = "", digits: int = 4) -> str:
    """As a person would write it, in the unit asked for or in one that suits its size."""
    if into:
        target = quantity(into)
        if target.dims != value.dims:
            raise Unclear(f"{into} does not fit, because it is {kind(value.dims)}.")
        return f"{neat(value.value / target.value, digits)} {pretty(into)}"
    if value.dims == NONE:
        return neat(value.value, digits)
    for dims, units in SHOWN:
        if dims == value.dims:
            for name in units:
                number = value.value / quantity(name).value
                if abs(number) >= (0.1 if name == "mm" else 1) or name == units[-1]:
                    return f"{neat(number, digits)} {name}"
    return f"{neat(value.value, digits)} {base(value.dims)}"


def pretty(name: str) -> str:
    """mm^2 as mm², and Nm as N·m."""
    name = re.sub(r"(?:\*\*|\^)(-?\d+)", lambda m: _up(int(m[1])), name.strip())
    known = {"nm": "N·m", "Nm": "N·m", "ncm": "N·cm", "Ncm": "N·cm", "ohm": "Ω", "uF": "µF",
             "uH": "µH", "kv": "rpm/V", "kohm": "kΩ", "um": "µm"}
    name = re.sub(r"(?<=m)([23])(?!\d)", lambda m: _up(int(m[1])), name)  # cm2
    return known.get(name) or name.replace("*", "·")


INTO = re.compile(
    r"(.+?)\s+(?:in|into|to|as)\s+([A-Za-zµΩ°%\"][^\s+=]*(?: ?[/*·] ?[A-Za-zµΩ]\S*)?)", re.I)


def work_out(text: str) -> str:
    """The answer to a sum with units, in the unit asked for with "in"."""
    text, into = text.strip().rstrip("=? "), ""
    if match := INTO.fullmatch(text):
        try:
            quantity(match[2])
            text, into = match[1], match[2]
        except Unclear:
            pass
    return show(quantity(text), into)
