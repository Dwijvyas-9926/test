"""Engineering formulas that can be solved for any of their letters.

An AI is good at choosing the right formula and bad at arithmetic, so it only names the formula and
the values. The answer shows the formula, the values and the result, like in a lab book.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from . import sections
from .quantities import (
    NONE,
    PREFIXES,
    RATE,
    Quantity,
    Unclear,
    celsius,
    neat,
    pretty,
    quantity,
    show,
)


@dataclass(frozen=True)
class Formula:
    name: str
    text: str  # result = expression
    letters: dict[str, tuple[str, str]]  # letter: what it is, the unit it is shown in
    note: str = ""
    also: str = ""  # other words it is asked for with

    @property
    def result(self) -> str:
        return self.text.split("=", 1)[0].strip()

    @property
    def right(self) -> str:
        return self.text.split("=", 1)[1].strip()


def _f(name: str, text: str, note: str = "", also: str = "", **letters: str) -> Formula:
    parts = {}
    for letter, what in letters.items():
        words, _, unit = what.rpartition(", ")
        parts[letter] = (words, unit) if words and " " not in unit else (what, "")
    return Formula(name, text, parts, note, also)


FORCES, SPAN = "force, N", "length, mm"
E_, I_ = "Young's modulus of the material, GPa", "second moment of area, mm^4"
FORMULAS = [
    # Strength and stiffness
    _f("rectangle second moment of area", "I = b*h^3/12", I=I_, b="width, mm",
       h="height in the direction of the load, mm", also="moment of inertia section bar"),
    _f("round bar second moment of area", "I = pi*d^4/64", I=I_, d="diameter, mm",
       also="rod shaft"),
    _f("tube second moment of area", "I = pi*(D^4 - d^4)/64", I=I_, D="outer diameter, mm",
       d="inner diameter, mm", also="pipe hollow"),
    _f("cantilever deflection", "d = F*L^3/(3*E*I)", d="deflection at the end, mm", F=FORCES,
       L=SPAN, E=E_, I=I_, note="One end fixed, the force at the free end.",
       also="beam arm bend bending bends sag"),
    _f("cantilever deflection with a spread load", "d = w*L^4/(8*E*I)", d="deflection, mm",
       w="load per length, N/mm", L=SPAN, E=E_, I=I_),
    _f("simply supported beam deflection", "d = F*L^3/(48*E*I)", d="deflection in the middle, mm",
       F=FORCES, L="distance between the supports, mm", E=E_, I=I_,
       note="Both ends rest on supports, the force in the middle.", also="bend sag shelf"),
    _f("cantilever bending stress", "s = F*L*y/I", s="stress at the fixed end, MPa", F=FORCES,
       L=SPAN, y="distance from the middle to the surface (half the height), mm", I=I_,
       also="arm bending break strength"),
    _f("bending stress of a rectangle", "s = 6*M/(b*h^2)", s="stress, MPa",
       M="bending moment, N*m", b="width, mm", h="height, mm"),
    _f("tensile stress", "s = F/A", s="stress, MPa", F=FORCES, A="cross-section, mm^2",
       also="pull axial compression stress"),
    _f("stretch of a rod", "d = F*L/(A*E)", d="how much longer, mm", F=FORCES, L=SPAN,
       A="cross-section, mm^2", E=E_, also="elongation strain extension"),
    _f("safety factor", "n = S/s", n="safety factor", S="strength of the material, MPa",
       s="stress, MPa"),
    _f("torsion stress of a shaft", "t = 16*T/(pi*d^3)", t="shear stress, MPa", T="torque, N*m",
       d="diameter, mm", also="twist shaft torque"),
    _f("shaft twist", "a = T*L/(G*J)", a="angle, deg", T="torque, N*m", L=SPAN,
       G="shear modulus, GPa", J="polar moment of area, mm^4", also="torsion angle"),
    _f("buckling of a column", "F = pi^2*E*I/(K*L)^2", F="force at which it buckles, N", E=E_, I=I_,
       K="end factor: 1 for pinned, 0.5 for fixed, 2 for one free end", L=SPAN, also="euler"),
    _f("wall stress of a pipe under pressure", "s = p*d/(2*t)", s="stress, MPa",
       p="pressure, bar", d="diameter, mm", t="wall thickness, mm", also="hoop vessel tank"),
    _f("spring rate", "k = G*d^4/(8*D^3*n)", k="spring rate, N/mm", G="shear modulus, GPa",
       d="wire diameter, mm", D="mean coil diameter, mm", n="active coils",
       also="coil compression spring"),
    _f("spring force", "F = k*x", F=FORCES, k="spring rate, N/mm", x="how far it is pressed, mm",
       also="hooke"),
    _f("bolt torque", "T = K*F*d", T="tightening torque, N*m",
       K="friction factor, about 0.2 dry and 0.15 oiled", F="clamping force, kN",
       d="thread diameter, mm", also="screw tightening preload"),
    _f("heat expansion", "d = a*L*T", d="how much longer, mm", a="expansion coefficient, 1/K",
       L=SPAN, T="temperature change, K", also="thermal expansion grow"),
    # Movement and machines
    _f("force", "F = m*a", F=FORCES, m="mass, kg", a="acceleration, m/s^2", also="newton"),
    _f("weight", "F = m*g0", F=FORCES, m="mass, kg"),
    _f("torque", "T = F*r", T="torque, N*m", F=FORCES, r="length of the lever, mm",
       also="moment lever arm servo"),
    _f("shaft power", "P = T*w", P="power, W", T="torque, N*m", w="speed, rpm",
       also="motor power torque speed rpm"),
    _f("motor speed without load", "n = KV*U", n="speed, rpm", KV="motor constant, kv",
       U="voltage, V", also="kv rating"),
    _f("motor torque", "T = I/KV", T="torque, N*m", I="current, A", KV="motor constant, kv",
       also="kv rating torque constant"),
    _f("gear ratio", "n2 = n1*z1/z2", n2="output speed, rpm", n1="input speed, rpm",
       z1="teeth of the driving gear", z2="teeth of the driven gear", also="gears pulley belt"),
    _f("belt drive steps", "k = N*u/(p*z)", k="steps per length, 1/mm", N="steps per turn",
       u="microsteps", p="belt pitch, mm", z="teeth of the pulley",
       also="stepper steps per mm gt2 belt"),
    _f("screw drive steps", "k = N*u/l", k="steps per length, 1/mm", N="steps per turn",
       u="microsteps", l="lead of the screw, mm", also="stepper steps per mm lead screw"),
    _f("lead screw torque", "T = F*l/(2*pi*e)", T="torque, N*m", F=FORCES,
       l="lead of the screw, mm", e="efficiency, about 0.3 for a trapezoidal screw and 0.9 for a "
       "ball screw", also="lift linear actuator"),
    _f("kinetic energy", "E = m*v^2/2", E="energy, J", m="mass, kg", v="speed, m/s"),
    _f("potential energy", "E = m*g0*h", E="energy, J", m="mass, kg", h="height, m",
       also="lift"),
    _f("centrifugal force", "F = m*w^2*r", F=FORCES, m="mass, kg", w="speed, rpm",
       r="radius, mm", also="spinning rotating"),
    _f("falling time", "t = sqrt(2*h/g0)", t="time, s", h="height, m", also="drop fall"),
    _f("impact speed", "v = sqrt(2*g0*h)", v="speed, m/s", h="height, m", also="drop fall"),
    _f("natural frequency", "f = sqrt(k/m)/(2*pi)", f="frequency, Hz", k="stiffness, N/mm",
       m="mass, kg", also="resonance vibration"),
    # Electronics
    _f("ohm's law", "U = I*R", U="voltage, V", I="current, A", R="resistance, ohm",
       also="voltage current resistance"),
    _f("electric power", "P = U*I", P="power, W", U="voltage, V", I="current, A"),
    _f("heat in a resistor", "P = I^2*R", P="power, W", I="current, A", R="resistance, ohm",
       also="loss dissipation"),
    _f("voltage divider", "Uo = Ui*R2/(R1 + R2)", Uo="output voltage, V", Ui="input voltage, V",
       R1="upper resistor, ohm", R2="lower resistor, ohm"),
    _f("led resistor", "R = (U - Uf)/I", R="resistor, ohm", U="supply voltage, V",
       Uf="forward voltage of the LED, V", I="LED current, mA"),
    _f("rc time constant", "t = R*C", t="time to 63 percent, ms", R="resistance, ohm",
       C="capacitance, uF", also="charge capacitor"),
    _f("rc filter", "f = 1/(2*pi*R*C)", f="cut-off frequency, Hz", R="resistance, ohm",
       C="capacitance, nF", also="low pass high pass corner cutoff"),
    _f("lc resonance", "f = 1/(2*pi*sqrt(L*C))", f="frequency, kHz", L="inductance, uH",
       C="capacitance, nF", also="oscillator tank"),
    _f("energy in a capacitor", "E = C*U^2/2", E="energy, J", C="capacitance, uF",
       U="voltage, V"),
    _f("reactance of a capacitor", "X = 1/(2*pi*f*C)", X="reactance, ohm", f="frequency, Hz",
       C="capacitance, nF", also="impedance"),
    _f("reactance of an inductor", "X = 2*pi*f*L", X="reactance, ohm", f="frequency, Hz",
       L="inductance, uH", also="impedance coil"),
    _f("buck converter duty cycle", "D = Uo/Ui", D="duty cycle", Uo="output voltage, V",
       Ui="input voltage, V", also="step down"),
    _f("boost converter duty cycle", "D = 1 - Ui/Uo", D="duty cycle", Ui="input voltage, V",
       Uo="output voltage, V", also="step up"),
    _f("chip temperature rise", "T = P*Rt", T="temperature rise, K", P="power, W",
       Rt="thermal resistance, K/W", also="heatsink junction heat sink regulator"),
    _f("heat in a linear regulator", "P = (Ui - Uo)*I", P="power, W", Ui="input voltage, V",
       Uo="output voltage, V", I="current, A", also="ldo 7805 dropout"),
    _f("op amp gain", "A = 1 + Rf/Rg", A="gain", Rf="feedback resistor, ohm",
       Rg="resistor to ground, ohm", also="non-inverting amplifier"),
    _f("adc reading", "n = U/Uref*2^b", n="reading", U="voltage, V", Uref="reference voltage, V",
       b="bits", also="analog read resolution"),
    # Flight and flow
    _f("wing lift", "L = r*v^2*S*c/2", L="lift, N", r="air density, kg/m^3", v="speed, m/s",
       S="wing area, dm^2", c="lift coefficient", also="plane rc wing"),
    _f("stall speed", "v = sqrt(2*m*g0/(r*S*c))", v="speed, m/s", m="mass, kg",
       r="air density, kg/m^3", S="wing area, dm^2", c="highest lift coefficient, about 1.2",
       also="plane rc wing"),
    _f("wing loading", "w = m/S", w="wing loading, g/dm^2", m="mass, g", S="wing area, dm^2"),
    _f("drag", "F = r*v^2*A*c/2", F="drag, N", r="density, kg/m^3", v="speed, m/s",
       A="frontal area, cm^2", c="drag coefficient", also="air resistance"),
    _f("propeller tip speed", "v = w*D/2", v="speed, m/s", w="speed, rpm",
       D="propeller diameter, in", also="mach"),
    _f("hover power", "P = sqrt(T^3/(2*r*A))/e", P="electric power, W", T="thrust, N",
       r="air density, kg/m^3", A="area of all propeller discs, cm^2",
       e="efficiency of propeller and motor, about 0.45", also="drone hovering thrust"),
    _f("reynolds number", "Re = r*v*L/u", Re="Reynolds number", r="density, kg/m^3",
       v="speed, m/s", L="length, mm", u="viscosity, Pa*s"),
    _f("flow in a pipe", "Q = v*pi*d^2/4", Q="flow, L/min", v="speed, m/s", d="diameter, mm",
       also="volume flow rate"),
    # 3D printing and cutting
    _f("print flow", "Q = w*h*v", Q="flow, mm^3/s", w="line width, mm", h="layer height, mm",
       v="print speed, mm/s", also="volumetric speed 3d printing"),
    _f("cutting speed", "v = pi*d*n", v="cutting speed, m/min", d="diameter, mm", n="speed, 1/min",
       also="mill milling lathe drill spindle rpm"),
    _f("feed rate", "f = n*z*c", f="feed, mm/min", n="speed, 1/min", z="number of teeth",
       c="feed per tooth, mm", also="milling cnc"),
]
AIR = 1.225
SAME = {"load": "force", "weight": "force", "modulus": "young's modulus", "span": "length",
        "elastic modulus": "young's modulus", "e modulus": "young's modulus", "rpm": "speed",
        "deflection": "deflection", "bend": "deflection", "yield strength": "strength"}


def named(name: str) -> Formula:
    """The formula that is meant. Raises Unclear with the closest names if it is not clear."""
    wanted = _words(name)
    if not wanted:
        raise Unclear("Say which formula, such as cantilever deflection.")
    if wanted <= {"beam", "deflection", "bending", "bend", "load", "end", "point"} and (
            wanted & {"beam", "deflection"}) and "end" not in wanted:
        raise Unclear("Which one: cantilever deflection (one end fixed, as an arm), or simply "
                      "supported beam deflection (both ends rest on something)?")
    scores = []
    for formula in FORMULAS:
        title, more = _words(formula.name), _words(formula.also)
        if wanted == title:
            return formula
        score = 3 * len(wanted & title) + len(wanted & more) - 0.4 * len(title - wanted)
        scores.append((score, formula))
    scores.sort(key=lambda s: -s[0])
    best = [f for s, f in scores if s >= scores[0][0] - 0.4 and s > 1.5]
    if len(best) == 1:
        return best[0]
    raise Unclear("Which one: " + ", ".join(
        f.name for _, f in scores[:5]) + "?")


def meant(text: str) -> str:
    """For an AI: the checked formula that a question with numbers in it seems to need, or ''."""
    if len(re.findall(r"\d+(?:\.\d+)?", text)) < 2:
        return ""
    said = _words(text)
    scores = sorted(((3 * len(said & _words(f.name)) + 2 * len(said & _words(f.also)), -n)
                     for n, f in enumerate(FORMULAS)), reverse=True)
    if scores[0][0] < 4:
        return ""
    best = [FORMULAS[-n] for score, n in scores[:2] if score >= max(4, scores[0][0] - 2)]
    return ("For this there may be a checked formula. Do not write your own: call formula with "
            "its name and these values, with units. " + " Or: ".join(
                f'name "{f.name}": {about(f)}'.replace("\n", "; ") for f in best))


def _words(text: str) -> set[str]:
    return {w.removesuffix("s") for w in re.findall(r"[a-z0-9]+", text.lower())} - {
        "of", "a", "an", "the", "for", "with", "in", "at", "formula", "calculate", "under"}


def about(formula: Formula) -> str:
    letters = "\n".join(f"{letter}: {what}" + (f" ({pretty(unit)})" if unit else "")
                        for letter, (what, unit) in formula.letters.items())
    return "\n".join(line for line in (
        f"{formula.name[0].upper()}{formula.name[1:]}: {nice(formula.text)}", letters,
        formula.note, sections.hint(formula)) if line)


def nice(text: str) -> str:
    text = re.sub(r"\^(\d)", lambda m: "⁰¹²³⁴⁵⁶⁷⁸⁹"[int(m[1])], text)
    return text.replace("sqrt", "√").replace("g0", "g").replace("pi", "π").replace("*", "·")


def solve(name: str, values: dict[str, object]) -> str:
    """The letter that was left out, with the way there."""
    formula = named(name)
    values, known, sizes = sections.taken_out(formula, values)
    shown = {letter: show(value, formula.letters[letter][1]) for letter, value in known.items()}
    for letter, given in values.items():
        letter = _letter(formula, str(letter))
        if given in (None, ""):
            continue
        known[letter] = _value(formula, letter, str(given))
        shown[letter] = str(given).strip()
    if "r" in formula.letters and "air density" in formula.letters["r"][0] and "r" not in known:
        known["r"], shown["r"] = Quantity(AIR, (-3, 1, 0, 0, 0, 0)), "1.225 kg/m³ (air)"
    missing = [letter for letter in formula.letters if letter not in known]
    if len(missing) != 1:
        what = "Everything is given. Leave out what I should work out." if not missing else (
            "I still need " + ", ".join(f"{m} ({formula.letters[m][0]})" for m in missing)
            + ". One of them can stay out, and is the answer.")
        raise Unclear(f"{about(formula)}\n{what}")
    wanted, (what, unit) = missing[0], formula.letters[missing[0]]
    if wanted == formula.result:
        answer = quantity(formula.right, known)
    else:
        answer = _found(formula, known, wanted)
    try:
        said = show(answer, unit)
    except Unclear as error:
        raise Unclear(f"The units do not fit together. {about(formula)}") from error
    natural = show(answer)
    given = "\n".join(f"  {letter} = {shown[letter]}{_with_unit(formula, letter, shown[letter])}"
                      f"  ({formula.letters[letter][0]})" for letter in formula.letters
                      if letter in shown)
    return (f"{wanted} = {said}  ({what}){sections.as_a_bar(formula, wanted, answer, sizes)}\n\n"
            f"{formula.name[0].upper()}{formula.name[1:]}: {nice(formula.text)}\n{given}"
            + (f"\n{formula.note}" if formula.note else "")
            + (f"\nThat is {natural}." if unit and natural.split()[-1] != said.split()[-1]
               and answer.dims not in (NONE, RATE) and answer.value and _far(said) else ""))


def _far(said: str) -> bool:
    """Whether a number is awkward in the usual unit, so another one helps."""
    return "×" in said or not 0.01 <= abs(float(said.split()[0].replace(",", ""))) < 10_000


def _letter(formula: Formula, name: str) -> str:
    if name in formula.letters:
        return name
    low = re.sub(r"[_\s]+", " ", name.lower().replace("youngs", "young's")).strip()
    low = SAME.get(low, low)
    fits = [k for k, (what, _) in formula.letters.items()
            if k.lower() == low or low in what.lower()]
    if not fits and low == "length" and "L" in formula.letters:
        return "L"
    if len(fits) == 1:
        return fits[0]
    raise Unclear(f"There is no {name} in it.\n{about(formula)}")


def _with_unit(formula: Formula, letter: str, given: str) -> str:
    unit = formula.letters[letter][1]
    return f" {pretty(unit)}" if unit and re.fullmatch(r"-?[\d.,]+", given) else ""


def _value(formula: Formula, letter: str, given: str) -> Quantity:
    what, unit = formula.letters[letter]
    target = quantity(unit).dims if unit else NONE
    if re.fullmatch(r"-?[\d.,]+(?:e-?\d+)?", given.strip(), re.I):  # a bare number is in that unit
        return quantity(f"{given} * {unit}" if unit else given)
    if short := re.fullmatch(r"([\d.]+) ?([pnuµkM])", given.strip()):  # 10k, 100n
        return Quantity(float(short[1]) * PREFIXES[short[2]], target)
    if target == (0, 0, 0, 0, 1, 0) and (degrees := celsius(given)) is not None:
        return Quantity(degrees, target)  # a difference in degrees
    from . import tables
    if material := tables.property_of(given, letter, what):
        return material
    value = quantity(given)
    if value.dims != target:
        if value.dims == (0, 1, 0, 0, 0, 0) and target == (1, 1, -2, 0, 0, 0):
            return Quantity(value.value * 9.80665, target)  # "5 kg" as a force is its weight
        raise Unclear(f"{letter} is {what}, so {given} does not fit. Give it in "
                      f"{pretty(unit) or 'a plain number'}.")
    return value


def _found(formula: Formula, known: dict[str, Quantity], wanted: str) -> Quantity:
    """Tries sizes from tiny to huge until both sides of the formula agree."""
    unit = formula.letters[wanted][1]
    dims = quantity(unit).dims if unit else NONE
    target = known[formula.result].value

    def off(value: float) -> float:
        try:
            return quantity(formula.right, known | {wanted: Quantity(value, dims)}).value - target
        except Unclear:
            return math.nan
    last, low = math.nan, 0.0
    for step in range(-360, 361):
        value = 10 ** (step / 24)
        now = off(value)
        if now == 0:
            return Quantity(value, dims)
        if not math.isnan(last) and not math.isnan(now) and (last < 0) != (now < 0):
            high, rising = value, now > 0
            for _ in range(200):
                middle = (low + high) / 2
                if (off(middle) > 0) == rising:
                    high = middle
                else:
                    low = middle
            answer = (low + high) / 2
            if abs(off(answer)) <= max(abs(target), 1e-30) * 1e-6:
                return Quantity(float(f"{answer:.12g}"), dims)
        last, low = now, value
    raise Unclear("No value fits. Check the numbers: is one of them too large or too small?")


def listed() -> str:
    return "\n".join(f"{f.name}: {nice(f.text)}" for f in FORMULAS)


__all__ = ["FORMULAS", "Formula", "about", "listed", "named", "neat", "solve"]
