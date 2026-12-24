"""Says the wake phrase to the real windows, over another program. Windows only."""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from show import picture

home = Path(tempfile.mkdtemp()).resolve()
os.environ["BENCHMATE_HOME"] = str(home)
(home / "config.json").write_text(json.dumps(
    {"folders": [str(home)], "voice": False, "ready": True}))

import webview  # noqa: E402

from benchmate import system  # noqa: E402
from benchmate.config import Config  # noqa: E402
from benchmate.ui import Shell  # noqa: E402

user32, failed = ctypes.windll.user32, 0


def check(name, fine):
    global failed
    failed += not fine
    print("PASS" if fine else "FAIL", name, flush=True)


def place(handle):
    box = (ctypes.c_long * 4)()
    user32.GetWindowRect(ctypes.c_void_p(handle), box)
    return tuple(box)


def size(handle):
    left, top, right, bottom = place(handle)
    return right - left, bottom - top


def drawn(handle):
    """How much of the window has something in it besides the background."""
    from PIL import ImageGrab
    shot = ImageGrab.grab(place(handle)).convert("RGB")
    shot = shot.crop((4, 4, shot.width - 4, shot.height - 4))
    colours = shot.getcolors(1 << 24)
    return 1 - max(colours)[0] / (shot.width * shot.height)


def steps(shell):
    try:
        shell.app.greeted.wait(30)
        time.sleep(4)
        subprocess.Popen(["notepad.exe"])
        time.sleep(4)
        notepad = system.find_window("notepad")[0]
        system.bring_forward(notepad)
        bar = shell.bar.handle
        for turn in (1, 2):
            began = time.time()
            shell.send({"kind": "wake"})
            while place(bar)[0] < 0 and time.time() - began < 5:
                time.sleep(0.002)
            check(f"turn {turn}: the pill is there after {(time.time() - began) * 1000:.0f} ms",
                  time.time() - began < 0.3)
            while drawn(bar) < 0.03 and time.time() - began < 5:
                pass
            check(f"it is drawn after {(time.time() - began) * 1000:.0f} ms",
                  time.time() - began < 0.6)
            for number in range(20):
                shell.send({"kind": "level", "value": 0.3 + number % 4 / 6})
                time.sleep(0.03)
                shell.idle_since = time.time()
            picture(f"pill {turn}")
            check(f"it is small: {size(bar)}", size(bar)[1] < 110 * shell.scale)
            check("the keyboard stays in Notepad", system.in_front() == notepad)
            shell.send({"kind": "partial", "text": "what is fifteen percent of eight hundred"})
            shell.send({"kind": "reply", "task": 1, "text": "120\nThat is fifteen percent."})
            time.sleep(1)
            check(f"the answer is drawn: {drawn(bar):.3f}", drawn(bar) > 0.005)
            picture(f"answer {turn}")
            check(f"it grows for the answer: {size(bar)}", size(bar)[1] > 150 * shell.scale)
            shell.idle_since = 0
            time.sleep(2)
            check("it goes away", place(bar)[0] < 0)
        # A typed task that goes on in another program: what it does, and a way to stop it
        task = shell.app.brain.submit("click the zebra button")  # it looks for it for a while
        time.sleep(1.2)
        check(f"the step is shown: {place(bar)}", place(bar)[0] >= 0 and size(bar)[1] < 110 * (
            shell.scale))
        picture("working")
        left, top, right, bottom = place(bar)
        x, y = right - int(60 * shell.scale), (top + bottom) // 2
        shell.make_way(x, y)
        check("it moves away for a click below it", place(bar)[0] < 0)
        shell.app.stop()
        check("stopped", not task.busy or not task.thread.join(1) and not task.busy)
    except Exception as error:
        check(f"no error, but {type(error).__name__}: {error}", False)
    print("done", flush=True)
    os._exit(1 if failed else 0)


shell = Shell(webview, Config.load(), hidden="--hidden" in sys.argv)
threading.Thread(target=steps, args=(shell,), daemon=True).start()
shell.run()
