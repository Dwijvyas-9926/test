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


SIZING: list[tuple[Callable[[Asked], str | None], str]] = [
    (_led, "calculated, with the usual voltage of that colour"),
    (_thrust, "a rule of thumb: thrust of twice the weight"),
    (_stress, "calculated"), (_inertia, "calculated"),
    (_parts, "typical datasheet values. Check the one you have"),
]


def answer(text: str) -> tuple[str, str] | None:
    """What was worked out and how sure it is. text: as spoken.normal() gives it."""
    for solve, basis in SIZING:
        if said := solve(read(text)):
            return said, basis
    return None
