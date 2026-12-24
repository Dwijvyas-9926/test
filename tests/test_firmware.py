"""Sketches: found, compiled, mistakes in plain words, and onto a board only after a click.

The compiler is a stand-in that answers as arduino-cli does. evals/firmware.py uses the real one.
"""

import pytest
from serial.tools.list_ports_common import ListPortInfo

from benchmate import serialport
from benchmate.workshop import asked, firmware

BLINK = """const int ledPin = 13;
void setup() {
  pinMode(ledPn, OUTPUT);
}
void loop() {}
"""
KNOWN = {"Arduino Uno": "arduino:avr:uno", "Arduino Nano": "arduino:avr:nano",
         "ESP32 Dev Module": "esp32:esp32:esp32", "ESP32S3 Dev Module": "esp32:esp32:esp32s3",
         "ESP32-CAM": "esp32:esp32:cam"}
GOOD = {"success": True, "compiler_err": "", "builder_result": {"executable_sections_size": [
    {"name": "text", "size": 3226, "max_size": 32256},
    {"name": "data", "size": 205, "max_size": 2048}]}}


class Tool:
    """What arduino-cli is asked, and what it says."""

    def __init__(self):
        self.asked, self.compiled, self.uploaded = [], GOOD, {}
        self.ports = [{"port": {"address": "COM5", "protocol": "serial", "properties": {
            "vid": "0x10C4", "pid": "0xEA60"}}}]

    def __call__(self, *given, seconds=60):
        self.asked.append(list(map(str, given)))
        if given[:2] == ("board", "listall"):
            return {"boards": [{"name": n, "fqbn": k} for n, k in KNOWN.items()]}
        if given[:2] == ("board", "list"):
            return {"detected_ports": self.ports}
        return self.compiled if given[0] == "compile" else self.uploaded

    def did(self, what):
        return [a for a in self.asked if a[0] == what]


@pytest.fixture
def tool(monkeypatch):
    tool = Tool()
    monkeypatch.setattr(firmware, "_ask", tool)
    here = [ListPortInfo("COM5"), ListPortInfo("COM3")]
    here[0].description, here[0].vid = "CP2102 USB to UART (COM5)", 0x10C4
    here[1].description = "Bluetooth (COM3)"
    monkeypatch.setattr(serialport.list_ports, "comports", lambda: here)
    return tool


@pytest.fixture
def sketches(home):
    for name, code in (("blink", BLINK), ("wifi_logger", "#include <WiFi.h>\nvoid setup() {}"),
                       ("esc_test", "#include <Servo.h>\nServo esc;")):
        (home / "Arduino" / name).mkdir(parents=True)
        (home / "Arduino" / name / f"{name}.ino").write_text(code)
    return home / "Arduino"


@pytest.fixture
def brain(make_brain, sketches, tool):
    return make_brain()


@pytest.mark.parametrize("said, do, name, place", [
    ("compile my sketch", "compile", "sketch", ""),
    ("compile blink for the arduino uno", "compile", "blink", "arduino uno"),
    ("does my sketch compile?", "compile", "sketch", ""),
    ("check my arduino code for errors", "compile", "arduino code", ""),
    ("upload it to my board", "flash", "it", "board"),
    ("Upload the blink sketch to the ESP32", "flash", "blink sketch", "ESP32"),
    ("compile and upload the sketch to COM5", "flash", "sketch", "COM5"),
    ("flash the esp32 with wifi logger", "flash", "wifi logger", "esp32"),
    ("which com port is my board on", "plugged", "", ""),
    ("is my arduino connected", "plugged", "", ""),
    ("what boards are connected", "plugged", "", "")])
def test_understood(said, do, name, place):
    wish = asked.recognise(said)
    assert (wish.do, wish.name, wish.place) == (do, name, place)


@pytest.mark.parametrize("said", [
    "upload the report to google drive", "build a website for my drone", "program the meeting",
    "upload my photo", "load the file into bambu studio", "check the code of conduct",
    "verify the invoice", "upload the video to youtube"])
def test_not_about_firmware(brain, said):
    assert brain.bench.find(said) is None


def test_a_sketch_compiles_and_the_board_is_asked_once(brain, tool, monkeypatch):
    chosen = []
    monkeypatch.setattr(brain, "choose", lambda title, options, key="": chosen.append(options)
                        or "Arduino Uno")
    kind, said = brain.run("compile blink")
    assert kind == "reply" and "blink compiles for Arduino Uno" in said
    assert "10% of the program memory and 10% of the RAM" in said
    assert chosen == [[*KNOWN][:4]]
    assert tool.did("compile")[0][2] == "arduino:avr:uno"
    brain.run("compile it")  # nothing is asked again
    brain.run("compile my sketch")
    assert len(chosen) == 1 and len(tool.did("compile")) >= 2


def test_mistakes_are_said_in_plain_words(brain, tool):
    tool.compiled = {"success": False, "error": "Error during build: exit status 1",
                     "compiler_err": "C:\\Users\\Dev\\Arduino\\blink\\blink.ino: In function 'void "
                     "setup()':\nC:\\Users\\Dev\\Arduino\\blink\\blink.ino:3:11: error: 'ledPn' "
                     "was not declared in this scope\n   pinMode(ledPn, OUTPUT);\n"}
    _, said = brain.run("compile blink for the uno")
    assert "does not compile for Arduino Uno. The mistake:" in said
    assert "Line 3 of blink.ino: ledPn is not known here. Did you mean ledPin?" in said
    assert "pinMode(ledPn, OUTPUT);" in said
    kind, said = brain.run("upload blink to the uno")
    assert kind == "error" and "the board stays as it is" in said and not tool.did("upload")


@pytest.mark.parametrize("why, wanted", [
    ("DHT.h: No such file or directory", "Manage Libraries and search for DHT"),
    ("expected ';' before 'digitalWrite'", "a ; is missing"),
    ("expected '}' at end of input", "never closed"),
    ("too few arguments to function 'void go(int)'", "gets too few values"),
    ("'class Servo' has no member named 'wirte'", "has no wirte"),
    ("\u2018ledPn\u2019 was not declared in this scope; did you mean \u2018ledPin\u2019?",
     "Did you mean ledPin?"),
    ("something new", "something new.")])
def test_plain_words(why, wanted):
    assert wanted in firmware.plain(why)


@pytest.mark.parametrize("said, wanted", [
    ("undefined reference to `loop'", "no loop()"),
    ("Sketch too big; see https://support.arduino.cc", "too big for the Uno"),
    ("region `dram0_0_seg' overflowed by 4000 bytes", "too big for the Uno"),
    ("Platform 'esp32:esp32' not installed", "Boards Manager"),
    ("fork/exec: no such thing\nError during build: exit status 1", "fork/exec")])
def test_other_failures(tmp_path, said, wanted):
    sketch = tmp_path / "a.ino"
    assert wanted in firmware.explain(said, sketch, firmware.Built(sketch, "Uno", "x"))[0]


def test_nothing_goes_onto_a_board_without_a_click(brain, tool):
    brain.answers.append((False,))
    _, said = brain.run("upload blink to the uno")
    assert said == "Left the board as it is." and not tool.did("upload")
    request = next(v for k, v in brain.events if k == "approval").request
    assert request.careful and "COM5" in request.detail and "replaces the program" in request.detail
    assert "propellers" not in request.detail
    brain.answers.append((True,))
    _, said = brain.run("upload blink to the uno")
    assert "blink is on the Arduino Uno now" in said
    assert tool.did("upload")[0][1:5] == ["--fqbn", "arduino:avr:uno", "-p", "COM5"]


def test_motors_come_with_a_warning(brain, tool):
    brain.answers.append((False,))
    brain.run("flash the nano with esc test")
    request = next(v for k, v in brain.events if k == "approval").request
    assert "Take the propellers off" in request.detail and "propellers" in request.spoken


def test_the_code_gives_the_board_away(brain, tool):
    _, said = brain.run("compile wifi logger")
    assert "compiles for ESP32 Dev Module (assumed from the code" in said


def test_a_sketch_outside_its_own_folder(home, tool, monkeypatch):
    seen = []
    (home / "try.ino").write_text("void setup() {}")
    (home / "photo.jpg").write_bytes(b"x")
    (home / "pins.h").write_text("#define LED 2")

    def ask(*given, seconds=60):
        folder = given[-1]
        seen.append((folder.name, sorted(p.name for p in folder.iterdir())))
        return GOOD
    monkeypatch.setattr(firmware, "_ask", ask)
    assert not firmware.build(home / "try.ino", "Uno", "x", home / "out").problems
    assert seen == [("try", ["pins.h", "try.ino"])]


@pytest.mark.parametrize("said, wanted", [
    ("the esp32", ["ESP32 Dev Module"]), ("esp32-s3", ["ESP32S3 Dev Module"]),
    ("esp 32", ["ESP32 Dev Module"]), ("arduino nano", ["Arduino Nano"]),
    ("Arduino Uno", ["Arduino Uno"]), ("teensy", [])])
def test_what_a_board_is_called(said, wanted):
    assert firmware.meant(said, KNOWN) == wanted


@pytest.mark.parametrize("said, wanted", [
    ("could not open port 'COM5': PermissionError(13, 'Access is denied.')", "in use by another"),
    ("A fatal error occurred: Failed to connect to ESP32: Wrong boot mode detected", "BOOT"),
    ("avrdude: stk500_recv(): programmer is not responding", "Old Bootloader"),
    ("strange thing", "strange thing")])
def test_why_an_upload_fails(said, wanted):
    assert wanted in firmware.refused(said, "COM5")


def test_platformio(home, make_brain, monkeypatch, tool):
    folder = home / "rover"
    (folder / "src").mkdir(parents=True)
    (folder / "platformio.ini").write_text("[env:x]\nplatform = espressif32\nboard = esp32dev\n")
    (folder / "src" / "main.cpp").write_text("int motor;")
    ran = []

    def run(program, *given, seconds):
        ran.append(list(map(str, given)))
        return True, ("RAM:   [=   ]   8.1% (used 26660 bytes from 327680 bytes)\n"
                      "Flash: [==  ]  18.0% (used 236000 bytes from 1310720 bytes)\n"), ""
    monkeypatch.setattr(firmware, "platformio", lambda: "pio")
    monkeypatch.setattr(firmware, "_run", run)
    brain = make_brain()
    _, said = brain.run("compile rover")
    assert "rover compiles for esp32dev" in said and "18% of the program memory" in said
    brain.answers.append((True,))
    _, said = brain.run("upload rover to my board")
    assert "rover is on the esp32dev now" in said and ran[-1][-2:] == ["--upload-port", "COM5"]


def test_ports_in_plain_words(brain):
    _, said = brain.run("which com port is my board on")
    assert said == "COM5: CP2102 USB to UART"


def test_the_name_of_a_board_may_change_its_capitals():
    known = {"Arduino UNO": "arduino:avr:uno", "Arduino Uno Mini": "arduino:avr:unomini",
             "Arduino Uno WiFi": "arduino:avr:unowifi", "Arduino Nano": "arduino:avr:nano"}
    assert firmware.meant("the uno", known) == ["Arduino UNO"]
    assert firmware.common(known) == ["Arduino UNO", "Arduino Nano"]
