"""Knowing what is in front, what is being done and what was done, and acting on that."""

import threading
import time

import pytest

from benchmate import office, system, windows
from benchmate.context import Context
from benchmate.store import Store


@pytest.fixture
def desk(make_brain, home, monkeypatch):
    """A brain, some files, and a list of windows to put on the desktop."""
    brain = make_brain()
    brain.windows, brain.did = [], []
    for name in ("report.docx", "budget.docx", "plan.txt", "wing.stl"):
        (home / name).write_text("x")
    (home / "Lab").mkdir()
    brain.index.refresh()
    monkeypatch.setattr(system, "windows_open", lambda: list(brain.windows))
    monkeypatch.setattr(system, "selected_files", lambda: [])
    monkeypatch.setattr(windows, "can_open", lambda path: True)
    monkeypatch.setattr(windows, "open_with_default",
                        lambda path: brain.did.append(f"open {path.name}"))

    def pdf(path, *_):
        made = path.with_suffix(".pdf")
        made.write_text("pdf")
        brain.did.append(f"pdf {path.name}")
        return made
    monkeypatch.setattr(office, "pdf", pdf)
    return brain


def test_it_is_the_file_just_worked_on(desk, home):
    desk.run("open the report")
    desk.run("convert it to PDF")
    assert desk.did[-1] == "pdf report.docx"
    desk.run("move it to Lab")  # now "it" is the PDF that came out
    assert (home / "Lab" / "report.pdf").exists() and (home / "report.docx").exists()
    desk.run("open it")
    assert desk.did[-1] == "open report.pdf"


def test_this_is_the_file_in_front(desk):
    desk.run("open the report")
    desk.windows.append((7, "plan.txt - Notepad", "notepad.exe"))
    desk.run("convert this to PDF")
    assert desk.did[-1] == "pdf plan.txt"


def test_a_selection_counts_when_explorer_is_in_front(desk, home, monkeypatch):
    monkeypatch.setattr(system, "selected_files", lambda: [str(home / "wing.stl")])
    desk.run("open the report")
    desk.windows.append((7, "Documents", "explorer.exe"))
    desk.run("move it to Lab")
    assert (home / "Lab" / "wing.stl").exists()


def test_do_the_same_with_another_file(desk):
    desk.run("convert the report to PDF")
    desk.run("do the same with the budget")
    desk.run("and plan too")
    assert desk.did == ["pdf report.docx", "pdf budget.docx", "pdf plan.txt"]


def test_what_did_you_just_do(desk, make_brain):
    assert desk.run("what did you just do")[1] == "Nothing yet."
    desk.run("add order motors to my list")
    answer = desk.run("what did you just do?")[1]
    assert answer == 'You asked "add order motors to my list". Added: Order motors.'
    assert "add order motors" in desk.run("what have you done today")[1]
    again = make_brain()  # after a restart
    assert "add order motors" in again.run("what have you done today")[1]


def test_what_failed_is_known_too(desk):
    desk.run("remove hello from plan")
    assert "Not done" in desk.run("did it work")[1]


def test_the_ai_is_told_what_happened_just_before(desk, ai):
    desk.run("convert the report to PDF")
    ai.replies.append("Done.")
    desk.run("now make a nicer version of it for my teacher")
    asked = str(ai.seen[-1])
    assert "convert the report to PDF" in asked and "report.pdf" in asked
    ai.replies.append("Done.")
    desk.run("which planets have rings")
    assert "convert the report" not in str(ai.seen[-1])


def test_private_things_are_not_told_to_another_service(tmp_path):
    store = Store(tmp_path / "x.db")
    for request in ("message Ravi saying the code is 4411", "open the report"):
        store.run("INSERT INTO history(request, reply, time) VALUES (?,?,?)", request, "Done.",
                  time.time())
    (told,) = Context(store).for_ai("send it again", private=False)
    assert "open the report" in told and "4411" not in told
    assert "4411" in Context(store).for_ai("send it again")[0]


def test_continue_does_the_rest_of_what_was_stopped(desk):
    started, go = threading.Event(), threading.Event()

    def slow(arguments=None):
        started.set()
        go.wait(5)
        return "Saved it."
    desk.toolbox.tools["convert_to_pdf"].plan = lambda path: __import__(
        "benchmate.tools", fromlist=["Plan"]).Plan(slow)
    task = desk.submit("convert the report to PDF and open plan and open budget")
    started.wait(5)
    desk.unfinished = (time.time(), task, [task.request])
    desk.stop(task.id)
    go.set()
    task.thread.join(10)
    assert desk.did == []
    desk.run("continue")
    assert desk.did == ["open plan.txt", "open budget.docx"]


def test_continue_after_nothing_goes_to_the_ai(desk, ai):
    ai.replies.append("Continue what?")
    assert desk.run("continue")[1] == "Continue what?"


def test_what_am_i_working_on(desk):
    desk.windows.append((7, "plan.txt - Notepad", "notepad.exe"))
    assert desk.run("what am I working on")[1].startswith("You are in Notepad, with plan.txt.")


def test_it_can_be_what_the_step_before_made(desk, home, monkeypatch):
    def screenshot(folder, *_):
        (home / "Screen.png").write_text("x")
        return f"Saved {home / 'Screen.png'}"
    monkeypatch.setattr(system, "screenshot", screenshot)
    desk.run("open the report")
    desk.run("take a screenshot and open it")
    assert desk.did[-1] == "open Screen.png"
    desk.run("open the plan and add a line saying hello to it")
    assert (home / "plan.txt").read_text().splitlines() == ["x", "Hello"]
