"""Starts the real Benchmate and uses it from outside, the way a person would. Windows only."""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from show import picture

from benchmate.desktop import Desktop

home = Path(tempfile.mkdtemp()).resolve()
os.environ["BENCHMATE_HOME"] = str(home)
(home / "Documents").mkdir()
config = {"folders": [str(home / "Documents")], "voice": False, "name": "Sam"}
(home / "config.json").write_text(json.dumps(config))
user32, failed = ctypes.windll.user32, 0
PORT = 9333
START = [sys.executable, "-c", "import webview; webview.settings['REMOTE_DEBUGGING_PORT'] = "
         f"{PORT}; from benchmate.ui import main; main()"]


def look_inside():
    """What the page itself says went wrong."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as play:
        try:
            for page in play.chromium.connect_over_cdp(
                    f"http://127.0.0.1:{PORT}", timeout=15000).contexts[0].pages:
                page.set_default_timeout(8000)
                page.on("pageerror", lambda error: print("PAGE ERROR", error))
                print("PAGE", page.url, page.evaluate(
                    """async () => {
                    const late = new Promise(r => setTimeout(() => r("no answer"), 4000));
                    let hello; try { hello = await Promise.race([
                      window.pywebview.api.ask("hello", []), late]);
                    } catch (e) { hello = String(e); }
                    return [document.documentElement.dataset.view, document.visibilityState,
                      Object.keys(window.pywebview?.api || {}), hello,
                      document.querySelector("#page")?.innerText.slice(0, 200)]; }"""), flush=True)
        except Exception as error:
            print("LOOK", type(error).__name__, str(error)[:600], flush=True)



def until(done, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        if value := done():
            return value
        time.sleep(0.2)
    return None


def check(name, fine):
    global failed
    failed += not fine
    print("PASS" if fine else "FAIL", name, flush=True)
    if not fine:
        picture(name)


def shown(title):
    handle = user32.FindWindowW(None, title)
    box = (ctypes.c_long * 4)()
    user32.GetWindowRect(ctypes.c_void_p(handle), box)
    return handle if handle and user32.IsWindowVisible(handle) and box[2] > 0 else 0


began = time.time()
app = subprocess.Popen(START)
main = until(lambda: shown("Benchmate"))
check(f"the window opens ({time.time() - began:.1f}s)", main)
desktop = Desktop()
desktop.use((main, "Benchmate", "python.exe"))
ready = until(lambda: "get you set up" in desktop.read(), 40)
check(f"the first page is there ({time.time() - began:.1f}s)", ready)
time.sleep(1)
picture("first run")
try:
    for _ in range(4):
        if "private and free" not in desktop.read().lower():
            desktop.scroll(True)
    desktop.click(desktop.named("private and free"))
except Exception:
    look_inside()
    app.terminate()
    raise
picture("first run, private")
desktop.click(desktop.named("Start"))
time.sleep(2)
desktop.read()
desktop.type(desktop.named("type a request"), "what is 15% of 800", True)
check("a typed command is answered", until(lambda: "120" in desktop.read(), 10))
desktop.type(desktop.named("type a request"), "add order propellers to my list", True)
desktop.click(desktop.named("Today"))
for _ in range(20):  # the page can be drawn a moment before Windows lists what is on it
    if "ropellers" in desktop.read():
        break
    time.sleep(0.5)
check("the to-do is on the Today page", "ropellers" in desktop.read())
picture("today")
desktop.click(desktop.named("Talk"))
desktop.type(desktop.named("type a request"), "timer 6 seconds", True)
time.sleep(1)
picture("talk")
subprocess.Popen(["notepad.exe"])
time.sleep(1)
user32.PostMessageW(main, 0x10, 0, 0)
check("closing only hides it", until(lambda: not shown("Benchmate"), 10)
      and app.poll() is None)
notepad = until(lambda: user32.FindWindowW("Notepad", None), 10)
user32.SetForegroundWindow(notepad)
front = user32.GetForegroundWindow()
bar = until(lambda: shown("Benchmate bar"), 20)
check("the reminder shows the small bar", bar)
time.sleep(1)
check("without taking the keyboard", user32.GetForegroundWindow() == front)
picture("bar")
check("which goes away by itself", until(lambda: not shown("Benchmate bar"), 15))
again = subprocess.run(START, timeout=60)
check("starting it again shows the running one",
      again.returncode == 0 and until(lambda: shown("Benchmate"), 10))
app.terminate()
print("failed:", failed)
os._exit(1 if failed else 0)
