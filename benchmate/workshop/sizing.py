"""First sizes for a new build: the resistor of an LED, the thrust each motor needs, the stress in
a rod, what a servo or a strip of LEDs draws. Like problems.py: every word has to be known."""

from __future__ import annotations

import math
import re
from collections.abc import Callable

from . import tables
from .problems import Asked, G, _section, _sure, grams, neat, read, si

# colour: volts across it. A white or blue LED is the same chip.
LEDS = {"infrared": 1.2, "ir": 1.2, "red": 2.0, "orange": 2.1, "yellow": 2.1, "amber": 2.1,
        "green": 2.9, "blue": 3.1, "white": 3.1, "uv": 3.3, "": 2.0}
ROTORS = {"quad": 4, "quads": 4, "quadcopter": 4, "quadrotor": 4, "drone": 4, "tricopter": 3,
          "hexacopter": 6, "hexa": 6, "hex": 6, "octocopter": 8, "octo": 8}


def _led(q: Asked) -> str | None:
    """what resistor for a red LED on 5 V, a white LED at 12 V with 20 mA"""
    if not q.has("leds?") or not q.has("resistors?", "resistance", "ohms?"):
        return None
    if any(not .002 < size < .011 for size in q.all("length")):  # a 5 mm LED
        return None
    colours = [c for c in LEDS if c and q.has(c)]
    volts, given = q.all("volts"), q.one("current")
    if len(colours) > 1 or len(volts) not in (1, 2) or not _sure(
            q, "led leds resistor resistors resistance ohm ohms drop forward supply battery pin "
               "light single series standard normal indicator 5mm 3mm value current limiting "
               "connect connected through before " + " ".join(LEDS)):
        return None
    colour = colours[0] if colours else ""
    supply = max(volts)
    drop = min(volts) if len(volts) == 2 else LEDS[colour]
    name = f"{colour} LED" if colour else "LED"
    if supply - drop < .25:
        return (f"{neat(supply)} V is too little: a {name} needs about {neat(drop)} V, and the "
                "resistor needs some as well. Use a higher voltage and a transistor.")

    def choice(amps: float) -> tuple[float, float]:
        value = next(v * 10 ** p for p in range(7) for v in tables.E12
                     if v * 10 ** p >= (supply - drop) / amps * .97)
        return value, (supply - drop) / value

    value, amps = choice(given or .010)
    out = [f"{tables.ohms(value)}. A {name} drops about {neat(drop)} V, so {si(amps, 'A', 2)} "
           "flows."]
    if not given:
        full, much = choice(.020)
        out.append(f"That is bright enough to see. For full brightness take {tables.ohms(full)}, "
                   f"{si(much, 'A', 2)}.")
        if supply <= 5:
            out.append("An Arduino pin gives 20 mA at most, an ESP32 pin rather 10.")
    if (heat := amps ** 2 * value) > .125:
        out.append(f"It turns {si(heat, 'W', 2)} into heat, so take a resistor for "
                   f"{'half a watt' if heat < .25 else f'{math.ceil(heat * 2)} W'}.")
    return " ".join(out)


def _thrust(q: Asked) -> str | None:
    """how much thrust per motor for a 900 g quad"""
    mass = q.one("mass")
    kinds = [n for w, n in ROTORS.items() if re.search(rf"\b{w}\b", q.text)]
    if not mass or not kinds or not q.has("thrust") or not _sure(
            q, "thrust motor motors propeller propellers prop props each fly flying hover hovering "
               "lift total minimum least drone copter frame weighs weight weighing heavy all up "
               "required ratio needed " + " ".join(ROTORS)):
        return None
    rotors = next((n for w, n in ROTORS.items() if n != 4 and re.search(rf"\b{w}\b", q.text)), 4)
    each = mass / rotors
    return (f"At least {grams(2 * each)} per motor, {grams(2 * mass)} in all, on {rotors} motors: "
            f"twice its weight, for calm flying. For sport or wind take {grams(4 * each)} per "
            f"motor. It hovers at {grams(each)} each, so half throttle or less. Count the battery "
            "in the weight.")


def _stress(q: Asked) -> str | None:
    """stress in a 10 mm steel rod with 500 N"""
    if not q.has("stress", "tension") or q.has("bend", "bending", "torsion", "shear", "hoop"):
        return None
    force, mass = q.one("force"), q.one("mass")
    force = force if force is not None else mass * G if mass else None
    area = q.one("area")
    if area is None:
        round_ = q.has("rod", "round", "diameter", "wire", "bolt", "tube", "pipe", "shaft")
        sizes = [v for k, v, _ in q.amounts if k == "length"]
        if q.has("tube", "pipe", "hollow", "bolt") or not sizes:
            return None
        q.all("length")
        if round_ and len(sizes) == 1:
            area = math.pi / 4 * sizes[0] ** 2
        elif not round_ and len(sizes) == 2:
            area = sizes[0] * sizes[1]
        else:
            return None
    if not force or not _sure(
            q, "stress tension tensile rod round diameter wire shaft bar strip flat square x by × "
               "force load loaded pull pulled pulling hanging weight cross section area axial "
               "thick wide width thickness safe ok okay strong enough"):
        return None
    stress = force / area
    out = f"{neat(stress / 1e6, 3)} MPa: {si(force, 'N')} on {neat(area * 1e6, 3)} mm²."
    if q.material and q.material.strength:
        share = stress / 1e6 / q.material.strength
        out += (f" {q.material.called[0].upper()}{q.material.called[1:]} takes about "
                f"{neat(q.material.strength)} MPa, so that is "
                f"{neat(100 * share, 2)} percent of what it holds. "
                + ("Safe for a steady load." if share < .3 else
                   "Little is left for shocks: make it thicker." if share < .7 else
                   "Too much: make it thicker."))
    return out


def _inertia(q: Asked) -> str | None:
    """moment of inertia of a 20 mm rod, of a 20 x 5 mm bar"""
    if not q.has("inertia", "second moment", "section modulus") or not (found := _section(q)):
        return None
    if not _sure(q, "moment second area inertia polar section modulus rod round shaft diameter bar "
                    "beam strip flat tube pipe wall walls inner outer rectangle rectangular solid "
                    "hollow wide width thick thickness high height tall x by × "):
        return None
    inertia, half, note = found
    out = (f"{neat(inertia * 1e12)} mm⁴ for bending, and the section modulus is "
           f"{neat(inertia / half * 1e9)} mm³")
    if not note:  # round
        out += f". For twisting it is {neat(2 * inertia * 1e12)} mm⁴"
    return out + (f". Here {note}" if note else "") + (
        ". That is the one of the area. For how hard it is to spin I need its weight too.")


# What the parts on a bench draw and give: typical values from their datasheets.
# name: (as said, volts, current, torque or what it does, weight in g, what to watch)
PARTS: dict[str, tuple[str, str, str, str, float, str]] = {
    "SG90": ("sg ?-?90", "5 V", "100 to 250 mA while it moves and about 700 mA when it is stuck",
             "1.8 kg·cm at 4.8 V", 9, "Give servos their own 5 V supply and join the grounds."),
    "MG90S": ("mg ?-?90s?", "5 V", "150 to 300 mA while it moves and about 800 mA when it is stuck",
              "1.8 kg·cm at 4.8 V, 2.2 at 6 V", 13.4,
              "Give servos their own 5 V supply and join the grounds."),
    "MG996R": ("mg ?-?99[56]r?", "4.8 to 7.2 V",
               "500 to 900 mA while it moves and 2.5 A when it is stuck",
               "9.4 kg·cm at 4.8 V, 11 at 6 V", 55, "It needs its own supply of at least 3 A."),
    "28BYJ-48": ("28 ?-?byj(?: ?-?48)?", "5 V", "about 240 mA", "about 0.34 kg·cm, with 2048 steps "
                 "for a turn", 35, "Drive it with a ULN2003, never from the pins."),
    "WS2812B": ("ws ?-?281[12]b?|neopixels?", "5 V", "60 mA for each LED at full white", "", 0,
                "Colours and lower brightness need far less. Feed long strips from both ends."),
    "HC-SR04": ("hc ?-?sr ?-?04", "5 V", "15 mA", "", 8.5,
                "Its echo pin gives 5 V: use a divider for an ESP32 or Raspberry Pi."),
    "ESP32": ("esp ?-?32", "3.3 V, or 5 V at the USB of a board",
              "about 80 mA with Wi-Fi connected, with peaks near 500 mA, and 10 µA in deep sleep",
              "", 0, "Use a supply for 500 mA or more, or it resets when it starts to send. A "
              "whole "
              "board sleeps at far more than the chip, often 1 to 10 mA."),
    "ESP8266": ("esp ?-?8266|nodemcu|d1 mini", "3.3 V, or 5 V at the USB of a board",
                "about 70 mA with Wi-Fi connected, with peaks near 400 mA, and 20 µA in deep sleep",
                "", 0, "Use a supply for 500 mA or more."),
    "nRF24L01": ("nrf ?-?24(?: ?l01)?", "1.9 to 3.6 V", "about 12 mA, and 115 mA with the "
                 "amplifier and antenna", "", 0, "Put 10 µF right at its supply pins."),
    "SIM800L": ("sim ?-?800l?", "3.4 to 4.4 V", "up to 2 A in short bursts", "", 0,
                "Neither 3.3 V nor 5 V suits it. Use a LiPo cell or a 4 V supply with 1000 µF."),
    "MPU6050": ("mpu ?-?6050|gy ?-?521", "3.3 V", "3.9 mA", "", 0, ""),
    "SSD1306 OLED": ("ssd ?-?1306|0\\.96(?: inch)? oled", "3.3 to 5 V", "about 20 mA", "", 0, ""),
    "Raspberry Pi 5": ("(?:raspberry )?pi 5", "5 V", "about 0.6 A idle and up to 2.4 A when it "
                       "works hard, without USB devices", "", 0, "Its supply gives 5 A."),
    "Raspberry Pi 4": ("(?:raspberry )?pi 4b?", "5 V", "about 0.6 A idle and 1.3 A when it works "
                       "hard, without USB devices", "", 0, "Its supply gives 3 A."),
}
PART = re.compile(r"(?<![\w.])(?:" + "|".join(
    f"(?P<p{i}>{p[0]})" for i, p in enumerate(PARTS.values())) + r")(?![\w.])")


def _parts(q: Asked) -> str | None:
    """how much current does an SG90 need, for 60 WS2812B LEDs, torque of an MG996R"""
    found = list(PART.finditer(q.text))
    if len(found) != 1:
        return None
    name = list(PARTS)[int(found[0].lastgroup[1:])]
    _, volts, amps, torque, weight, watch = PARTS[name]
    count = re.search(r"\b(\d+) (?:x )?(?=\S* ?(?:‹|$)|\w)", q.text[:found[0].start()] + "x")
    q.text = PART.sub(" ", q.text)
    q.text = re.sub(r"\b\d+\b", " ", q.text) if count else q.text
    if not _sure(q, "current draw draws drawn consume consumes consumption amps amp milliamps "
                    "power supply voltage volts torque strong lift weight weigh weighs heavy servo "
                    "servos motor stepper module sensor board led leds strip max maximum stall "
                    "stalled peak idle moving maximal typical average mean sleep deep wifi wi-fi"):
        return None
    if q.has("torque", "strong", "lift"):
        return f"{name}: {torque}." if torque else None
    if q.has("weight", "weighs?", "heavy"):
        return f"{name}: about {neat(weight * (int(count[1]) if count else 1))} g." if (
            weight) else None
    if q.has("voltage", "volts") and not q.has("current", "amps?"):
        return f"{name}: {volts}. {watch}".strip()
    if not q.has("current", "draws?", "drawn", "consumes?", "consumption", "amps?", "power",
                 "supply", "milliamps"):
        return None
    if count and name == "WS2812B":
        whole = int(count[1]) * .06
        return (f"{si(whole, 'A')} at 5 V for {count[1]} LEDs at full white, {si(whole * 5, 'W')}. "
                f"Coloured light needs about a third. Take a supply for {neat(whole * 1.2, 2)} A, "
                "and feed long strips from both ends.")
    if count and int(count[1]) > 1:
        return f"Each {name} draws {amps}, at {volts}. Add them up for all {count[1]}. {watch}"
    return f"{name}: {amps}, at {volts}. {watch}".strip()


def _shape(q: Asked) -> str | None:
    """volume of a cylinder 20 mm diameter and 50 mm long, area of a circle with radius 5 cm"""
    if q.material or not q.has("volume", "area", "surface", "circumference"):
        return None
    if not _sure_of_lengths(q, "volume area surface circumference cylinder circle sphere ball cone "
                               "box cuboid block cube rectangle square tube pipe diameter radius "
                               "wide width long length high height tall deep depth thick x × * "
                               "round across by"):
        return None
    wide = q.called("length", "diameter|across")
    if wide is None and (half := q.called("length", "radius")) is not None:
        wide = 2 * half
    rest = [q.amounts[i][1] for i in range(len(q.amounts)) if i not in q.used]
    if q.has("circle", "sphere", "ball") and wide is None and len(rest) == 1:
        wide, rest = rest[0], []

    def flat(value: float) -> str:
        return f"{neat(value * 1e4)} cm²" if value < .1 else f"{neat(value)} m²"

    def full(value: float) -> str:
        litres = f", {neat(value * 1e3)} litres" if value > 1e-4 else ""
        return f"{neat(value * 1e6)} cm³{litres}"
    if q.has("circle") and wide and not rest:
        return (f"Area {flat(math.pi * wide ** 2 / 4)}, circumference "
                f"{neat(math.pi * wide * 1000)} mm.")
    if q.has("sphere", "ball") and wide and not rest:
        return f"Volume {full(math.pi * wide ** 3 / 6)}, surface {flat(math.pi * wide ** 2)}."
    if q.has("cylinder", "cone") and wide and len(rest) == 1:
        volume = math.pi * wide ** 2 / 4 * rest[0]
        if q.has("cone"):
            return f"{full(volume / 3)}."
        return (f"Volume {full(volume)}, surface "
                f"{flat(math.pi * wide * rest[0] + math.pi * wide ** 2 / 2)} with both ends.")
    if q.has("cube") and len(rest) == 1 and wide is None:
        return f"Volume {full(rest[0] ** 3)}, surface {flat(6 * rest[0] ** 2)}."
    if q.has("box", "cuboid", "block") and len(rest) == 3 and wide is None:
        a, b, c = rest
        return f"Volume {full(a * b * c)}, surface {flat(2 * (a * b + b * c + a * c))}."
    if q.has("rectangle") and q.has("area") and len(rest) == 2 and wide is None:
        return f"{flat(rest[0] * rest[1])}."
    return None


def _sure_of_lengths(q: Asked, words: str) -> bool:
    """Every word is known, and there is nothing but lengths."""
    if not q.amounts or any(kind != "length" for kind, *_ in q.amounts):
        return False
    return _sure(Asked(q.text, []), words)


def _spool(q: Asked) -> str | None:
    """how many metres of filament are in a 1 kg spool, how long is 35 g of petg filament"""
    if not q.has("filament", "spool") or not q.has("met(?:er|re)s?", "m", "long", "length"):
        return None
    mass, thick = q.one("mass"), q.one("length")
    if q.has("spool") and mass is None and not q.amounts:
        mass = 1.0
    if not mass or not _sure(q, "filament filaments spool spools metre metres meter meters m long "
                                "length there left on roll 3d printer printing"):
        return None
    material = q.material or tables.material("pla")
    across = thick or .00175
    if across > .004:
        return None
    long = mass / (material.density * 1000 * math.pi / 4 * across ** 2)
    return (f"About {neat(long, 3)} m of {material.name}, {neat(across * 1000)} mm thick. "
            f"{'' if q.material else 'PETG is 3% shorter, ABS 19% longer.'}").strip()


def _lipo(q: Asked) -> str | None:
    """how long to charge a 1500 mAh 4S at 1C, storage voltage of a lipo"""
    if q.has("charge", "charging") and q.has("long", "time") and len(q.all("charge")) == 1:
        size, _ = q.all("charge")[0], q.all("cells")
        speed, amps = q.all("degrees") or q.all("rating"), q.all("current")
        if len(speed) + len(amps) > 1 or not _sure(
                q, "charge charging lipo battery pack cell cells time hours minutes full fully "
                   "empty "
                   "drone quad"):
            return None
        amps = amps[0] if amps else size * (speed[0] if speed else 1)
        if not 0 < amps <= 10 * size:
            return None
        hours = size / amps
        said = f"{neat(hours * 60, 2)} minutes" if hours < 1.95 else f"{neat(hours, 2)} hours"
        more = "" if amps <= size * 1.05 else (
            f" That is {neat(amps / size, 2)}C. Only do that if the label of the pack allows it, "
            "as 1C is the safe choice.")
        return (f"About {said} at {si(amps, 'A', 3)}, from empty. The last part takes longer, so "
                f"count 15% more. Never leave it alone while it charges.{more}")
    if q.amounts or not q.has("lipo", "li-po", "li-ion") or not q.has("voltages?", "volts?"):
        return None
    words = "lipo li-po li-ion voltage voltages volt volts cell cells battery batteries single "
    for asked, value, why in (
            ("storage|store|storing", 3.8, "Bring it there when you don't fly for two days or "
                                           "more."),
            ("minimum|min|lowest|empty|cutoff|cut-off", 3.3, "That is under load, so land at 3.5 "
                                                             "V. "
             "Below 3 V it is damaged for good."),
            ("maximum|max|full|fully|highest|charged", 4.2, "Above that it can catch fire."),
            ("nominal", 3.7, "")):
        if q.has(asked) and _sure(q, words + asked.replace("|", " ")):
            packs = ", ".join(f"{n}S {neat(n * value)} V" for n in (2, 3, 4, 6))
            return f"{neat(value)} V per cell: {packs}. {why}".strip()
    return None


# inches of the propeller: motors, KV on 4S, KV on 6S
PROPS = {3: ("1404 to 1507", "3600 to 4200", "2500 to 2900"),
         5: ("2207 to 2306", "2300 to 2700", "1700 to 1950"),
         7: ("2507 to 2809", "1600 to 1900", "1200 to 1500"),
         10: ("3110 to 3115", "1000 to 1300", "700 to 900")}


def _motor(q: Asked) -> str | None:
    """what kv for a 5 inch quad on 6S, which propeller for a 2207 motor"""
    words = ("kv motor motors prop props propeller propellers quad quadcopter drone fpv size best "
             "good right suitable build freestyle long range racing brushless inch frame goes fits "
             "fit")
    if stator := re.search(r"(?<![\w.])([1-3]\d)(0\d|1[0-5])(?:\.5)?(?![\w.])", q.text):
        if not q.has("props?", "propellers?") or q.amounts:
            return None
        wide, rest = int(stator[1]), Asked(q.text.replace(stator[0], " "))
        inch = next((i for most, i in ((13, "2 to 2.5"), (16, "3"), (21, "3.5 to 4"), (24, "5"),
                                       (28, "6 to 7"), (32, "9 to 10")) if wide <= most), "")
        if not inch or not _sure(rest, words):
            return None
        return (f"{inch} inch. {stator[0]} means that the stator is {wide} mm wide and "
                f"{int(stator[2])} mm high. The KV decides how steep it can be: feel the motors "
                "after two minutes of hovering.")
    size, cells = q.one("length"), q.one("cells")
    if not size or not q.has("kv", "motors?") or not _sure(q, words):
        return None
    found = PROPS.get(round(size / .0254))
    if not found or cells not in (None, 4, 6):
        return None
    kv = f"{found[1]} KV on 4S or {found[2]} KV on 6S" if not cells else (
        f"{found[1 if cells == 4 else 2]} KV on {cells:.0f}S")
    return f"Motors of size {found[0]}, with {kv}. The lower end for long flights and heavy loads."


def _signal(q: Asked) -> str | None:
    """pwm frequency for a servo"""
    if q.amounts or not q.has("pwm", "signal", "pulse") or not _sure(
            q, "pwm frequency signal pulse width servo servos esc escs range normal standard "
               "hobby rc control controls use"):
        return None
    if q.has("servos?"):
        return ("50 Hz, so a pulse every 20 ms. 1 ms is one end, 1.5 ms the middle and 2 ms the "
                "other end. Many servos turn further with 0.5 to 2.5 ms.")
    if q.has("escs?"):
        return ("1000 µs is stop and 2000 µs is full throttle, 50 to 400 times a second. For "
                "drones DShot300 or DShot600 is better: digital, and nothing to calibrate.")
    return None


SIZING: list[tuple[Callable[[Asked], str | None], str]] = [
    (_led, "calculated, with the usual voltage of that colour"),
    (_thrust, "a rule of thumb: thrust of twice the weight"),
    (_stress, "calculated"), (_inertia, "calculated"),
    (_parts, "typical datasheet values. Check the one you have"),
    (_shape, "calculated"), (_spool, "calculated from the density"),
    (_lipo, "calculated from the usual cell voltages"),
    (_motor, "typical builds. The thrust table of the maker decides"),
    (_signal, "the usual standard for hobby servos and ESCs"),
]


def answer(text: str) -> tuple[str, str] | None:
    """What was worked out and how sure it is. text: as spoken.normal() gives it."""
    for solve, basis in SIZING:
        if said := solve(read(text)):
            return said, basis
    return None
