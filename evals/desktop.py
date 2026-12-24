"""Works in real Windows programs: Notepad, a file dialog, and a page built like WhatsApp.

Run it on a machine you are not using: it takes over the mouse and keyboard focus.
python evals/desktop.py [--program PATH --keys ctrl+i --file FILE]
"""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from show import picture

from benchmate import system, windows
from benchmate.desktop import ControlError, Desktop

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
    check("import the file", lambda: desktop.open_file(found, Path(options.file), options.keys))
    time.sleep(6)
    picture("file imported")
    sys.exit(1 if failed else 0)

(folder / "hello.txt").write_text("Words from a file.")
subprocess.Popen(["notepad.exe"])
notepad = check("find Notepad", lambda: window("notepad"))
seen = check("read Notepad", lambda: desktop.use(notepad))
print(seen)
check("type into it", lambda: need(
    desktop.type(desktop.named("text editor"), "Typed by Benchmate", False), "Typed"))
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
title = check("open a chat", lambda: need(desktop.open_chat(chat, "Ravi Kumar"), "Ravi Kumar"))
check("send a message", lambda: desktop.send_chat(title, "I'll be ten minutes late"))
drawing = folder / "AVION v12.step"
drawing.write_text("ISO-10303-21;")
photo = Path(system.screenshot(folder).removeprefix("Saved ").strip().rstrip("."))
check("send files", lambda: desktop.send_chat(title, "", [drawing, photo]))
time.sleep(1)
check("everything arrived", lambda: [need(desktop.read(), t) for t in (
    "SENT I'll be ten minutes late", "SENTFILE AVION v12.step", f"SENTFILE {photo.name}")][:0])
picture("chat")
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
