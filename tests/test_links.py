"""What belongs together, and what opening a program does with that."""

import time
from types import SimpleNamespace

import pytest

from benchmate import system, windows
from benchmate.links import Links, app_name, in_title
from benchmate.store import Store


@pytest.fixture
def links(tmp_path):
    return Links(Store(tmp_path / "x.db"))


@pytest.mark.parametrize("program, title, app, document", [
    ("bambu-studio.exe", "wing.stl - Bambu Studio", "bambu studio", "wing.stl"),
    ("Notepad.exe", "*notes.txt - Notepad", "notepad", "notes.txt"),
    ("Notepad.exe", "Untitled - Notepad", "notepad", ""),
    ("WINWORD.EXE", "Drone report - Word", "word", "Drone report"),
    ("Fusion360.exe", "AVION v12* - Autodesk Fusion", "autodesk fusion", "AVION v12"),
    ("EXCEL.EXE", "Book1 - Excel", "excel", ""),
    ("Spotify.exe", "Spotify", "spotify", ""),
])
def test_what_a_window_shows(program, title, app, document):
    assert app_name(program, title) == app and in_title(title, app) == document


def test_links_grow_with_use_and_fade_without(links):
    app, old, new = "app:fusion", "work:Glider", "work:Avion"
    for _ in range(3):
        links.together(app, old)
    links.together(app, new)
    assert [t for t, _ in links.near(app)] == [old, new]
    links.store.run("UPDATE links SET time=time-? WHERE a=? AND b=?", 90 * 86400, app, old)
    assert [t for t, _ in links.near(app)] == [new, old]


def test_a_link_reaches_one_step_further(links):
    links.together("app:fusion", "work:Avion", by=2)
    links.together("work:Avion", "person:Ravi Kumar")
    assert [t for t, _ in links.near("app:fusion")] == ["work:Avion", "person:Ravi Kumar"]
    assert links.near("app:fusion", "person")[0][1] < links.near("work:Avion", "person")[0][1]
    assert links.facts("send the avion to someone") == [
        "Avion is often used with: Fusion, Ravi Kumar"]
    assert "People: Ravi Kumar" in links.describe("fusion")
    assert links.forget("avion") and not links.near("app:fusion")


@pytest.fixture
def lab(make_brain, home, monkeypatch):
    """A brain with Bambu Studio and Word, and two files."""
    brain, did, there = make_brain(), [], []
    for name in ("wing.stl", "body.stl", "report.docx"):
        (home / name).write_text("x")
    brain.index.refresh()
    apps = [{"Name": n, "AppID": n, "Target": n} for n in ("Bambu Studio", "Word")]
    monkeypatch.setattr(windows, "list_apps", lambda: apps)
    monkeypatch.setattr(windows, "list_programs", lambda: apps)
    monkeypatch.setattr(windows, "start_app", lambda app: did.append(f"start {app}"))
    monkeypatch.setattr(windows, "open_with_default", lambda path: did.append(f"open {path.name}"))
    monkeypatch.setattr(brain, "open_with", lambda file, app: did.append(
        f"{file.name} in {app}") or f"Opened {file.name}.")
    monkeypatch.setattr(system, "windows_open", lambda: list(there))
    return SimpleNamespace(brain=brain, did=did, there=there, home=home)


def test_opening_a_program_offers_what_belongs_to_it(lab):
    brain = lab.brain
    assert brain.run("open Bambu Studio")[1] == "Started Bambu Studio."  # nothing is known yet
    brain.saw("bambu-studio.exe", "wing.stl - Bambu Studio")
    answer = brain.run("open Bambu Studio")[1]
    assert answer.endswith("Last time you had wing.stl open in it. Shall I open it?")
    brain.run("yes please")
    assert lab.did[-1] == "wing.stl in Bambu Studio"
    brain.run("open Bambu Studio")
    assert "From now on" in brain.run("Yes.")[1]
    lab.did.clear()
    assert "It goes with Bambu Studio." in brain.run("open Bambu Studio")[1]
    assert lab.did == ["wing.stl in Bambu Studio"]  # one window, with the file in it
    brain.run("only the program")
    assert "Shall I open it?" in brain.run("open Bambu Studio")[1]
    assert brain.run("no")[1] == "All right."


def test_no_offer_if_it_is_open_already_or_the_file_is_gone(lab):
    brain = lab.brain
    brain.saw("bambu-studio.exe", "wing.stl - Bambu Studio")
    lab.there.append((5, "body.stl - Bambu Studio", "bambu-studio.exe"))
    assert "Shall I" not in brain.run("open Bambu Studio")[1]
    lab.there.clear()
    assert "Shall I" in brain.run("open Bambu Studio")[1]
    (lab.home / "wing.stl").unlink()
    assert brain.run("open Bambu Studio")[1] == "Started Bambu Studio."


def test_nothing_is_offered_in_the_middle_of_a_longer_request(lab):
    lab.brain.saw("bambu-studio.exe", "wing.stl - Bambu Studio")
    assert "Shall I" not in lab.brain.run("open Bambu Studio and open Word")[1]


def test_the_name_in_the_window_can_differ_a_little(links):
    links.together("app:bambustudio", "work:wing")
    links.together("app:arduino ide 2 3 2", "work:blink")
    assert links.known("Bambu Studio") == "app:bambustudio"
    assert links.known("Arduino IDE") == "app:arduino ide 2 3 2"


def test_him_is_the_person_last_written_to(lab):
    brain = lab.brain
    assert brain.who("send it to him") == "send it to him"  # nobody yet
    brain._used("send_whatsapp", {"person": "Ravi Kumar", "text": "hi"}, "Sent.")
    assert brain.who("send it to him") == "send it to Ravi Kumar"
    assert brain.who("tell him I'm late") == "tell Ravi Kumar I'm late"
    assert brain.who("message her on WhatsApp") == "message Ravi Kumar on WhatsApp"
    assert brain.who("message her brother") == "message her brother"
    brain._lately = [(at - 1000, t) for at, t in brain._lately]
    assert brain.who("send it to him") == "send it to him"


def test_another_service_is_not_told_the_titles_of_windows(lab):
    brain = lab.brain
    brain.saw("Fusion360.exe", "Secret plan v3 - Autodesk Fusion")
    brain.saw("Fusion360.exe", "wing.stl - Autodesk Fusion")
    said = " ".join(brain.links.facts("open fusion", titles=False))
    assert "wing.stl" in said and "Secret" not in said
    assert "Secret" in " ".join(brain.links.facts("open autodesk fusion"))


def test_an_old_yes_starts_nothing(lab):
    lab.brain.saw("bambu-studio.exe", "wing.stl - Bambu Studio")
    lab.brain.run("open Bambu Studio")
    lab.brain.offer = (time.time() - 100, lab.brain.offer[1])
    lab.did.clear()
    lab.brain.run("yes")
    assert lab.did == []


def test_files_worked_on_together_open_together(lab):
    brain = lab.brain
    brain.saw("bambu-studio.exe", "wing.stl - Bambu Studio")
    brain.saw("WINWORD.EXE", "report - Word")
    for _ in range(3):  # going back and forth
        brain.saw("bambu-studio.exe", "wing.stl - Bambu Studio")
        brain.saw("WINWORD.EXE", "report - Word")
    answer = brain.run("get back to the wing")[1]
    assert answer == "Opened wing.stl, report.docx. They go with wing.stl."
    assert lab.did == ["wing.stl in Bambu Studio", "open report.docx"]
    assert "report.docx" in brain.run("what goes with wing?")[1]


def test_moving_a_file_keeps_its_links(lab):
    (lab.home / "Lab").mkdir()
    lab.brain.saw("bambu-studio.exe", "wing.stl - Bambu Studio")
    lab.brain.run("move wing.stl to Lab")
    assert lab.brain.links.near("app:bambu studio", "file")[0][0].endswith("wing.stl")


def test_private_windows_and_browsers_leave_no_links(lab):
    lab.brain.saw("chrome.exe", "wing.stl - Google Chrome")
    lab.brain.saw("Notepad.exe", "password.txt - Notepad")
    lab.brain.saw("Spotify.exe", "Daft Punk - One More Time")
    lab.brain.saw("player.exe", "Some Band - Some Song")
    assert lab.brain.store.rows("SELECT * FROM links") == []
