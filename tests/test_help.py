"""Every example on the Help page works as it stands there, without the AI."""

import os
import re
import shutil
import struct
import time
from pathlib import Path

import pytest
from serial.tools.list_ports_common import ListPortInfo
from test_everyday import doing

from benchmate import helping, serialport
from benchmate.app import STOP
from benchmate.workshop import firmware

SAMPLE = Path(__file__).parent / "files" / "sensor_board"
# Someone has to think of what goes into the table
FOR_THE_AI = ["make a table of my motors in Excel"]
EXAMPLES = [say for _, _, tries in helping.TOPICS for say, _ in tries]


def cube(path, size=20.0):
    c = [(x * size, y * size, z * size) for z in (0, 1) for y in (0, 1) for x in (0, 1)]
    faces = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
             (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
    path.write_bytes(bytes(80) + struct.pack("<I", 12) + b"".join(
        struct.pack("<12fH", 0, 0, 0, *c[a], *c[b], *c[d], 0) for a, b, d in faces))


@pytest.fixture
def say(tmp_path, monkeypatch):
    """Someone who has the files and things that the examples are about."""
    from openpyxl import Workbook
    from PIL import Image
    from pypdf import PdfWriter

    monkeypatch.setenv("BENCHMATE_HOME", str(tmp_path / "data"))
    documents = tmp_path / "Documents"
    for name in ("blink", "drone"):
        (documents / name).mkdir(parents=True)
    shutil.copytree(SAMPLE, documents / "Sensor")
    (documents / "blink" / "blink.ino").write_text("void setup() {}\nvoid loop() {}\n")
    (documents / "drone" / "frame notes.txt").write_text("The arms are 5 mm.")
    (documents / "motor datasheet.txt").write_text("KV 1800")
    cube(documents / "bracket.stl")
    (documents / "bracket.step").write_text("ISO-10303-21;")
    (documents / "log.csv").write_text("time (s),voltage (V)\n0,12\n1,11.8\n2,11.7\n")
    book = Workbook()
    for row in (("load (N)", "bend (mm)"), (10, 1.1), (20, 2.0), (30, 3.2)):
        book.active.append(row)
    book.save(documents / "test.xlsx")
    for name in ("a.pdf", "b.pdf"):
        pdf = PdfWriter()
        pdf.add_blank_page(200, 200)
        pdf.write(documents / name)
    Image.new("RGB", (40, 40)).save(documents / "Screenshot 1.png")
    port = ListPortInfo("COM5")
    port.description, port.vid = "CP2102 USB to UART (COM5)", 0x10C4
    monkeypatch.setattr(serialport.list_ports, "comports", lambda: [port])
    monkeypatch.setattr(firmware, "_ask", lambda *given, **more: {
        "listall": {"boards": [{"name": "ESP32 Dev Module", "fqbn": "esp32:esp32:esp32"}]}}.get(
            given[1], {"success": True, "builder_result": {}, "detected_ports": []}))
    return doing(tmp_path, monkeypatch.setattr)


@pytest.mark.skipif(os.name == "nt", reason="it would really record the mouse of this laptop, and "
                    "more. The words are the same on every system")
def test_every_example_works(say, monkeypatch):
    """One after the other, as "make it 5 mm taller" is about the box made before."""
    eyes = say.brain.desktop
    monkeypatch.setattr(eyes, "use_front", lambda look=True: "Report - Editor")
    monkeypatch.setattr(eyes, "read", lambda: "Error 5: Access is denied.")
    monkeypatch.setattr(eyes, "named", lambda label, *_: 1)
    monkeypatch.setattr(eyes, "label", lambda number: {"label": "Export"})
    monkeypatch.setattr(eyes, "click", lambda number, look: None)
    left = []
    for example in EXAMPLES:
        if example == "stop":  # the app itself does that, whatever else it is doing
            assert STOP.fullmatch(example)
        elif re.search(r"\bAI\b|TypeError|AttributeError", done := say(example)):
            left.append((example, done))
    assert [e for e, _ in left] == FOR_THE_AI, left


def test_what_they_do(say, monkeypatch):
    """A few of them from end to end, as they stand."""
    for name in ("log.csv", "test.xlsx"):
        assert "AI" not in say(f"lab report from {name}")
    assert say("open the last screenshot") == "open Screenshot 1.png"
    assert say("get back to the drone project") == "open drone"
    assert say("merge a.pdf and b.pdf") == "open a merged.pdf"
    assert "Put blink on the ESP32" in say("upload blink to the ESP32")


def test_the_newest_of_a_kind_may_be_anywhere(say, tmp_path, monkeypatch):
    pictures = tmp_path / "Pictures" / "Screenshots"  # where Windows itself puts them
    pictures.mkdir(parents=True)
    newest = pictures / "Screenshot (3).png"
    newest.write_bytes((tmp_path / "Documents" / "Screenshot 1.png").read_bytes())
    os.utime(newest, (time.time() + 60, time.time() + 60))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    done = say("open the last screenshot")
    assert done == "ASKS Let me use this folder from now on?; open Screenshot (3).png"
    assert say("open the last screenshot") == "open Screenshot (3).png"  # asked only once
