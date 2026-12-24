"""Compiles real sketches with the real Arduino compiler, one of them with a mistake in it.

    python evals/firmware.py <folder with arduino-cli>
"""

import os
import sys
import tempfile
import time
from pathlib import Path

home = Path(tempfile.mkdtemp()).resolve()
os.environ["BENCHMATE_HOME"] = str(home / "data")
os.environ["PATH"] = str(Path(sys.argv[1]).resolve()) + os.pathsep + os.environ["PATH"]

from benchmate.brain import Brain  # noqa: E402
from benchmate.config import Config  # noqa: E402
from benchmate.workshop import firmware  # noqa: E402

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
SKETCHES = {
    "blink": BLINK, "misspelt": BLINK.replace("pinMode(ledPin", "pinMode(ledPn"),
    "no_semicolon": BLINK.replace("delay(500);", "delay(500)", 1),
    "no_library": "#include <DHT.h>\n" + BLINK, "no_loop": "void setup() {}\n",
    "too_big": "const char x[40000] PROGMEM = {1};\nvoid setup() { Serial.begin(9600); for (long "
               "i = 0; i < 40000; i++) Serial.write(pgm_read_byte(&x[i])); }\nvoid loop() {}\n"}
WANTED = {
    "blink": ["blink compiles for Arduino Uno", "% of the program memory and"],
    "misspelt": ["Line 3 of misspelt.ino", "Did you mean ledPin?"],
    "no_semicolon": ["a ; is missing"], "no_library": ["search for DHT"], "no_loop": ["no loop()"],
    "too_big": ["too big for the Arduino Uno"]}
documents = home / "Documents"
for name, code in SKETCHES.items():
    (documents / name).mkdir(parents=True)
    (documents / name / f"{name}.ino").write_text(code)
(documents / "loose.ino").write_text(BLINK)  # not in a folder of its own
WANTED["loose"] = ["loose compiles for Arduino Uno"]

said = []
brain = Brain(Config(folders=[str(documents)]), lambda kind, task, value: said.append(
    (kind, value)))
brain.index.refresh()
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
try:  # there is no board on this machine
    answer = brain.bench.find("upload blink to the uno")()
except Exception as error:
    answer = str(error)
print(answer)
sys.exit(wrong > 0 or "No board is connected" not in answer)
