"""Questions about Benchmate itself, things done later, and the time elsewhere."""

import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from benchmate import __version__, commands, helping, later, system, update, weather
from benchmate.companion import DO


def test_who_and_which_version(make_brain):
    brain = make_brain()
    assert "engineering companion" in brain.run("who are you?")[1]
    assert __version__ in brain.run("which version are you")[1]
    assert "Hey Jarvis" in brain.run("how do I wake you")[1]
    assert "change your voice to" in brain.run("how do I change your voice?")[1]


@pytest.mark.parametrize("newest, said", [("9.0.0", "Version 9.0.0 is ready"),
                                          ("", "the newest"), (None, "can't reach GitHub")])
def test_looking_for_an_update_says_what_was_found(make_brain, monkeypatch, newest, said):
    def ask():
        if newest is None:
            raise OSError("no internet")
        return newest
    monkeypatch.setattr(update, "newest", ask)
    brain = make_brain()
    assert said in brain.run("check for updates")[1]
    assert (("update", "9.0.0") in brain.events) == (newest == "9.0.0")


def test_the_microphone_can_be_paused_by_voice(make_brain):
    brain, paused = make_brain(), []
    assert "voice is off" in brain.run("stop listening")[1]
    brain.pause_listening = lambda: paused.append(1)
    assert "Resume" in brain.run("turn off the microphone")[1] and paused == [1]


def test_help_about_one_thing(make_brain):
    brain = make_brain()
    assert "export the gerbers" in brain.run("what can you do with KiCad?")[1]
    assert "flight time" in brain.run("what can you do for my drone")[1]
    assert helping.about("world peace") == ""
    assert brain.run("open the help page")[1] == "Here it is." and ("page", "help") in brain.events


NOW = datetime(2026, 5, 4, 18, 0)


@pytest.mark.parametrize("said, when, what", [
    ("shut down at 11 pm", NOW.replace(hour=23), "shut down"),
    ("at 11 pm, shut down the laptop", NOW.replace(hour=23), "shut down the laptop"),
    ("mute the sound in 20 minutes", NOW + timedelta(minutes=20), "mute the sound"),
    ("in half an hour open YouTube", NOW + timedelta(minutes=30), "open YouTube"),
    ("lock the laptop in an hour and a half", NOW + timedelta(minutes=90), "lock the laptop"),
    ("open the lab folder tomorrow at 9 am", datetime(2026, 5, 5, 9), "open the lab folder")])
def test_the_time_is_taken_off_the_sentence(said, when, what):
    assert later.split(said, NOW) == (when, what)


@pytest.mark.parametrize("said", [
    "open the meeting notes from 5 pm", "send Ravi a message at 5 pm", "write see you at 5 pm",
    "open the file from yesterday", "play the song again", "open the 5 pm report",
    "remind me at 5 pm to open the door", "turn it up", "start a timer in 5 minutes",
    "search for trains at 5 pm", "stop"])
def test_what_is_not_an_order_for_later(make_brain, said):
    assert later.find(make_brain(), said, commands.find) is None


def test_done_when_its_time_comes(make_brain, monkeypatch):
    brain, done = make_brain(), []
    monkeypatch.setattr(system, "mute", lambda on=True: done.append("mute") or "Muted.")
    assert "I'll mute the sound" in brain.run("mute the sound in 20 minutes")[1] and not done
    brain._watch_reminders()
    assert not done
    brain.store.run("UPDATE reminders SET at=?", time.time() - 1)
    brain._watch_reminders()
    for _ in range(100):
        if done:
            break
        time.sleep(0.02)
    assert done == ["mute"] and not brain.companion.reminders()


def test_what_was_missed_is_not_done_late(make_brain, monkeypatch):
    brain, off = make_brain(), []
    monkeypatch.setattr(system, "power", lambda what, seconds=20: off.append(what) or "x")
    brain.store.run("INSERT INTO reminders(at, text) VALUES (?,?)", time.time() - 4000,
                    DO + "shut down")
    brain._watch_reminders()
    assert not off and any("I did not shut down" in str(v) for k, v in brain.events
                           if k == "reminder")


def test_shutting_down_later_needs_a_click_and_can_be_taken_back(make_brain, monkeypatch):
    brain, off = make_brain(), []
    monkeypatch.setattr(system, "power", lambda what, seconds=20: off.append((what, seconds)))
    brain.answers.append((False,))
    assert "stays on" in brain.run("shut down in an hour")[1] and not brain.companion.reminders()
    brain.answers.append((True,))
    assert "cancel shutdown" in brain.run("shut down in an hour")[1]
    assert "stays on" in brain.run("cancel shutdown")[1] and not brain.companion.reminders()
    brain.answers.append((True,))
    brain.run("shut down in an hour")
    brain.store.run("UPDATE reminders SET at=?", time.time() - 1)
    brain._watch_reminders()
    assert off == [("shut down", 60)]
    assert any("in a minute" in str(v) for k, v in brain.events if k == "reminder")


def test_the_time_in_another_city():
    def fetch(url):
        if "geocoding" in url:
            assert "New%20York" in url
            return json.dumps({"results": [{"name": "New York", "latitude": 40.7,
                                            "longitude": -74.0}]}).encode()
        return json.dumps({"utc_offset_seconds": -4 * 3600}).encode()
    said = weather.time_in("New York", fetch, datetime(2026, 5, 4, 12, 30, tzinfo=timezone.utc))
    assert said.startswith("It's 8:30 AM on Monday in New York")
    assert weather.clock_asked("what time is it in New York") == "New York"
    for other in ("time in 20 minutes", "what is the time in the video", "what time is it"):
        assert not weather.clock_asked(other)


def test_the_journal_of_one_day(make_brain):
    brain = make_brain()
    brain.run("log the new arm broke at 40 N")
    path = brain.journal.path("Lab")
    then = datetime.now() - timedelta(days=1)
    path.write_text(f"# Lab journal\n\n## {then:%A} {then.day} {then:%B %Y}\n\n- **10:00** Soldered"
                    " the board\n" + path.read_text(encoding="utf-8").split("\n", 1)[1],
                    encoding="utf-8")
    assert brain.run("what did I log yesterday?")[1] == "- 10:00 Soldered the board"
    today = brain.run("what's in my journal from today")[1]
    assert "arm broke at 40 N" in today and "Soldered" not in today


@pytest.mark.parametrize("said, wanted", [
    ("3/8 inch in mm", "9.525 mm"), ("1 1/2 inch in mm", "38.1 mm"),
    ("how many grams is 2 ounces", "56.699 grams"), ("square root of 144", "12"),
    ("what's the square root of 50", "7.07107"), ("2 to the power of 10", "1,024"),
    ("12 times 7", "84"), ("volume of a cylinder 20 mm diameter and 50 mm long", "15.71 cm³"),
    ("area of a circle with radius 5 cm", "78.54 cm²"), ("volume of a 20 mm cube", "8 cm³"),
    ("how long is 35 g of PETG filament", "11.5 m"),
    ("how long to charge a 1500 mAh 4S at 1C", "60 minutes at 1.5 A"),
    ("charge time of a 1300 mAh 6S at 3C", "Only do that if the label"),
    ("storage voltage of a LiPo", "4S 15.2 V"), ("what KV for a 5 inch quad on 6S", "1700 to 1950"),
    ("which prop for a 2207 motor", "5 inch"), ("PWM frequency for a servo", "50 Hz")])
def test_more_sums(make_brain, said, wanted):
    assert wanted in make_brain().run(said)[1]
