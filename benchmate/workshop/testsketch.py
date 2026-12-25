"""Writes the sketch that tries out a wiring: it says on the serial port whether each part answers
and what it measures. Only what comes with the board is used, so it compiles without a library.
Register numbers and sums are from the datasheets of the parts."""

from __future__ import annotations

import re

from .wiring import Wiring

# Where a part keeps the number of its own kind, and what that is
WHO = {"MPU6050": (0x75, 0x68), "MPU9250": (0x75, 0x71), "ICM20948": (0x00, 0xEA),
       "BME280": (0xD0, 0x60), "BMP280": (0xD0, 0x58), "BMP180": (0xD0, 0x55),
       "BMP388": (0x00, 0x50), "BNO055": (0x00, 0xA0), "ADXL345": (0x00, 0xE5),
       "LIS3DH": (0x0F, 0x33), "LSM6DS3": (0x0F, 0x69), "APDS9960": (0x92, 0xAB),
       "VL53L0X": (0xC0, 0xEE), "HMC5883L": (0x0A, 0x48), "MAX30102": (0xFF, 0x15),
       "CCS811": (0x20, 0x81), "TCS34725": (0x92, 0x44), "TSL2591": (0xB2, 0x50)}
# What is often sold under another name
OFTEN = {"MPU6050": ((0x70, "an MPU6500"), (0x71, "an MPU9250")),
         "MPU9250": ((0x70, "an MPU6500, without a compass"), (0x73, "an MPU9255")),
         "BME280": ((0x58, "a BMP280, without humidity"),),
         "BMP280": ((0x60, "a BME280, which measures humidity too"),)}
HELPERS = """
// Asks an I2C part for some bytes, beginning at a register. -1: it has no registers.
bool fetch(int address, int reg, byte *into, int count) {
  Wire.beginTransmission(address);
  if (reg >= 0) Wire.write((byte)reg);
  if (Wire.endTransmission() != 0) return false;
  if ((int)Wire.requestFrom(address, count) != count) return false;
  for (int i = 0; i < count; i++) into[i] = Wire.read();
  return true;
}

void tell(int address, int first, int second = -1, int third = -1) {
  Wire.beginTransmission(address);
  Wire.write((byte)first);
  if (second >= 0) Wire.write((byte)second);
  if (third >= 0) Wire.write((byte)third);
  Wire.endTransmission();
}

int pair(byte *from) {  // two bytes as a number that can be below zero
  return (int16_t)((from[0] << 8) | from[1]);
}

void lookAround() {
  Serial.println(F("On the I2C wires:"));
  int found = 0;
  for (int address = 8; address < 120; address++) {
    Wire.beginTransmission(address);
    if (Wire.endTransmission() == 0) {
      Serial.print(F("  0x"));
      Serial.println(address, HEX);
      found++;
    }
  }
  if (!found) Serial.println(F("  nothing. Check VCC, GND, and if SDA and SCL are swapped."));
}
"""
# For each I2C part with simple sums: what starts it, and what reads and prints
READS = {
    "MPU6050": ("tell({at}, 0x6B, 0);", """
  byte b[14];
  if (!fetch({at}, 0x3B, b, 14)) return;
  Serial.print(F("  acceleration in g: "));
  for (int i = 0; i < 3; i++) {{ Serial.print(pair(b + 2 * i) / 16384.0); Serial.print(' '); }}
  Serial.print(F("  turning in degrees/s: "));
  for (int i = 4; i < 7; i++) {{ Serial.print(pair(b + 2 * i) / 131.0); Serial.print(' '); }}
  Serial.println();"""),
    "BH1750": ("tell({at}, 0x10);", """
  byte b[2];
  delay(200);
  if (!fetch({at}, -1, b, 2)) return;
  Serial.print(((b[0] << 8 | b[1]) & 0xFFFF) / 1.2);
  Serial.println(F(" lux"));"""),
    "SHT31": ("", """
  byte b[6];
  tell({at}, 0x24, 0x00);
  delay(20);
  if (!fetch({at}, -1, b, 6)) return;
  Serial.print(-45 + 175.0 * (uint16_t)(b[0] << 8 | b[1]) / 65535);
  Serial.print(F(" C  "));
  Serial.print(100.0 * (uint16_t)(b[3] << 8 | b[4]) / 65535);
  Serial.println(F(" % humidity"));"""),
    "AHT20": ("tell({at}, 0xBE, 0x08, 0x00);", """
  byte b[6];
  tell({at}, 0xAC, 0x33, 0x00);
  delay(100);
  if (!fetch({at}, -1, b, 6)) return;
  Serial.print(((uint32_t)(b[3] & 15) << 16 | (uint32_t)b[4] << 8 | b[5]) * 200.0 / 1048576 - 50);
  Serial.print(F(" C  "));
  Serial.print(((uint32_t)b[1] << 12 | (uint32_t)b[2] << 4 | b[3] >> 4) * 100.0 / 1048576);
  Serial.println(F(" % humidity"));"""),
    "AS5600": ("", """
  byte b[2];
  if (!fetch({at}, 0x0C, b, 2)) return;
  Serial.print((pair(b) & 0x0FFF) * 360.0 / 4096);
  Serial.println(F(" degrees"));"""),
    "INA219": ("", """
  byte b[2];
  if (!fetch({at}, 0x02, b, 2)) return;
  Serial.print((((uint16_t)pair(b)) >> 3) * 0.004);
  Serial.print(F(" V  "));
  if (!fetch({at}, 0x01, b, 2)) return;
  Serial.print(pair(b) * 0.1);  // with the 0.1 ohm resistor of the usual module
  Serial.println(F(" mA"));"""),
    "DS3231": ("", """
  byte b[2];
  if (!fetch({at}, 0x11, b, 2)) return;
  Serial.print(b[0] + (b[1] >> 6) * 0.25);
  Serial.print(F(" C, seconds: "));
  if (!fetch({at}, 0x00, b, 1)) return;
  Serial.println((b[0] >> 4) * 10 + (b[0] & 15));"""),
}


def _said(text: str) -> str:
    return f'Serial.println(F("{text}"));'


def _code(pin: str) -> str:
    """GP14 is 14 in a sketch. D5 and A0 have names there."""
    return pin.removeprefix("GP")


def write(wiring: Wiring) -> str:
    """The sketch, or "" if none of the parts has one."""
    tops, setups, loops, functions, bus = [], [], [], [], False
    for number, part in enumerate((p for p in wiring.parts if p.test), 1):
        pins = [_code(w.to) for w in wiring.wires if w.part == part.name and w.kind == "signal"]
        short = re.sub(r"\W+", "", part.name.split("(")[0].title())
        make = MAKERS[part.test]
        top, setup, loop, more = make(wiring, part, pins, short, number)
        tops.append(top)
        setups.append(setup)
        loops.append(loop)
        functions.append(more)
        bus = bus or part.test == "i2c"
    if not setups:
        return ""
    wires = [f"//   {w.part}: {w.pin} to {w.to}" + (f", {w.by}" if w.by else "")
             for w in wiring.wires]
    begin = ["  Serial.begin(115200);", "  delay(1500);"]
    if bus:
        esp = wiring.board.kind in ("esp32", "esp8266")
        begin += [f"  Wire.begin({_code(wiring.board.sda)}, {_code(wiring.board.scl)});" if esp
                  else "  Wire.begin();", "  lookAround();"]
    head = [f"// Tries {wiring.name} on the {wiring.board.name}.",
            "// Open the serial monitor at 115200 baud.",
            *wires, *(f"// {care}" for care in wiring.cares()), ""]
    if bus:
        head.append("#include <Wire.h>")
    out = [*head, *filter(None, tops), HELPERS if bus else "", *filter(None, functions),
           "void setup() {", *begin, *filter(None, setups), "}", "", "void loop() {",
           *filter(None, loops), "  delay(500);", "}", ""]
    text = "\n".join(out).replace("µ", "u").replace("Ω", "ohm")
    return re.sub(r"\n{3,}", "\n\n", text)


def _i2c(wiring, part, pins, short, number):
    at, code = wiring.addresses[part.name], part.name.split()[0]
    top = f"const int {short.upper()} = {at};"
    who = WHO.get(code)
    first = [f'  Serial.print(F("{part.name}: "));']
    if who:
        first += ["  {", "  byte id = 0;",
                  f"  if (!fetch({short.upper()}, 0x{who[0]:02X}, &id, 1)) "
                  + _said(f"does not answer at {at}"),
                  f"  else if (id == 0x{who[1]:02X}) " + _said("answers, and it is one"),
                  *(f"  else if (id == 0x{n:02X}) " + _said(f"answers, but it is {what}")
                    for n, what in OFTEN.get(code, ())),
                  "  else {", '    Serial.print(F("answers, with the unexpected number 0x"));',
                  "    Serial.println(id, HEX);", "  }", "  }"]
    else:
        first += [f"  Wire.beginTransmission({short.upper()});",
                  "  if (Wire.endTransmission() == 0) " + _said("answers"),
                  "  else " + _said(f"does not answer at {at}")]
    start, read = READS.get(code, ("", ""))
    if start:
        first.append("  " + start.format(at=short.upper()))
    more = f"void read{short}() {{{read.format(at=short.upper())}\n}}\n" if read else ""
    return top, "\n".join(first), f"  read{short}();" if read else "", more


def _ultrasonic(wiring, part, pins, short, number):
    return (f"const int TRIG = {pins[0]}, ECHO = {pins[1]};",
            "  pinMode(TRIG, OUTPUT);\n  pinMode(ECHO, INPUT);", "  readDistance();", """
void readDistance() {
  digitalWrite(TRIG, LOW);
  delayMicroseconds(3);
  digitalWrite(TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG, LOW);
  unsigned long time = pulseIn(ECHO, HIGH, 30000UL);  // there and back, in microseconds
  if (time == 0) {
    Serial.println(F("HC-SR04: no echo. Nothing within 4 m, or TRIG and ECHO are swapped."));
    return;
  }
  Serial.print(F("HC-SR04: "));
  Serial.print(time / 58.3);
  Serial.println(F(" cm"));
}
""")


def _servo(wiring, part, pins, short, number):
    return (f"const int SERVO = {pins[0]};", "  pinMode(SERVO, OUTPUT);",
            '  Serial.println(F("servo: a little to one side"));\n  turnTo(1300);\n'
            '  Serial.println(F("servo: a little to the other side"));\n  turnTo(1700);', """
void turnTo(int micros_) {  // 1000 to 2000 are the ends of most servos
  for (int i = 0; i < 50; i++) {  // one second
    digitalWrite(SERVO, HIGH);
    delayMicroseconds(micros_);
    digitalWrite(SERVO, LOW);
    delay(18);
  }
}
""")


def _stepper(wiring, part, pins, short, number):
    return (f"const int STEP_PIN = {pins[0]}, DIR_PIN = {pins[1]};",
            "  pinMode(STEP_PIN, OUTPUT);\n  pinMode(DIR_PIN, OUTPUT);",
            '  Serial.println(F("stepper: one turn"));\n  turn(HIGH);\n'
            '  Serial.println(F("stepper: one turn back"));\n  turn(LOW);', """
void turn(int way) {
  digitalWrite(DIR_PIN, way);
  delay(5);
  for (int i = 0; i < 200; i++) {  // 1.8 degrees each, without microsteps
    digitalWrite(STEP_PIN, HIGH);
    delayMicroseconds(5);
    digitalWrite(STEP_PIN, LOW);
    delay(5);
  }
}
""")


def _hx711(wiring, part, pins, short, number):
    return (f"const int DT_PIN = {pins[0]}, SCK_PIN = {pins[1]};\nlong emptyValue = 0;",
            "  pinMode(SCK_PIN, OUTPUT);\n  digitalWrite(SCK_PIN, LOW);\n  pinMode(DT_PIN, "
            "INPUT);\n  emptyValue = readLoad();", """  {
  long now = readLoad();
  Serial.print(F("HX711: "));
  Serial.print(now);
  Serial.print(F("  since the start: "));
  Serial.println(now - emptyValue);  // divide by its value for 1 g to get grams
  }""", """
long readLoad() {
  unsigned long began = millis();
  while (digitalRead(DT_PIN) == HIGH) {  // low when a value is ready
    if (millis() - began > 1000) {
      Serial.println(F("HX711: does not answer. Check DT and SCK."));
      return 0;
    }
    delay(1);
  }
  unsigned long value = 0;
  noInterrupts();
  for (int i = 0; i < 25; i++) {  // 24 bits, and one more for a gain of 128
    digitalWrite(SCK_PIN, HIGH);
    delayMicroseconds(1);
    if (i < 24) value = value << 1 | (digitalRead(DT_PIN) == HIGH);
    digitalWrite(SCK_PIN, LOW);
    delayMicroseconds(1);
  }
  interrupts();
  if (value & 0x800000UL) return (long)value - 0x1000000L;  // below zero
  return (long)value;
}
""")


def _analog(wiring, part, pins, short, number):
    name = f"{short.upper()}_PIN"
    return (f"const int {name} = {pins[0]};", "", f"""  Serial.print(F("{part.name}: "));
  Serial.print(100.0 * analogRead({name}) / {wiring.board.most});
  Serial.println(F(" %"));""", "")


def _input(wiring, part, pins, short, number):
    name = f"{short.upper()}_PIN"
    return (f"const int {name} = {pins[0]};", f"  pinMode({name}, INPUT);",
            f'  Serial.println(digitalRead({name}) == HIGH ? F("{part.name}: yes") : '
            f'F("{part.name}: no"));', "")


def _button(wiring, part, pins, short, number):
    return (f"const int BUTTON = {pins[0]};", "  pinMode(BUTTON, INPUT_PULLUP);",
            '  Serial.println(digitalRead(BUTTON) == LOW ? F("button: pressed") : '
            'F("button: not pressed"));', "")


def _blink(wiring, part, pins, short, number):
    return (f"const int LIGHT = {pins[0]};", "  pinMode(LIGHT, OUTPUT);",
            "  digitalWrite(LIGHT, HIGH);\n  delay(500);\n  digitalWrite(LIGHT, LOW);\n"
            '  Serial.println(F("LED: on for half a second"));', "")


def _serial(wiring, part, pins, short, number):
    board = wiring.board
    rx, tx = _code(board.rx), _code(board.tx)
    top, port, begin = "", "Serial1", "  Serial1.begin(9600);"
    if board.kind == "esp32":
        begin = f"  Serial1.begin(9600, SERIAL_8N1, {rx}, {tx});"
    elif board.kind in ("avr", "esp8266"):
        top, port = f"#include <SoftwareSerial.h>\nSoftwareSerial module({rx}, {tx});", "module"
        begin = "  module.begin(9600);"
    what = '  Serial.println(F("What it says appears below, as it is:"));'
    return (top, f"{begin}\n{what}", f"""  unsigned long began = millis();
  while (millis() - began < 2000) {{
    if ({port}.available()) Serial.write({port}.read());
    if (Serial.available()) {port}.write(Serial.read());
  }}""", "")


MAKERS = {"i2c": _i2c, "ultrasonic": _ultrasonic, "servo": _servo, "stepper": _stepper,
          "hx711": _hx711, "analog": _analog, "input": _input, "button": _button,
          "blink": _blink, "serial": _serial}
