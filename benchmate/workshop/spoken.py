"""Engineering questions as people ask them, answered at once and without AI. An answer is only
given when every word of the question is understood, so nothing here guesses."""

from __future__ import annotations

import contextlib
import math
import re
from collections.abc import Callable

from . import flight, formulas, problems, sizing, tables, trouble
from .quantities import Unclear, neat, quantity, work_out

FILLER = set("""a an the of for to in on at is are was be do does did i we you it its me my our this
    that what what's whats which how big much many give tell show find look up need needed want
    should must can could would will use used using have has get please just exactly about and with
    when size value right correct proper best recommended normal standard usual typical know say if
    one from there some any by calculate work out type kind s""".split())
NUMBER = r"\d+(?:\.\d+)?"
METRIC = rf"m ?{NUMBER}(?: ?[x×] ?{NUMBER})?"
INCH = r"#?(?:4-40|6-32|8-32|10-24|10-32|1/4-20|5/16-18|3/8-16|1/2-13)"
THREAD = re.compile(rf"(?<![\w.])(?:{METRIC}|{INCH})(?![\w.])")
SPELLED = [(re.compile(pattern), new) for pattern, new in (
    (r"\bp\.? ?l\.? ?a\b", "pla"), (r"\bp\.? ?e\.? ?t\.? ?g\b|\bpet g\b", "petg"),
    (r"\ba\.? b\.? s\b", "abs"), (r"\bt\.? p\.? u\b", "tpu"), (r"\ba\.? s\.? a\b", "asa"),
    (r"\bi ?(?:2|two|squared|square) ?c\b", "i2c"), (r"\ba\.? w\.? g\b", "awg"),
    (r"\be\.? ?s\.? ?p[ -]?32\b", "esp32"), (r"\be\.? ?s\.? ?p[ -]?8266\b", "esp8266"),
    (r"\bli[ -]?po(?:ly)?\b|\blie po\b|\blithium polymer\b", "lipo"),
    (r"\baluminum\b", "aluminium"),
    (r"\bcolor\b", "colour"), (r"\bgray\b", "grey"), (r"\bpurple\b", "violet"),
    (r"\bmillimet(?:er|re)s?\b", "mm"), (r"\bcentimet(?:er|re)s?\b", "cm"),
    (r"\bmet(?:er|re)s?\b", "m"), (r"\binch(?:es)?\b", "inch"), (r"\bgrams?\b", "g"),
    (r"\bkilo(?:gram)?s?\b", "kg"), (r"\bvolts?\b", "v"), (r"\bamp(?:ere|)s?\b", "a"),
    (r"\bkilo ?ohms?\b", "kohm"), (r"\bmega ?ohms?\b", "mohm"), (r"Ω|\bohms?\b", "ohm"),
    (r"\bm (?=\d+(?:\.\d+)? (?:screw|bolt|nut|thread|hole|tap|washer|insert|clearance))", "m"),
    (r"(?<=for )m (?=\d)|(?<=for an )m (?=\d)|(?<=tap )m (?=\d)", "m"),
    (r"\bsingle layer\b", "layer"))]


def normal(text: str) -> str:
    text = " ".join(text.lower().replace("’", "'").split()).strip(" .?!")
    for pattern, new in SPELLED:
        text = pattern.sub(new, text)
    return text


def left(text: str, *patterns: str | re.Pattern) -> set[str]:
    """The words that are left when these are taken out, without the usual small words."""
    for pattern in patterns:
        text = re.sub(pattern, " ", text)
    return {w.removesuffix("'s") for w in re.findall(r"[^\s,?!;:]+", text)} - FILLER


def words(text: str) -> set[str]:
    return set(text.split())


THREADS = words("""tap tapping tapped drill drilling bit hole holes clearance through thread threads
    threaded screw screws bolt bolts nut nuts insert inserts heat set heatset heat-set brass hex
    allen key wrench spanner head cap socket pitch washer close loose diameter metric dimensions
    table data details torque tight tighten tightened hard class grade steel stainless mm fit
    machine width across flats height coarse make put""")


def _thread(text: str) -> str | None:
    found = THREAD.findall(text)
    if len(found) != 1:
        return None
    size, grade = found[0].replace(" ", "").replace("×", "x"), re.search(
        r"\b(8\.8|10\.9|12\.9|4\.6|5\.8|a2-70)\b", text)
    rest = left(text, THREAD, r"\b(?:8\.8|10\.9|12\.9|4\.6|5\.8|a2-70)\b")
    if rest - THREADS or not rest and text not in (found[0], size) and not re.search(
            r"\b(?:what|tell|about|size)\b", text):
        return None
    if rest & {"torque", "tight", "tighten", "tightened", "hard"}:
        return tables.torque(size, grade[1] if grade else "8.8")
    for keys, what in ((("insert", "inserts", "heatset", "heat-set"), "insert"),
                       (("hex", "allen", "key"), "key"), (("washer",), "washer"),
                       (("nut", "nuts", "wrench", "spanner"), "nut"), (("head",), "head"),
                       (("pitch",), "pitch"), (("clearance", "through"), "clearance"),
                       (("tap", "tapping", "tapped"), "tap")):
        if rest & set(keys):
            return tables.hole(size, what)
    if rest & {"drill", "hole", "holes", "bit", "drilling"}:
        both = tables.hole(size, "clearance"), tables.hole(size, "tap")
        return "\n".join(dict.fromkeys(both))
    return tables.thread(size)


def _fit(text: str) -> str | None:
    match = re.search(
        r"\b(h\d{1,2})\b(?:[ /]+(?:with |and |to )?((?:js|[d-hkmnp])\d{1,2})\b)?", text)
    size = re.search(rf"(?<![\w.])({NUMBER}) ?(?:mm)?(?![\w.])", text)
    if not match or not size or left(text, r"\b(?:js|[d-hkmnp])\d{1,2}\b", size.re, "/") - words(
            "fit fits tolerance tolerances limits shaft hole bore mm diameter press sliding pin"):
        return None
    if match[2]:
        return tables.fit(float(size[1]), match[1].upper(), match[2])
    shaft = "shaft" in text or "pin" in text
    return tables.fit(float(size[1]), match[1] if shaft else match[1].upper())


NAMES = sorted({n for m in tables.MATERIALS for n in m.names.split("|")}, key=len, reverse=True)
MATERIAL = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(n) for n in NAMES) + r")(?![\w-])")
ABOUT = words("""density dense strength strong tensile yield properties property melting melt melts
    temperature temp temperatures nozzle bed print printing printed prints settings setting dry
    drying dried heat resistance expansion stiffness stiff modulus young young's youngs elastic
    elasticity material filament plastic metal heavy soften softens soft hot long expand expands
    data hours before degrees weigh weighs""")


def _material(text: str) -> str | None:
    found = list(dict.fromkeys(tables.material(m).name for m in MATERIAL.findall(text)))
    rest = left(text, MATERIAL, r"\b(?:3d|3-d)\b")
    if not found or re.search(NUMBER, MATERIAL.sub(" ", text).replace("3d", "")):
        return None
    if len(found) > 1:
        if rest - ABOUT - words("compare comparison or vs versus difference differences between "
                                "better stronger stiffer lighter heavier than"):
            return None
        if not rest and not re.search(r"\bor\b", text):
            return None
        return compare([tables.material(n) for n in found])
    if not rest or rest - ABOUT:
        return None
    one = tables.material(found[0])
    title = one.title
    if one.name in tables.FILAMENTS and rest & words("nozzle bed print printing prints settings "
                                                     "setting dry drying dried temperature temp"):
        nozzle, bed, dry, more = tables.FILAMENTS[one.name]
        if rest & {"dry", "drying", "dried"}:
            return f"Dry {one.called} at {dry}."
        return f"{title}: nozzle {nozzle} °C, bed {bed} °C. {more} Dry it at {dry}."
    if rest & {"density", "dense", "heavy", "weigh", "weighs"}:
        return f"{title}: {neat(one.density)} g/cm³."
    if rest & {"modulus", "stiffness", "stiff", "young", "young's", "youngs", "elastic"}:
        return f"{title}: Young's modulus {neat(one.modulus)} GPa." if one.modulus else None
    if rest & {"strength", "strong", "tensile", "yield"}:
        kind = "yields at" if one.modulus > 60 else "breaks at"
        return f"{title} {kind} about {neat(one.strength)} MPa." + (
            f" {one.note}" if one.note else "")
    if rest & {"expansion", "expand", "expands"}:
        return f"{title} grows {neat(one.expansion)} µm per metre and degree."
    if rest & words("melting melt melts soften softens soft hot temperature temp resistance"):
        return f"{title} {one.heat}."
    return tables.about_material(one)


def compare(some: list[tables.Material]) -> str:
    out = []
    for one in some[:4]:
        out.append(f"{one.title}: {neat(one.density)} g/cm³, {neat(one.strength)} MPa strong, "
                   f"{neat(one.modulus)} GPa stiff, {one.heat}. {one.note}".strip())
    light = min(some, key=lambda m: m.density)
    strong = max(some, key=lambda m: m.strength / m.density)
    out.append(f"Lightest: {light.called}. Strongest for its weight: {strong.called}.")
    return "\n".join(out)


UNIT = r"(?:mm|cm|m|inch)"
SHAPES = words("""weight weigh weighs heavy mass plate block sheet bar rod tube cylinder pipe shaft
    solid round square long length diameter thick thickness wide wall outer inner inside outside
    x mm cm m inch cube piece made""")


def _weight(text: str) -> str | None:
    """'weight of a 100 x 50 x 5 mm aluminium plate', 'steel rod 10 mm diameter 200 mm long'"""
    if not re.search(r"\b(?:weight|weigh|weighs|heavy|mass)\b", text):
        return None
    names = MATERIAL.findall(text)
    without = MATERIAL.sub(" ", text)
    if len(names) != 1 or left(without, rf"(?<![\w.]){NUMBER} ?{UNIT}?(?![\w.])", "×") - SHAPES:
        return None
    one = tables.material(names[0])
    found = re.findall(rf"(?<![\w.])({NUMBER}) ?({UNIT})?(?![\w.])", without.replace("×", " x "))
    last, sizes = "mm", []
    for number, unit_ in reversed(found):  # "100 x 50 x 5 cm": all of them are in cm
        last = unit_ or last
        sizes.insert(0, float(number) * {"mm": 0.1, "cm": 1, "m": 100, "inch": 2.54}[last])
    kind = set(re.findall(r"\w+", without))
    if kind & {"tube", "pipe"} and len(sizes) == 3:
        outer, second, length = sizes
        inner = outer - 2 * second if "wall" in kind or "thick" in kind else second
        if not 0 < inner < outer:
            return None
        volume = math.pi / 4 * (outer ** 2 - inner ** 2) * length
    elif kind & {"rod", "cylinder", "round", "shaft", "diameter"} and len(sizes) == 2:
        volume = math.pi / 4 * sizes[0] ** 2 * sizes[1]
    elif "cube" in kind and len(sizes) == 1:
        volume = sizes[0] ** 3
    elif len(sizes) == 3 and not kind & {"rod", "tube", "pipe", "cylinder"}:
        volume = math.prod(sizes)
    else:
        return None
    grams = volume * one.density
    said = f"{neat(grams / 1000, 3)} kg" if grams >= 1000 else f"{neat(grams, 3)} g"
    return (f"About {said} in {one.called}: "
            f"{neat(volume, 4)} cm³ at {neat(one.density)} g/cm³.")


def _wire(text: str) -> str | None:
    known = words("wire wires cable gauge awg thick thickness thin current carry handle take max "
                  "maximum over long length away run resistance diameter power supply")
    gauge = re.search(r"\b(\d{1,2}) ?(?:awg|gauge)\b|\bawg ?(\d{1,2})\b", text)
    amps = re.search(rf"(?<![\w.])({NUMBER}) ?a\b", text)
    metres = re.search(rf"(?<![\w.])({NUMBER}) ?m\b", text)
    volts = re.search(rf"(?<![\w.])({NUMBER}) ?v\b", text)
    used = [m.re for m in (gauge, amps, metres, volts) if m]
    if not re.search(r"\b(?:wire|wires|cable|awg|gauge)\b", text) or left(text, *used) - known:
        return None
    if gauge and not amps:
        number = int(gauge[1] or gauge[2])
        return tables.wire(number) if 4 <= number <= 40 else None
    if amps and not gauge:
        return tables.wire_for(float(amps[1]), float(metres[1]) if metres else 0,
                               float(volts[1]) if volts else 0)
    if amps and gauge:
        most = tables.WIRES.get(int(gauge[1] or gauge[2]))
        if most is None:
            return None
        verdict = "Yes, just about" if float(amps[1]) > 0.8 * most else "Yes"
        return (f"{verdict if float(amps[1]) <= most else 'No'}. {gauge[1] or gauge[2]} AWG takes "
                f"about {neat(most)} A as a single wire in free air.")
    return None


COLOUR = r"\b(?:" + "|".join((*tables.COLOURS, "gold", "silver")) + r")\b"
OHMS = rf"(?<![\w.])({NUMBER}) ?(k|kohm|mohm|meg|ohm|r)?(?![\w.])"


def _ohms(text: str) -> float | None:
    if short := re.search(r"(?<![\w.])(\d+)k(\d+)\b", text):  # 4k7
        return float(f"{short[1]}.{short[2]}") * 1000
    found = re.search(rf"(?<![\w.])({NUMBER}) ?(k|kohm|mohm|meg|ohm|r)\b", text)
    if not found:
        return None
    return float(found[1]) * {"k": 1e3, "kohm": 1e3, "mohm": 1e6, "meg": 1e6}.get(found[2], 1)


def _resistor(text: str) -> str | None:
    shades = re.findall(COLOUR, text)
    known = words("resistor resistors resistance colour colours code codes band bands stripes ohm "
                  "tolerance rings")
    if len(shades) >= 3 and not left(text, COLOUR) - known:
        return tables.colours_to_value(shades)
    value = _ohms(text)
    rest = left(text, r"(?<![\w.])\d+k\d+\b", rf"(?<![\w.]){NUMBER} ?(?:kohm|k|mohm|meg|ohm|r)\b")
    if value and rest & {"colour", "colours", "bands", "stripes"} and not rest - known:
        return tables.value_to_colours(value)
    if value and rest & {"nearest", "closest", "e12", "e24", "next"} and not (
            rest - known - {"nearest", "closest", "e12", "e24", "next"}):
        few = tables.standard(value, tables.E12)
        many = tables.standard(value, tables.E24)
        return f"{tables.ohms(many)} in E24, {tables.ohms(few)} in E12."
    code = re.search(r"(?<![\w.])(\d{3,4}|\d*r\d+)(?![\w.])", text)
    if code and rest & {"smd", "marked", "marking", "markings", "says", "code", "labelled",
                        "mean", "means"} and (
            rest & {"resistor", "capacitor", "smd"}) and not (
            left(text, code.re) - known - words("smd marked marking markings says labelled "
                                                "capacitor mean means written")):
        return tables.marking(code[1], "capacitor" if "capacitor" in rest else "resistor")
    return None


def _divider(text: str) -> str | None:
    volts = re.findall(rf"(?<![\w.])({NUMBER}) ?v?(?![\w.])", text)
    if "divider" not in text or len(volts) != 2 or left(text, rf"(?<![\w.]){NUMBER} ?v?(?![\w.])"
                                                        ) - words("voltage divider resistors "
                                                                  "resistor design make down"):
        return None
    high, low = sorted(map(float, volts), reverse=True)
    return tables.divider(high, low)


def _trace(text: str) -> str | None:
    amps = re.search(rf"(?<![\w.])({NUMBER}) ?a\b", text)
    ounce = re.search(rf"(?<![\w.])({NUMBER}) ?(?:oz|ounce)\b", text)
    rise = re.search(rf"(?<![\w.])({NUMBER}) ?(?:c|°c|degrees?|k)\b", text)
    used = [m.re for m in (amps, ounce, rise) if m]
    if not amps or not re.search(r"\b(?:trace|track)\b", text) or left(text, *used) - words(
            "trace track width wide pcb board circuit copper thick rise temperature carry current "
            "layer outer inner"):
        return None
    return tables.trace(float(amps[1]), float(rise[1]) if rise else 10,
                        float(ounce[1]) if ounce else 1)


def _battery(text: str) -> str | None:
    cells = re.search(r"(?<![\w.])(\d{1,2}) ?(?:s|cells?)\b", text)
    volts = re.search(rf"(?<![\w.])({NUMBER}) ?v\b", text)
    known = words("lipo battery batteries pack cell full empty left charge charged percent "
                  "percentage voltage nominal storage store storing safe low minimum maximum max "
                  "min land landing state reads shows measures v fully remaining level")
    used = [m.re for m in (cells, volts) if m]
    if not cells or not 1 <= int(cells[1]) <= 14 or left(text, *used) - known or not (
            left(text, *used) & known):
        return None
    return tables.lipo(int(cells[1]), float(volts[1])) if volts else tables.cells(int(cells[1]))


BEARING = re.compile(r"(?<![\w.])(" + "|".join(sorted(tables.BEARINGS, key=len, reverse=True))
                     + r")[- ]?(?:zz|2rs|rs|2z|z)?(?![\w.])")


def _bearing(text: str) -> str | None:
    if not re.search(r"\bbearings?\b", text) and not re.search(r"\blm\d+uu\b", text):
        return None
    known = words("bearing bearings ball linear mm inner outer inside outside diameter dimensions "
                  "wide width shaft axle rod fits fit x bore")
    if (code := BEARING.search(text)) and not left(text, BEARING) - known:
        return tables.bearing(code[1])
    if (size := re.search(rf"(?<![\w.]){NUMBER} ?x ?{NUMBER}(?: ?x ?{NUMBER})?", text)) and not (
            left(text, size.re) - known):
        return tables.bearing(size[0].replace(" ", ""))
    shaft = re.search(rf"(?<![\w.])({NUMBER}) ?(?:mm)?(?![\w.])", text)
    if shaft and "shaft" in text and not left(text, shaft.re) - known:
        return tables.bearings_for(float(shaft[1]))
    return None


SENSORS = {re.sub(r"[\s-]", "", part.lower()) for name in tables.I2C for part in (
    name.split()[0], name.split()[-1]) if re.search(r"\d", part)}
SENSOR = re.compile(r"(?<![\w.])(?:" + "|".join(sorted(SENSORS, key=len, reverse=True))
                    + r")(?![\w.])")


def _i2c(text: str) -> str | None:
    found = list(dict.fromkeys(SENSOR.findall(re.sub(r"(?<=[a-z]) (?=\d{3,})", "", text))))
    joined = re.sub(r"(?<=[a-z]) (?=\d{3,})", "", text)
    known = words("i2c address addresses sensor sensors display bus same together share clash "
                  "conflict work connect run oled module imu default hex device chip uses oled or")
    if address := re.fullmatch(r".*\b0x([0-7][0-9a-f])\b.*", text):
        return tables.at_address(address[1]) if not left(text, r"\b0x\w\w\b") - known else None
    if not found or left(joined, SENSOR) - known:
        return None
    if len(found) == 1:
        return tables.sensor(found[0]) if re.search(r"\b(?:i2c|address)\b", text) else None
    return tables.clash([f.upper() for f in found])


BOARD_NAMES = sorted((n for names in tables.BOARDS for n in names.split("|")), key=len,
                     reverse=True)
BOARD = re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, BOARD_NAMES)) + r")(?![\w-])")
LINES = {"i2c": "I2C", "sda": "I2C", "scl": "I2C", "spi": "SPI", "pwm": "PWM", "analog": "Analog",
         "analogue": "Analog", "adc": "Analog", "serial": "Serial", "uart": "Serial",
         "rx": "Serial", "tx": "Serial", "interrupt": "Interrupts", "interrupts": "Interrupts",
         "input": "Only inputs", "avoid": "Leave alone|Careful", "safe": "Leave alone|Careful",
         "boot": "Careful", "strapping": "Careful", "dac": "Analog output"}


def _board(text: str) -> str | None:
    found = BOARD.findall(text)
    rest = left(text, BOARD)
    if not found or not rest & (words("pin pins pinout gpio gpios") | set(LINES)) or (
            rest - set(LINES) - words("pin pins pinout gpio gpios board arduino wifi wi-fi only "
                                      "wifi, not touch leave alone default hardware")):
        return None
    whole = tables.board(found[0]).split("\n")
    wanted = [p for word in sorted(rest & set(LINES)) for p in LINES[word].split("|")]
    lines = [line for line in whole[1:] if any(line.startswith(w) for w in wanted)]
    if wanted and not lines:
        return f"{whole[0]}: any pin will do, or I have no note about that.\n" + "\n".join(
            whole[1:])
    return f"{whole[0]}. " + ". ".join(lines) + "." if lines else "\n".join(whole)


def _flight(text: str) -> str | None:
    if not re.search(r"\b(?:drone|quad\w*|hexa\w*|tricopter|octo\w*)\b", text) or not re.search(
            r"\b(?:flight time|hover\w*|throttle|fly|flies|thrust|air ?time|how long)\b", text):
        return None
    rest = left(text, rf"(?<![\w.]){NUMBER} ?-?(?:kg|g|inch|in|mah|ah|a|v|s|c|\")?(?![\w.])")
    if rest - set(flight.ROTORS) - words(
            "flight time hover hovering fly flies air airtime thrust long weighs weighing weight "
            "prop props propeller propellers motor motors battery lipo cell each per total ratio "
            "power current throttle percent g kg inch mah s c"):
        return None
    return flight.from_words(text)


def _formula(text: str) -> str | None:
    match = re.fullmatch(r"(?:what(?:'s| is) |show me |give me |tell me )?(?:the )?(?:formula"
                         r"|equation)s? (?:for|of) (?:the |an? )?(.+)"
                         r"|(?:what(?:'s| is) )?(?:the )?(.+?) (?:formula|equation)"
                         r"|how (?:do|can|would) (?:i|you) (?:calculate|work out|compute) "
                         r"(?:the |an? )?(.+)", text)
    if not match:
        return None
    return formulas.about(formulas.named(match[1] or match[2] or match[3]))


def _worked(text: str) -> str | None:
    match = re.fullmatch(r"(?:what(?:'s| is)|calculate|work out|how much is|compute)? ?"
                         r"((?:[\d(√-]|sqrt|pi\b).*)", text)
    if not match:
        return None
    sum_ = match[1]
    for word, sign in ((r"multiplied by|times", "*"), (r"divided by|over|by", "/"), (r"plus", "+"),
                       (r"minus", "-"), (r"squared", "^2"), (r"cubed", "^3")):
        sum_ = re.sub(rf"\s*\b(?:{word})\b", f" {sign}", sum_, flags=re.I)
    if not re.search(r"[*/×·÷^+]|sqrt|√|(?<=\d) x (?=\d)|\w - ", sum_) or (
            not re.search(r"[a-zΩµ]", sum_, re.I)):
        return None
    return work_out(sum_)


TOPICS: tuple[Callable[[str], str | None], ...] = (
    _weight, _thread, _fit, _bearing, _material, _wire, _resistor, _divider, _trace, _flight,
    _battery, _i2c, _board, _formula)


# How sure each kind of answer is
BASIS = {
    _weight: "calculated, with the usual density",
    _fit: "standard table (ISO 286)",
    _bearing: "standard table",
    _material: "typical datasheet values. Your part can differ",
    _wire: "calculated, with the usual limits for copper wire in air",
    _resistor: "calculated",
    _divider: "calculated",
    _trace: "calculated (IPC-2221)",
    _flight: "calculated, with assumed losses. Measure one flight to be sure",
    _battery: "calculated, with typical cell voltages",
    _i2c: "the usual addresses. Check the datasheet of your board",
    _board: "from the maker's documents. Check the print on your board",
    _formula: "textbook formula",
}


class Said(str):
    """An answer that knows how sure it is."""
    basis = ""

    @property
    def whole(self) -> str:
        return f"{self}\nBasis: {self.basis}." if self.basis else str(self)


def _basis(topic, said: str) -> Said:
    out = Said(said)
    out.basis = BASIS.get(topic, "")
    if topic is _thread:
        out.basis = ("calculated for steel screws, with assumed friction" if "N·m" in said
                     else "standard table (ISO metric, or UN for inches)")
    return out


def answer(text: str) -> Said | None:
    """The answer to an engineering question, or None if this is not one that is understood."""
    if len(text) > 200:
        return None
    low = normal(text)
    for topic in TOPICS:
        try:
            if said := topic(low):
                return _basis(topic, said)
        except Unclear:
            continue
    with contextlib.suppress(Unclear, OverflowError, ZeroDivisionError):
        if found := problems.answer(low) or sizing.answer(low):
            said = Said(found[0])
            said.basis = found[1]
            return said
    if found := trouble.answer(text):
        said = Said(found)
        said.basis = trouble.BASIS
        return said
    try:  # as written, because MW is not mW
        said = _worked(text.strip(" ?."))
        return Said(said) if said else None
    except (Unclear, OverflowError, ZeroDivisionError):
        return None


NEXT = re.compile(r"(?:and |then |ok |okay |now )*(?:what about |how about |for |with |in "
                  r"|the same for |same for )?(?:the |an? )?(.+?)(?: then| instead| too)?")


def next_one(text: str, before: str) -> str | None:
    """'and for M6?' after 'tap drill for M5'. before: the question that was answered last."""
    match, before = NEXT.fullmatch(normal(text)), normal(before)
    if not match or not before or match[1] == normal(text):
        return None
    new = match[1]
    for kind in (THREAD, MATERIAL, BEARING, SENSOR, BOARD,
                 re.compile(rf"(?<![\w.]){NUMBER} ?(?:mm|a|v|s|awg|ohm|kohm|k)(?![\w.])")):
        if kind.fullmatch(new) and len(kind.findall(before)) == 1:
            if kind.groups == 0 and re.match(r"\d", new) and (
                    re.sub(r"[\d. ]", "", new) != re.sub(r"[\d. ]", "", kind.search(before)[0])):
                continue
            return answer(kind.sub(lambda _: new, before))
    return None


def volume_weight(volume: str, name: str) -> str:
    one = tables.material(name)
    if not one:
        raise Unclear(f"I don't know the material {name}.")
    amount = quantity(volume)
    return f"{neat(amount.value * one.density * 1e6, 3)} g"
