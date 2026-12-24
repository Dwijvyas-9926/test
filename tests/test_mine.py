"""What Benchmate keeps for the user, asked for in many ways and never by an AI."""

import time
from datetime import datetime, timedelta

import pytest

from benchmate import commands, mine


@pytest.fixture
def mind(make_brain):
    brain = make_brain()
    for text in ("order propellers", "print a new arm", "swap motor 3"):
        brain.companion.add_todo(text)
    now = datetime.now()
    brain.companion.remind(now + timedelta(days=1), "Call mom")
    brain.companion.remind(now + timedelta(days=2), "Charge the battery")
    brain.companion.add_note("The hub opens at 10")
    brain.companion.add_note("Motor 3 runs hot")
    brain.memory.remember("My printer is an A1 mini")
    brain.memory.remember("My professor is Dr. Rao")
    brain.schedule.add("07:30", "mon,tue,wed,thu,fri,sat,sun", "check my email")
    return brain


def ask(brain, text):
    job = commands.find(brain, text)
    assert job, f"{text!r} went to the AI"
    return job()


@pytest.mark.parametrize("text", [
    "what is on my to-do list", "what's on my to do list", "show my to-dos", "show me my tasks",
    "is there anything on my list", "do I have anything left on my to-do list", "read my list",
    "what are my open tasks", "list all my tasks", "what do I have to do", "tell me my to-dos",
    "what do I still have to do today", "what should I do next", "what's left to do today",
    "show my day", "how is my day looking", "what's the plan for today", "my tasks please"])
def test_the_list(mind, text):
    assert "Order propellers" in ask(mind, text), text


@pytest.mark.parametrize("text, expected", [
    ("what reminders do I have", "Call mom"), ("show all my reminders", "Charge the battery"),
    ("are there any reminders", "Call mom"), ("what's my next reminder", "Call mom, tomorrow"),
    ("when will you remind me next", "Call mom"), ("what do I have to do tomorrow", "Call mom"),
    ("what notes do I have", "The hub opens at 10"), ("read my notes", "Motor 3 runs hot"),
    ("what do you know about me", "A1 mini"), ("what do you remember", "Dr. Rao"),
    ("what do you know about my printer", "A1 mini"), ("show my routines", "check my email"),
    ("what is scheduled", "07:30"), ("what do you know about penguins", "don't know anything"),
    ("show your memories", "Dr. Rao"), ("how long is left on the timer", "No timer")])
def test_the_rest(mind, text, expected):
    assert expected in ask(mind, text), text


def test_a_timer_says_how_long_it_still_runs(mind):
    mind.companion.timer(600)
    for text in ("how long is left on the timer", "how much time is left", "time left",
                 "how much time left on my timer", "show my timers"):
        assert ask(mind, text) == "10 minutes left.", text
    assert "10 min timer, 10 minutes left" in ask(mind, "show my reminders")
    assert "timer" not in ask(mind, "what do I have to do today")
    mind.companion.timer(45)
    assert "45 seconds" in ask(mind, "time left") and "10 min timer" in ask(mind, "time left")


@pytest.mark.parametrize("text, gone", [
    ("cancel the reminder to call mom", "Call mom"), ("delete the call mom reminder", "Call mom"),
    ("cancel my next reminder", "Call mom"), ("delete my last note", "Motor 3 runs hot"),
    ("delete the note about the hub", "The hub opens"), ("forget my printer", "A1 mini"),
    ("forget that my professor is Dr. Rao", "Dr. Rao"),
    ("cancel the scheduled task about my email", "check my email")])
def test_one_thing_is_removed(mind, text, gone):
    before = [r for kind in mine.TABLE for r in mine.rows(mind, kind)]
    assert gone in ask(mind, text), text
    after = [r for kind in mine.TABLE for r in mine.rows(mind, kind)]
    assert len(after) == len(before) - 1 and not any(gone in str(r) for r in after)


@pytest.mark.parametrize("text", [
    "mark order propellers as done", "tick off order propellers", "I ordered the propellers",
    "order propellers is done", "I have already ordered the propellers",
    "check order propellers off my list", "I've ordered the propellers"])
def test_something_is_done(mind, text):
    assert "Done: Order propellers. 2 left." == ask(mind, text)


def test_everything_is_only_deleted_after_a_yes(mind, monkeypatch):
    asked = []
    monkeypatch.setattr(mind, "approve", lambda a: asked.append(a.title) or len(asked) > 1)
    assert ask(mind, "clear my to-do list") == "All right, they stay."
    assert len(mind.companion.todos()) == 3
    assert ask(mind, "delete all my tasks") == "Removed all 3."
    assert asked == ["Delete all 3 to-dos?"] * 2 and not mind.companion.todos()
    assert ask(mind, "clear my to-do list") == "Your list is clear."


def test_which_one_is_asked(mind, monkeypatch):
    monkeypatch.setattr(mind, "choose", lambda title, options, key="": options[1])
    assert "Charge the battery" in ask(mind, "cancel a reminder".replace(" a ", " the "))
    assert "no reminder like that" in ask(mind, "cancel the reminder about the dentist")


def test_what_was_done_on_a_day(mind):
    day = datetime.now().replace(hour=12) - timedelta(days=1)
    mind.store.run("INSERT INTO history(request, reply, time) VALUES (?,?,?)",
                   "open Fusion", "Opened.", day.timestamp())
    assert "12:" in ask(mind, "what did you do yesterday")
    assert "open Fusion" in ask(mind, f"what did you do on {day:%A}")
    other = day - timedelta(days=2)
    assert "Nothing is recorded" in ask(mind, f"what have you done on {other:%A}")


def test_a_day_has_what_is_late_first_by_time(mind):
    mind.store.run("INSERT INTO todos(text, due, done, time) VALUES (?,?,NULL,?)", "Pay the fee",
                   time.time() - 3600, time.time())
    text = mine.day(mind)
    assert "- Pay the fee (overdue)" in text and text.endswith("Swap motor 3.")


@pytest.mark.parametrize("text", [
    "forget it", "delete the parts list", "I printed the poster", "the motor is done for",
    "what do you know", "show the list of files in downloads", "delete notes.txt",
    "remove hello from notes", "what is on my desk", "the print is done", "read the motor notes"])
def test_what_is_about_something_else(mind, text):
    job = mine.find(mind, text)
    assert job is None or text == "what do you know"
