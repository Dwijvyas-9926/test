"""Compiles real sketches with the real Arduino compiler, one of them with a mistake in it.

    python evals/firmware.py <folder with arduino-cli>
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

home = Path(tempfile.mkdtemp()).resolve()
os.environ["BENCHMATE_HOME"] = str(home / "data")
os.environ["PATH"] = str(Path(sys.argv[1]).resolve()) + os.pathsep + os.environ["PATH"]

from benchmate.brain import Brain  # noqa: E402
from benchmate.config import Config  # noqa: E402
from benchmate.workshop import crashes, firmware, monitor  # noqa: E402

BLINK = """const int ledPin = 13;
void setup() {
  pinMode(ledPin, OUTPUT);
}
void loop() {
  digitalWrite(ledPin, HIGH);
  delay(500);
  digitalWrite(ledPin, LOW);
  delay(500);
}
"""
CRASHER = """float *latest;
__attribute__((noinline))
float readSensor() {
  return *latest * 2;
}
void setup() { Serial.begin(115200); }
void loop() { Serial.println(readSensor()); }
"""
SKETCHES = {
    "crasher": CRASHER, "blink": BLINK,
    "misspelt": BLINK.replace("pinMode(ledPin", "pinMode(ledPn"),
    "no_semicolon": BLINK.replace("delay(500);", "delay(500)", 1),
    "no_library": "#include <DHT.h>\n" + BLINK, "no_loop": "void setup() {}\n",
    # Two arrays, because none may be longer than 32767 here
    "too_big": "const char x[20000] PROGMEM = {1}, y[20000] PROGMEM = {1};\nvoid setup() { "
               "Serial.begin(9600); for (int i = 0; i < 20000; i++) Serial.write(pgm_read_byte("
               "&x[i]) + pgm_read_byte(&y[i])); }\nvoid loop() {}\n"}
WANTED = {
    "blink": ["blink compiles for Arduino UNO", "% of the program memory and"],
    "misspelt": ["Line 3 of misspelt.ino", "Did you mean ledPin?"],
    "no_semicolon": ["a ; is missing"], "no_library": ["search for DHT"], "no_loop": ["no loop()"],
    "too_big": ["too big for the Arduino UNO"]}
documents = home / "Documents"
for name, code in SKETCHES.items():
    (documents / name).mkdir(parents=True)
    (documents / name / f"{name}.ino").write_text(code)
(documents / "loose.ino").write_text(BLINK)  # not in a folder of its own
WANTED["loose"] = ["loose compiles for Arduino UNO"]
WANTED["crasher"] = ["crasher compiles for Arduino UNO"]

said = []
brain = Brain(Config(folders=[str(documents)]), lambda kind, task, value: said.append(
    (kind, value)))
brain.index.refresh()


def chosen(title: str, options: list, *_) -> str:
    """Nobody is here to click. A question where none is due shows in the answer."""
    print("  ASKED:", title, options)
    return options[0][0] if isinstance(options[0], tuple) else options[0]


brain.choose = chosen
print("boards:", list(firmware.boards()))
print("boards:", len(firmware.boards()), " plugged in:", firmware.plugged())
wrong = 0
for name, wanted in WANTED.items():
    began, job = time.monotonic(), brain.bench.find(f"compile {name.replace('_', ' ')} for the uno")
    try:
        answer = job()
    except Exception as error:
        answer = f"{type(error).__name__}: {error}"
    fine = all(w in answer for w in wanted)
    wrong += not fine
    print("ok  " if fine else "FAIL", f"{time.monotonic() - began:5.1f}s {name}: {answer}\n")
    if not fine:
        print("   raw:", str(firmware._ask("compile", "--fqbn", "arduino:avr:uno",
                                             documents / name, seconds=300))[:3000])
print("again:", end=" ")
began = time.monotonic()
brain.bench.find("compile blink")()
print(f"{time.monotonic() - began:.1f}s")


def names(sketch: str) -> dict[str, tuple[Path, int]]:
    """Where the functions of a compiled sketch are, from the tool next to addr2line."""
    folder = Path(brain.bench.sketches.parent) / "firmware"
    elf = max(folder.rglob(f"{sketch}.ino.elf"), key=lambda p: p.stat().st_mtime)
    tool = crashes.finder(elf, monitor.data_folders())
    print("  ", elf.name, "is read by", tool)
    listed = subprocess.run([str(tool).replace("addr2line", "nm"), "-C", str(elf)],
                            capture_output=True, text=True).stdout
    return {m[2]: (elf, int(m[1], 16)) for m in re.finditer(
        r"^([0-9a-f]+) [Tt] (\w+)(?:\(.*\))?$", listed, re.M)}


def check(name: str, function: str, line: int) -> None:
    """The line of a crash in that function."""
    global wrong
    try:
        elf, at = names(name)[function]
        frames = crashes.where(elf, [at & 0xffffff if at > 0x800000 and at < 0x900000 else at],
                               crashes.finder(elf, monitor.data_folders()))
        file = crashes.own_file(frames[0], documents / name / f"{name}.ino")
        fine = (frames[0].function, frames[0].line, file and file.name) == (
            function, line, f"{name}.ino")
        print("ok  " if fine else "FAIL", "line of", function, frames, file)
    except Exception as error:
        fine = False
        print("FAIL line of", function, type(error).__name__, error)
    wrong += not fine


brain.bench.find("compile crasher for the uno")()
check("crasher", "readSensor", 4)  # line 3 makes no code of its own on this processor
if "--esp32" in sys.argv:  # Arduino's own core for the Nano ESP32, if all of it is on its server
    index = json.loads((Path(os.environ["LOCALAPPDATA"]) / "Arduino15" / "package_index.json"
                        ).read_text(encoding="utf-8"))
    own = next(p for p in index["packages"] if p["name"] == "arduino")
    core = [p for p in own["platforms"] if p["architecture"] == "esp32"][-1]
    needs = {(t["packager"], t["name"], t["version"]) for t in core["toolsDependencies"]}
    links = [core["url"]] + [s["url"] for p in index["packages"] for t in p["tools"]
                             if (p["name"], t["name"], t["version"]) in needs
                             for s in t["systems"] if "mingw32" in s["host"]]
    elsewhere = [u for u in links if "//downloads.arduino.cc/" not in u]
    print("esp32 core", core["version"], "elsewhere:", elsewhere)
    if not elsewhere:
        subprocess.run([str(firmware.arduino()), "core", "install", "arduino:esp32"], check=True)
        began = time.monotonic()
        print(brain.bench.find("compile crasher for the nano esp32")())
        print(f"{time.monotonic() - began:.0f}s")
        check("crasher", "readSensor", 3)
        elf, at = names("crasher")["readSensor"]
        sketch = documents / "crasher" / "crasher.ino"
        brain.bench.monitor.put(firmware.Built(sketch, "", "", elf.parent), "COM5")
        brain.serial.port = "COM5"
        sha = hashlib.sha256(elf.read_bytes()).hexdigest()[:16]
        brain.serial.recent.extend([
            "Guru Meditation Error: Core  1 panic'ed (LoadProhibited). Exception was unhandled.",
            "EXCVADDR: 0x00000000", f"Backtrace: {at + 3:#x}:0x3fceb2a0",
            f"ELF file SHA256: {sha}"])
        answer = brain.bench.find("why did my board crash")()
        print(answer)
        wrong += "of crasher.ino, in readSensor()" not in answer
try:  # there is no board on this machine
    answer = brain.bench.find("upload blink to the uno")()
except Exception as error:
    answer = str(error)
print(answer)
sys.exit(wrong > 0 or "No board is connected" not in answer)
