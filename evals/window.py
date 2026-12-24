"""Drives the real window against a real model and takes pictures of it. Not part of pytest."""

import argparse
import os
import tempfile
import time
import tkinter as tk
from pathlib import Path

from PIL import ImageGrab

options = argparse.ArgumentParser()
options.add_argument("--url", default="")
options.add_argument("--model", default="")
options = options.parse_args()

home = Path(tempfile.mkdtemp()).resolve()
os.environ["BENCHMATE_HOME"] = str(home / "data")
downloads, project = home / "Downloads", home / "Documents" / "drone"
downloads.mkdir()
project.mkdir(parents=True)


def put(name):
    (downloads / name).write_text("x")
    os.utime(downloads / name, (time.time() - 9999,) * 2)  # old enough to be sorted


for name in ("BME280-datasheet.pdf", "esp32_pinout.png", "invoice.pdf", "motor_test.ino"):
    put(name)
(project / "main.ino").write_text("int speed = 10;\n")

from benchmate.config import Config  # noqa: E402
from benchmate.settings import SettingsWindow  # noqa: E402
from benchmate.ui import Window  # noqa: E402

root = tk.Tk()
window = Window(root, Config(
    folders=[str(downloads), str(home / "Documents")], projects=[str(project)],
    url=options.url, model=options.model,
))


def until(done, seconds=600):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        if done():
            return
        time.sleep(0.02)
    picture("problem")
    raise SystemExit("TIMEOUT\n" + window.output.get("1.0", "end"))


def finished():
    until(lambda: not any(t.busy for t in window.brain.tasks.values()) and window.events.empty())


def picture(name, box=root):
    box.lift()
    for _ in range(25):
        root.update()
        time.sleep(0.02)
    x, y = box.winfo_rootx(), box.winfo_rooty()
    area = (x, y, x + box.winfo_width(), y + box.winfo_height())
    ImageGrab.grab(area, xdisplay=os.environ.get("DISPLAY")).save(f"{name}.png")


picture("1-home")
window._send("it works, motors spin")
finished()
(project / "main.ino").write_text("int speed = 99;\n")
window._send("what changed")
finished()
picture("2-what-changed")

start = time.time()
window._show(0)
window.entry.focus_force()
window.entry.insert(0, "Sort my Downloads folder")
window.entry.event_generate("<Return>")
until(lambda: window.questions)
print(f"asked for approval after {time.time() - start:.0f}s")
window.entry.focus_force()
window.entry.event_generate("<Return>")
window.entry.event_generate("<space>")
root.update()
assert window.questions, "a key press approved something"
briefing = window.brain.submit("briefing")
until(lambda: not briefing.busy)
print("a second task finished while the first one waited")
picture("3-approval")
window.approve_button.invoke()
finished()
picture("4-done")
assert (downloads / "Documents" / "invoice.pdf").exists()

task = window.brain.tasks[window.shown]
print(window.brain.save_routine("tidy up", task.steps))
put("new.pdf")
window._send("tidy up")
finished()
assert (downloads / "Documents" / "new.pdf").exists(), "the routine did nothing"

window._on_notice(0, "Your board just crashed: Guru Meditation Error")
window._show(0)
picture("5-notice")
settings = SettingsWindow(root, window.config, window._apply_settings)
settings._test()
until(lambda: "works" in settings.result.cget("text"))
picture("6-settings", settings.box)
tabs = next(c for c in settings.box.winfo_children() if c.winfo_class() == "TNotebook")
for i in range(1, 4):
    tabs.select(i)
    picture(f"{6 + i}-settings", settings.box)
settings._save()
window._send("help")
finished()
print("settings saved and everything restarted")
window.quit()
