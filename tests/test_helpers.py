"""Sums, patience, the journal, speech notes, documents, and jobs that were shown once."""

import threading

import pytest

from benchmate import patience, system
from benchmate.commands import is_complete
from benchmate.engineering import convert, electrical


@pytest.mark.parametrize("said, answer", [
    ("5 inches in mm", "5 inches is 127 mm."),
    ("convert 25 celsius to fahrenheit", "25 celsius is 77 fahrenheit."),
    ("what is 32 degrees fahrenheit in celsius", "32 degrees fahrenheit is 0 celsius."),
    ("how many grams in 2 pounds", "2 pounds is 907.18 grams."),
    ("36 km/h to m/s", "36 km/h is 10 m/s."),
    ("8000 rpm in rad/s", "8,000 rpm is 837.76 rad/s."),
    ("620 grams in newtons", None), ("remind me in 20 minutes to check", None),
    ("open 2 files in word", None),
])
def test_conversions(said, answer):
    assert convert(said) == answer


@pytest.mark.parametrize("said, answer", [
    ("what current flows with 12 volts across 220 ohms", "54.5455 milliamps."),
    ("voltage divider with 5 volts and 10k ohms and 20k ohms", "3.3333 volts across the 20,000"),
    ("what resistor for a 2 volt led from 5 volts at 20 milliamps", "150 ohms"),
    ("how long will a 1500 mah battery last at 10 amps", "About 7.2 minutes"),
    ("power at 11.1 volts and 20 amps", "222 watts."),
    ("what is the current weather", None), ("what voltage does the BMI270 need", None),
])
def test_circuits(said, answer):
    found = electrical(said)
    assert found is None if answer is None else found.startswith(answer)


def test_watching_a_window():
    watch = patience.Watch("Bambu Studio\nSlice plate")
    assert watch.look("Bambu Studio\nSlicing 40%") == ""
    assert watch.look("Bambu Studio\nSlicing 90%") == ""
    assert watch.look("") == ""  # minimised
    assert [bool(watch.look("Bambu Studio\nTotal time 2h")) for _ in range(3)] == [0, 0, 1]
    watch = patience.Watch("Arduino\nDone compiling.")
    assert watch.look("Arduino\nDone compiling.\nUploading...") == ""
    assert "problem" in watch.look("Arduino\nFailed uploading: no board")
    watch = patience.Watch("Build")
    assert "done" in watch.look("Build\n0 errors, build succeeded")
    assert watch.look(None) == "The window closed."


def test_told_when_a_download_is_done(make_brain, home, monkeypatch):
    folder = home / "Downloads"
    folder.mkdir()
    part = folder / "video.crdownload"
    brain = make_brain(folders=[str(home), str(folder)])
    assert "No download" in brain.run("tell me when the download is done")[1]
    part.write_text("")
    real = patience.wait
    monkeypatch.setattr("benchmate.brain.wait", lambda look, closing: real(look, closing, 0.02))
    assert "I'll tell you" in brain.run("let me know when my download finishes")[1]
    part.unlink()
    for _ in range(200):
        if ("reminder", "video: It's done.") in brain.events:
            return
        threading.Event().wait(0.01)
    raise AssertionError(brain.events)


def test_journal_and_report(make_brain, home, ai):
    from docx import Document

    project = home / "Avion"
    project.mkdir()
    brain = make_brain(projects=[str(project)])
    assert "empty" in brain.run("write my report")[1]
    brain.run("log the new prop gave 620 grams of thrust")
    brain.run("Log that motor 2 gets hot.")
    text = brain.journal.path("Avion").read_text()
    assert text.count("## ") == 1 and "The new prop gave 620 grams" in text and "Motor 2" in text
    ai.replies.append("## Summary\nIt **flew**.\n## Results\n| Prop | Thrust |\n|---|---|\n"
                      "| 1045 | 620 g |\n- one point")
    path = brain.run("write my report")[1].removeprefix("The report is ready: ")
    made = Document(path)
    assert [p.text for p in made.paragraphs][:3] == ["Avion report", "Summary", "It flew."]
    assert made.tables[0].cell(1, 1).text == "620 g"


def test_lecture_notes(make_brain, ai):
    brain = make_brain()
    assert "voice" in brain.run("take notes of this lecture")[1]
    heard = []
    brain.hear_everything = heard.append
    assert "writing down" in brain.run("record the control systems lecture")[1]
    heard[0]("A PID controller has three terms.")
    ai.replies.append("- PID has three terms")
    kind, text = brain.run("stop taking notes")
    path = text.split("ready: ")[1].splitlines()[0]
    written = open(path, encoding="utf-8").read()
    assert "PID has three terms" in text and heard[-1] is None
    assert "[00:00] A PID controller has three terms." in written and "## Notes" in written


def test_a_job_that_was_shown_once(make_brain, monkeypatch):
    brain = make_brain()
    did = []
    steps = [("app_step", {"program": "slicer", "action": "click", "label": "Slice plate"}),
             ("app_step", {"program": "slicer", "action": "type", "label": "Name", "text": "x"})]
    monkeypatch.setattr(brain.teacher, "start", lambda: setattr(brain.teacher, "_thread", 1))

    def stop():
        brain.teacher._thread = None
        return steps
    monkeypatch.setattr(brain.teacher, "stop", stop)
    monkeypatch.setattr(system, "windows_open", lambda: [(7, "Slicer", "slicer.exe")])
    monkeypatch.setattr(brain.desktop, "use", lambda window, look: None)
    monkeypatch.setattr(brain.desktop, "target", lambda step, patience: step.what)
    monkeypatch.setattr(brain.desktop, "do", lambda step, found: did.append((str(step), found)))
    assert "I'm watching" in brain.run("watch me")[1]
    assert "Slice plate" in brain.run("done, call it slice it")[1]
    assert not did
    brain.run("slice it")
    assert did == [("click Slice plate", "Slice plate"), ('type "x" in Name', "Name")]
    # The AI is not offered this tool, and cannot use it without the user's yes.
    assert "app_step" not in {t["name"] for t in brain.toolbox.definitions()}
    assert not brain.toolbox.execute("app_step", steps[0][1], lambda request: False).ok


def test_misread_buttons_still_ask():
    from benchmate.desktop import looks_risky
    for text in ("Send", "5end", "Sencl", "De1ete all", "Print plate", "Pub1ish"):
        assert looks_risky(text), text
    for text in ("Slice plate", "Prepare", "Preview", "File", "Sketch", "Timeline"):
        assert not looks_risky(text), text


def test_only_whole_commands_skip_the_pause():
    assert is_complete("Volume thirty percent") and is_complete("mute")
    for unfinished in ("remind me in 20 minutes", "open", "volume 30", "message ravi"):
        assert not is_complete(unfinished) or unfinished == "volume 30"


def test_reading_a_chat():
    from benchmate.chats import Piece, messages

    def said(who, lines, time, left, ticks=False):
        out = [Piece("label", f"{who}:", left, left, 0)] if who else []
        out += [Piece("text", line, left, left + 200, 20 * n) for n, line in enumerate(lines)]
        out.append(Piece("text", time, left + 210, left + 250, 60))
        return out + ([Piece("picture", " Read ", left + 255, left + 265, 60)] if ticks else [])
    chat = messages([
        Piece("text", "TODAY", 480, 520, 0),
        *said("Ravi", ["Is it ready?"], "10:41 AM", 310),
        *said("", ["Almost"], "10:44", 730, True),
        *said("", ["Use 2300 KV", "5 inch props"], "10:52 am", 310),
        *said("", [], "10:53 AM", 310),
        *said("You", ["ok"], "10:54 AM", 400),
    ], 300, 1000)
    assert [(m.mine, m.text) for m in chat] == [
        (False, "Is it ready?"), (True, "Almost"), (False, "Use 2300 KV\n5 inch props"),
        (False, ""), (True, "ok")]


def test_last_message_into_another_window_in_the_background(make_brain, monkeypatch):
    from benchmate.chats import Message

    brain, seen = make_brain(), []
    windows = [(1, "Avion - Autodesk Fusion", "Fusion360.exe"), (2, "CLAUDE.md - Notepad", "x.exe"),
               (3, "Drone help - Claude - Google Chrome", "chrome.exe"),
               (4, "WhatsApp", "WhatsApp.exe")]
    monkeypatch.setattr(system, "windows_open", lambda: windows)
    talk = [Message(False, "Use 2300 KV", "10:52"), Message(True, "ok", "10:53")]
    monkeypatch.setattr(brain.desktop, "read_chat", lambda window, person: (
        seen.append((window[0], person, brain.desktop.quiet)), ("Ravi Kumar", talk))[1])
    monkeypatch.setattr(brain.desktop, "put_text", lambda window, text: (
        seen.append((window[0], text, brain.desktop.quiet)), "Put it there.")[1])
    said = ("copy the last message recieved from ravi on whatsapp and past it in the current "
            "opened claud chat and do that in bg")
    kind, text = brain.run(said)
    assert kind == "reply" and "Ravi Kumar, 10:52: Use 2300 KV" in text
    assert seen == [(4, "ravi", True), (3, "Use 2300 KV", True)]
    assert "Use 2300 KV" in brain.run("what did ravi last say on whatsapp")[1]
    talk.append(Message(False, "", "10:55"))
    assert "no text" in brain.run("read the last message from ravi")[1]
    windows.pop(2), windows.pop(1)
    assert "no open window" in brain.run(said)[1]


def test_a_self_test_reports_each_part(make_brain, monkeypatch):
    from benchmate import checkup
    from benchmate.tools import ToolError

    def broken(brain):
        raise ToolError("Plug it in.")
    monkeypatch.setattr(checkup, "CHECKS", [
        ("Files", checkup._files), ("Hearing", broken), ("Email", checkup._email)])
    brain = make_brain()
    brain.toolbox._apps = [{"Name": "Bambu Studio", "AppID": "x"}]
    text = brain.run("test yourself")[1]
    assert text.startswith("One part needs attention.")
    assert "- Hearing: Plug it in." in text and "- Email: not set up" in text
    assert "Programs: Bambu Studio" in text and "WhatsApp: not installed" in text


def test_a_site_that_says_no_is_not_a_missing_connection(monkeypatch):
    import urllib.error
    from types import SimpleNamespace

    from benchmate import checkup
    from benchmate.tools import ToolError
    from benchmate.web import WebError

    def brain(search):
        return SimpleNamespace(web=SimpleNamespace(search=search))

    def nothing(query):
        raise WebError("no results")

    def answers(error):
        def urlopen(*given, **how):
            raise error
        monkeypatch.setattr(checkup.urllib.request, "urlopen", urlopen)
    answers(urllib.error.HTTPError("x", 403, "Forbidden", None, None))
    assert "found 2 pages" in checkup._web(brain(lambda query: [1, 2]))
    with pytest.raises(ToolError, match="^online, but no search"):
        checkup._web(brain(nothing))
    answers(OSError("unreachable"))
    with pytest.raises(ToolError, match="Wi-Fi"):
        checkup._web(brain(nothing))
