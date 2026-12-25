"""Word problems from the bench, worked out at once: how much an arm bends, what torque a motor
gives, how hot a regulator gets. An AI gets such sums wrong easily, so they are done in code.

Every number needs its unit and every word has to be known, or the question is left to the AI."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from . import quantities, tables

G = 9.80665
NUMBER = r"\d[\d,]*(?:\.\d+)?"
# what it is, how it may be written, how much one of it is
UNITS: list[tuple[str, str, float]] = [
    ("torque", r"newton ?-?m|nm|n[ ·*.]m", 1), ("torque", r"newton ?-?cm|n ?cm", .01),
    ("torque", r"kgf?[ ·*.-]?cm", G / 100), ("torque", r"g[ ·*.-]cm", G / 1e5),
    ("torque", r"oz[ ·*.-]?in(?:ch)?|ounce[ -]inch", .00706155),
    ("area", r"mm2|mm²|square mm|mm squared", 1e-6),
    ("speed", r"m/s|m per second|m a second", 1), ("speed", r"km/h|kmh|km per hour", 1 / 3.6),
    ("length", r"mm", 1e-3), ("length", r"cm", 1e-2), ("length", r"inch|\"|in(?= prop)", .0254),
    ("length", r"m", 1), ("force", r"kn|kilonewtons?", 1000), ("force", r"newtons?|n", 1),
    ("mass", r"kg|kgs|kilos?", 1), ("mass", r"g|gms?", 1e-3),
    ("power", r"kw|kilowatts?", 1000), ("power", r"mw|milliwatts?", 1e-3),
    ("power", r"watts?|w", 1), ("charge", r"mah|milliamp hours?|milli ?amp ?hours?", 1e-3),
    ("charge", r"ah|a hours?|amp hours?", 1), ("current", r"ma|milliamps?|milli ?a", 1e-3),
    ("current", r"a", 1), ("volts", r"mv|millivolts?", 1e-3), ("volts", r"v", 1),
    ("farads", r"pf|picofarads?", 1e-12), ("farads", r"nf|nanofarads?", 1e-9),
    ("farads", r"[uµμ]f|microfarads?", 1e-6), ("ohms", r"kohm|k", 1e3), ("ohms", r"mohm|meg", 1e6),
    ("ohms", r"ohm", 1), ("hertz", r"khz|kilohertz", 1e3), ("hertz", r"mhz|megahertz", 1e6),
    ("hertz", r"hz|hertz", 1), ("rpm", r"rpm|revs? per minute|turns per minute", 1),
    ("pressure", r"bar", 1e5), ("pressure", r"psi", 6894.757), ("pressure", r"mpa", 1e6),
    ("pressure", r"kpa", 1e3), ("degrees", r"degrees?(?: (?:celsius|c))?|°c?|c(?! ?rating)", 1),
    ("teeth", r"teeth|tooth|t", 1), ("kv", r"kv", 1), ("cells", r"s|cells?", 1),
    ("flutes", r"flutes?|fluted|cutting edges?", 1), ("bits", r"bits?", 1),
    ("bytes", r"bytes?|characters?", 1), ("bytes", r"kb|kilobytes?", 1000), ("baud", r"baud", 1),
    ("microsteps", r"micro ?-?steps?|micro ?-?stepping", 1), ("steps", r"steps?", 1),
    ("rating", r"c rating", 1), ("percent", r"percent|%", 1),
]
UNIT = "|".join(sorted((p for _, p, _ in UNITS), key=len, reverse=True))
AMOUNT = re.compile(rf"(?<![\w.,])({NUMBER})[ -]?({UNIT})(?![\w²])")
SMALL = set("""a an the of for to in on at is are be do does did i we you it its my our this that
    what what's whats which how much many give gives given tell me show find calculate work out with
    and when if will would can could should need needed want get gets has have having one from by
    from then there about please just exactly under between over as so take takes make makes or
    using use used run runs running per each turning value right long some any into i'm know
    must than there's say per want them they whose""".split())


@dataclass
class Asked:
    """A question with its numbers taken out."""
    text: str  # with ‹0›, ‹1› where the numbers were
    amounts: list[tuple[str, float, str]] = field(default_factory=list)  # kind, in SI, as said
    material: tables.Material | None = None
    used: set[int] = field(default_factory=set)

    def has(self, *words: str) -> bool:
        return bool(re.search(rf"\b(?:{'|'.join(words)})\b", self.text))

    def all(self, kind: str) -> list[float]:
        found = [i for i, a in enumerate(self.amounts) if a[0] == kind]
        self.used |= set(found)
        return [self.amounts[i][1] for i in found]

    def one(self, kind: str) -> float | None:
        """The only amount of this kind that is not used yet."""
        found = [i for i, a in enumerate(self.amounts) if a[0] == kind and i not in self.used]
        if len(found) != 1:
            return None
        self.used.add(found[0])
        return self.amounts[found[0]][1]

    def called(self, kind: str, label: str) -> float | None:
        """The amount with that word right behind or before it: 20 mm wide, width of 20 mm."""
        for match in re.finditer(rf"‹(\d+)›(?: in)? (?:{label})\b"
                                 rf"|\b(?:{label})(?: of| is|:| =)? ‹(\d+)›", self.text):
            n = int(match[1] or match[2])
            if self.amounts[n][0] == kind and n not in self.used:
                self.used.add(n)
                return self.amounts[n][1]
        return None


def read(text: str) -> Asked:
    from .spoken import MATERIAL
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"(?<=\d) ?/ ?(?=\d)", "/", text).replace("’", "'")
    text = re.sub(r"\b1/(?=\d+ ?micro)", "", text)  # 1/16 microstepping
    text = re.sub(rf"(?<![\w.])({NUMBER}) ?(?:x|×|by) ?({NUMBER}) ?(?:x|×|by) ?({NUMBER}) ?({UNIT})"
                  r"(?![\w²])", r"\1 \4 x \2 \4 x \3 \4", text)
    # "20 x 5 mm", "20 and 60 teeth", "from 20 to 80 degrees": both have the unit
    text = re.sub(rf"(?<![\w.])({NUMBER})( ?(?:x|×|by|and|to) ?)({NUMBER}) ?({UNIT})(?![\w²])",
                  lambda m: f"{m[1]} {m[4]}{' ' + m[2].strip() + ' '}{m[3]} {m[4]}"
                  if not (m[2].strip() == "to" and m[3] == "1") else m[0], text)
    asked = Asked("")

    def number(match: re.Match) -> str:
        kind, _, size = next(u for u in UNITS if re.fullmatch(u[1], match[2]))
        asked.amounts.append((kind, float(match[1].replace(",", "")) * size, match[0]))
        return f"‹{len(asked.amounts) - 1}›"
    asked.text = AMOUNT.sub(number, text)
    names = MATERIAL.findall(asked.text)
    if len(ones := {tables.material(n) for n in names}) == 1 and next(iter(ones)).modulus:
        asked.material = tables.material(names[0])
        asked.text = MATERIAL.sub(" ", asked.text)
    return asked


def _sure(asked: Asked, words: str) -> bool:
    """Whether nothing in the question is left that is not understood."""
    rest = re.sub(r"‹\d+›|\.(?=\s|$)", " ", asked.text)
    left = {w.strip("'").removesuffix("'s") for w in re.findall(r"[^\s,?!;:()]+", rest)}
    return not left - SMALL - set(words.split()) and len(asked.used) == len(asked.amounts)


def neat(value: float, digits: int = 4) -> str:
    """Rounded, also above a thousand: 26,551 with 2 digits is 27,000."""
    if value and abs(value) >= 10 ** digits:
        value = round(value, digits - 1 - math.floor(math.log10(abs(value))))
    return quantities.neat(value, digits)


def torque_of(value: float) -> str:
    return f"{neat(value, 3)} N·m, or {neat(value / G * 100, 3)} kg·cm"


def grams(kg: float) -> str:
    return f"{neat(kg, 3)} kg" if kg >= 1 else f"{neat(kg * 1000, 3)} g"


def si(value: float, unit: str, digits: int = 3) -> str:
    for size, letter in ((1e9, "G"), (1e6, "M"), (1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "µ"),
                         (1e-9, "n"), (1e-12, "p")):
        if abs(value) >= size * .9995:
            return f"{neat(value / size, digits)} {letter}{unit}"
    return f"{neat(value, digits)} {unit}"


# ---- strength

BEAM = r"beam|arm|bar|strip|rod|tube|shaft|shelf|cantilever|boom|spar|strut|plate|lever|pipe|frame"
BEAM_WORDS = f"""{BEAM.replace('|', ' ')} bend bends bending sag sags deflect deflects deflection
    flex flexes droop droops hold holds carry carries support supports break breaks snap snaps fail
    survive strong enough load loaded weight force pull end ends tip free fixed clamped side hang
    hangs hanging hung push pushed pushing press put middle center centre both resting rests
    supported supports round flat solid hollow printed 3d long length wide width thick thickness
    high height tall deep diameter outer inner wall x × by drone put lift how far max maximum most
    safely before"""


def _section(q: Asked) -> tuple[float, float, str] | None:
    """Second moment of area and half the height, from the sizes that are said."""
    if not q.has("diameter", "round", "rod", "shaft", "tube", "pipe"):
        wide = q.called("length", "wide|width")
        thick = q.called("length", "thick|thickness|high|height|tall|deep")
        if wide is None and thick is None and (
                pair := re.search(r"‹(\d+)› (?:x|×|by) ‹(\d+)›", q.text)):
            q.used |= {int(pair[1]), int(pair[2])}
            wide, thick = (q.amounts[int(n)][1] for n in pair.groups())
        if wide and thick:
            return wide * thick ** 3 / 12, thick / 2, "the thickness is measured up and down"
        return None
    wall = q.called("length", "wall|walls|wall thickness")
    inner = q.called("length", "inner diameter|inner|inside")
    outer = q.called("length", "outer diameter|outer|outside|diameter|round|thick")
    if outer is None:  # "a 6 mm rod 40 cm long": the thin one
        free = [i for i, a in enumerate(q.amounts) if a[0] == "length" and i not in q.used]
        if len(free) < 1 or len(free) > 2:
            return None
        n = min(free, key=lambda i: q.amounts[i][1])
        q.used.add(n)
        outer = q.amounts[n][1]
    inner = inner if inner is not None else outer - 2 * wall if wall else 0
    if q.has("tube", "pipe", "hollow") and not inner or not 0 <= inner < outer:
        return None
    return math.pi / 64 * (outer ** 4 - inner ** 4), outer / 2, ""


def _beam(q: Asked) -> str | None:
    """how much does a 30 cm PLA arm 20 mm wide and 5 mm thick bend under 5 N, what can it hold"""
    bends = q.has("bends?", "bending", "sags?", "deflects?", "deflection", "flex(?:es)?", "droops?")
    holds = q.has("holds?", "carry", "carries", "supports?(?! at)", "breaks?", "snaps?", "survive",
                  "strong", "lift", "fail")
    if not (bends or holds) or not q.has(BEAM) or not q.material or not q.material.modulus:
        return None
    # The length first if it is called that, then the section, then the length that is left
    length = q.called("length", "long|length")
    if not (section := _section(q)):
        return None
    length = length or q.one("length")
    if not length:
        return None
    force, mass = q.one("force"), q.one("mass")
    force = force if force is not None else mass * G if mass else None
    if not _sure(q, BEAM_WORDS) or bends and not force:
        return None
    inertia, half, _ = section
    e, strong = q.material.modulus * 1e9, q.material.strength * 1e6
    middle = q.has("middle", "center", "centre", "both", "supported", "resting", "rests", "shelf",
                   "between")
    end = q.has("ends?", "tip", "arm", "cantilever", "fixed", "clamped", "hang", "hangs", "hanging",
                "boom", "lever", "hung") and not q.has("both")
    ways = [("Fixed at one end, with the load at the other", 3, 1)] * (not middle or end) + [
        ("Resting on both ends, with the load in the middle", 48, .25)] * (middle or not end)
    if middle and end:
        ways = ways[1:] if q.has("both", "supported", "resting", "rests") else ways[:1]
    out, printed = [], q.material.modulus < 5
    for way, stiff, lever in ways:
        most = strong * inertia / (half * length * lever)
        if force:
            bend = force * length ** 3 / (stiff * e * inertia)
            verdict = ("" if not holds else "yes, " if most >= force * (3 if printed else 2) else
                       "only just, " if most >= force else "no, ")
            fails = "breaks" if printed or q.material.modulus < 6 else "gives way"
            say = f"it {fails} at about {grams(most / G)}"
            if most < force:
                out.append(f"{way}: {verdict or 'it does not hold, '}{say}.")
                continue
            out.append(f"{way}: {verdict}it bends {si(bend, 'm')}, and {say}.")
            if bend > length / 10:
                out.append("That is more than a tenth of its length, so it is too soft for this "
                           "load, and the real bend is a bit smaller.")
        else:
            safe = most / (3 if printed else 2)
            bend = safe * length ** 3 / (stiff * e * inertia)
            out.append(f"{way}: about {grams(safe / G)} ({neat(safe, 2)} N) is safe. It then bends "
                       f"{si(bend, 'm')}, and fails at about {grams(most / G)}.")
    if printed:
        out.append("A printed part is weaker across its layers, so print it lying flat.")
    return " ".join(out)


STIFF_WORDS = """stiff stiffer rigid sturdy ok okay fine good is change changed do not else instead
    otherwise thicker wider better improve made material camera motor battery payload sensor gimbal
    servo box monitor phone laptop speaker lamp tool part something thing object ideal suitable
    works work way help dimensions size sizes design mount bracket holder"""
STIFF = .01  # of the length. What a person calls stiff, for want of anything better
STIFFER = ("petg", "pc", "aluminium", "steel", "carbon fibre")


def _stiff_enough(q: Asked) -> str | None:
    """I want a 25 cm arm out of nylon for a 200 g camera, 18 x 6 mm. Is that stiff enough?"""
    if not q.has("stiff", "rigid", "sturdy", "thick enough", "enough", "how thick", "ok") or not (
            q.material and q.material.modulus) or not q.has(BEAM, "bracket", "holder", "mount"):
        return None
    length = q.called("length", "long|length")
    flat = not q.has("diameter", "round", "rod", "shaft", "tube", "pipe")
    if not flat or not (section := _section(q)) or not (length := length or q.one("length")):
        return None
    force, mass = q.one("force"), q.one("mass")
    force = force if force is not None else mass * G if mass else None
    if not force or not _sure(q, f"{BEAM_WORDS} {STIFF_WORDS}"):
        return None
    both = q.has("both", "supported", "resting", "rests", "shelf")
    way, stiff, lever = (("resting on both ends", 48, .25) if both else
                         ("fixed at one end, with the load at the other", 3, 1))
    inertia, half, _ = section
    e, thick = q.material.modulus * 1e9, 2 * half
    bend = force * length ** 3 / (stiff * e * inertia)
    most = q.material.strength * 1e6 * inertia / (half * length * lever)
    printed, limit = q.material.modulus < 5, STIFF * length
    share = f"{neat(100 * bend / length, 2)} percent of its length"
    if most < force:
        start = f"No, it breaks: {way}, it holds about {grams(most / G)}."
    elif bend <= limit:
        start = (f"Yes. {way[0].upper()}{way[1:]}, it bends {si(bend, 'm')}, {share}, and breaks "
                 f"at about {grams(most / G)}.")
        if most < force * (3 if printed else 2):
            start = start.replace("Yes.", "Stiff enough, but not strong enough to be safe.")
    else:
        strong = most >= force * (3 if printed else 2) and q.has("strong") and not q.has("stiff")
        start = (f"{'Strong enough, but soft' if strong else 'No, it is too soft'}: {way}, it "
                 f"bends {si(bend, 'm')}, {share}. It breaks at about {grams(most / G)}.")
    out = [start]
    if bend > limit or most < force * 3:
        more = max((bend / limit) ** (1 / 3), (force * 3 / most) ** .5)
        ways = [f"make it {neat(math.ceil(thick * more * 2000) / 2, 3)} mm thick"]
        shorter = length * min((limit / bend) ** .5, most / (force * 3), 1)
        if shorter > length / 4:
            ways.append(f"make it {neat(math.floor(shorter * 100), 3)} cm long")
        for name in STIFFER:
            other = tables.material(name)
            if other and other.modulus > q.material.modulus and (
                    bend * q.material.modulus / other.modulus <= limit
                    and other.strength / q.material.strength * most >= force * 3):
                ways.append(f"keep the size and take {other.called}")
                break
        out.append(f"To get below {neat(limit * 1000, 2)} mm, {', or '.join(ways)}. Thickness "
                   "helps most: twice as thick is eight times as stiff.")
    out.append("I count 1 percent of the length as stiff.")
    if printed:
        out.append("Print it lying flat, because it is weaker across its layers.")
    return " ".join(out)


def _cylinder(q: Asked) -> str | None:
    """force of a 32 mm pneumatic cylinder at 6 bar"""
    bore, pressure = q.one("length"), q.one("pressure")
    if not (bore and pressure) or not q.has("cylinder", "piston", "ram", "bore") or not _sure(
            q, "force cylinder piston ram bore pneumatic hydraulic air push pushes strong diameter "
               "pressure lift press"):
        return None
    force = pressure * math.pi / 4 * bore ** 2
    return (f"{si(force, 'N')}, about {grams(force / G)}, when it pushes. Reckon with 10 to 20 "
            "percent less for friction, and less when it pulls, by the area of its rod.")


def _spin(q: Asked) -> str | None:
    """centrifugal force of 10 g at 5 cm and 10000 rpm"""
    mass, radius, rpm = q.one("mass"), q.one("length"), q.one("rpm")
    if not (mass and radius and rpm) or not q.has("centrifugal", "centripetal") or not _sure(
            q, "centrifugal centripetal force acceleration mass weight radius spinning spins "
               "rotating distance speed diameter"):
        return None
    radius = radius / 2 if q.has("diameter") else radius
    pull = (rpm * math.tau / 60) ** 2 * radius
    return (f"{si(mass * pull, 'N')}, like the weight of {grams(mass * pull / G)}. "
            f"That is {neat(pull / G, 3)} times gravity.")


def _grows(q: Asked) -> str | None:
    """how much does a 1 m aluminium bar grow from 20 to 80 degrees"""
    length, heat = q.one("length"), q.all("degrees")
    if not (length and q.material) or not 1 <= len(heat) <= 2 or not q.has(
            "grows?", "expands?", "expansion", "longer", "shrinks?", "contracts?") or not _sure(
            q, BEAM.replace("|", " ") + " grow grows expand expands expansion longer shrink "
            "shrinks contract heat heated hotter warmer cooled temperature thermal rail part "
            "length sheet block wire rise"):
        return None
    change = abs(heat[0] - heat[-1]) if len(heat) == 2 else heat[0]
    return (f"{si(q.material.expansion * 1e-6 * length * change, 'm')} for {neat(change)} degrees, "
            f"in {q.material.called} ({neat(q.material.expansion)} µm per metre and degree).")


# ---- things that turn

TURN = """motor motors shaft give gives deliver delivers make makes produce torque power speed
    fast spin spins spinning turn turns watts rpm does drive gearbox gear gears output input
    mechanical at rotate rotates engine drill spindle required"""


def _power(q: Asked) -> str | None:
    """what torque does a motor give at 200 watts and 5000 rpm"""
    torque, power, rpm = q.one("torque"), q.one("power"), q.one("rpm")
    if [torque, power, rpm].count(None) != 1 or not _sure(q, TURN):
        return None
    if torque is None and q.has("torque"):
        torque = power / (rpm * math.tau / 60)
        return f"{torque_of(torque)}. That is without losses."
    if power is None and q.has("power", "watts"):
        power = torque * rpm * math.tau / 60
        return (f"{si(power, 'W')} at the shaft. An electric motor needs about "
                f"{si(power / .8, 'W', 2)} for that.")
    if rpm is None and q.has("speed", "fast", "rpm"):
        return f"{neat(power / torque * 60 / math.tau, 4)} rpm, without losses."
    return None


def _gears(q: Asked) -> str | None:
    """3000 rpm with a 20 tooth gear and a 60 tooth gear, a 5 to 1 gearbox at 1500 rpm"""
    known = TURN + """ ratio teeth tooth pinion driving driven drives pulley pulleys wheel belt
        reduction small large big to 1 : becomes other second first after come comes"""
    teeth, rpm, torque = q.all("teeth"), q.one("rpm"), q.one("torque")
    if ratio := re.search(rf"(?<![\w.‹])({NUMBER}) ?(?:to|:) ?1\b", q.text):
        q.text = q.text.replace(ratio[0], " ")
        by = float(ratio[1])
    elif len(teeth) == 2:
        by = teeth[1] / teeth[0]
    else:
        return None
    if not by or not q.has("gears?", "gearbox", "ratio", "pinion", "pulleys?", "reduction") or (
            not _sure(q, known)) or ratio and not (rpm or torque):
        return None
    out = [f"The ratio is {neat(by, 3)} to 1" if by >= 1 else
           f"The ratio is 1 to {neat(1 / by, 3)}, so it turns faster"]
    if rpm:
        out.append(f"{neat(rpm)} rpm becomes {neat(rpm / by, 4)} rpm")
    if torque:
        out.append(f"{neat(torque, 3)} N·m becomes {neat(torque * by, 3)} N·m")
    elif by != 1:
        out.append(f"the torque gets {neat(by if by > 1 else 1 / by, 3)} times "
                   f"{'larger' if by > 1 else 'smaller'}, less a few percent for friction")
    return ". ".join(o[0].upper() + o[1:] for o in out) + "."


def _kv(q: Asked) -> str | None:
    """how fast does a 2300 kv motor spin on 4s"""
    kv, cells, volts, prop = q.one("kv"), q.one("cells"), q.one("volts"), q.one("length")
    if not kv or bool(cells) == bool(volts) or not _sure(
            q, TURN + " kv battery lipo on brushless prop propeller load rating voltage full"):
        return None
    full, usual = (cells * 4.2, cells * 3.7) if cells else (volts, volts)
    loaded = .78 * kv * usual
    out = f"{neat(kv * full, 3)} rpm without a load" + (
        f" on a full {cells:.0f}S battery ({neat(full, 3)} V)" if cells else "")
    out += f". With a propeller expect about {neat(loaded, 2)} rpm."
    if prop:
        tip = loaded / 60 * math.pi * prop
        out += f" The tips then move at {neat(tip, 3)} m/s, Mach {neat(tip / 343, 2)}."
    return out


def _rolling(q: Asked) -> str | None:
    """tip speed of a 5 inch prop at 25000 rpm, how fast is a robot with 65 mm wheels at 200 rpm"""
    size, rpm, speed = q.one("length"), q.one("rpm"), q.one("speed")
    prop, wheel = q.has("props?", "propellers?", "tips?"), q.has("wheels?", "tyres?", "tires?")
    if not size or prop == wheel or bool(rpm) == bool(speed) or not _sure(
            q, TURN + " prop propeller propellers tip tips wheel wheels tyre tyres tire tires robot"
               " car rover drive go goes move moves diameter mach reach travel"):
        return None
    round_ = math.pi * size
    if speed:
        return f"{neat(speed / round_ * 60, 4)} rpm."
    speed = rpm / 60 * round_
    if wheel:
        return f"{neat(speed, 3)} m/s, or {neat(speed * 3.6, 3)} km/h, if the wheels do not slip."
    mach = speed / 343
    return (f"{neat(speed, 3)} m/s, Mach {neat(mach, 2)}. " + (
        "Above Mach 0.8 it gets loud and loses efficiency." if mach > .8 else
        "Below Mach 0.8, so that is fine."))


def _lift(q: Asked) -> str | None:
    """what servo torque do I need to lift 500 g at 15 cm"""
    mass, arm, force = q.one("mass"), q.one("length"), q.one("force")
    if bool(mass) == bool(force) or not arm or not q.has("torque", "servo") or not _sure(
            q, "servo motor stepper torque lift lifting lifts hold holding holds move raise arm "
               "lever stall distance away required end gripper robot weight load radius strong "
               "kind size"):
        return None
    torque = (force or mass * G) * arm
    return (f"{torque_of(torque)}, to hold it level. Choose "
            f"one with at least twice that, {neat(torque / G * 200, 2)} kg·cm, so that it can move "
            "it. Add the weight of the arm itself.")


def _steps(q: Asked) -> str | None:
    """steps per mm for a 1.8 degree stepper with 16 microsteps and a 2 mm pitch lead screw"""
    if not q.has("mm") or not q.has("(?:micro)?steps?", "stepper") and not any(
            a[0] in ("steps", "microsteps") for a in q.amounts):
        return None
    if part := re.search(r"\b1/(\d+)\b", q.text):
        q.text = q.text.replace(part[0], " ")
    micro = float(part[1]) if part else q.one("microsteps") or 1
    angle, whole, teeth = q.one("degrees"), q.one("steps"), q.one("teeth")
    pitch = q.one("length") or (.002 if q.has("gt2") else None)
    turn = whole or 360 / (angle or 1.8)
    if not pitch or not _sure(
            q, "steps step stepper motor mm microstepping microsteps lead screw leadscrew pitch "
               "belt gt2 pulley driver leading thread t8 nema 17 23 rod threaded set setting axis"):
        return None
    if teeth is None and q.has("belt", "gt2", "pulley"):
        return None
    way = pitch * 1000 * (teeth or 1)
    return (f"{neat(turn * micro / way, 5)} steps per mm: {neat(turn)} steps a turn"
            + (f" with {neat(micro)} microsteps" if micro != 1 else "")
            + f", and {neat(way)} mm a turn."
            + ("" if angle or whole else " That is for a usual motor with 1.8 degrees a step."))


# Cutting speed in m/min with a high speed steel tool and with a carbide one, mm per tooth and mm
CUTTING = {"aluminium": (75, 250, .010), "stainless": (12, 60, .005), "steel": (25, 100, .006),
           "brass": (50, 150, .009), "copper": (40, 120, .008), "titanium": (10, 45, .005),
           "plastic": (60, 200, .015)}


def _cutting(q: Asked) -> str | None:
    """spindle speed for a 6 mm end mill in aluminium, feed for 2 flutes at 10000 rpm"""
    size, rpm, flutes = q.one("length"), q.one("rpm"), q.one("flutes")
    if not size or not (.0003 < size < .1) or not q.has(
            "end ?mill", "mill", "milling", "drill", "drilling", "cutter", "router", "bit") or (
            not q.has("speed", "rpm", "feed", "feeds", "feedrate", "fast")) or not _sure(
            q, "spindle speed speeds rpm feed feeds rate feedrate end mill milling endmill drill "
               "drilling cutter router bit bits hole hss carbide cutting cut turn fast cnc "
               "through set diameter stock"):
        return None
    drill = q.has("drill", "drilling", "hole")
    if drill and q.has("feed", "feeds", "feedrate") or not (q.material or rpm):
        return None
    name = q.material.name if q.material else ""
    kind = next((k for k in CUTTING if k in name), "plastic" if q.material and
                q.material.modulus < 6 else "" if q.material else "aluminium")
    if not kind:
        return None
    slow, fast, tooth = CUTTING[kind]
    carbide = q.has("carbide") or not (drill or q.has("hss"))
    out = []
    if rpm is None:
        rpm = (fast if carbide else slow) / (math.pi * size)
        out.append(f"About {neat(rpm, 2)} rpm with {'a carbide' if carbide else 'an HSS'} "
                   f"{'drill' if drill else 'tool'} ({fast if carbide else slow} m/min in "
                   f"{q.material.called}).")
        if carbide and rpm > 24000:
            out.append("If your spindle does not reach that, use its highest speed.")
    if not drill:
        chip = tooth * size * 1000
        out.append(f"{'Feed' if out else 'About'} {neat(rpm * (flutes or 2) * chip, 2)} mm/min for "
                   f"{neat(flutes or 2)} flutes at {neat(chip, 2)} mm per tooth"
                   + ("" if q.material else " in aluminium") + ".")
    out.append("Start with half the feed and listen to it." if not drill
               else "Go slower for deep holes, and use cutting oil in metal.")
    return " ".join(out)


# ---- electronics

LOAD = """heater motor led leds strip load device lamp bulb fan pump supply adapter battery circuit
    element draw draws pull pulls consume consumes current power voltage resistance resistor amps
    watts volts ohms ohm v amperage through across heat dissipate rated running on off dc rail"""


def _electric(q: Asked) -> str | None:
    """what current does a 12V 60W heater draw"""
    volts, amps, watts, ohms = (q.one(k) for k in ("volts", "current", "power", "ohms"))
    if [volts, amps, watts, ohms].count(None) != 2 or not _sure(q, LOAD):
        return None
    if volts and amps:
        watts, ohms = volts * amps, volts / amps
    elif volts and watts:
        amps, ohms = watts / volts, volts ** 2 / watts
    elif volts and ohms:
        amps, watts = volts / ohms, volts ** 2 / ohms
    elif amps and watts:
        volts, ohms = watts / amps, watts / amps ** 2
    elif amps and ohms:
        volts, watts = amps * ohms, amps ** 2 * ohms
    else:
        volts, amps = math.sqrt(watts * ohms), math.sqrt(watts / ohms)
    order = [(k, v) for k, v in (
        ("current|draws?|pulls?|how many a|amperage", si(amps, "A")),
        ("voltage|how many v", si(volts, "V")),
        ("power|watts|heat|consumes?|dissipate", si(watts, "W")),
        ("resistance|resistor|how many ohm", si(ohms, "Ω")))]
    first = next((v for k, v in order if q.has(k)), None)
    if not first:
        return None
    said = {a[2].replace(" ", "") for a in q.amounts}
    rest = [v for _, v in order if v != first and v.replace(" ", "").lower() not in said]
    return f"{first}. The rest: {', '.join(rest)}."


def _drop(q: Asked) -> str | None:
    """voltage drop over 5 meters of 1.5 mm2 wire at 10 amps"""
    length, area, amps, volts = (q.one(k) for k in ("length", "area", "current", "volts"))
    if gauge := re.search(r"\b(\d{1,2}) ?(?:awg|gauge)\b|\bawg ?(\d{1,2})\b", q.text):
        number = int(gauge[1] or gauge[2])
        area, q.text = tables._area(number) * 1e-6, q.text.replace(gauge[0], " ")
    if not (length and area and amps) or not q.has("drops?", "loss", "lose") or not _sure(
            q, "voltage volts drop drops loss lose wire wires cable copper supply lead leads "
               "thick length system"):
        return None
    drop = .0175e-6 * 2 * length / area * amps
    out = f"{si(drop, 'V')} there and back over {neat(length)} m, as {si(drop * amps, 'W')} of heat"
    if volts:
        part = drop / volts * 100
        out += f". That is {neat(part, 2)} percent of {neat(volts)} V" + (
            ", too much for most things. Take a thicker wire" if part > 5 else ", which is fine")
    return out + "."


# most volts in, volts it needs above the output, most amps, degrees per watt without a heat sink
REGULATORS = {"ams1117": (15, 1.3, 1.0, 90), "lm1117": (15, 1.2, .8, 90), "1117": (15, 1.3, 1, 90),
              "lm7805": (25, 2, 1.0, 65), "l7805": (25, 2, 1.0, 65), "7805": (25, 2, 1.0, 65),
              "lm317": (37, 3, 1.5, 65), "ap2112": (6, .4, .6, 180)}


def _regulator(q: Asked) -> str | None:
    """how much heat does a regulator make from 12V to 5V at 500mA, can an AMS1117 do it"""
    volts, amps = q.all("volts"), q.one("current")
    name = next((n for n in REGULATORS if q.has(n)), "")
    if name:
        q.text = q.text.replace(name, " ")
    if len(volts) != 2 or not amps or not (name or q.has("regulator", "ldo")) or not _sure(
            q, "regulator linear voltage ldo heat hot warm dissipate dissipates waste power drop "
               "drops step down convert converts produce lose handle supply input output loss "
               "watts generate generates chip"):
        return None
    high, low = max(volts), min(volts)
    heat = (high - low) * amps
    most, needs, current, rise = REGULATORS.get(name, (0, 0, 0, 65))
    why = []
    if name:
        if high > most:
            why.append(f"it takes at most {neat(most)} V")
        if high - low < needs:
            why.append(f"it needs {neat(needs)} V more than it gives")
        if amps > current:
            why.append(f"it gives at most {neat(current)} A")
    if heat * rise > 85:
        why.append("it would get far too hot")
    out = f"{si(heat, 'W')} of heat. " + (
        f"That makes {'the ' + name.upper() if name else 'it'} about {neat(heat * rise, 2)} "
        f"degrees hotter than the air without a heat sink ({rise} degrees per watt assumed).")
    if name:
        out = (f"No: {' and '.join(why)}. " if why else "Yes. ") + out
    if heat * rise > 85:
        return out + " Use a buck converter, or a heat sink."
    return out


def _filter(q: Asked) -> str | None:
    """cutoff frequency of 10k and 100nF, what resistor for 1 kHz with 100 nF"""
    ohms, farads, hertz = q.one("ohms"), q.one("farads"), q.one("hertz")
    known = """rc low high pass filter cutoff cut-off cut corner frequency time constant resistor
        capacitor cap charge charging audio circuit values"""
    if not q.has("filter", "cutoff", "cut-off", "corner", "rc", "time constant", "frequency",
                 "charge", "charging") or not _sure(q, known):
        return None
    if ohms and farads and not hertz:
        said = f"{si(1 / (math.tau * ohms * farads), 'Hz')} cutoff frequency"
        slow = f"{si(ohms * farads, 's')} time constant"
        if q.has("time", "charge", "charging"):
            return f"{slow}. After five of them, {si(5 * ohms * farads, 's')}, it is full."
        return f"{said}, with a {slow}."
    if not hertz or ohms and farads or not q.has("resistor", "capacitor", "cap", "values"):
        return None
    if ohms:
        return f"{si(1 / (math.tau * hertz * ohms), 'F')} for {si(hertz, 'Hz')}."
    exact = 1 / (math.tau * hertz * (farads or 1e-7))
    near = tables.standard(exact)
    return (f"{si(near, 'Ω')} with {si(farads or 1e-7, 'F')} gives "
            f"{si(1 / (math.tau * near * (farads or 1e-7)), 'Hz')}. The exact value is "
            f"{si(exact, 'Ω')}.")


def _pull_up(q: Asked) -> str | None:
    """pull up resistor for i2c at 400 kHz"""
    hertz = q.one("hertz")
    q.one("volts")
    if not q.has("pull ?-?ups?") or not q.has("i2c") or not _sure(
            q, "pull up pull-up pullup pullups ups resistor resistors i2c bus value speed fast"):
        return None
    if hertz and hertz > 1e6 or q.has("fast") and not hertz:
        return None
    ohm = "4.7 kΩ" if (hertz or 1e5) <= 1e5 else "2.2 kΩ" if hertz <= 4e5 else "1 kΩ"
    return (f"{ohm} from SDA and from SCL to the supply, for {si(hertz or 1e5, 'Hz')} and short "
            "wires. Many sensor boards already have them: with several boards on one bus, leave "
            "out your own.")


def _reading(q: Asked) -> str | None:
    """what voltage is an adc reading of 512 on a 10 bit adc with 5 v"""
    bits, volts = q.one("bits"), q.one("volts")
    raw = re.search(r"(?<![\w.‹/])(\d+)(?![\w.›/])", q.text)
    if not (raw and bits and volts) or not q.has("adc", "analog", "analogread", "reading"):
        return None
    q.text = q.text.replace(raw[0], " ", 1)
    if not _sure(q, "adc analog analogread read reading voltage volts reference ref vref arduino "
                    "esp32 pico raw supply") or float(raw[1]) > 2 ** bits:
        return None
    return (f"{si(float(raw[1]) / 2 ** bits * volts, 'V', 4)}. One step is "
            f"{si(volts / 2 ** bits, 'V')}.")


def _sending(q: Asked) -> str | None:
    """how long does it take to send 100 bytes at 9600 baud"""
    size, baud = q.one("bytes"), q.one("baud")
    if not (size and baud) or not _sure(
            q, "send sending sent transmit transfer receive serial uart time over data"):
        return None
    return (f"{si(size * 10 / baud, 's')}: every byte takes 10 bits with its start and stop bit, "
            f"so {neat(baud / 10)} bytes a second.")


def _rating(q: Asked) -> str | None:
    """how many amps can a 1500 mah 100c battery give, what c rating do I need for 60 amps"""
    charge = q.one("charge")
    if not charge:
        return None
    known = """battery lipo pack amps current give gives deliver max maximum continuous c rating
        rated discharge burst supply provide draw safely safe"""
    if found := re.search(r"(?<![\w.‹])(\d+) ?c\b", q.text):
        q.text = q.text.replace(found[0], " ")
    rating = float(found[1]) if found else (q.one("degrees") or q.one("rating"))
    amps = q.one("current")
    q.one("cells")
    if bool(rating) == bool(amps) or not q.has("battery", "lipo", "pack") or not _sure(q, known):
        return None
    if rating and q.has("how many a", "current", "amperage"):
        return (f"{neat(charge * rating, 3)} A by its label. Many labels promise too much, so plan "
                f"with {neat(charge * rating * .6, 2)} A.")
    if amps and q.has("rating", "c"):
        most = math.ceil(amps / charge)
        return (f"At least {most}C. Take about {math.ceil(most * .3) * 5}C, because labels promise "
                "too much.")
    return None


# ---- flow

FLUIDS = {"water": (998, 1.0e-3), "air": (1.204, 1.81e-5), "oil": (870, .1)}


def _reynolds(q: Asked) -> str | None:
    """reynolds number of water at 2 m/s in a 20 mm pipe"""
    size, speed = q.one("length"), q.one("speed")
    fluid = next((f for f in FLUIDS if q.has(f)), "")
    if not (size and speed and fluid) or not q.has("reynolds") or not _sure(
            q, "reynolds number water air oil pipe tube flow flowing hose diameter wing chord "
               "moving through inner"):
        return None
    density, thick = FLUIDS[fluid]
    number = density * speed * size / thick
    said = f"{neat(number, 3)} for {fluid} at 20 °C"
    if q.has("wing", "chord"):
        return said + "."
    return f"{said}. " + ("The flow is laminar." if number < 2300 else
                          "The flow is in between." if number < 4000 else "The flow is turbulent.")


# ---- printing

PRINT_RULES = [
    (r"press ?-?fit", "Draw the hole 0.1 mm larger than the part for a press fit, because printed "
     "holes come out small.{size} Print a short test ring first."),
    (r"(?:sliding|slide|slip) ?-?fit|sliding|slide", "Leave 0.2 to 0.3 mm between parts that slide."
     "{size}"),
    (r"(?:loose|clearance) ?-?fit|clearance between|snap ?-?fit|tolerances?|gap", "Leave 0.1 mm "
     "for a press fit, 0.2 to 0.3 mm for parts that slide, and 0.4 to 0.5 mm for a loose fit."),
    (r"walls?", "At least 1.2 mm, which is three lines with a 0.4 mm nozzle. Take 2 mm for a case "
     "and 3 mm or more where screws or loads pull."),
    (r"overhangs?", "Up to about 45 degrees from upright prints without support, up to 60 with "
     "good cooling."),
    (r"bridges?|bridging", "Up to about 10 mm is clean, and 30 to 50 mm works with good cooling."),
    (r"infill", "15 percent for things that only stand there, 25 to 40 for parts under load. More "
     "walls make a part stronger than more infill does."),
    (r"layer ?-?height", "0.2 mm for most things with a 0.4 mm nozzle, 0.12 for fine detail and "
     "0.28 for speed. Stay between a quarter and three quarters of the nozzle."),
]


def _printing(q: Asked) -> str | None:
    """press fit for a 22 mm bearing in PLA, how thick should walls be"""
    kinds = [r for r in PRINT_RULES if q.has(r[0])]
    if len(kinds) == 2 and kinds[1] is PRINT_RULES[2]:  # "press fit tolerance"
        kinds.pop()
    printed = q.material and q.material.modulus < 5 or q.has("print", "printed", "printing", "3d")
    metal = not printed and not q.material and kinds == PRINT_RULES[:1] and q.has("bearings?")
    if len(kinds) != 1 or not printed and not metal:
        return None
    size = q.one("length")
    if not _sure(q, """press fit sliding slide slip loose clearance snap tolerance tolerances gap
            wall walls thick thickness thin minimum min overhang overhangs angle bridge bridges
            bridging infill layer height print prints printed printing 3d part parts bearing magnet
            shaft hole pin case box enclosure best good far without support supports percentage
            strong stronger bridged steep distance leave be maximum max 3d-printed percent"""):
        return None
    extra = {"press": .1, "slid": .25}.get(next((k for k in ("press", "slid") if q.has(
        k + r"\w*")), ""), 0)
    if metal:
        return (f"In a 3D print, draw the hole {neat(size * 1000 + .1, 5)} mm wide and print a "
                "short test ring first. In metal, a P7 hole holds the ring tightly and N7 a bit "
                "less, for example for soft housings and light loads.") if size else None
    return kinds[0][1].replace("{size}", f" For {neat(size * 1000)} mm draw "
                               f"{neat(size * 1000 + extra, 5)} mm." if size and extra else "")


USUAL = "calculated, with typical values for the material"
PROBLEMS: list[tuple[Callable[[Asked], str | None], str]] = [
    (_stiff_enough, USUAL + ". A real part differs by its shape and how it was made"),
    (_beam, USUAL + ". A real part differs by its shape and how it was made"),
    (_cylinder, "calculated"), (_spin, "calculated"), (_grows, USUAL), (_regulator,
     "calculated, with typical limits. Check the datasheet of yours"),
    (_drop, "calculated for copper at 20 °C"), (_electric, "calculated"), (_filter, "calculated"),
    (_pull_up, "the usual values"), (_reading, "calculated"), (_sending, "calculated"),
    (_rating, "calculated"), (_steps, "calculated"), (_gears, "calculated"),
    (_kv, "calculated, with a usual loss under load"), (_rolling, "calculated"),
    (_lift, "calculated"), (_power, "calculated"),
    (_cutting, "usual starting values. Your machine and tool decide"), (_reynolds, "calculated"),
    (_printing, "usual values for a tuned printer with a 0.4 mm nozzle"),
]


def answer(text: str) -> tuple[str, str] | None:
    """What was worked out and how sure it is. text: as spoken.normal() gives it."""
    if not re.search(r"\d|\bwalls?\b|infill|overhang|bridg|layer|fit\b|pull ?-?up", text):
        return None
    for solve, basis in PROBLEMS:
        if said := solve(read(text)):
            return said, basis
    return None
