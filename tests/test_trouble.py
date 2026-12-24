"""The usual causes of common faults: known at once, and only when that is what was asked."""

import re

import pytest

from benchmate.voice import speakable
from benchmate.workshop import spoken, trouble


@pytest.mark.parametrize("said, wanted", [
    ("why is my print stringing", "Dry the filament"),
    ("my print warps, what can I do?", "brim"),
    ("corners of my print are lifting", "brim"),
    ("My print won't stick to the bed", "first layer"),
    ("print keeps coming off the plate", "first layer"),
    ("layer shift on my bambu", "belts"),
    ("layers are splitting", "10 °C hotter"),
    ("my nozzle is clogged", "cold pull"),
    ("the extruder is clicking", "cold pull"),
    ("how do I fix elephant foot", "0.1 to 0.2 mm"),
    ("the holes in my print are too small", "0.2 mm for a hole"),
    ("the supports are hard to remove", "0.25 mm for PETG"),
    ("my motor gets hot, why?", "rough bearing"),
    ("why do my drone motors get hot after flying", "KV"),
    ("my quad flips on takeoff", "turning direction"),
    ("my drone drifts to the left", "accelerometer"),
    ("jello in my fpv video", "new propellers"),
    ("motor 3 twitches and doesn't spin", "three motor wires"),
    ("my drone wont arm", "arming flags"),
    ("why is my flight time so short", "Weight"),
    ("how do I calibrate an ESC", "propellers off"),
    ("esp32 keeps restarting, why", "Brownout"),
    ("brownout detector was triggered", "470 µF"),
    ("upload failed wrong boot mode", "BOOT button"),
    ("I can't upload to my arduino", "Old Bootloader"),
    ("Windows doesn't recognise my ESP32", "CH340"),
    ("the serial monitor shows garbage", "Serial.begin()"),
    ("the BME280 doesn't work", "SDA and SCL"),
    ("my voltage regulator gets very hot", "times the current"),
    ("my servo jitters", "own 5 V supply"),
    ("is a puffed battery safe", "Never press or pierce it"),
    ("the solder doesn't stick", "flux"),
    ("my l298n gets hot", "DRV8833"),
    ("screws on my drone keep coming loose", "thread locker"),
    ("my M3 tap broke", "cutting oil")])
def test_the_usual_causes(said, wanted):
    found = spoken.answer(said)
    assert found and wanted in found.whole and "Basis: the usual causes" in found.whole


@pytest.mark.parametrize("said", [
    "my laptop is hot", "my printer is offline", "why is my report not printing",
    "print this page", "the video is shaky", "my headset is not detected", "the door is stuck",
    "why is my motor controller code not working", "is my motor hot",
    "my esp32 keeps restarting after I added the display code of Ravi",
    "write a report about why drone motors get hot", "I dropped my drone in the lake",
    "stop the print", "remove the supports file", "is the nozzle hot"])
def test_other_things_are_left_alone(said):
    assert trouble.answer(said) is None


def test_every_entry_is_short_and_complete():
    for one in trouble.TROUBLES:
        assert 3 <= len(one.steps) <= 5 and len(one.lead) < 130, one.lead
        assert all(len(step) < 200 and step[-1] in ".:" for step in one.steps), one.lead
        re.compile(one.sign), re.compile(one.about)


def test_a_long_answer_is_not_cut_in_the_middle_aloud():
    said = speakable(spoken.answer("why is my print stringing").whole)
    assert said.endswith("cooler. The rest is on screen.")
