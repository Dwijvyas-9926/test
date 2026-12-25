"""A board that crashes: heard, explained in plain words, and with the line if the program is known.

The logs are as the boards print them. The addresses are looked up in a program that is compiled
here, or by a stand-in where this machine has no compiler.
"""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import time

import pytest
from serial.tools.list_ports_common import ListPortInfo

from benchmate import serialport
from benchmate.workshop import asked, crashes, firmware, monitor

START = """ets Jul 29 2019 12:21:46

rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)
entry 0x400805e4
Starting
"""
NULL = """Reading sensor
Guru Meditation Error: Core  1 panic'ed (LoadProhibited). Exception was unhandled.

Core  1 register dump:
PC      : 0x400d1a2c  PS      : 0x00060830  A0      : 0x800d3f4c  A1      : 0x3ffb2270
EXCVADDR: 0x00000000  LBEG    : 0x40086165  LEND    : 0x40086175  LCOUNT  : 0xffffffff

Backtrace: 0x400d1a29:0x3ffb2270 0x400d3f49:0x3ffb2290 0x4008a3c6:0x3ffb22b0 |<-CORRUPTED

ELF file SHA256: 1a2b3c4d5

Rebooting...
ets Jul 29 2019 12:21:46

rst:0xc (SW_CPU_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)
Starting
"""


def test_a_crash_is_read_with_its_calls():
    crash = crashes.read((START + NULL).splitlines())
    assert "address that is not allowed" in crash.why and crash.null and crash.count == 1
    assert crash.places == [0x400d1a29, 0x400d3f49, 0x4008a3c6] and crash.program == "1a2b3c4d5"
    assert crashes.read((START + NULL * 4).splitlines()).count == 4
    assert crashes.read(START.splitlines()) is None


@pytest.mark.parametrize("log, why", [
    ("Brownout detector was triggered\n\nets Jul 29 2019\nrst:0xf (BROWNOUT_RST)", "voltage"),
    ("Guru Meditation Error: Core  0 panic'ed (Interrupt wdt timeout on CPU0).", "interrupt"),
    ("E (10273) task_wdt: Task watchdog got triggered. The following tasks did not reset the "
     "watchdog in time:\nE (10273) task_wdt:  - IDLE0 (CPU 0)", "stuck"),
    ("rst:0x8 (TG1WDT_SYS_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)", "stuck"),
    ("***ERROR*** A stack overflow in task loopTask has been detected.\nabort() was called at PC "
     "0x4008a1b2 on core 1\nBacktrace: 0x40083a01:0x3ffb1f50", "stack"),
    ("CORRUPT HEAP: Bad tail at 0x3ffb8a14. Expected 0xbaad5678 got 0x00000000\nassert failed: "
     "multi_heap_free multi_heap_poisoning.c:253 (head != NULL)", "overwritten"),
    ("assert failed: xQueueSemaphoreTake queue.c:1545 (( pxQueue ))", "queue or semaphore"),
    ("assert failed: tcp_alloc tcp.c:1851 (Required to lock)", "check in the program"),
    ("Guru Meditation Error: Core  1 panic'ed (IntegerDivideByZero).", "divided by zero"),
    ("Exception (28):\nepc1=0x40201234 epc2=0x00000000 excvaddr=0x00000000", "not allowed"),
    ("Soft WDT reset\n>>>stack>>>", "stuck"),
    ("E (31) flash_parts: partition 0 invalid magic number\nflash read err, 1000", "empty"),
    ("rst:0x1 (POWERON_RESET),boot:0x3 (DOWNLOAD_BOOT(UART0/UART1/SDIO_REI_REO_V2))\nwaiting for "
     "download", "waits for an upload"),
    ("++ MbedOS Fault Handler ++\n\nFaultType: HardFault", "not allowed")])
def test_what_a_crash_means(log, why):
    crash = crashes.read((START + log).splitlines())
    assert crash and why in crash.why and crash.steps


def test_a_riscv_board_and_an_esp8266_give_their_places():
    crash = crashes.read(["Guru Meditation Error: Core  0 panic'ed (Load access fault).",
                          "MEPC    : 0x42001234  RA      : 0x42005679  SP      : 0x3fc9a0b0",
                          "MTVAL   : 0x00000004"])
    assert crash.places == [0x42001234, 0x42005678] and crash.null
    crash = crashes.read(["Exception (28):", "epc1=0x40201234 epc2=0x0 excvaddr=0x00000000"])
    assert crash.places == [0x40201234] and crash.null


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("gcc")
                    or not shutil.which("addr2line"), reason="no compiler for ELF programs here")
def test_the_line_comes_out_of_a_real_program(tmp_path):
    code = tmp_path / "weather.ino.cpp"
    code.write_text('#line 1 "weather.ino"\nint read_sensor(int *at) {\n  int x = 1;\n  return *at '
                    '+ x;\n}\nint main() {\n  return read_sensor(0);\n}\n')
    elf = tmp_path / "weather.ino.elf"
    subprocess.run(["gcc", "-g", "-O0", "-no-pie", "-x", "c++", str(code), "-o", str(elf)],
                   check=True, cwd=tmp_path)
    names = subprocess.run(["nm", str(elf)], capture_output=True, text=True).stdout
    at = int(re.search(r"(\w+) T _Z11read_sensorPi", names)[1], 16)
    assert crashes.program(tmp_path) == elf
    frame, = crashes.where(elf, [at], crashes.finder(elf, []))
    (tmp_path / "weather.ino").write_text("#include <Wire.h>\nint counter;\n")
    (tmp_path / "sensor.ino").write_text("int read_sensor(int *at) {\n  int x = 1;\n")
    file = crashes.own_file(frame, tmp_path / "weather.ino")  # it is on the second tab
    assert (frame.function, file.name, frame.line) == ("read_sensor", "sensor.ino", 1)


@pytest.fixture
def port(monkeypatch):
    here = [ListPortInfo("COM5"), ListPortInfo("COM3")]
    here[0].description, here[0].vid = "CP2102 USB to UART (COM5)", 0x10C4
    here[1].description = "Bluetooth (COM3)"
    monkeypatch.setattr(serialport.list_ports, "comports", lambda: here)


class Wire:
    """A board on the other end of the cable."""

    def __init__(self, says=b""):
        self.says, self.got, self.closed = says, [], False

    @property
    def in_waiting(self):
        return len(self.says)

    def read(self, most):
        out, self.says = self.says[:most], self.says[most:]
        time.sleep(0 if out else 0.01)
        return out

    def write(self, data):
        self.got.append(data)
        self.says += b"echo " + data

    def close(self):
        self.closed = True


@pytest.fixture
def brain(make_brain, port, monkeypatch):
    brain = make_brain()
    brain.wire = Wire()
    brain.speeds = []
    monkeypatch.setattr(serialport.SerialLogger, "_open", staticmethod(
        lambda port, baud: brain.speeds.append((port, baud)) or brain.wire))
    monkeypatch.setattr(monitor, "WAIT", 0.5)
    yield brain
    if brain.serial.running:
        brain.serial.stop()


def test_what_the_board_says(brain):
    brain.wire.says = b"temp: 23.5\r\nhum: 40\r\n"
    assert brain.run("what does the board say?")[1] == "temp: 23.5\nhum: 40"
    assert brain.speeds == [("COM5", 115200)]  # not the Bluetooth port
    assert "already recording COM5" in brain.run("record the serial output")[1]
    assert "Saved" in brain.run("stop recording the serial output")[1] and brain.wire.closed


def test_the_speed_is_the_one_in_the_sketch(brain, home):
    folder = home / "Arduino" / "slow"
    folder.mkdir(parents=True)
    (folder / "slow.ino").write_text("void setup() { Serial.begin(9600); }")
    brain.bench.sketch = (time.time(), folder / "slow.ino")
    assert "at 9600 baud" in brain.run("listen to the board")[1]
    brain.run("stop the serial monitor")
    assert "at 57600 baud" in brain.run("record the serial output at 57600 baud")[1]


def test_a_wrong_speed_is_noticed(brain):
    brain.wire.says = bytes([0xFF, 0x80, 0x03, 0xE0, 0x1C, 0x00] * 20) + b"\n"
    assert "the speed is wrong" in brain.run("read the serial monitor")[1]


def test_a_crash_is_told_and_explained(brain):
    brain.wire.says = (START + NULL).encode()
    brain.run("record the serial output")
    for _ in range(100):
        if any(k == "notice" for k, _ in brain.events):
            break
        time.sleep(0.05)
    told = next(v for k, v in brain.events if k == "notice")
    assert "address that is not allowed" in told and "why did my board crash" in told
    said = brain.run("why did it crash?")[1]
    assert "Something is used before it was set up" in said and "1. Check that begin()" in said
    assert "I can name the line of a crash when I put the program on the board" in said
    assert "address that is not allowed" in brain.run("why does my ESP32 keep restarting")[1]


def test_without_a_crash_the_usual_causes_are_told(brain):
    assert "Basis: the usual causes" in brain.run("why does my ESP32 keep restarting")[1]


@pytest.mark.parametrize("same", [True, False, None])
def test_the_line_is_only_named_for_the_program_that_crashed(brain, home, monkeypatch, tmp_path,
                                                             same):
    folder, out = home / "Arduino" / "weather", tmp_path / "out"
    folder.mkdir(parents=True), out.mkdir()
    sketch, elf = folder / "weather.ino", out / "weather.ino.elf"
    sketch.write_text("#include <Wire.h>\nfloat readSensor() {\n  return bme->temperature();\n}\n"
                      "void loop() {\n  readSensor();\n}\n")
    elf.write_bytes(b"\x7fELF" + bytes(14) + b"\x5e\x00" + b"program")
    os.utime(elf, (time.time() + 5, time.time() + 5))
    brain.bench.monitor.put(firmware.Built(sketch, "ESP32 Dev Module", "esp32", out), "COM5")
    sha = hashlib.sha256(elf.read_bytes()).hexdigest()[:9]
    monkeypatch.setattr(crashes, "finder", lambda elf, roots: "addr2line")
    monkeypatch.setattr(crashes, "where", lambda elf, places, tool: [
        crashes.Frame("Adafruit_BME280::temperature", "C:/x/Adafruit_BME280.cpp", 210),
        crashes.Frame("readSensor", str(sketch), 3), crashes.Frame("loop", str(sketch), 6)])
    log = NULL.replace("1a2b3c4d5", {True: sha, False: "999999999", None: "000000000"}[same])
    brain.wire.says = log.encode()
    brain.run("record the serial output")
    time.sleep(0.4)
    said = brain.run("why did the board crash")[1]
    if same is False:
        assert "runs another program" in said and "Line 3" not in said
    else:
        assert "Line 3 of weather.ino, in readSensor().\n    return bme->temperature();" in said
        assert "The crash itself was in Adafruit_BME280::temperature()" in said
        assert "weather as it was compiled" in said


def test_sending_to_the_board_takes_a_click(brain):
    brain.answers.append((False,))
    assert brain.run("send led on to the board")[1] == "Nothing was sent." and not brain.wire.got
    brain.answers.append((True,))
    assert "echo led on" in brain.run("send led on to the board")[1]
    assert brain.wire.got == [b"led on\n"]


@pytest.mark.parametrize("said, do", [
    ("record the serial output", "listen"), ("open the serial monitor", "listen"),
    ("listen to the esp32", "listen"), ("monitor the serial port on COM5", "listen"),
    ("what is my board saying", "hears"), ("show me the serial output", "hears"),
    ("stop recording the serial output", "quiet"), ("why did my esp32 crash", "crashed"),
    ("explain the crash", "crashed"), ("decode the backtrace", "crashed"),
    ("send the sketch to the board", "flash")])
def test_how_it_is_asked(said, do):
    assert asked.recognise(said).do == do


@pytest.mark.parametrize("said", ["send the report to the board", "why did it crash",
                                  "why did Fusion crash", "listen to music", "stop"])
def test_what_is_not_about_a_board(make_brain, monkeypatch, said):
    monkeypatch.setattr(serialport.list_ports, "comports", list)
    assert make_brain().bench.find(said) is None
