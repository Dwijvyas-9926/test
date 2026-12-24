import time
from datetime import datetime

import pytest

from benchmate.companion import Companion, numbers, parse_when
from benchmate.memory import Memory

NOW = datetime(2026, 12, 24, 14, 0)  # a Thursday


@pytest.fixture
def companion(store):
    return Companion(store, Memory(store))


@pytest.mark.parametrize("text, when, rest", [
    ("in ten minutes to check the print", "24 14:10", "check the print"),
    ("in half an hour stretch", "24 14:30", "stretch"),
    ("call Ravi in an hour and a half", "24 15:30", None),
    ("at 5 to call home", "24 17:00", "call home"),
    ("at 5:30 pm leave", "24 17:30", "leave"),
    ("at 9 am take medicine", "25 09:00", "take medicine"),
    ("tomorrow at 9 submit the report", "25 09:00", "submit the report"),
    ("submit the report by friday", "25 09:00", "submit the report"),
    ("on thursday buy screws", "31 09:00", "buy screws"),
    ("tonight charge the battery", "24 21:00", "charge the battery"),
    ("pay fees by 28 december", "28 09:00", "pay fees"),
])
def test_times_people_say(text, when, rest):
    found, left = parse_when(text, NOW)
    assert found.strftime("%d %H:%M") == when
    assert rest is None or left == rest


def test_no_time_is_no_time():
    assert parse_when("buy M3 screws", NOW) is None
    assert numbers("volume to twenty five percent, thirty and sixty-one") == (
        "volume to 25 percent, 30 and 61")


def test_todos(companion):
    assert "Added: Buy M3 screws" in companion.add_todo("buy M3 screws")
    companion.add_todo("submit the lab report tomorrow at 9")
    assert companion.todos()[0][1] == "Submit the lab report"  # the one with a date comes first
    assert "1 left" in companion.finish_todo("the lab report")
    assert companion.finish_todo("wash the car") == ""
    assert "Buy M3 screws" in companion.describe_todos()


def test_learns_only_clear_facts_from_the_user(companion):
    assert companion.learn("I'm working on a drone for the AVION contest")
    assert companion.learn("my drone's flight controller is a Pixhawk 6C")
    assert not companion.learn("my password is hunter2")
    assert not companion.learn("what is my drone's weight?")
    assert not companion.learn("open the drone folder")
    assert not companion.learn("I'm working on a drone for the AVION contest")
    assert len(companion.memory.facts()) == 2


def test_reminders_fire_once(companion):
    companion.timer(0)
    companion.remind(datetime.fromtimestamp(time.time() + 500), "later")
    assert len(companion.due()) == 1 and companion.due() == []
    assert companion.reminders()[0][2] == "later"


def test_activity_adds_up_and_skips_private_windows(companion, store):
    for _ in range(3):
        companion.saw("chrome.exe", "ESP32 datasheet - Google Chrome", 60)
    companion.saw("chrome.exe", "Bank - Incognito", 60)
    assert len(store.rows("SELECT * FROM activity")) == 1
    store.run("UPDATE activity SET since=?, until=?", time.time() - 4000, time.time() - 400)
    assert companion.last_worked_on() == ["ESP32 datasheet in Chrome (1 h 00 min)"]


def test_large_spoken_numbers():
    for said, written in (
        ("two hundred and fifty", "250"), ("one thousand two hundred", "1200"),
        ("eight hundred", "800"), ("twelve point five", "12.5"), ("a hundred metres", "100 metres"),
        ("rock and roll", "rock and roll"), ("chapter 2 and 3", "chapter 2 and 3"),
    ):
        assert numbers(said) == written


def test_the_day_as_blocks(make_brain):
    brain = make_brain()
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    for program, since, until in (("chrome.exe", 0, 600), ("chrome.exe", 660, 1200),
                                  ("code.exe", 1200, 1210), ("Fusion360.exe", 1300, 1900)):
        brain.store.run("INSERT INTO activity(program, title, since, until) VALUES (?,?,?,?)",
                        program, "x", midnight + since, midnight + until)
    strip = brain.companion.strip()
    assert strip["blocks"] == [["Chrome", midnight, midnight + 1200],
                               ["Fusion360", midnight + 1300, midnight + 1900]]
    assert list(strip["spent"]) == ["Chrome", "Fusion360", "VS Code"]


def test_stopwatch(companion, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr("benchmate.companion.time.time", lambda: clock[0])
    assert "not running" in companion.watch_says()
    companion.start_watch()
    clock[0] += 42.25
    assert companion.watch_says() == "42.2 seconds so far."
    clock[0] += 83
    assert companion.watch_says() == "2 min 5 s so far. This lap: 1 min 23 s."
    assert companion.watch_says(stop=True) == "2 min 5 s."
    assert "not running" in companion.watch_says(stop=True)
