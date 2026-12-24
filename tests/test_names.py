"""Names that speech recognition spells its own way, and learning from corrections and tasks."""

from types import SimpleNamespace

import numpy as np
import pytest

from benchmate.echo import RATE, Echo
from benchmate.memory import Memory
from benchmate.names import Names
from benchmate.store import Store
from benchmate.voice import HANGING, cuts_in


@pytest.fixture
def names(tmp_path):
    made = Names(Store(tmp_path / "x.db"), lambda: ["Bambu Studio", "Obsidian", "Avion"])
    made.met("Ravi Kumar")
    return made


@pytest.mark.parametrize("heard, right", [  # most of these were really heard in our tests
    ("Open bamboo studio and import test.stl.", "Open Bambu Studio and import test.stl."),
    ("Export the step file of the avian design in Fusion 360.",
     "Export the step file of the Avion design in Fusion 360."),
    ("Export the Avian Design Infusion 360.", "Export the Avian Design in Fusion 360."),
    ("message Ravi Han WhatsApp.", "message Ravi hi on WhatsApp."),
    ("message ravi high on whatsapp", "message ravi hi on WhatsApp"),
    ("send it to Robbie on WhatsApp.", "send it to Ravi on WhatsApp."),
    ("open vs code and git hub", "open VS Code and GitHub"),
    ("ask chat gpt about esp 32 pins", "ask ChatGPT about ESP32 pins"),
])
def test_names_are_put_right(names, heard, right):
    assert names.fix(heard) == right


@pytest.mark.parametrize("text", [
    "Move the report to the review folder", "read it to me", "buy a bamboo plant",
    "Search Google for jupiter the planet", "take a note: one note about paint",
    "set the volume to 30", "to review the plan", "it depends on shape and size",
    "use cloud AI services", "Open the canvas app", "what is on my list",
])
def test_ordinary_words_are_left_alone(names, text):
    assert names.fix(text) == text


LAST = "Export the step file of the wing dezign for Ravvy in Fusion 360."


@pytest.mark.parametrize("said, again", [
    ("No, I said Ravi.", LAST.replace("Ravvy", "Ravi")[:-1]),
    ("not Ravvy, Ravi", LAST.replace("Ravvy", "Ravi")[:-1]),
    ("I meant R-A-V-I", LAST.replace("Ravvy", "Ravi")[:-1]),
    ("No, I said open Chrome", "open Chrome"),
])
def test_a_correction_does_it_again(names, said, again):
    assert names.correction(said, LAST)[0].rstrip(".") == again


@pytest.mark.parametrize("said", ["I mean it", "I meant the other one", "open Chrome", "no",
                                  "I mean what is this", "I said thank you"])
def test_other_sentences_are_no_corrections(names, said):
    assert names.correction(said, LAST) is None


def test_a_corrected_word_is_known_from_then_on(names):
    names.correction("No, I said Vyom.", "open the viome folder")
    assert names.fix("Send the Viome report") == "Send the Vyom report"
    assert names.correction("when I say blinky I mean Blink Test", "")[1].startswith("Okay")
    assert names.fix("open blinky") == "open Blink Test"
    assert not names.learn("the file", "Avion")  # too common to always mean something else


def test_what_worked_twice_is_done_again_without_the_ai(make_brain, ai, home):
    brain = make_brain()
    (home / "plan.txt").write_text("x")
    steps = [("open_path", {"path": str(home / "plan.txt")})]
    for _ in range(2):
        brain.memory.worked("Please get my plan ready", steps, True)
    opened = []
    brain.toolbox.tools["open_path"].plan = lambda path: __import__(
        "benchmate.tools", fromlist=["Plan"]).Plan(lambda: opened.append(path) or "Opened it.")
    assert brain.run("get my plan ready") == ("reply", "Opened it.")
    assert opened == [str(home / "plan.txt")]


def test_only_what_means_the_same_every_time_is_repeated(tmp_path):
    memory = Memory(Store(tmp_path / "x.db"))
    one, other = [("start_app", {"name": "Chrome"})], [("start_app", {"name": "Edge"})]
    for request, way, whole in (("start browsing", one, True), ("open this", one, True),
                                ("message Ravi", one, False)):
        memory.worked(request, way, whole)
        assert memory.known_way(request) == []  # asked again at once: maybe it went wrong
        memory.worked(request, way, whole)
    assert memory.known_way("Start browsing, please") == one
    assert memory.known_way("open this") == memory.known_way("message Ravi") == []
    memory.worked("start browsing", other, True)
    assert memory.known_way("start browsing") == []  # it was done differently: wait and see
    assert "start_app" in memory.similar_way("start my browsing")
    assert memory.similar_way("what is a servo") == ""


@pytest.mark.parametrize("heard, saying, kind", [
    ("Stop.", "The motors arrived.", "stop"), ("wait wait", "The motors arrived.", "wait"),
    ("the next step is", "The next step is printing.", ""), ("stop", "Press stop first.", ""),
    ("The motors", "The motors arrived.", ""), ("", "x", ""),
])
def test_cutting_in(heard, saying, kind):
    assert cuts_in(heard, saying) == kind


def test_it_waits_when_more_is_coming():
    assert HANGING.search("Take a screenshot and send it to")
    assert HANGING.search("Open Chrome and.")
    assert not HANGING.search("Open Chrome.")


def test_its_own_voice_is_taken_out_of_the_microphone():
    rng = np.random.default_rng(0)
    own = np.convolve(rng.normal(0, 0.1, 6 * RATE), np.ones(4) / 2)[:6 * RATE].astype(np.float32)
    other = np.zeros(8 * RATE, np.float32)
    at = 4 * RATE
    other[at:at + RATE] = 0.1 * np.sin(np.arange(RATE) * 0.2)
    room = np.zeros(2600)
    room[2400], room[2500] = 0.5, 0.2  # 0.15 s late, with an echo
    heard = other.copy()
    heard[:6 * RATE] += np.convolve(own, room)[:6 * RATE].astype(np.float32)
    echo = Echo()
    echo.play(own, RATE)
    clean = np.concatenate([echo.clean(b) for b in heard.reshape(-1, 1600)])

    def loud(sound, start, end):
        return float(np.sqrt(np.mean(sound[int(start * RATE):int(end * RATE)] ** 2)))
    assert loud(clean, 2, 3.9) < 0.1 * loud(heard, 2, 3.9)
    assert loud(clean, 4.1, 4.9) > 0.6 * loud(other, 4.1, 4.9)
    assert np.array_equal(Echo().clean(other[:1600]), other[:1600])  # untouched in silence


@pytest.fixture
def notepad(make_brain, monkeypatch):
    """A brain with pretend windows. What it does to them ends up in brain.did."""
    from benchmate import system, windows

    brain = make_brain()
    brain.did, brain.open = [], []
    brain.toolbox._apps = [{"Name": "Notepad", "AppID": "np"}, {"Name": "Word", "AppID": "wd"}]
    monkeypatch.setattr(system, "windows_open", lambda: list(brain.open))
    monkeypatch.setattr(system, "bring_forward", lambda h, *_: brain.did.append(("front", h)))
    monkeypatch.setattr(windows, "start_app", lambda app: (
        brain.did.append(("start", app)), brain.open.append((9, "Untitled - Notepad", "n.exe"))))
    monkeypatch.setattr(brain.desktop, "put_text", lambda w, text: brain.did.append((w[0], text)))
    monkeypatch.setattr(brain.desktop, "use", lambda w, look=True: brain.did.append(("use", w[0])))
    monkeypatch.setattr(brain.desktop, "write_here", lambda text: brain.did.append(("here", text)))
    return brain


@pytest.mark.parametrize("said", [
    "In Notepad write buy milk", "open notepad and write buy milk", "write buy milk in notepad.",
    "In the notepad, type buy milk", "type buy milk in note pad",
    "go to notepad and write buy milk"])
def test_writes_in_the_notepad_that_is_open(notepad, said):
    notepad.open += [(5, "How to use Notepad - Google Chrome", "chrome.exe"),
                     (4, "*list - Notepad", "Notepad.exe")]
    assert notepad.run(said) == ("reply", "Wrote it in Notepad.")
    assert notepad.did == [(4, "Buy milk")] or notepad.did == [(4, "buy milk")]


def test_starts_notepad_only_if_none_is_open(notepad, ai):
    assert notepad.run("in notepad write hello")[1] == "Wrote it in Notepad."
    assert notepad.did == [("start", "np"), (9, "Hello")]
    assert "open already" in notepad.run("open notepad")[1]
    assert notepad.did[2:] == [("front", 9)]
    assert notepad.run("open a new notepad")[1] == "Started Notepad."
    ai.replies.append("Dear Sir, I was ill.")
    notepad.run("in notepad write a letter to my principal")
    assert notepad.did[-1] == (9, "Dear Sir, I was ill.")
    notepad.open.insert(0, (7, "Document1 - Word", "WINWORD.EXE"))
    assert notepad.run("write hello there in word")[1] == "Wrote it in Word."
    assert notepad.did[-2:] == [("use", 7), ("here", "Hello there")]


def test_makes_files(make_brain, home, monkeypatch):
    import zipfile

    from docx import Document

    from benchmate import windows
    opened = []
    monkeypatch.setattr(windows, "open_with_default", lambda path: opened.append(str(path)))
    brain = make_brain()
    for said in ("Make a new file called meeting notes",
                 "Create a Word document called project plan",
                 "Create an Excel sheet named expenses", "make a file called hello.py",
                 "create a text file called shopping that says milk and eggs"):
        assert "Made" in brain.run(said)[1], said
    assert (home / "shopping.txt").read_text() == "Milk and eggs"
    assert (home / "meeting notes.txt").exists() and (home / "hello.py").exists()
    assert Document(str(home / "project plan.docx")).paragraphs == []
    assert "xl/workbook.xml" in zipfile.ZipFile(home / "expenses.xlsx").namelist()
    assert "already" in brain.run("create a text file called shopping")[1]
    brain.answers.append((False,))
    brain.run("delete shopping.txt")
    assert (home / "shopping.txt").exists()  # it asked, and the answer was no


def test_office_files_the_ai_makes(make_brain, monkeypatch, home):
    import zipfile

    from pptx import Presentation

    from benchmate import sheets, windows
    monkeypatch.setattr(windows, "open_with_default", lambda path: None)
    monkeypatch.setattr(windows, "can_open", lambda path: True)
    brain = make_brain()
    yes = lambda request: True  # noqa: E731
    done = brain.toolbox.execute("write_spreadsheet", {"name": "Expenses", "rows": [
        ["Rent", "5,000"], ["Food", "3000"], ["Phone", "09876543210"], ["Total", "=SUM(B1:B2)"],
    ]}, yes)
    assert done.ok, done.text
    sheet = zipfile.ZipFile(done.text[6:]).read("xl/worksheets/sheet1.xml").decode()
    assert "<v>5000</v>" in sheet and "<f>SUM(B1:B3)</f>" in sheet and ">09876543210</t>" in sheet
    assert sheets.number("1,50,000") == 150000 and sheets.number("2.5") == 2.5
    done = brain.toolbox.execute("make_presentation", {"title": "Drones", "slides": [
        {"title": "Motors", "points": ["KV", "Thrust"]}]}, yes)
    assert [s.shapes.title.text for s in Presentation(done.text[6:]).slides] == ["Drones", "Motors"]
    (home / "photo.png").write_bytes(b"")
    from PIL import Image
    Image.new("RGB", (4, 4)).save(home / "photo.png")
    assert brain.run("convert photo.png to pdf")[1].endswith("photo.pdf")
    assert brain.run("zip the photo.png")[1].endswith("photo.zip")


@pytest.fixture
def sent(make_brain, home, monkeypatch):
    brain = make_brain()
    brain.sent = []
    monkeypatch.setattr(brain, "open_whatsapp", lambda person: person)
    monkeypatch.setattr(brain.desktop, "send_chat", lambda title, text, files: brain.sent.append(
        (title, text, [f.name for f in files])))
    monkeypatch.setattr(brain, "approve", lambda request: True)
    (home / "resume.pdf").write_text("x")
    brain.names.met("Ravi Kumar")
    return brain


@pytest.mark.parametrize("said, what", [
    ("send my resume to Ravi on WhatsApp", ("Ravi", "", ["resume.pdf"])),
    ("make a text file called ideas and send it to Ravi on WhatsApp", ("Ravi", "", ["ideas.txt"])),
    ("zip the resume and send it to Ravi on WhatsApp", ("Ravi", "", ["resume.zip"])),
    ("send good morning to Ravi on WhatsApp", ("Ravi", "Good morning", [])),
    ("send Ravi a message that I will be late", ("Ravi", "I will be late", [])),
    ("tell Ravi I am coming", ("Ravi", "I am coming", [])),
])
def test_it_sends_the_thing_and_not_its_name(sent, said, what):
    assert sent.run(said)[0] == "reply"
    assert sent.sent == [what]


@pytest.mark.parametrize("said", [
    "send my holiday photos to Ravi on WhatsApp", "tell me a joke", "tell Ravi to come early",
    "type my address in the chrome search bar", "write my address in notepad"])
def test_what_it_does_not_fully_understand_goes_to_the_ai(sent, ai, said):
    ai.replies.append("Hm.")
    assert sent.run(said) == ("reply", "Hm.") and sent.sent == []


def test_it_knows_the_state_of_the_laptop(make_brain, ai, monkeypatch):
    from benchmate import state, system
    monkeypatch.setattr(state, "battery", lambda: (41, False))
    monkeypatch.setattr(state, "connected", lambda: True)
    monkeypatch.setattr(system, "volume", lambda: (30, False))
    monkeypatch.setattr(system, "windows_open", lambda: [
        (1, "Private letter - Word", "WINWORD.EXE"), (2, "Mail - Google Chrome", "chrome.exe")])
    brain = make_brain()
    line = state.summary()
    assert "battery 41%, not charging" in line and "volume 30%" in line
    assert "in front: Word" in line and "also open: Chrome" in line
    assert "Private letter" not in line  # titles can be private and this goes to the AI
    ai.replies.append("Hm.")
    brain.run("what do you make of all this")
    assert "The laptop right now" in str(ai.seen[-1])
    assert brain.run("what's the volume") == ("reply", "Volume is at 30 percent.")
    assert brain.run("which apps are open")[1] == "Word is in front. Also open: Chrome."


def test_without_internet_it_says_so_and_still_works(make_brain, ai, monkeypatch):
    from benchmate import state
    monkeypatch.setattr(state, "connected", lambda: False)
    brain = make_brain()
    monkeypatch.setattr(type(brain.config), "is_local", property(lambda config: False))
    kind, text = brain.run("write me an essay about gears please")
    assert kind == "error" and "offline" in text and not ai.seen
    assert brain.run("am I online")[1].startswith("No")
    assert brain.run("what is 25 percent of 480")[1] == "120"


def test_it_warns_before_the_battery_is_empty(make_brain, monkeypatch):
    from benchmate import state
    brain, said, level = make_brain(), [], [(40, False)]
    monkeypatch.setattr(brain, "notice", lambda text, every=0: said.append(text))
    monkeypatch.setattr(state, "battery", lambda: level[0])
    for level[0] in ((40, False), (15, False), (14, False), (6, False), (5, False)):
        brain.watch_power()
    assert len(said) == 2 and "15 percent" in said[0] and "6 percent" in said[1]
    for level[0] in ((5, True), (12, False)):
        brain.watch_power()
    assert len(said) == 3


@pytest.mark.parametrize("heard, meant", [
    ("moved the report from downloads to documents", "move the report from downloads to documents"),
    ("import test.sdl", "import test.stl"),
    ("the motors moved the arm", "the motors moved the arm"),
    ("What is 10% of AD?", "What is 10% of 80?"), ("volume to fitty", "volume to 50"),
    ("remind me in tin minutes to call", "remind me in 10 minutes to call"),
    ("write an ad for the shop", "write an ad for the shop"),
    ("what is 10% of a dirty engine", "what is 10% of a dirty engine"),
])
def test_words_nobody_would_say_to_it(make_brain, heard, meant):
    assert make_brain().names.fix(heard) == meant


def test_no_word_is_lost_next_to_a_name(make_brain, monkeypatch):
    """Names are put right in what was said. The words around them stay, whatever they are."""
    from benchmate.names import KNOWN
    names = make_brain().names
    monkeypatch.setattr(names, "own", lambda: [
        *KNOWN, "Autodesk Fusion", "Bambu Studio", "Notepad", "Wind Tunnel", "Robot Arm"])
    names.met("Ravi Kumar")
    lost = []
    for name in ("Notepad", "Word", "Google Chrome", "Bambu Studio", "Wind Tunnel"):
        for word in ("add", "and", "to", "it", "now", "in", "on", "then", "write", "please", "for",
                     "with", "that", "paste", "close", "put", "a", "the", "is", "again", "motors",
                     "tomorrow", "hello", "ten"):
            for said in (f"open {name} {word} the last one", f"in the open {name} {word} my line",
                         f"{word} it in {name} {word} here"):
                got = names.fix(said)
                if [w for w in said.lower().split() if w not in got.lower().split()
                        and w not in name.lower().split()]:
                    lost.append(f"{said} -> {got}")
    assert not lost, lost[:12]


@pytest.mark.parametrize("said, does", [
    ("send a joke to Ravi", "AI"), ("send a message to Ravi", "asks"),
    ("send good morning to Ravi", ("Ravi", "Good morning", []))])
def test_what_is_sent_without_naming_whatsapp(sent, ai, monkeypatch, said, does):
    ai.replies.append("Hm.")
    monkeypatch.setattr(sent, "ask_for", lambda question: "see you")
    reply = sent.run(said)
    if does == "AI":
        assert reply[1] == "Hm." and not sent.sent
    else:
        assert sent.sent == [("Ravi", "See you", []) if does == "asks" else does]


def test_it_reminds_every_day(make_brain, monkeypatch):
    brain, told = make_brain(), []
    assert "09:00" in brain.run("remind me every day at 9 to drink water")[1]
    assert not brain.companion.reminders()
    monkeypatch.setattr(brain, "emit", lambda kind, task, value: told.append((kind, value)))
    monkeypatch.setattr(brain.schedule, "due", lambda now: ["remind me to drink water"])
    brain._run_due()
    assert told == [("reminder", "Drink water")]


def test_do_it_again_and_what_it_is(make_brain, ai, monkeypatch):
    from benchmate import system
    brain, put = make_brain(), []
    monkeypatch.setattr(system, "windows_open", lambda: [(1, "Untitled - Notepad", "Notepad.exe")])
    monkeypatch.setattr(brain, "write_in", lambda app, text: put.append(text) or "Wrote it.")
    brain.run("what is 15 percent of 800")
    brain.run("write it in notepad")
    brain.run("do it again")
    assert put == ["120", "120"]  # the answer, and not "Wrote it."


@pytest.mark.parametrize("rows, total, right", [
    (["Rent: 5000", "Food: 3,000", "=SUM(A2:A3)"], False,
     [["Rent", 5000], ["Food", 3000], ["Total", "=SUM(B1:B2)"]]),
    ([["Item", "Cost"], ["Rent", "5000"]], True,
     [["Item", "Cost"], ["Rent", 5000], ["Total", "=SUM(B1:B2)"]]),
    ([["A", "2", "3"], ["Sum", "=SUM(B1:C1)"]], False, [["A", 2, 3], ["Sum", "=SUM(B1:C1)"]]),
    ([["Item", "Qty", "Cost"], ["M3", "4", "10"], ["", "", "=SUM(C2:C2)"]], False,
     [["Item", "Qty", "Cost"], ["M3", 4, 10], ["Total", "", "=SUM(C1:C2)"]]),
    ([], True, []), (["Time 10:30, room 4"], False, [["Time 10:30", "room 4"]]),
])
def test_rows_from_the_ai_add_up(rows, total, right):
    from benchmate import sheets
    assert sheets.table(rows, total) == right


def test_a_new_notepad_gets_the_words_and_not_the_old_one(make_brain, monkeypatch):
    from benchmate import system
    brain, there, put = make_brain(), [(1, "*Untitled - Notepad", "Notepad.exe")], []
    monkeypatch.setattr(system, "windows_open", lambda: list(there))
    monkeypatch.setattr(brain.toolbox, "plan", lambda name, given: SimpleNamespace(
        run=lambda: there.append((2, "Untitled - Notepad", "Notepad.exe"))))
    monkeypatch.setattr(brain.desktop, "find_exactly", lambda window: window)
    monkeypatch.setattr(brain.desktop, "put_text", lambda window, text: put.append(
        (window[0], text)))
    brain.run("Open a new Notepad and write hello.")
    assert put == [(2, "Hello")] and len(there) == 2


def test_the_next_step_waits_for_the_window_that_was_opened(make_brain, monkeypatch):
    from benchmate import commands, system
    front, did = [10], []
    monkeypatch.setattr(system, "in_front", lambda: front[0])
    monkeypatch.setattr(system, "settle", lambda before: did.append(f"wait {before}"))
    monkeypatch.setattr(commands, "_open", lambda brain, m: lambda: did.append(m[1]) or "Opened.")
    monkeypatch.setattr(commands, "_shortcut", lambda brain, keys: did.append(keys) or "Done.")
    only = [(commands.re.compile(r"open (\w+)"), commands._open)]
    monkeypatch.setattr(commands, "PATTERNS", only)
    make_brain().run("open report and print it")
    assert did == ["report", "wait 10", "ctrl+p"]


@pytest.mark.parametrize("said, text", [
    ("tell Ravi I am leaving now", "I am leaving now"),
    ("message Ravi saying thank you", "Thank you"),
    ("can you message Ravi on WhatsApp saying call me please", "Call me please"),
])
def test_the_end_of_a_message_is_part_of_it(sent, said, text):
    assert sent.run(said)[0] == "reply"
    assert sent.sent == [("Ravi", text, [])]


@pytest.mark.parametrize("said, meant", [
    ("open Chrome please", "open Chrome"), ("Hey Jarvis, mute it now, thanks.", "mute it"),
    ("send the report to Ravi now", "send the report to Ravi")])
def test_polite_words_around_a_command(said, meant):
    from benchmate.commands import tidy
    assert tidy(said) == meant


def test_closing_a_page_leaves_the_other_tabs(make_brain, monkeypatch):
    from benchmate import system
    brain, did = make_brain(), []
    monkeypatch.setattr(system, "windows_open", lambda: [
        (2, "Lofi mix - YouTube - Google Chrome", "chrome.exe"), (3, "a - Notepad", "notepad.exe")])
    monkeypatch.setattr(system, "bring_forward", lambda handle, settle=0: did.append(handle))
    monkeypatch.setattr(system, "arrange", lambda *given: did.append(given[1]) or "Done.")
    monkeypatch.setattr(brain.desktop, "use_front", lambda look=True: None)
    monkeypatch.setattr(brain.desktop, "press", lambda keys, look: did.append(keys))
    brain.run("close youtube")
    brain.run("close chrome")
    brain.run("close notepad")
    assert did == [2, "ctrl+w", "close", "close"]


def test_a_file_that_no_program_opens_is_made_all_the_same(make_brain, monkeypatch, home):
    from benchmate import windows
    opened = []
    monkeypatch.setattr(windows, "open_with_default", opened.append)
    monkeypatch.setattr(windows, "can_open", lambda path: False)
    brain = make_brain()
    answer = brain.run("make a word document called plan")[1]
    assert "No program on this laptop opens .docx files yet." in answer
    assert opened == [] and brain.made_lately()[0].name == "plan.docx"


def test_a_voice_change_heard_a_little_wrong(make_brain):
    brain = make_brain()
    brain.run("Check your voice to Nora.")
    assert brain.config.voice_name == "Nora"


def test_repeat_that_says_it_again_and_does_nothing(make_brain, monkeypatch):
    from benchmate import system
    brain, did = make_brain(), []
    monkeypatch.setattr(system, "set_volume", lambda level: did.append(level) or "Volume 40.")
    brain.run("volume 40")
    assert brain.run("Repeat that.")[1] == "Volume 40." and did == [40]
    brain.run("do it again")
    assert did == [40, 40]


def test_undo_means_the_move_that_was_just_made(make_brain, monkeypatch, home):
    from benchmate import commands
    pressed = []
    monkeypatch.setattr(commands, "_shortcut", lambda brain, keys: pressed.append(keys) or "Done.")
    (home / "Lab").mkdir()
    (home / "wing.stl").write_text("x")
    brain = make_brain()
    brain.run("move wing.stl to Lab")
    assert (home / "Lab" / "wing.stl").exists()
    brain.run("undo that")
    assert (home / "wing.stl").exists() and pressed == []
    brain.run("undo that")
    assert pressed == ["ctrl+z"]


@pytest.mark.parametrize("said, does", [
    ("search youtube for drones and play the first one", False),
    ("search youtube for salt and pepper", True)])
def test_a_second_task_is_not_searched_for(make_brain, said, does):
    from benchmate import commands
    assert (commands.find(make_brain(), said) is not None) is does


def test_what_worked_once_is_repeated_later(tmp_path):
    memory = Memory(Store(tmp_path / "x.db"))
    way = [("start_app", {"name": "Fusion"}), ("open_url", {"url": "https://a.example"})]
    memory.worked("get my workbench ready", way, True)
    assert memory.known_way("get my workbench ready") == []
    memory.store.run("UPDATE ways SET time=time-601")
    assert memory.known_way("Get my workbench ready, please.") == way


def look_up(name):
    return [("open_url", {"url": f"https://parts.example/{name}", "browser": "default"}),
            ("save_page", {"name": f"{name} datasheet"})]


def test_a_request_like_two_others_needs_no_ai(tmp_path):
    memory = Memory(Store(tmp_path / "x.db"))
    memory.worked("get the datasheet of the BMI270", look_up("BMI270"), True)
    assert memory.known_way("get the datasheet of the ESP32") == []  # one example is not enough
    memory.worked("get the datasheet of the MPU6050", look_up("MPU6050"), True)
    assert memory.known_way("Get the datasheet of the TB6612.") == look_up("TB6612")
    assert memory.known_way("get the datasheet of the TB6612 and mail to Ravi") == []
    assert memory.known_way("get the price of the TB6612") == []
    assert memory.known_way("get the datasheet of this") == []
    memory.forget_way("get the datasheet of the TB6612")  # "that's wrong"
    assert memory.known_way("get the datasheet of the TB6612") == []


def test_wrong_makes_it_forget_how(make_brain):
    brain = make_brain()
    brain.memory.worked("get my plan ready", [("start_app", {"name": "Chrome"})], True)
    brain.memory.worked("get my plan ready", [("start_app", {"name": "Chrome"})], True)
    brain.last_request = "get my plan ready"
    assert "What did you want?" in brain.run("No, that's wrong.")[1]
    assert brain.memory.known_way("get my plan ready") == []
