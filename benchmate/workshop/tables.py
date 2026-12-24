"""Values an engineer keeps looking up: threads, materials, wires, resistors, fits, bearings,
filaments, sensor addresses and boards. Typical or standard values, with where they come from."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .quantities import Quantity, Unclear, neat, quantity

# --- Threads -------------------------------------------------------------------------------
# size: pitch, tap drill, clearance close / normal / loose (ISO 273), nut across flats and height
# (ISO 4032), cap screw head diameter and hex key (ISO 4762), washer (ISO 7089)
METRIC: dict[float, tuple[float, ...]] = {
    1.6: (0.35, 1.25, 1.7, 1.8, 2.0, 3.2, 1.3, 3.0, 1.5, 4),
    2: (0.4, 1.6, 2.2, 2.4, 2.6, 4, 1.6, 3.8, 1.5, 5),
    2.5: (0.45, 2.05, 2.7, 2.9, 3.1, 5, 2.0, 4.5, 2, 6),
    3: (0.5, 2.5, 3.2, 3.4, 3.6, 5.5, 2.4, 5.5, 2.5, 7),
    4: (0.7, 3.3, 4.3, 4.5, 4.8, 7, 3.2, 7, 3, 9),
    5: (0.8, 4.2, 5.3, 5.5, 5.8, 8, 4.7, 8.5, 4, 10),
    6: (1.0, 5.0, 6.4, 6.6, 7.0, 10, 5.2, 10, 5, 12),
    8: (1.25, 6.8, 8.4, 9.0, 10.0, 13, 6.8, 13, 6, 16),
    10: (1.5, 8.5, 10.5, 11.0, 12.0, 16, 8.4, 16, 8, 20),
    12: (1.75, 10.2, 13.0, 13.5, 14.5, 18, 10.8, 18, 10, 24),
    14: (2.0, 12.0, 15.0, 15.5, 16.5, 21, 12.8, 21, 12, 28),
    16: (2.0, 14.0, 17.0, 17.5, 18.5, 24, 14.8, 24, 14, 30),
    20: (2.5, 17.5, 21.0, 22.0, 24.0, 30, 18.0, 30, 17, 37),
    24: (3.0, 21.0, 25.0, 26.0, 28.0, 36, 21.5, 36, 19, 44),
    30: (3.5, 26.5, 31.0, 33.0, 35.0, 46, 25.6, 45, 22, 56),
}
INSERTS = {2: 3.2, 2.5: 4.0, 3: 4.0, 4: 5.6, 5: 6.4, 6: 8.0, 8: 9.7}  # hole for a heat-set insert
IMPERIAL = {  # outer diameter in mm, turns per inch, tap drill in mm and by name
    "#4-40": (2.845, 40, 2.26, "#43"), "#6-32": (3.505, 32, 2.71, "#36"),
    "#8-32": (4.166, 32, 3.45, "#29"), "#10-24": (4.826, 24, 3.80, "#25"),
    "#10-32": (4.826, 32, 4.04, "#21"), "1/4-20": (6.35, 20, 5.11, "#7"),
    "5/16-18": (7.938, 18, 6.53, "F"), "3/8-16": (9.525, 16, 7.94, "5/16 in"),
    "1/2-13": (12.7, 13, 10.72, "27/64 in"),
}
# Yield strength in MPa of the bolt classes
CLASSES = {"8.8": 640, "10.9": 940, "12.9": 1100, "a2-70": 450, "4.6": 240, "5.8": 400}

# --- Materials -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Material:
    names: str
    density: float  # g/cm³
    modulus: float  # GPa
    strength: float  # MPa: yield for metals, tensile for the others
    expansion: float  # µm per metre and degree
    heat: str  # what happens at which temperature
    note: str = ""
    shear: float = 0  # GPa

    @property
    def name(self) -> str:
        return self.names.split("|")[0]

    @property
    def called(self) -> str:
        """As it is written in a sentence: PLA, aluminium 6061-T6."""
        if self.modulus < 6 and len(self.name) < 5 or self.name in ("fr4", "peek"):
            return self.name.upper()
        return re.sub(r"-t(?=\d)", "-T", self.name).replace("ti-6al-4v", "Ti-6Al-4V")

    @property
    def title(self) -> str:
        return self.called[0].upper() + self.called[1:]


MATERIALS = [Material(*row) for row in (
    ("mild steel|steel|s235|a36|1018|structural steel", 7.85, 205, 235, 12, "melts near 1450 °C",
     "", 79),
    ("stainless steel 304|stainless steel|stainless|304|a2|inox", 8.0, 193, 215, 17.3,
     "melts near 1400 °C", "", 77),
    ("spring steel|music wire", 7.85, 206, 1000, 12, "loses its temper above 200 °C",
     "Strength depends a lot on the wire size.", 79),
    ("aluminium 6061-t6|aluminium 6061|aluminum 6061|6061|aluminium|aluminum|6061 t6", 2.70, 69,
     276, 23.6, "loses strength above 150 °C", "", 26),
    ("aluminium 7075-t6|aluminium 7075|aluminum 7075|7075|7075 t6", 2.81, 72, 503, 23.6,
     "loses strength above 100 °C", "Cannot be welded well.", 27),
    ("aluminium 5052-h32|aluminium 5052|aluminum 5052|5052", 2.68, 70, 193, 23.8,
     "loses strength above 150 °C", "The one to choose for bent sheet.", 26),
    ("titanium ti-6al-4v|titanium|ti64|grade 5 titanium", 4.43, 114, 880, 8.6,
     "usable to about 400 °C", "", 44),
    ("brass", 8.50, 97, 310, 20.5, "melts near 900 °C", "", 37),
    ("copper", 8.96, 117, 70, 16.5, "melts at 1085 °C", "", 45),
    ("carbon fibre plate|carbon fibre|carbon fiber|carbon|cfrp", 1.55, 70, 600, 3,
     "its resin softens near 120 °C", "For a woven 0/90 plate along the fibres. Its dust is "
     "harmful, and it conducts electricity.", 5),
    ("fr4|pcb|glass epoxy|g10", 1.85, 22, 310, 14, "softens near 130 °C", "", 8),
    ("pla", 1.24, 3.5, 50, 68, "softens near 55 °C", "Stiff and brittle. Not for a hot car."),
    ("petg|pet-g", 1.27, 2.1, 47, 60, "softens near 70 °C", "Tough, and good outdoors."),
    ("abs", 1.04, 2.2, 40, 90, "softens near 98 °C", "Smells and warps without an enclosure."),
    ("asa", 1.07, 2.1, 42, 95, "softens near 98 °C", "Like ABS, and the sun does not harm it."),
    ("tpu|tpu 95a", 1.21, 0.05, 35, 150, "softens near 70 °C", "Flexible, for dampers and feet."),
    ("nylon|pa|pa6|pa12|polyamide", 1.10, 1.8, 50, 90, "usable to about 100 °C",
     "Very tough. It takes in water, so dry it before printing."),
    ("polycarbonate|pc", 1.20, 2.3, 62, 68, "softens near 130 °C", "Strong, tough and warps."),
    ("pp|polypropylene", 0.90, 1.4, 32, 120, "usable to about 90 °C", "Bends without breaking."),
    ("peek", 1.30, 3.8, 98, 47, "usable to about 240 °C", "Needs a special printer."),
    ("pom|delrin|acetal", 1.41, 3.0, 65, 110, "usable to about 90 °C", "Slides well: gears."),
    ("acrylic|pmma|plexiglass", 1.18, 3.2, 70, 70, "softens near 90 °C", "Brittle."),
    ("plywood|birch plywood", 0.68, 9, 40, 8, "burns", "Depends on the direction of the layers."),
    ("balsa", 0.16, 3.4, 20, 6, "burns", "Along the grain. Varies a lot from piece to piece."),
    ("water", 1.00, 0, 0, 0, "boils at 100 °C"),
)]
# nozzle °C, bed °C, drying
FILAMENTS = {
    "pla": ("190 to 220", "50 to 60", "50 °C for 4 to 6 hours", "Fan on full."),
    "petg": ("230 to 250", "70 to 85", "65 °C for 4 to 6 hours", "Fan at 30 to 50 percent."),
    "abs": ("240 to 260", "90 to 110", "80 °C for 4 hours", "Closed printer, hardly any fan."),
    "asa": ("240 to 260", "90 to 110", "80 °C for 4 hours", "Closed printer, hardly any fan."),
    "tpu": ("220 to 235", "30 to 50", "55 °C for 4 to 6 hours", "Slowly, 20 to 40 mm/s."),
    "nylon": ("250 to 280", "70 to 100", "80 °C for 8 to 12 hours", "Closed printer, very dry."),
    "polycarbonate": ("260 to 300", "100 to 120", "80 °C for 8 hours", "Closed printer."),
}

# --- Bearings: inner, outer, width in mm -----------------------------------------------------
BEARINGS = {
    "623": (3, 10, 4), "624": (4, 13, 5), "625": (5, 16, 5), "626": (6, 19, 6), "607": (7, 19, 6),
    "608": (8, 22, 7), "609": (9, 24, 7), "693": (3, 8, 4), "695": (5, 13, 4), "688": (8, 16, 5),
    "mr105": (5, 10, 4), "mr115": (5, 11, 4), "mr63": (3, 6, 2.5), "6000": (10, 26, 8),
    "6001": (12, 28, 8), "6002": (15, 32, 9), "6003": (17, 35, 10), "6004": (20, 42, 12),
    "6005": (25, 47, 12), "6200": (10, 30, 9), "6201": (12, 32, 10), "6202": (15, 35, 11),
    "6203": (17, 40, 12), "6204": (20, 47, 14), "6205": (25, 52, 15), "6800": (10, 19, 5),
    "6801": (12, 21, 5), "6802": (15, 24, 5), "6803": (17, 26, 5), "6804": (20, 32, 7),
    "6805": (25, 37, 7), "6900": (10, 22, 6), "6902": (15, 28, 7), "lm8uu": (8, 15, 24),
    "lm6uu": (6, 12, 19), "lm10uu": (10, 19, 29), "lm12uu": (12, 21, 30),
}

# --- Electronics ------------------------------------------------------------------------------
COLOURS = ("black", "brown", "red", "orange", "yellow", "green", "blue", "violet", "grey", "white")
TOLERANCE = {"brown": "1", "red": "2", "green": "0.5", "blue": "0.25", "violet": "0.1",
             "gold": "5", "silver": "10"}
E12 = (10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82)
E24 = (10, 11, 12, 13, 15, 16, 18, 20, 22, 24, 27, 30, 33, 36, 39, 43, 47, 51, 56, 62, 68, 75, 82,
       91)
# Amps a wire in the open can take before it gets hot (Handbook of Electronic Tables)
WIRES = {10: 55, 12: 41, 14: 32, 16: 22, 18: 16, 20: 11, 22: 7, 24: 3.5, 26: 2.2, 28: 1.4,
         30: 0.86}
I2C = {
    "BME280": "0x76 0x77", "BMP280": "0x76 0x77", "BMP180": "0x77", "BMP388": "0x76 0x77",
    "MPU6050": "0x68 0x69", "MPU9250": "0x68 0x69", "ICM20948": "0x68 0x69", "DS3231": "0x68",
    "DS1307": "0x68", "SSD1306 display": "0x3C 0x3D", "SH1106 display": "0x3C 0x3D",
    "LCD backpack PCF8574": "0x27 0x20", "LCD backpack PCF8574A": "0x3F 0x38",
    "ADS1115": "0x48 0x49 0x4A 0x4B", "INA219": "0x40 0x41 0x44 0x45", "INA226": "0x40 0x41",
    "PCA9685 servo driver": "0x40", "VL53L0X": "0x29", "VL53L1X": "0x29", "TCS34725": "0x29",
    "TSL2561": "0x39 0x29 0x49", "TSL2591": "0x29", "BH1750": "0x23 0x5C", "HMC5883L": "0x1E",
    "QMC5883L": "0x0D", "MLX90614": "0x5A", "MCP4725": "0x60 0x62", "MCP23017": "0x20 0x21",
    "SHT31": "0x44 0x45", "AHT20": "0x38", "HTU21D": "0x40", "SI7021": "0x40",
    "MAX30102": "0x57", "AT24C32 memory": "0x57 0x50", "BNO055": "0x28 0x29",
    "BNO085": "0x4A 0x4B", "APDS9960": "0x39", "LSM6DS3": "0x6A 0x6B", "AS5600": "0x36",
    "TCA9548A multiplexer": "0x70", "ADXL345": "0x53 0x1D", "LIS3DH": "0x18 0x19",
    "MPR121": "0x5A 0x5B", "CCS811": "0x5A 0x5B", "SGP30": "0x58", "SCD30": "0x61",
    "SCD41": "0x62",
}
BOARDS = {
    "arduino uno|uno|atmega328p|atmega328|arduino nano|nano": (
        "Arduino Uno and Nano (ATmega328P)", "5 V pins, at most 20 mA each",
        "I2C: SDA A4, SCL A5", "SPI: CS 10, MOSI 11, MISO 12, SCK 13",
        "PWM: 3, 5, 6, 9, 10, 11", "Interrupts: 2, 3", "Serial: RX 0, TX 1, also used by USB",
        "Analog: A0 to A5 with 10 bits, on the Nano also A6 and A7, which are only inputs"),
    "arduino mega|mega|mega 2560|atmega2560": (
        "Arduino Mega 2560", "5 V pins, at most 20 mA each", "I2C: SDA 20, SCL 21",
        "SPI: MISO 50, MOSI 51, SCK 52, CS 53", "PWM: 2 to 13, 44, 45, 46",
        "Interrupts: 2, 3, 18, 19, 20, 21", "Serial: 0/1, 19/18, 17/16, 15/14 (RX/TX)",
        "Analog: A0 to A15 with 10 bits"),
    "esp32|esp32 devkit|esp32 wroom|wroom": (
        "ESP32 (WROOM, DevKit)", "3.3 V pins. 5 V harms them",
        "I2C: SDA 21, SCL 22 by default, other pins work too",
        "SPI: CS 5, MOSI 23, MISO 19, SCK 18",
        "Leave alone: 6 to 11, they belong to the flash memory",
        "Careful at start-up: 0, 2, 5, 12, 15. Keep 12 low",
        "Only inputs, without pull-ups: 34, 35, 36, 39",
        "Analog with Wi-Fi on: only 32 to 39. The others belong to ADC2, which Wi-Fi uses",
        "Analog output: 25, 26", "Serial: RX 3, TX 1, also used by USB"),
    "esp32-s3|esp32 s3|esp32s3": (
        "ESP32-S3", "3.3 V pins. 5 V harms them", "I2C: SDA 8, SCL 9 by default, any pin works",
        "Careful at start-up: 0, 3, 45, 46", "USB: 19, 20",
        "Leave alone: 26 to 32, and 35 to 37 on boards with octal PSRAM"),
    "esp32-c3|esp32 c3|esp32c3": (
        "ESP32-C3", "3.3 V pins. 5 V harms them", "I2C: SDA 8, SCL 9 by default, any pin works",
        "Careful at start-up: 2, 8, 9", "USB: 18, 19",
        "Leave alone: 12 to 17, they belong to the flash memory"),
    "esp8266|nodemcu|wemos d1|d1 mini": (
        "ESP8266 (NodeMCU, D1 mini)", "3.3 V pins", "I2C: SDA D2 (GPIO4), SCL D1 (GPIO5)",
        "Careful at start-up: D3 (GPIO0), D4 (GPIO2), D8 (GPIO15)",
        "Leave alone: GPIO6 to 11", "Analog: only A0, 0 to 3.3 V on these boards, 1 V on the chip",
        "Safest pins: D1, D2, D5, D6, D7"),
    "raspberry pi pico|pico|rp2040": (
        "Raspberry Pi Pico (RP2040)", "3.3 V pins", "I2C: SDA GP4, SCL GP5 by default",
        "SPI: MISO GP16, CS GP17, SCK GP18, MOSI GP19", "Analog: GP26, GP27, GP28 with 12 bits",
        "PWM: every pin", "Serial: TX GP0, RX GP1"),
}
# Volts of one resting LiPo cell and what is left in it
LIPO = ((4.20, 100), (4.15, 95), (4.11, 90), (4.08, 85), (4.02, 80), (3.98, 75), (3.95, 70),
        (3.91, 65), (3.87, 60), (3.85, 55), (3.84, 50), (3.82, 45), (3.80, 40), (3.79, 35),
        (3.77, 30), (3.75, 25), (3.73, 20), (3.71, 15), (3.69, 10), (3.61, 5), (3.27, 0))

# --- Fits (ISO 286), in µm, for sizes up to 3, 6, 10, 18, 30, 50, 80 and 120 mm ----------------
STEPS = (3, 6, 10, 18, 30, 50, 80, 120)
GRADES = {
    5: (4, 5, 6, 8, 9, 11, 13, 15), 6: (6, 8, 9, 11, 13, 16, 19, 22),
    7: (10, 12, 15, 18, 21, 25, 30, 35), 8: (14, 18, 22, 27, 33, 39, 46, 54),
    9: (25, 30, 36, 43, 52, 62, 74, 87), 10: (40, 48, 58, 70, 84, 100, 120, 140),
    11: (60, 75, 90, 110, 130, 160, 190, 220),
}
UPPER = {  # how far below the size a loose shaft begins
    "d": (20, 30, 40, 50, 65, 80, 100, 120), "e": (14, 20, 25, 32, 40, 50, 60, 72),
    "f": (6, 10, 13, 16, 20, 25, 30, 36), "g": (2, 4, 5, 6, 7, 9, 10, 12), "h": (0,) * 8,
}
LOWER = {  # how far above the size a tight shaft begins
    "k": (0, 1, 1, 1, 2, 2, 2, 3), "m": (2, 4, 6, 7, 8, 9, 11, 13),
    "n": (4, 8, 10, 12, 15, 17, 20, 23), "p": (6, 12, 15, 18, 22, 26, 32, 37),
}
FEELS = {"d": "a loose running fit", "e": "a loose running fit", "f": "a running fit",
         "g": "a sliding fit", "h": "a snug fit that still goes in by hand",
         "k": "a transition fit, for a light tap", "m": "a transition fit, for a mallet",
         "n": "a tight transition fit", "p": "a press fit"}


def mm(value: float) -> str:
    return neat(value, 5)


def thread(name: str) -> str:
    """M5: its tap drill, clearance holes, nut, screw head and insert."""
    if found := next((k for k in IMPERIAL if k.replace("#", "") == name.replace("#", "")), ""):
        outer, turns, drill, called = IMPERIAL[found]
        return (f"{found}: {mm(outer)} mm outside, {turns} threads per inch ({mm(25.4 / turns)} mm "
                f"pitch). Tap drill {mm(drill)} mm ({called}).")
    match = re.fullmatch(r"m ?(\d+(?:\.\d+)?)(?: ?[x×] ?(\d+(?:\.\d+)?))?", name.strip(), re.I)
    size = float(match[1]) if match else 0
    if size not in METRIC:
        raise Unclear(f"I have no table for {name}. I know M1.6 to M30 and the usual inch sizes, "
                      "such as 1/4-20.")
    pitch, drill, close, normal, loose, flats, height, head, key, washer = METRIC[size]
    size = int(size) if size == int(size) else size
    if match[2] and float(match[2]) != pitch:
        fine = float(match[2])
        if fine > pitch:
            raise Unclear(f"M{size} has a pitch of {pitch} mm at most.")
        return (f"M{size}x{match[2]} (fine thread): tap drill {mm(size - fine)} mm. The clearance "
                f"holes are the same as for M{size}: {mm(normal)} mm, or {mm(close)} mm close.")
    out = (f"M{size}: pitch {mm(pitch)} mm\nTap drill: {mm(drill)} mm\nClearance hole: "
           f"{mm(normal)} mm, close {mm(close)} mm, loose {mm(loose)} mm\nNut: {mm(flats)} mm "
           f"across the flats, {mm(height)} mm high\nCap screw: head {mm(head)} mm wide and "
           f"{size} mm high, hex key {mm(key)} mm\nWasher: {mm(washer)} mm")
    if size in INSERTS:
        out += (f"\nHole for a heat-set insert: about {mm(INSERTS[size])} mm, but it depends on "
                "the maker")
    return out


def hole(size: str, what: str) -> str:
    """One value, for a short spoken answer. what: tap, clearance, insert, key, nut, head, pitch."""
    match = re.fullmatch(r"m ?(\d+(?:\.\d+)?)(?: ?[x×] ?(\d+(?:\.\d+)?))?", size.strip(), re.I)
    number = float(match[1]) if match else 0
    if number not in METRIC or match[2]:
        return thread(size)
    row, name = METRIC[number], f"M{match[1]}"
    if what == "insert" and number in INSERTS:
        return (f"About {mm(INSERTS[number])} mm for a heat-set insert {name}. It depends on the "
                "maker, so check its sheet.")
    return {
        "tap": f"{mm(row[1])} mm for tapping {name}, with its pitch of {mm(row[0])} mm.",
        "clearance": f"{mm(row[3])} mm for {name}. A close one is {mm(row[2])} mm and a loose one "
                     f"{mm(row[4])} mm.",
        "key": f"{mm(row[8])} mm hex key for a cap screw {name}.",
        "nut": f"{mm(row[5])} mm across the flats and {mm(row[6])} mm high for an {name} nut.",
        "head": f"{mm(row[7])} mm wide and {match[1]} mm high for a cap screw {name}.",
        "pitch": f"{mm(row[0])} mm for the normal {name}.",
        "washer": f"{mm(row[9])} mm wide for an {name} washer.",
    }.get(what) or thread(size)


def torque(size: str, grade: str = "8.8") -> str:
    match, grade = re.fullmatch(r"m ?(\d+(?:\.\d+)?)", size.strip(), re.I), grade.lower()
    number = float(match[1]) if match else 0
    if number not in METRIC or grade not in CLASSES:
        raise Unclear("I know M1.6 to M30 in the classes " + ", ".join(CLASSES) + ".")
    area = math.pi / 4 * (number - 0.9382 * METRIC[number][0]) ** 2
    force = 0.7 * CLASSES[grade] * area
    return (f"About {neat(0.2 * force * number / 1000, 2)} N·m for a dry M{match[1]} of class "
            f"{grade}, which clamps with about {neat(force / 1000, 2)} kN. Oiled, take three "
            "quarters of that. In plastic or an insert, much less.")


def material(name: str) -> Material | None:
    low = re.sub(r"\s+", " ", name.lower().strip())
    low = re.sub(r"^(?:the |a )|(?: filament| plastic| alloy| sheet| plate)$", "", low)
    for one in MATERIALS:
        if low in one.names.split("|"):
            return one
    return None


def about_material(one: Material) -> str:
    out = [one.title, f"Density: {neat(one.density)} g/cm³"]
    if one.modulus:
        out += [f"Young's modulus: {neat(one.modulus)} GPa",
                f"Strength: about {neat(one.strength)} MPa",
                f"Grows {neat(one.expansion)} µm per metre and degree"]
    out.append(one.heat[0].upper() + one.heat[1:])
    if one.name in FILAMENTS:
        nozzle, bed, dry, more = FILAMENTS[one.name]
        out.append(f"Printing: nozzle {nozzle} °C, bed {bed} °C. {more} Dry it at {dry}.")
    if one.note:
        out.append(one.note)
    if one.modulus < 5 and one.modulus:
        out.append("A printed part is weaker than this, above all between its layers.")
    return "\n".join(out)


def property_of(name: str, letter: str, what: str) -> Quantity | None:
    """The value of a material where a formula needs one: "steel" for Young's modulus."""
    one = material(name)
    if not one:
        return None
    low = what.lower()
    if "young" in low:
        return quantity(f"{one.modulus} GPa")
    if "shear modulus" in low:
        return quantity(f"{one.shear or one.modulus / 2.7:.4g} GPa")
    if "strength" in low:
        return quantity(f"{one.strength} MPa")
    if "density" in low:
        return quantity(f"{one.density} g/cm^3")
    if "expansion" in low:
        return Quantity(one.expansion * 1e-6, (0, 0, 0, 0, -1, 0))
    raise Unclear(f"{letter} is {what}, which {one.name} does not tell me.")


def bearing(name: str) -> str:
    code = re.sub(r"[-\s]?(?:zz|2rs|rs|2z|z|dd)$", "", name.lower().replace(" ", ""))
    if code in BEARINGS:
        inner, outer, width = BEARINGS[code]
        return (f"{code.upper()}: {mm(inner)} mm inside, {mm(outer)} mm outside, {mm(width)} mm "
                "wide.")
    if match := re.fullmatch(r"(\d+(?:\.\d+)?)[x×](\d+(?:\.\d+)?)(?:[x×](\d+(?:\.\d+)?))?", code):
        wanted = tuple(float(m) for m in match.groups() if m)
        if found := [k for k, v in BEARINGS.items() if v[:len(wanted)] == wanted]:
            return f"That is a {' or '.join(k.upper() for k in found)}."
    raise Unclear(f"I don't have the bearing {name} in my table.")


def bearings_for(shaft: float) -> str:
    found = [f"{k.upper()} ({mm(v[1])} x {mm(v[2])} mm)" for k, v in BEARINGS.items()
             if v[0] == shaft]
    if not found:
        raise Unclear(f"I know no bearing for a {mm(shaft)} mm shaft.")
    return f"On a shaft of {mm(shaft)} mm: {', '.join(found)}."


def fit(size: float, hole_: str, shaft: str = "") -> str:
    """Limits of a hole such as H7 and a shaft such as g6."""
    if not 0 < size <= 120:
        raise Unclear("My table of fits goes up to 120 mm.")
    at = next(i for i, step in enumerate(STEPS) if size <= step)

    def limits(code: str) -> tuple[int, int]:
        match = re.fullmatch(r"([a-z]{1,2})(\d{1,2})", code, re.I)
        grade = GRADES.get(int(match[2])) if match else None
        letter = match[1].lower() if match else ""
        if not grade or code[0].isupper() and letter != "h":
            raise Unclear(f"I don't know the fit {code}. I know holes H5 to H11 and shafts d, e, "
                          "f, g, h, k, m, n and p.")
        if code[0].isupper():
            return 0, grade[at]
        if letter == "js":
            return -grade[at] // 2, grade[at] // 2
        if letter in UPPER:
            return -UPPER[letter][at] - grade[at], -UPPER[letter][at]
        if letter in LOWER:
            start = 0 if letter == "k" and int(match[2]) > 7 else LOWER[letter][at]
            return start, start + grade[at]
        raise Unclear(f"I don't know the shaft {code}.")

    def told(code: str, what: str) -> str:
        low, high = limits(code)
        return f"{what} {code}: {size + low / 1000:.3f} to {size + high / 1000:.3f} mm"
    out = [told(hole_, "Hole" if hole_[0].isupper() else "Shaft")]
    if shaft:
        out.append(told(shaft, "Shaft"))
        (a, b), (c, d) = limits(hole_), limits(shaft)
        loosest, tightest = b - c, a - d
        if tightest >= 0:
            out.append(f"Clearance {tightest} to {loosest} µm: "
                       f"{FEELS.get(shaft[0], 'a clearance fit')}.")
        elif loosest <= 0:
            out.append(f"Interference {-loosest} to {-tightest} µm: a press fit.")
        else:
            out.append(f"From {loosest} µm clearance to {-tightest} µm interference: "
                       f"{FEELS.get(shaft[0], 'a transition fit')}.")
    return "\n".join(out)


def ohms(value: float) -> str:
    for size, name in ((1e6, "MΩ"), (1e3, "kΩ")):
        if value >= size:
            return f"{neat(value / size)} {name}"
    return f"{neat(value)} Ω"


def colours_to_value(words: list[str]) -> str:
    """brown black red gold is 1 kΩ with 5 percent."""
    words = [{"gray": "grey", "purple": "violet"}.get(w, w) for w in words]
    if words and words[0] in ("gold", "silver"):  # read from the wrong end
        words = words[::-1]
    count = {3: 2, 4: 2, 5: 3, 6: 3}.get(len(words))
    if not count or any(w not in COLOURS for w in words[:count]):
        raise Unclear("Name three to six colours from one end, such as brown, black, red, gold.")
    number = int("".join(str(COLOURS.index(w)) for w in words[:count]))
    third = words[count]
    size = {"gold": 0.1, "silver": 0.01}.get(third) or 10.0 ** COLOURS.index(third)
    out = ohms(number * size)
    if len(words) > count + 1:
        out += f" with {TOLERANCE.get(words[count + 1], '20')} percent tolerance"
    return out + "."


def value_to_colours(value: float) -> str:
    if not 0.1 <= value < 1e11:
        raise Unclear("That is no usual resistor value.")
    power = math.floor(math.log10(value) + 1e-9)
    digits = round(value / 10 ** (power - 2))
    if digits >= 1000:
        digits, power = digits // 10, power + 1
    bands = []
    if digits % 10 == 0:
        two = digits // 10
        bands.append([COLOURS[two // 10], COLOURS[two % 10], _times(power - 1)])
    three = [COLOURS[digits // 100], COLOURS[digits // 10 % 10], COLOURS[digits % 10],
             _times(power - 2)]
    bands.append(three)
    out = f"{ohms(value)}: " + ", ".join(bands[0])
    if len(bands) > 1:
        out += ", and then the tolerance. With five bands: " + ", ".join(three)
    best = standard(value, E24)
    if abs(best / value - 1) > 0.004:
        out += f". It is no E24 value. The nearest one is {ohms(best)}"
    return out + "."


def _times(power: int) -> str:
    if power >= 0:
        return COLOURS[power] if power < 10 else "?"
    return {-1: "gold", -2: "silver"}.get(power, "?")


def standard(value: float, series: tuple[int, ...] = E24) -> float:
    """The nearest value that is made."""
    power = math.floor(math.log10(value))
    around = [s * 10.0 ** (p - 1) for p in (power - 1, power, power + 1) for s in series]
    return float(f"{min(around, key=lambda v: abs(math.log(v / value))):.3g}")


def marking(code: str, part: str = "") -> str:
    """What 104 or 4R7 or 103 on a part means. part: resistor or capacitor, if it is known."""
    code = code.upper()
    if match := re.fullmatch(r"(\d*)R(\d+)", code):
        return f"{code} on a resistor is {neat(float(f'{match[1] or 0}.{match[2]}'))} Ω."
    if not re.fullmatch(r"\d{3,4}", code):
        raise Unclear("I read codes such as 104, 4702 or 4R7.")
    number, power = int(code[:-1]), int(code[-1])
    out = f"{code} on a resistor is {ohms(number * 10 ** power)}"
    if len(code) == 3 and power < 8:
        pico = number * 10 ** power
        size, name = next((s, n) for s, n in ((1e6, "µF"), (1e3, "nF"), (0, "pF")) if pico >= s)
        value = f"{neat(pico / (size or 1))} {name}"
        if part == "capacitor":
            return f"{code} on a capacitor is {value}."
        if part != "resistor":
            out += f", and on a capacitor {value}"
    return out + "."


def divider(high: float, low: float) -> str:
    """Two E24 resistors that turn one voltage into another."""
    if not 0 < low < high:
        raise Unclear("The second voltage has to be the smaller one.")
    best = min(((a * 100.0, b * 10.0 ** p) for a in E24 for b in E24 for p in (1, 2, 3)),
               key=lambda r: (round(abs(high * r[1] / sum(r) - low) / low, 3), abs(sum(r) - 1e4)))
    out, current = high * best[1] / sum(best), high / sum(best)
    text = (f"{ohms(best[0])} on top and {ohms(best[1])} to ground give {neat(out, 3)} V from "
            f"{neat(high)} V, with {neat(current * 1000, 3)} mA flowing.")
    return text + " Only for a signal: anything that draws current pulls it down."


def _area(gauge: int) -> float:
    return math.pi / 4 * (0.127 * 92 ** ((36 - gauge) / 39)) ** 2


def wire(gauge: int) -> str:
    area = _area(gauge)
    diameter = math.sqrt(area * 4 / math.pi)
    text = (f"{gauge} AWG: {neat(diameter, 3)} mm thick, {neat(area, 3)} mm², "
            f"{neat(17.24 / area, 3)} mΩ per metre")
    if gauge in WIRES:
        text += f". It takes about {neat(WIRES[gauge])} A as a single wire in free air"
    return text + "."


def wire_for(amps: float, metres: float = 0, volts: float = 0) -> str:
    fits = [g for g, most in WIRES.items() if most >= amps]
    if not fits:
        return f"{neat(amps)} A is more than one 10 AWG wire takes. Use 8 AWG or thicker, or two."
    def lost(gauge: int) -> float:
        return amps * 2 * metres * 0.01724 / _area(gauge)
    # On a long way it is not the heat that decides but the voltage that gets lost
    enough = [g for g in fits if not (metres and volts) or lost(g) <= 0.03 * volts]
    gauge = max(enough) if enough else min(fits)
    text = f"{gauge} AWG ({neat(_area(gauge), 2)} mm²) for {neat(amps)} A"
    if metres:
        text += f". Over {neat(metres)} m and back it loses {neat(lost(gauge), 2)} V"
        return text + (f", {neat(lost(gauge) / volts * 100, 2)} percent." if volts else ".")
    return text + (" as a single wire in free air. Go one or two sizes thicker in a bundle or for "
                   "a long way.")


def trace(amps: float, rise: float = 10, ounce: float = 1) -> str:
    """Width of a circuit board trace by IPC-2221."""
    def width(k: float) -> float:
        return (amps / (k * rise ** 0.44)) ** (1 / 0.725) / (ounce * 1.378) * 0.0254
    return (f"{neat(width(0.048), 2)} mm on an outer layer and {neat(width(0.024), 2)} mm on an "
            f"inner one for {neat(amps)} A, with {neat(ounce)} oz copper getting {neat(rise)} °C "
            "warmer (IPC-2221).")


def lipo(cells: int, volts: float) -> str:
    each = volts / cells
    if not 2.5 <= each <= 4.4:
        raise Unclear(f"That would be {neat(each, 3)} V for each of the {cells} cells, which a "
                      "LiPo never has.")
    left = 100.0 if each >= 4.2 else 0.0
    for (high, more), (low, less) in zip(LIPO, LIPO[1:], strict=False):
        if low <= each <= high:
            left = less + (more - less) * (each - low) / (high - low)
    text = f"About {left:.0f} percent, at {neat(each, 3)} V per cell"
    if each < 3.3:
        text += ". That is too low. It may be damaged, so do not fast-charge it"
    elif each < 3.6:
        text += ". Land and charge it"
    elif 3.78 <= each <= 3.87:
        text += ", which is right for storing it"
    return text + ". Measured at rest. Under load it shows less."


def cells(count: int) -> str:
    return (f"{count}S LiPo: {neat(count * 3.7)} V nominal, {neat(count * 4.2)} V full, "
            f"{neat(count * 3.8)} V for storing, and not below {neat(count * 3.5)} V when landing.")


def sensor(name: str) -> str:
    low = re.sub(r"[\s_-]", "", name.lower())
    found = [k for k in I2C if low and low in re.sub(r"[\s_-]", "", k.lower())]
    if not found:
        raise Unclear(f"I don't know the I2C address of {name}. Its datasheet has it.")
    return " ".join(f"{k}: {' or '.join(I2C[k].split())}." for k in found[:3])


def at_address(address: str) -> str:
    code = f"0x{int(address, 16):02X}"
    found = [k for k, v in I2C.items() if code in v.split()]
    return f"{code} is used by {', '.join(found)}." if found else (
        f"None of the parts I know uses {code}.")


def clash(names: list[str]) -> str:
    """Whether these can share one I2C bus."""
    parts = {}
    for name in names:
        low = re.sub(r"[\s_-]", "", name.lower())
        found = [k for k in I2C if low and low in re.sub(r"[\s_-]", "", k.lower())]
        if not found:
            raise Unclear(f"I don't know the I2C address of {name}.")
        parts[name] = I2C[found[0]].split()
    order, chosen = sorted(parts, key=lambda n: len(parts[n])), {}

    def place(at: int) -> bool:
        if at == len(order):
            return True
        for address in parts[order[at]]:
            if address not in chosen.values():
                chosen[order[at]] = address
                if place(at + 1):
                    return True
                del chosen[order[at]]
        return False
    if place(0):
        moved = [n for n in names if chosen[n] != parts[n][0]]
        text = "They fit together: " + ", ".join(f"{n} at {chosen[n]}" for n in names) + "."
        return text + (f" For that, change the address of {' and '.join(moved)} with its "
                       "address pin." if moved else "")
    return ("They clash: " + ", ".join(f"{n} can only be at {' or '.join(parts[n])}"
                                       for n in names)
            + ". Use a TCA9548A multiplexer, or the second I2C port of an ESP32.")


def board(name: str) -> str:
    low = name.lower().strip()
    for names, lines in BOARDS.items():
        if low in names.split("|"):
            return "\n".join(lines)
    raise Unclear(f"I have no pin table for {name}. I know: "
                  + ", ".join(v[0] for v in BOARDS.values()) + ".")
