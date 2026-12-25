"""Which pin goes where: a sensor, motor driver or display on an Arduino, ESP32 or Pico, with what
harms it, and a picture of it. The pins are the usual ones of each board, and no pin is given out
twice. testsketch.py writes the program that tries it."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from . import tables


class NoRoom(ValueError):
    """The board does not have enough pins, or two parts can't share the bus."""


@dataclass(frozen=True)
class Board:
    name: str
    volts: float  # of its pins
    low: str  # where 3.3 V comes out
    five: str  # where 5 V comes out
    sda: str
    scl: str
    mosi: str
    miso: str
    sck: str
    cs: str
    digital: tuple[str, ...]
    pwm: tuple[str, ...]
    analog: tuple[str, ...]
    rx: str
    tx: str
    kind: str  # how the test sketch tells them apart
    most: int = 1023  # what analogRead gives at the top

    @property
    def logic(self) -> str:
        return self.five if self.volts == 5 else self.low


UNO = Board("Arduino Uno", 5, "3.3V", "5V", "A4", "A5", "11", "12", "13", "10",
            ("2", "4", "7", "3", "6", "5"), ("9", "5", "6", "3"), ("A0", "A1", "A2", "A3"),
            "8", "7", "avr")
BOARDS: dict[str, Board] = {
    r"arduino uno|uno|atmega328p?": UNO,
    r"arduino nano|nano": Board(**(vars(UNO) | {"name": "Arduino Nano", "low": "3V3"})),
    r"arduino mega(?: 2560)?|mega(?: 2560)?|atmega2560": Board(
        "Arduino Mega", 5, "3.3V", "5V", "20", "21", "51", "50", "52", "53",
        ("22", "23", "24", "25", "26", "27", "28", "29"), ("9", "8", "7", "6"),
        ("A0", "A1", "A2", "A3"), "19", "18", "mega"),
    r"esp32[- ]?s3": Board(
        "ESP32-S3", 3.3, "3V3", "5V", "8", "9", "11", "13", "12", "10",
        ("4", "5", "6", "7", "15", "16"), ("4", "5", "6", "7"), ("1", "2", "4", "5"), "18", "17",
        "esp32", 4095),
    r"esp32[- ]?c3": Board(
        "ESP32-C3", 3.3, "3V3", "5V", "8", "9", "6", "5", "4", "7", ("10", "3", "1", "0"),
        ("10", "3", "1"), ("0", "1", "3"), "1", "0", "esp32", 4095),
    r"esp32(?:[- ]?(?:devkit|wroom))?(?: v1)?|wroom": Board(
        "ESP32", 3.3, "3V3", "VIN", "21", "22", "23", "19", "18", "5",
        ("25", "26", "27", "32", "33", "4"), ("13", "26", "27", "25"), ("34", "35", "32", "33"),
        "16", "17", "esp32", 4095),
    r"esp8266|node ?mcu|wemos(?: d1)?(?: mini)?|d1 mini": Board(
        "ESP8266", 3.3, "3V3", "VIN", "D2", "D1", "D7", "D6", "D5", "D8",
        ("D5", "D6", "D7", "D0", "D4"),
        ("D5", "D6", "D7"), ("A0",), "D6", "D5", "esp8266"),
    r"(?:raspberry pi )?pico(?: w| 2)?|rp2040": Board(
        "Raspberry Pi Pico", 3.3, "3V3", "VBUS", "GP4", "GP5", "GP19", "GP16", "GP18", "GP17",
        ("GP14", "GP15", "GP13", "GP12", "GP11"), ("GP14", "GP15", "GP13"),
        ("GP26", "GP27", "GP28"), "GP1", "GP0", "pico"),
}
BOARD = re.compile(r"(?<![\w-])(?:" + "|".join(BOARDS) + r")(?![\w-])")


@dataclass(frozen=True)
class Part:
    name: str
    words: str  # how it is called
    # The pin of the part, and what it needs: see Wiring._where
    pins: tuple[tuple[str, str], ...]
    notes: tuple[str, ...] = ()
    at_low: tuple[str, ...] = ()  # only for a board with 3.3 V pins
    at_five: tuple[str, ...] = ()  # only for one with 5 V pins
    library: str = ""
    care: str = ""
    test: str = ""  # which test sketch there is


I2C_PINS = (("VCC", "low"), ("GND", "gnd"), ("SDA", "sda"), ("SCL", "scl"))
SUPPLY = "Connect the GND of that supply to the GND of the board, or the signal has no return."
# The pin that chooses the address: low for the first address in the table, high for the second
CHOOSES = {"MPU6050": "AD0", "MPU9250": "AD0", "ICM20948": "AD0", "BME280": "SDO", "BMP280": "SDO",
           "BMP388": "SDO", "ADS1115": "ADDR", "SHT31": "ADDR", "BH1750": "ADDR", "BNO055": "ADR",
           "ADXL345": "SDO", "LIS3DH": "SDO", "LSM6DS3": "SDO"}
LIBRARIES = {
    "BME280": "Adafruit BME280", "BMP280": "Adafruit BMP280", "BMP180": "Adafruit BMP085",
    "BMP388": "Adafruit BMP3XX", "MPU6050": "Adafruit MPU6050", "ICM20948": "Adafruit ICM20X",
    "DS3231": "RTClib", "DS1307": "RTClib", "SSD1306 display": "Adafruit SSD1306",
    "SH1106 display": "U8g2", "LCD backpack PCF8574": "LiquidCrystal I2C",
    "LCD backpack PCF8574A": "LiquidCrystal I2C", "ADS1115": "Adafruit ADS1X15",
    "INA219": "Adafruit INA219", "PCA9685 servo driver": "Adafruit PWM Servo Driver",
    "VL53L0X": "Adafruit VL53L0X", "VL53L1X": "Pololu VL53L1X", "TCS34725": "Adafruit TCS34725",
    "TSL2561": "Adafruit TSL2561", "TSL2591": "Adafruit TSL2591", "BH1750": "BH1750",
    "HMC5883L": "Adafruit HMC5883", "MLX90614": "Adafruit MLX90614",
    "MCP4725": "Adafruit MCP4725", "MCP23017": "Adafruit MCP23017", "SHT31": "Adafruit SHT31",
    "AHT20": "Adafruit AHTX0", "HTU21D": "Adafruit HTU21DF", "SI7021": "Adafruit Si7021",
    "MAX30102": "SparkFun MAX3010x", "BNO055": "Adafruit BNO055", "BNO085": "Adafruit BNO08x",
    "APDS9960": "Adafruit APDS9960", "AS5600": "AS5600", "ADXL345": "Adafruit ADXL345",
    "LIS3DH": "Adafruit LIS3DH", "MPR121": "Adafruit MPR121", "CCS811": "Adafruit CCS811",
    "SGP30": "Adafruit SGP30", "SCD30": "Adafruit SCD30", "SCD41": "Sensirion I2C SCD4x"}
OTHER_NAMES = {
    "SSD1306 display": r"oled(?: (?:display|screen))?",
    "LCD backpack PCF8574": r"(?:16 ?x ?2 |20 ?x ?4 )?lcd(?: (?:display|screen))?(?: 16 ?x ?2)?",
    "MPU6050": r"gy-?521", "DS3231": r"(?:rtc|real[- ]time clock)(?: module)?",
    "PCA9685 servo driver": r"(?:16 channel )?servo driver"}

PARTS: list[Part] = [
    Part("HC-SR04", r"hc-?sr ?04|ultra ?sonic(?: distance)?(?: sensor| module)?",
         (("VCC", "five"), ("TRIG", "digital"), ("ECHO", "from5"), ("GND", "gnd")),
         ("It measures 2 cm to about 4 m.",), library="none needed", test="ultrasonic"),
    Part("servo", r"(?:sg-?90|mg-?90s?|mg-?99[56]r?)(?: servo)?|servo(?: motor)?",
         (("Signal (orange or white)", "pwm"), ("Plus (red)", "its own 5 to 6 V supply"),
          ("Minus (brown or black)", "gnd")),
         ("A servo pulls 0.5 A and more, too much for the pins and the regulator of a board. "
          + SUPPLY,), library="Servo, or ESP32Servo on an ESP32", test="servo"),
    Part("ESC", r"(?:brushless )?esc(?: with (?:a )?(?:brushless )?motor)?",
         (("Signal (white or yellow)", "pwm"), ("GND (black or brown)", "gnd"),
          ("Three thick wires", "the motor. Swap any two to turn it round")),
         ("Its red wire gives 5 V, if it has one. Leave it open while the board gets its power "
          "from USB.",), library="Servo, or ESP32Servo on an ESP32",
         care="Take the propellers off before you power it."),
    Part("DHT22", r"(?:dht-?(?:11|22)|am2302)(?: sensor)?",
         (("VCC", "logic"), ("DATA", "digital"), ("GND", "gnd")),
         ("A bare sensor needs 10 kΩ from DATA to VCC. One on a small board has it.",
          "Read it every 2 seconds at most."), library="DHT sensor library by Adafruit"),
    Part("DS18B20", r"ds18b20(?: (?:sensor|probe))?",
         (("VDD (red)", "logic"), ("DQ (yellow or white)", "digital"), ("GND (black)", "gnd")),
         ("Put 4.7 kΩ from DQ to VDD. Without it nothing is found.",
          "Several can share the same three wires."), library="DallasTemperature and OneWire"),
    Part("HX711", r"(?:hx-?711|load ?cell(?: amplifier)?)(?: (?:amplifier|module))?",
         (("VCC", "logic"), ("DT", "digital"), ("SCK", "digital"), ("GND", "gnd")),
         ("Load cell, usual colours: red to E+, black to E-, white to A-, green to A+. If the "
          "value falls under load, swap A+ and A-.",), library="HX711 by Bogdan Necula",
         test="hx711"),
    Part("microSD module", r"(?:micro ?)?sd(?: ?card)?(?: (?:module|reader|slot))?",
         (("VCC", "five"), ("CS", "cs"), ("SCK", "sck"), ("MOSI", "mosi"), ("MISO", "miso"),
          ("GND", "gnd")),
         ("5 V is for modules with a regulator, the small chip with 3 legs. One without any chip "
          "takes only 3.3 V.", "Format the card as FAT32."), library="SD, comes with the IDE"),
    Part("RC522 card reader", r"(?:mf)?rc-?522(?: (?:rfid|reader|module))*"
         r"|rfid(?: (?:reader|module))?",
         (("3.3V", "low"), ("SDA (SS)", "cs"), ("SCK", "sck"), ("MOSI", "mosi"),
          ("MISO", "miso"), ("RST", "digital"), ("GND", "gnd")),
         ("5 V destroys it. The pin called SDA is the chip select here.",),
         at_five=("Its inputs are made for 3.3 V, so a level shifter is the clean way.",),
         library="MFRC522"),
    Part("nRF24L01", r"nrf ?24(?:l01)?\+?(?: (?:radio|module))?",
         (("VCC", "low"), ("CE", "digital"), ("CSN", "cs"), ("SCK", "sck"), ("MOSI", "mosi"),
          ("MISO", "miso"), ("GND", "gnd")),
         ("Solder 10 to 100 µF right across its VCC and GND. That cures most cases of it not "
          "working.", "5 V on VCC destroys it."), library="RF24"),
    Part("GPS module", r"(?:u-?blox )?(?:neo-?[678]m )?gps(?: (?:module|receiver))?|neo-?[678]m",
         (("VCC", "logic"), ("TX", "rx"), ("RX", "tx"), ("GND", "gnd")),
         ("TX goes to RX and RX to TX. It talks at 9600 baud.",
          "The first fix takes minutes and needs open sky."),
         at_five=("Its RX is made for 3.3 V. Leave it open if you only read positions.",),
         library="TinyGPSPlus", test="serial"),
    Part("HC-05", r"hc-?0[56](?: (?:bluetooth|module))*|bluetooth module",
         (("VCC", "five"), ("TXD", "rx"), ("RXD", "to3"), ("GND", "gnd")),
         ("It talks at 9600 baud, and its code is mostly 1234.",), library="none needed",
         test="serial"),
    Part("L298N", r"l298n?(?: (?:motor )?(?:driver|module|bridge))?",
         (("ENA", "pwm"), ("IN1", "digital"), ("IN2", "digital"),
          ("12V", "plus of the motor supply"), ("GND", "gnd"),
          ("OUT1 and OUT2", "the motor")),
         ("Pull the jumper off ENA first.", "It loses about 2 V as heat. A TB6612 or DRV8871 "
          "loses far less.", SUPPLY), library="none needed"),
    Part("TB6612", r"tb6612(?:fng)?(?: (?:motor )?(?:driver|module))?",
         (("VM", "plus of the motor supply, up to 13.5 V"), ("VCC", "logic"), ("STBY", "logic"),
          ("PWMA", "pwm"), ("AIN1", "digital"), ("AIN2", "digital"), ("GND", "gnd"),
          ("AO1 and AO2", "the motor")), (SUPPLY,), library="none needed"),
    Part("DRV8825", r"drv-?8825(?: (?:stepper )?(?:motor )?(?:driver|module))?",
         (("VMOT", "plus of the motor supply, 8.2 to 45 V"), ("STEP", "digital"),
          ("DIR", "digital"), ("SLP and RST", "logic"), ("Both GND", "gnd"),
          ("A1 and A2", "one coil of the motor"), ("B1 and B2", "the other coil")),
         ("Put 100 µF across VMOT and GND, close to the driver.",
          "Set the current before you connect the motor: volts at the small screw = half the "
          "amps per coil."), library="none needed, or AccelStepper",
         care="Never plug or unplug the motor while it has power. That destroys the driver.",
         test="stepper"),
    Part("A4988", r"a4988(?: (?:stepper )?(?:motor )?(?:driver|module))?"
         r"|stepper(?: motor)?(?: driver)?|nema ?17",
         (("VMOT", "plus of the motor supply, 8 to 35 V"), ("VDD", "logic"), ("STEP", "digital"),
          ("DIR", "digital"), ("SLP and RST", "each other"), ("Both GND", "gnd"),
          ("1A and 1B", "one coil of the motor"), ("2A and 2B", "the other coil")),
         ("Put 100 µF across VMOT and GND, close to the driver.",
          "Set the current before you connect the motor. The print on its resistors decides: "
          "volts at the small screw = 8 x amps x R100 (0.1 Ω) or R050 (0.05 Ω)."),
         library="none needed, or AccelStepper",
         care="Never plug or unplug the motor while it has power. That destroys the driver.",
         test="stepper"),
    Part("relay module", r"relays?(?: (?:module|board))?",
         (("VCC", "five"), ("IN", "digital"), ("GND", "gnd"),
          ("COM and NO", "what it switches, in one of its two wires")),
         ("Most switch on when IN is low.",),
         at_low=("Some do not switch off with 3.3 V. Then use one made for 3.3 V.",),
         library="none needed",
         care="Mains voltage can kill. Have an electrician do and check that side."),
    Part("WS2812 strip", r"(?:ws281[125]b?|neo ?pixels?|addressable)(?: (?:led|rgb))?"
         r"(?: (?:strip|ring|leds?))?|(?:rgb )?led strip",
         (("DIN", "digital330"), ("5V", "its own 5 V supply"), ("GND", "gnd")),
         ("Allow 60 mA for each LED at full white.", "Put 1000 µF across its supply. " + SUPPLY),
         at_low=("If it flickers, the 3.3 V signal is too low: put a 74AHCT125 in between.",),
         library="Adafruit NeoPixel or FastLED"),
    Part("PIR sensor", r"(?:hc-?sr ?501|pir)(?: (?:motion )?(?:sensor|module))?"
         r"|motion (?:sensor|detector)",
         (("VCC", "five"), ("OUT", "digital"), ("GND", "gnd")),
         ("Its output is 3.3 V, safe for every board.", "It needs a minute to settle."),
         library="none needed", test="input"),
    Part("IR receiver", r"(?:vs ?1838b?|tsop ?\d+|(?:ir|infrared) (?:receiver|remote|sensor))"
         r"(?: (?:receiver|sensor))?",
         (("OUT", "digital"), ("GND", "gnd"), ("VS", "logic")),
         ("The order of its three legs differs. Check its datasheet.",), library="IRremote"),
    Part("MAX6675", r"max ?6675(?: (?:thermocouple )?(?:module|amplifier))?",
         (("VCC", "logic"), ("SO", "miso"), ("CS", "cs"), ("SCK", "sck"), ("GND", "gnd")),
         ("Type K, 0 to 1024 °C. If the value falls when it gets hot, swap the two wires.",),
         library="MAX6675 by Adafruit"),
    Part("MAX31855", r"max ?31855(?: (?:thermocouple )?(?:module|amplifier))?|thermocouple",
         (("VCC", "low"), ("DO", "miso"), ("CS", "cs"), ("CLK", "sck"), ("GND", "gnd")),
         ("If the value falls when it gets hot, swap the two wires.",),
         library="Adafruit MAX31855"),
    Part("MAX7219", r"max ?7219(?: (?:display|matrix|module))?|(?:led )?dot matrix(?: display)?",
         (("VCC", "five"), ("DIN", "mosi"), ("CS", "cs"), ("CLK", "sck"), ("GND", "gnd")),
         library="MD_MAX72XX or LedControl"),
    Part("ILI9341 display", r"ili ?9341(?: (?:tft|display|screen))*|(?:spi )?tft(?: (?:display"
         r"|screen))?",
         (("VCC", "low"), ("CS", "cs"), ("RESET", "digital"), ("DC", "digital"),
          ("MOSI", "mosi"), ("SCK", "sck"), ("LED", "low"), ("GND", "gnd")),
         at_five=("Its inputs are made for 3.3 V: put 10 kΩ or a level shifter into each line.",),
         library="Adafruit ILI9341, or TFT_eSPI on an ESP32"),
    Part("RS-485 module", r"(?:max ?485|rs-?485)(?: (?:module|converter))?",
         (("VCC", "five"), ("RO", "rx5"), ("DI", "tx"), ("DE and RE", "digital"),
          ("A and B", "A and B of the other side"), ("GND", "gnd")),
         ("120 Ω between A and B at both ends of a long cable.",), library="none needed"),
    Part("rotary encoder", r"(?:ky-?040|rotary encoder|encoder)(?: module)?",
         (("CLK", "digital"), ("DT", "digital"), ("SW", "digital"), ("+", "logic"),
          ("GND", "gnd")), library="Encoder, or ESP32Encoder on an ESP32"),
    Part("touch sensor", r"ttp ?223(?: (?:touch )?(?:sensor|module))?|touch (?:sensor|button)",
         (("VCC", "logic"), ("I/O", "digital"), ("GND", "gnd")), library="none needed",
         test="input"),
    Part("ACS712 current sensor", r"acs ?712(?: (?:current )?(?:sensor|module))?"
         r"|current sensor",
         (("VCC", "five"), ("OUT", "analog5"), ("GND", "gnd"),
          ("The two screws", "one wire of what you measure")),
         ("It gives 2.5 V at no current, then 185, 100 or 66 mV for each amp, for the 5, 20 and "
          "30 A type.",), library="none needed", care="High currents make screws hot. Tighten "
         "them, and have mains wiring done by an electrician."),
    Part("gas sensor", r"mq-?\d+(?: (?:gas )?sensor)?|gas sensor",
         (("VCC", "five"), ("AO", "analog5"), ("GND", "gnd")),
         ("Its heater takes about 150 mA. It is steady after some minutes, and better after a day.",
          "It shows a change. It is no safety alarm."), library="none needed"),
    Part("soil moisture sensor", r"(?:capacitive )?(?:soil )?moisture(?: sensor)?|soil sensor",
         (("VCC", "logic"), ("AOUT", "analog"), ("GND", "gnd")),
         ("Note what it shows dry and in water: those are 0 and 100 percent.",),
         library="none needed", test="analog"),
    Part("potentiometer", r"potentiometers?|pots?|joystick",
         (("One outer leg", "logic"), ("Middle leg", "analog"), ("Other outer leg", "gnd")),
         ("5 to 50 kΩ is right.",), library="none needed", test="analog"),
    Part("light sensor (LDR)", r"ldrs?|photo ?resistors?|light dependent resistor",
         (("One leg", "logic"), ("Other leg", "analog"),
          ("10 kΩ resistor", "gnd")),
         ("The resistor goes from the analog pin to GND. More light gives a higher value.",),
         library="none needed", test="analog"),
    Part("thermistor", r"thermistors?|ntc(?: \w+)?",
         (("One leg", "logic"), ("Other leg", "analog"), ("Resistor", "gnd")),
         ("The resistor goes from the analog pin to GND and has the value of the thermistor at "
          "25 °C, mostly 10 kΩ or 100 kΩ.",), library="none needed", test="analog"),
    Part("button", r"(?:push )?buttons?|(?:limit |micro ?)?switch|end ?stop",
         (("One side", "digital"), ("Other side", "gnd")),
         ("Use INPUT_PULLUP: then no resistor is needed, and pressed is LOW.",
          "One with 4 legs: take two that are diagonal."), library="none needed", test="button"),
    Part("LED", r"leds?",
         (("Long leg", "digital330"), ("Short leg", "gnd")),
         ("A white or blue one is dim at 3.3 V.",), library="none needed", test="blink"),
    Part("buzzer", r"(?:passive |active |piezo )?buzzers?|piezo",
         (("Plus", "pwm"), ("Minus", "gnd")),
         ("An active one beeps by itself. A passive one needs tone().",
          "If it takes more than 15 mA, put a transistor in between."), library="none needed"),
]


@cache
def parts() -> list[tuple[re.Pattern, Part]]:
    """All parts, those with long names first: "servo driver" is not a servo."""
    out = list(PARTS)
    for name, addresses in tables.I2C.items():
        first, second = [*addresses.split(), ""][:2]
        codes = [w for w in name.split() if re.search(r"\d", w)]
        code = codes[-1] if codes else name
        called = code.lower()
        letters = re.match(r"[a-z]+", called)
        words = re.escape(called[:letters.end()]) + "[- ]?" + re.escape(called[letters.end():])
        words += r"(?: (?:sensor|module|display|oled|imu|chip|board|backpack|gyro(?:scope)?"
        words += r"|accelerometer|lcd|screen))*"
        if other := OTHER_NAMES.get(name):
            words += f"|{other}"
        notes = [f"Its address is {first}"
                 + (f", or {second} with {CHOOSES[code]} at 3.3 V." if code in CHOOSES else
                    f", on some modules {second}." if second else ".")]
        pins, low, care = I2C_PINS, (), ""
        five = ("Give it 5 V only if the module has its own regulator.",)
        if "LCD" in name or code == "DS1307":
            pins = (("VCC", "five"), *I2C_PINS[1:])
            low = ("Its pull-ups go to 5 V, and the pins of this board take 3.3 V. Put a level "
                   "shifter into SDA and SCL.",)
            five = ()
        if "LCD" in name:
            notes.append("Turn the small blue screw on its back until you see the letters.")
        if code == "PCA9685":
            pins = (("VCC", "logic"), *I2C_PINS[1:], ("V+", "its own 5 to 6 V supply"))
            notes.append(SUPPLY)
            five = ()
        if code == "ADXL345":
            pins = (*I2C_PINS, ("CS", "low"))
        if code == "SSD1306":
            notes.append("The larger 1.3 inch ones mostly have an SH1106 and need another library.")
        out.append(Part(name if "LCD" not in name else "LCD with I2C backpack", words, pins,
                        tuple(notes), low, five, LIBRARIES.get(name, ""), care, "i2c"))
    both = [(p, re.compile(rf"(?<![\w-])(?:{p.words})(?![\w-])")) for p in out]
    return [(pattern, part) for part, pattern in both]


@dataclass
class Wire:
    part: str
    pin: str
    to: str
    by: str = ""  # what goes in between
    kind: str = ""  # power, ground, signal or note


@dataclass
class Wiring:
    board: Board
    parts: list[Part]
    wires: list[Wire] = field(default_factory=list)
    addresses: dict[str, str] = field(default_factory=dict)
    used: list[str] = field(default_factory=list)

    def __post_init__(self):
        shared = {p for part in self.parts for _, p in part.pins if p in (
            "sda", "scl", "mosi", "miso", "sck", "rx", "tx")}
        shared |= {"rx" for part in self.parts for _, p in part.pins if p == "rx5"}
        shared |= {"tx" for part in self.parts for _, p in part.pins if p == "to3"}
        self.used = [getattr(self.board, p) for p in shared]
        if len([p for p in self.parts if any(to in ("rx", "rx5") for _, to in p.pins)]) > 1:
            raise NoRoom("Only one part can use the serial port. The others need their own.")
        for part in self.parts:
            for pin, needs in part.pins:
                self.wires.append(self._where(part, pin, needs))
        self._share_the_bus()

    @property
    def name(self) -> str:
        names = list(dict.fromkeys(p.name for p in self.parts))
        return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))

    def _take(self, kind: str) -> str:
        options = [*getattr(self.board, kind), *(self.board.digital if kind == "pwm" else ())]
        for pin in options:
            if pin not in self.used:
                self.used.append(pin)
                return pin
        raise NoRoom(f"The {self.board.name} has not enough free pins for all of that.")

    def _where(self, part: Part, pin: str, needs: str) -> Wire:
        b, five = self.board, self.board.volts == 5
        halved = f"through 1 kΩ, and 2 kΩ from that {'pin' if not five else 'RXD'} to GND"
        if needs in ("low", "five", "logic"):
            return Wire(part.name, pin, getattr(b, needs), kind="power")
        if needs == "gnd":
            return Wire(part.name, pin, "GND", kind="ground")
        if needs in ("sda", "scl", "mosi", "miso", "sck", "rx", "tx"):
            return Wire(part.name, pin, getattr(b, needs), kind="signal")
        if needs == "cs":
            at = b.cs if b.cs not in self.used else self._take("digital")
            self.used.append(at)
            return Wire(part.name, pin, at, kind="signal")
        if needs in ("digital", "pwm", "analog"):
            return Wire(part.name, pin, self._take(needs), kind="signal")
        if needs == "digital330":
            return Wire(part.name, pin, self._take("digital"), "through 330 Ω", "signal")
        if needs == "from5":  # it puts out 5 V, which a 3.3 V pin does not take
            return Wire(part.name, pin, self._take("digital"), "" if five else halved, "signal")
        if needs == "analog5":
            return Wire(part.name, pin, self._take("analog"), "" if five else
                        "through 10 kΩ, and 20 kΩ from that pin to GND", "signal")
        if needs == "rx5":
            return Wire(part.name, pin, b.rx, "" if five else halved, "signal")
        if needs == "to3":  # it takes 3.3 V, and a 5 V board puts out more
            return Wire(part.name, pin, b.tx, halved if five else "", "signal")
        return Wire(part.name, pin, needs, kind="note")

    def _share_the_bus(self) -> None:
        """Two parts with the same address can't both be heard."""
        taking = [(part, tables.I2C.get(part.name) or tables.I2C["LCD backpack PCF8574"])
                  for part in self.parts if part.test == "i2c"]
        for part, known in sorted(taking, key=lambda t: len(t[1])):  # who has no choice is first
            free = [a for a in known.split() if a not in self.addresses.values()]
            if not free:
                raise NoRoom(f"The {part.name} and {self._at(known.split()[0])} both use "
                             f"{known.split()[0]}, so they can't share the two wires. Use a "
                             "TCA9548A multiplexer, or a second I2C port.")
            self.addresses[part.name] = free[0]

    def _at(self, address: str) -> str:
        return next(f"the {n}" for n, a in self.addresses.items() if a == address)

    def notes(self) -> list[str]:
        out, several = [], len(self.parts) > 1
        for part in self.parts:
            own = [*part.notes, *(part.at_five if self.board.volts == 5 else part.at_low)]
            out += [f"{part.name}: {note}" if several else note for note in own]
            if (at := self.addresses.get(part.name)) and at != tables.I2C.get(
                    part.name, at).split()[0]:
                out.append(f"Set the {part.name} to {at}, as another part here has its usual "
                           "address.")
        five = "five" in {needs for p in self.parts for _, needs in p.pins}
        if self.board.name in ("ESP32", "ESP8266", "Raspberry Pi Pico") and five:
            out.append(f"{self.board.five} has 5 V only while the USB cable is in.")
        return list(dict.fromkeys(out))

    def cares(self) -> list[str]:
        several = len(self.parts) > 1
        return [f"{p.name}: {p.care}" if several else p.care for p in self.parts if p.care]

    def told(self) -> str:
        lines = [f"{self.name} on the {self.board.name}:"]
        several = len(self.parts) > 1
        last = ""
        for wire in self.wires:
            if several and wire.part != last:
                lines.append(f"{wire.part}")
                last = wire.part
            lines.append(f"- {wire.pin} to {wire.to}" + (f", {wire.by}" if wire.by else ""))
        lines += self.cares()
        lines += self.notes()
        named = [f"{p.library} ({p.name})" if several else p.library for p in self.parts
                 if p.library and not p.library.startswith("none")]
        if named:
            lines.append(f"Library: {', '.join(named)}.")
        more = "Say \"draw it\" for a picture"
        more += (", or \"write the test sketch\"." if any(p.test for p in self.parts) else ".")
        return "\n".join([*lines, more])


# Understanding

ASKED = re.compile(r"\b(?:connect(?:ed|ing|ions?|s)?|wir(?:e|es|ed|ing)|hook(?:ed|ing)?|attach(?:ed"
                   r"|ing)?|interface|pins? go|goes? where)\b")
SKETCH = re.compile(r"\b(?:test|example|starter|sample|simple) (?:arduino )?(?:sketch|code|program"
                    r"|firmware)\b|\b(?:write|make|create|give me|generate)\b.*\b(?:sketch|code"
                    r"|firmware|program)\b")
DRAW = re.compile(r"\b(?:draw|diagram|picture|schematic|drawing|sketch out)\b")
SMALL = set("""how do does did i you we can could should would to a an the my this that it them its
    up with and on in into for from of at is are be please show me tell give draw make write create
    what which where pins pin go goes connect connected connecting connection connections connects
    wire wires wired wiring diagram picture drawing hook hooked hooking attach attached interface
    board module sensor correctly properly right way using use together both between need needed
    sketch code program test example starter sample simple arduino generate firmware read reads
    reading run runs work works working try see if now then will supply power cable breadboard
    schematic one some new usb also as well plus""".split())


def find(text: str) -> tuple[list[Part], Board | None] | None:
    """The parts and the board that are meant, or None if a word is left that is not known."""
    rest, board, found = f" {text} ", None, []
    for pattern, part in sorted(parts(), key=lambda p: -len(m[0]) if (
            m := p[0].search(rest)) else 1):
        if m := pattern.search(rest):
            found.append((m.start(), part))
            rest = rest[:m.start()] + " " * len(m[0]) + rest[m.end():]
    if len(re.findall(r"[a-z]", rest)) and (m := BOARD.search(rest)):
        named = next(b for words, b in BOARDS.items() if re.fullmatch(words, m[0]))
        rest = rest[:m.start()] + " " * len(m[0]) + rest[m.end():]
        board = named
    left = {w.strip("'").removesuffix("'s") for w in re.findall(r"[^\s,.?!;:]+", rest)}
    if left - SMALL:
        return None
    return [part for _, part in sorted(found, key=lambda f: f[0])], board


# The picture

COLOURS = ("#2a78d6", "#e8912d", "#3d9a50", "#8a5bc7", "#c2407e", "#1b9aaa", "#8a6d3b", "#5b6b7b")
SHOWN = {"power": "#d23c36", "ground": "#222222", "note": "#9a9a9a"}


def draw(wiring: Wiring, path: Path) -> Path:
    """One straight line for each wire, so nothing crosses and it can be ticked off."""
    from PIL import Image, ImageDraw

    from .graphs import INK, PAPER, SOFT, font
    names, small, big = font(26), font(21), font(32, True)
    row, top, gap = 58, 130, 34
    groups = [[w for w in wiring.wires if w.part == p.name] for p in wiring.parts]
    high = top + sum(len(g) * row + 56 + gap for g in groups) + 30
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    def long(text: str, with_font) -> float:
        return probe.textlength(text, font=with_font)
    left = 60 + int(max(long(w.pin, names) for w in wiring.wires)) + 60
    left = max(left, 60 + int(max(long(p.name, big) for p in wiring.parts)) + 40)
    middle = max([360, *(int(long(w.by, small)) + 60 for w in wiring.wires)])
    right = max(int(max(long(w.to, names) for w in wiring.wires)) + 80,
                int(long(wiring.board.name, big)) + 60)
    wide = left + middle + right + 40
    image = Image.new("RGB", (wide, high), PAPER)
    pen = ImageDraw.Draw(image)
    pen.text((40, 30), wiring.name, INK, font=big)
    title = left + middle
    pen.rounded_rectangle((title, 26, wide - 40, high - 30), 14, outline=INK, width=2)
    pen.text((title + 24, 42), wiring.board.name, INK, font=big)
    y, signals = top, 0
    for part, wires in zip(wiring.parts, groups, strict=True):
        pen.rounded_rectangle((40, y - 14, left, y + 44 + len(wires) * row), 14, outline=INK,
                              width=2)
        pen.text((60, y), part.name, INK, font=big)
        y += 56
        for wire in wires:
            colour = SHOWN.get(wire.kind) or COLOURS[signals % len(COLOURS)]
            signals += wire.kind == "signal"
            line = y + 16
            pen.text((60, y), wire.pin, INK, font=names)
            if wire.kind == "note":
                pen.text((left + 24, y + 3), wire.to, SOFT, font=small)
            else:
                pen.line((left, line, title, line), colour, 5)
                for x in (left, title):
                    pen.ellipse((x - 8, line - 8, x + 8, line + 8), colour)
                pen.text((title + 28, y), wire.to, INK, font=names)
                if wire.by:
                    pen.text((left + 24, y - 14), wire.by, SOFT, font=small)
            y += row
        y += gap
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path

