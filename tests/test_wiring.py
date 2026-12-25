"""Parts on boards: every pin once, nothing that harms a 3.3 V board, and sketches that compile."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from benchmate.workshop import testsketch, wiring
from benchmate.workshop.spoken import normal
from benchmate.workshop.wiring import NoRoom, Wiring

HEADERS = Path(__file__).parent / "files" / "arduino"
BOARDS = {b.name: b for b in wiring.BOARDS.values()}
PARTS = {p.name: p for _, p in wiring.parts()}


def plan(text, board="Arduino Uno"):
    parts, named = wiring.find(normal(text))
    return Wiring(named or BOARDS[board], parts)


def goes(wiring_):
    return {w.pin: w.to for w in wiring_.wires}


def test_a_sensor_on_an_esp32():
    done = plan("how do I connect an MPU6050 to an ESP32?")
    assert goes(done) == {"VCC": "3V3", "GND": "GND", "SDA": "21", "SCL": "22"}
    assert "0x68, or 0x69 with AD0 at 3.3 V" in done.told()
    assert goes(plan("wire up an MPU 6050 to the arduino nano"))["SDA"] == "A4"
    assert goes(plan("connect the mpu-6050 to a raspberry pi pico"))["SCL"] == "GP5"


@pytest.mark.parametrize("board", BOARDS.values(), ids=lambda b: b.name)
@pytest.mark.parametrize("part", PARTS.values(), ids=lambda p: p.name)
def test_each_part_fits_each_board(board, part):
    done = Wiring(board, [part])
    pins = [w.to for w in done.wires if w.kind == "signal"]
    assert len(pins) == len(set(pins)), "a pin is used twice"
    fives = {"from5", "rx5", "analog5"}
    for (pin, needs), wire in zip(part.pins, done.wires, strict=True):
        if needs in fives and board.volts < 5:
            assert "to GND" in wire.by, f"5 V from {pin} reaches a 3.3 V pin"
        if needs == "to3" and board.volts == 5:
            assert "to GND" in wire.by
        if needs == "low":
            assert wire.to == board.low
    # These pins keep the chip from starting, or belong to its memory
    never = {"ESP32": {str(n) for n in (0, 1, 2, 3, 6, 7, 8, 9, 10, 11, 12, 15)},
             "ESP32-S3": {"0", "3", "19", "20", "45", "46", *map(str, range(26, 38))},
             "ESP32-C3": {"2", *map(str, range(11, 20))}, "Arduino Uno": {"0", "1"},
             "Arduino Nano": {"0", "1"}, "Arduino Mega": {"0", "1"}}.get(board.name, set())
    assert not never & set(pins)
    if board.name == "ESP32" and any(k in ("digital", "pwm") for _, k in part.pins):
        for (_, needs), wire in zip(part.pins, done.wires, strict=True):
            assert needs not in ("digital", "pwm", "digital330") or int(wire.to) < 34


@pytest.mark.skipif(not shutil.which("g++"), reason="no compiler here")
@pytest.mark.parametrize("board", BOARDS.values(), ids=lambda b: b.name)
def test_every_test_sketch_compiles(board, tmp_path):
    files = []
    for part in PARTS.values():
        if part.test:
            files.append(tmp_path / f"{re.sub(r'[^A-Za-z0-9]', '_', part.name)}.cpp")
            files[-1].write_text('#include "Arduino.h"\n' + testsketch.write(
                Wiring(board, [part])), encoding="utf-8")
    several = [PARTS[n] for n in ("BME280", "MPU6050", "servo", "potentiometer")]
    files.append(tmp_path / "several.cpp")
    files[-1].write_text('#include "Arduino.h"\n' + testsketch.write(Wiring(board, several)),
                         encoding="utf-8")
    done = subprocess.run(["g++", "-fsyntax-only", "-Wall", "-Werror", "-I", str(HEADERS),
                           *map(str, files)], capture_output=True, text=True)
    assert len(files) > 30 and not done.returncode, done.stderr[:2000]


def test_parts_that_share_a_bus():
    done = plan("connect a DS3231 and an MPU6050 to the pico")
    assert done.addresses == {"DS3231": "0x68", "MPU6050": "0x69"}
    assert "Set the MPU6050 to 0x69" in done.told()
    assert "const int MPU6050 = 0x69;" in testsketch.write(done)
    with pytest.raises(NoRoom, match="both use 0x29"):
        plan("connect a VL53L0X and a VL53L1X to the ESP32")
    with pytest.raises(NoRoom, match="serial port"):
        plan("connect a GPS module and an HC-05 to the ESP32")
    two = plan("connect an RC522 and an SD card module to the uno")
    chosen = [w.to for w in two.wires if w.pin in ("CS", "SDA (SS)")]
    assert len(set(chosen)) == 2
    assert [w.to for w in two.wires if w.pin == "SCK"] == ["13", "13"]


def test_what_is_dangerous_is_said_first():
    for words, care in (("a relay", "Mains voltage can kill"), ("an ESC", "propellers off"),
                        ("an A4988", "destroys the driver")):
        lines = plan(f"how do I connect {words} to an ESP32").told().splitlines()
        first = next(i for i, line in enumerate(lines) if care in line)
        assert all(line.startswith("- ") for line in lines[1:first])


@pytest.mark.parametrize("text", [
    "connect to the wifi", "connect the bluetooth headphones", "connect my phone to the laptop",
    "how do I connect the MPU6050 to the ESP32 and send the data to my server",
    "hook up a servo to pin 9", "write a program that reads the MPU6050 and drives four motors"])
def test_what_is_left_to_the_ai(make_brain, text):
    assert make_brain().bench.find(text) is None


def test_from_the_wiring_to_the_sketch(make_brain, home, monkeypatch):
    brain = make_brain()
    monkeypatch.setattr(brain, "show_made", lambda path: "Here it is.")
    assert brain.bench.find("draw it") is None  # nothing was wired yet
    said = brain.run("how do I connect an HC-SR04 to an ESP32?")[1]
    assert "- ECHO to 26, through 1 kΩ, and 2 kΩ from that pin to GND" in said
    assert "Basis: the usual pins" in said
    brain.run("draw it")
    assert (home / "Benchmate" / "Wiring" / "HC-SR04 on ESP32.png").stat().st_size > 5000
    assert "Say \"compile it\"" in brain.run("write the test sketch")[1]
    sketch = home / "Arduino" / "HC_SR04_test" / "HC_SR04_test.ino"
    assert "const int TRIG = 25, ECHO = 26;" in sketch.read_text()
    kept = json.loads(brain.bench.sketches.read_text())
    assert kept == {str(sketch): "ESP32 Dev Module"}
    brain.run("write the test sketch")  # nothing is replaced
    assert (home / "Arduino" / "HC_SR04_test_2" / "HC_SR04_test_2.ino").exists()
    # The board of the last sketch is known from now on
    assert "SDA to 21" in brain.run("how do I connect an oled display")[1]
