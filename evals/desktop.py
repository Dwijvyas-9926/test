"""Works in real Windows programs: Notepad, a file dialog, and a page built like WhatsApp.

Run it on a machine you are not using: it takes over the mouse and keyboard focus.
python evals/desktop.py [--program PATH --keys ctrl+i --file FILE]
"""

import argparse
import ctypes
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from show import picture

from benchmate import clips, seeing, system, windows
from benchmate.desktop import ControlError, Desktop
from benchmate.patience import Watch, wait
from benchmate.teach import Teacher

options = argparse.ArgumentParser()
options.add_argument("--program")
options.add_argument("--keys", default="ctrl+o")
options.add_argument("--file")
options = options.parse_args()
folder, desktop, failed = Path(tempfile.mkdtemp()).resolve(), Desktop(), 0


def check(name, job):
    global failed
    began = time.time()
    try:
        out = job()
        print(f"PASS {time.time() - began:5.1f}s {name}: {str(out)[:300]!r}", flush=True)
        return out
    except Exception as error:
        failed += 1
        print(f"FAIL {time.time() - began:5.1f}s {name}: {type(error).__name__}: {error}")
        picture(name)
        return None


def need(value, text):
    if text not in str(value):
        raise AssertionError(f"{text!r} is not in {str(value)[:1500]!r}")
    return value


def window(name, seconds=40):
    for _ in range(seconds * 2):
        try:
            return desktop.find(name)
        except ControlError:
            time.sleep(0.5)
    return desktop.find(name)


if options.program:
    subprocess.Popen([options.program])
    name = Path(options.program).stem
    for _ in range(8):
        time.sleep(10)
        print([w[1:] for w in system.windows_open()], flush=True)
    picture("program started")
    found = check("find the program", lambda: window(name, 5))
    print(check("read it", lambda: desktop.use(found)))
    if system.waits_for_answer(found[0]):  # a new program's first-time setup
        try:
            answer = desktop.open_file(found, Path(options.file), options.keys)
        except ControlError as error:
            answer = str(error)
        check("leave a program alone that waits for an answer", lambda: need(answer, "waiting"))
        # Going on would mean accepting the maker's terms, and that is for a person to do.
        sys.exit(1 if failed else 0)
    check("import the file", lambda: desktop.open_file(found, Path(options.file), options.keys))
    time.sleep(8)
    picture("file imported")
    said = str(check("it is still running", lambda: desktop.use(window(name, 5))))
    print(said)
    check("the file is in the program", lambda: need(
        said + " ".join(t for t, _ in seeing.screen((0, 0, 1024, 768))), Path(options.file).stem))
    sys.exit(1 if failed else 0)

(folder / "hello.txt").write_text("Words from a file.")
subprocess.Popen(["notepad.exe"])
notepad = check("find Notepad", lambda: window("notepad"))
seen = check("read Notepad", lambda: desktop.use(notepad))
print(seen)
check("type into it", lambda: need(
    desktop.type(desktop.named("text editor"), "Typed by Benchmate", False), "Typed"))
check("see what a field holds", lambda: need(desktop.read(), "Typed by Benchmate"))
check("select all by key", lambda: desktop.press("ctrl+a"))
check("dictate at the cursor", lambda: desktop.write_here("Dictated words"))
picture("notepad")
check("open a menu by name", lambda: need(desktop.click(desktop.named("file")), "Open"))
check("press escape", lambda: desktop.press("esc"))
check("side by side", lambda: system.arrange("notepad", "left"))
subprocess.Popen(["notepad.exe", str(folder / "hello.txt")])
second = check("find the second one", lambda: window("hello"))
check("import through the Open dialog", lambda: desktop.open_file(
    second, folder / "hello.txt", "ctrl+o"))
check("picture of one window", lambda: system.screenshot(folder, "hello"))
subprocess.Popen(["cmd", "/k", "title secrets"], creationflags=subprocess.CREATE_NEW_CONSOLE)
time.sleep(4)


def attempt(job):
    try:
        return job()
    except ControlError as error:
        return error


check("terminals stay off-limits", lambda: need(
    attempt(lambda: desktop.find("secrets")), "off-limits"))
subprocess.run(["taskkill", "/f", "/im", "cmd.exe", "/fi", "WINDOWTITLE eq *secrets*"])

page = Path(__file__).with_name("chat_page.html").resolve().as_uri()
subprocess.Popen([windows._browser_path("edge"), f"--app={page}", "--no-first-run",
                  f"--user-data-dir={folder / 'edge'}", "--window-size=1000,700"])
chat = check("find the chat window", lambda: window("whatsapp"))
time.sleep(4)


def which_one(name, look=desktop.open_chat):
    try:
        raise AssertionError(f"it opened {look(chat, name)}")
    except system.Several as several:
        names = sorted(n for n, _ in several.found)
        assert names == ["Ravi Kumar", "Ravi Shah"], several.found
        return sorted(several.found)


title = check("open a chat", lambda: need(desktop.open_chat(chat, "Ravi Kumar"), "Ravi Kumar"))
several = check("two people called Ravi are not guessed", lambda: which_one("Ravi"))
print("INFO the choice:", several)
check("open the one that was chosen", lambda: need(
    desktop.open_chat(chat, several[1][0], several[1]), "Ravi Shah"))
title = check("a full name needs no question",
              lambda: need(desktop.open_chat(chat, "ravi kumar"), "Ravi Kumar"))
check("send a message", lambda: desktop.send_chat(title, "I'll be ten minutes late"))
drawing = folder / "AVION v12.step"
drawing.write_text("ISO-10303-21;")
photo = Path(system.screenshot(folder).removeprefix("Saved ").strip().rstrip("."))
check("send files", lambda: desktop.send_chat(title, "", [drawing, photo]))
time.sleep(1)
check("everything arrived", lambda: [need(desktop.read(), t) for t in (
    "SENT I'll be ten minutes late", "SENTFILE AVION v12.step", f"SENTFILE {photo.name}")][:0])
picture("chat")
# The same without coming to the front: Notepad stays there while the chat is read.
def edge(name, size="900,600"):
    subprocess.Popen([
        windows._browser_path("edge"), f"--app={Path(__file__).with_name(name).resolve().as_uri()}",
        "--no-first-run", f"--user-data-dir={folder / 'edge'}", f"--window-size={size}"])


edge("writing_page.html")
writing = check("find the page to write in", lambda: window("Assistant test"))
time.sleep(3)
fronts, over = [], threading.Event()


def watch_the_front():
    while not over.wait(0.005):
        if system.in_front() not in (0, None, second[0]):
            fronts.append(time.perf_counter())


for start in ("another chat is open", "the window is minimised"):
    if start.startswith("another"):
        desktop.open_chat(chat, "Mum")
    else:
        ctypes.windll.user32.ShowWindow(chat[0], 6)
    system.bring_forward(second[0])
    time.sleep(1)
    fronts.clear()
    over.clear()
    threading.Thread(target=watch_the_front, daemon=True).start()
    with desktop.quietly():
        kumar = "Ravi Kumar", check(f"two Ravis are not guessed while {start}",
                                    lambda: which_one("Ravi", desktop.read_chat))[0]
        found = check(f"read the last message while {start}",
                      lambda: desktop.read_chat(chat, *kumar))
        print(found)
        last = [m for m in found[1] if not m.mine][-1].text if found else ""
        check("it is the right one", lambda: need(last, "2300 KV") and need(last, "5 inch props"))
        if start.startswith("another"):
            check("write it into the other page", lambda: desktop.put_text(writing, last))
            check("the page took it", lambda: need(
                desktop.peek(writing[0]), "The page has: Use 2300 KV"))
    over.set()
    flash = sum(b - a for a, b in zip(fronts, fronts[1:], strict=False) if b - a < 0.05)
    check(f"the user's window stayed in front ({flash * 1000:.0f} ms away from it)",
          lambda: need(str(flash < 0.4), "True"))

# The clipboard keeps what the user had on it, whatever Benchmate pastes meanwhile
from PIL import Image  # noqa: E402

history = clips.History()
clips.write("copied by the user\nsecond line")
history.look()
desktop.use(second)
desktop.write_here("borrowed")
history.look()
check("text survives a paste", lambda: need(clips.read().text, "copied by the user"))
check("history leaves out borrowed text", lambda: need(
    history.describe() if len(history.items) == 1 else "too many", "1. copied by the user"))
system.copy_files([drawing, photo])
desktop.write_here("borrowed")
check("copied files survive a paste", lambda: need(clips.read(), drawing.name))
system._powershell("Add-Type -AssemblyName System.Windows.Forms, System.Drawing; [System.Windows."
                   "Forms.Clipboard]::SetImage([System.Drawing.Image]::FromFile('" + str(photo)
                   + "'))")
desktop.write_here("borrowed")
check("a copied picture survives a paste", lambda: need(
    clips.read(), "%d by %d" % Image.open(photo).size))
check("read the text in a copied picture", lambda: need(
    " ".join(t for t, _ in seeing.read(clips.picture())), "2300"))
clips.write("a password", private=True)
history.look()
check("private copies are not remembered", lambda: need(str(len(history.items)), "1"))
subprocess.Popen(["explorer.exe", "/select,", str(drawing)])
time.sleep(8)  # its title changes while it opens
folder_window = next(w for w in system.windows_open() if w[2].lower() == "explorer.exe")
check("read a folder window", lambda: desktop.use(folder_window))
check("select a file by name", lambda: need(
    desktop.click(desktop.named(drawing.name)), "AVION"))
check("files selected in Explorer", lambda: need(system.selected_files(), drawing.name))
system.arrange(folder_window[1], "close")
os.environ["BENCHMATE_HOME"] = str(folder / "home")
from benchmate import checkup  # noqa: E402
from benchmate.brain import Brain  # noqa: E402
from benchmate.config import Config  # noqa: E402

report = checkup.run(Brain(Config(folders=[str(folder)]), lambda *event: None))
print(report)
check("the self test runs", lambda: need(report, "Clipboard: borrowed and put back")
      and need(report, "reads text in pictures"))
print("INFO drives", system.removable_drives())

art = Path(__file__).with_name("drawn_page.html").resolve().as_uri()
subprocess.Popen([windows._browser_path("edge"), f"--app={art}", "--no-first-run",
                  f"--user-data-dir={folder / 'edge'}", "--window-size=900,600"])
drawn = check("find the program that draws its own buttons", lambda: window("Slicer test"))
time.sleep(3)
print(check("read text from the screen", lambda: need(desktop.use(drawn), "Slice plate")))
picture("drawn")
check("click text on the screen", lambda: desktop.click(desktop.named("slice plate")))
system.arrange("slicer test", "right")
system.arrange("assistant test", "left")  # in front, with the other one beside it
watch = Watch(desktop.peek(drawn[0]))
check("notice when it is done", lambda: need(wait(
    lambda: watch.look(desktop.peek(drawn[0])), threading.Event(), 1, 0.02), "Slicing complete"))

teacher = Teacher()
check("start watching", teacher.start)
time.sleep(1)


def click_like_a_person(label):
    """The real mouse, so the watching sees what it would see from a person."""
    left, top, right, bottom = desktop._items[desktop.named(label) - 1].box
    ctypes.windll.user32.SetCursorPos((left + right) // 2, (top + bottom) // 2)
    for flag in (2, 4):
        ctypes.windll.user32.mouse_event(flag, 0, 0, 0, 0)
        time.sleep(0.15)
    time.sleep(1)


desktop.use(window("whatsapp"))
desktop.type(desktop.named("search or start a new chat"), "ravi", False)
time.sleep(0.5)
desktop.read()
check("click as a person", lambda: click_like_a_person("Ravi Kumar"))
steps = check("learn a click", lambda: need(teacher.stop(), "'Ravi Kumar'"))
check("find it again by that name", lambda: desktop.label(desktop.named("Ravi Kumar")))
check("a part of two names is not guessed", lambda: need(
    attempt(lambda: desktop.named("Ravi")), "can mean"))
print(steps, teacher.skipped)
check("an unknown person stops it", lambda: need(
    attempt(lambda: desktop.open_chat(chat, "Nobody Here")), "nothing was sent"))
check("battery, lock state, idle time", lambda: (system.locked(), system.idle_seconds()))
check("dark mode", lambda: (system.dark_mode(True), system.dark_mode(False)))
for name, job in (("volume", lambda: system.set_volume(30)),
                  ("brightness", lambda: system.set_brightness(50))):
    try:  # test machines often have no sound card or screen to dim
        print("INFO", name, job())
    except Exception as error:
        print("INFO", name, "not available here:", error)
print("failed:", failed)
os._exit(1 if failed else 0)
