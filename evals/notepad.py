"""Writes in the real Notepad through whole sentences, and counts its windows: it must be one.

    python evals/notepad.py
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

home = Path(tempfile.mkdtemp())
os.environ["BENCHMATE_HOME"] = str(home / "data")
sys.path.insert(0, str(Path(__file__).parents[1]))

from show import picture  # noqa: E402

from benchmate import state, system  # noqa: E402
from benchmate.brain import Brain  # noqa: E402
from benchmate.config import Config  # noqa: E402

folder = home / "Documents"
folder.mkdir()
events, failed = [], 0
brain = Brain(Config(folders=[str(folder)], url="http://127.0.0.1:9/v1"),
              lambda kind, task, value: events.append((kind, value)))


def say(text):
    began = time.monotonic()
    brain.submit(brain.names.fix(text)).thread.join(60)
    print(f"{time.monotonic() - began:6.1f}s  {text} -> {events[-2][1]}", flush=True)
    time.sleep(1)


def check(what, right, seen=""):
    global failed
    failed += not right
    if not right:
        picture(what)
    print("PASS" if right else f"FAIL ({seen})", what, flush=True)


def notepads():
    return system.windows_of("notepad")


def inside():
    return brain.desktop.use(notepads()[0])


def holds(name, words):
    file = folder / name
    return file.exists() and words in file.read_text(encoding="utf-8-sig")


def clear():
    subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], check=False, capture_output=True)
    time.sleep(1)


clear()  # left open by another check
say("In Notepad write buy milk")
check("it starts Notepad if none is open", len(notepads()) == 1, notepads())
check("and the words are in it", "Buy milk" in inside(), inside())
say("in the notepad write call the workshop")
say("open notepad")
say("Type the motors arrived in note pad.")
seen = inside()
check("it stays with the one window", len(notepads()) == 1, notepads())
check("everything is in it", all(w in seen for w in (
    "Buy milk", "Call the workshop", "The motors arrived")), seen)
print(state.summary(), flush=True)
check("it knows what is in front", "in front: notepad" in state.summary().lower())
check("it knows the internet works", state.connected() and state.online())
say("save this as flight notes")
check("it saves under a name", holds("flight notes.txt", "The motors arrived"))
say("clear the notepad")
check("it clears it", "The motors arrived" not in inside(), inside())
say("open a new notepad")
check("a new one only when asked", len(notepads()) == 2, notepads())
say("Open a new Notepad and write second page.")
check("and writes in the new one", len(notepads()) == 3 and "Second page" in inside(), inside())
say("Write down in Notepad, the frame weighs 200 grams.")
check("which is then the one in front", len(notepads()) == 3 and "The frame" in inside(), inside())
say("Make a new text file called meeting notes that says bring the drone")
check("it makes a file with words", holds("meeting notes.txt", "Bring the drone"))
say("Create a folder called tests")
say("Move meeting notes to tests")
check("it moves files", (folder / "tests" / "meeting notes.txt").exists())
say("Create an Excel sheet named expenses")
say("Create a Word document called project report")
check("it makes office files", all((folder / n).exists() for n in (
    "expenses.xlsx", "project report.docx")))
(folder / "plan.txt").write_text("fly on Sunday")
say("Open the file called plan and select all and copy it")
check("the next step waits for the window", brain.clipboard_text() == "fly on Sunday",
      brain.clipboard_text())
check("and leaves no question of Windows on the screen", "notepad" in state.summary().lower())
say("zip the project report")
check("it zips", (folder / "project report.zip").exists())

# Opening a program brings up the file that goes with it
clear()
brain.index.refresh()
say("open plan")
time.sleep(1)
brain.saw(system.windows_open()[0][2], system.windows_open()[0][1])
print(brain.links.overview(), flush=True)
for go in ("offers", "offers again"):
    clear()
    say("open notepad")
    check(f"it {go} the file that belongs to it", "plan.txt" in events[-2][1], events[-2][1])
    say("yes")
    check("and opens it after a yes", any("plan" in w[1] for w in notepads()), notepads())
clear()
say("open notepad")
check("the third time it opens both at once", any("plan" in w[1] for w in notepads()), notepads())
check("in one window", len(notepads()) == 1, notepads())
clear()
say("In plan.txt replace Sunday with Monday")
check("it edits a file", holds("plan.txt", "fly on Monday"))
say("add a line saying bring water to it")
check("it knows which file it is", holds("plan.txt", "Bring water"))
say("undo that")
check("it puts it back", not holds("plan.txt", "Bring water") and holds("plan.txt", "Monday"))
say("add a line saying charge the batteries to project report")
say("convert project report to PDF")
check("it makes a PDF without Office", (folder / "project report.pdf").exists())
if (folder / "project report.pdf").exists():
    from pypdf import PdfReader
    text = PdfReader(folder / "project report.pdf").pages[0].extract_text()
    check("with the words in it", "batteries" in text, text)
say("do the same with plan")
check("it does the same with another file", (folder / "plan.pdf").exists())
say("move it to tests")
check("and knows what came out", (folder / "tests" / "plan.pdf").exists())
say("what did you just do")
check("it knows what it did", "move it to tests" in events[-2][1], events[-2][1])
say("open the file called plan")
say("what am I working on")
check("it knows where the user is", "plan" in events[-2][1].split(".")[0], events[-2][1])
clear()
sys.exit(1 if failed else 0)
