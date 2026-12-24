"""How long each step takes inside real Windows programs, and how fast Stop is.

    python evals/speed.py
"""

import http.server
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

home = Path(tempfile.mkdtemp())
os.environ["BENCHMATE_HOME"] = str(home / "data")
sys.path.insert(0, str(Path(__file__).parents[1]))

from benchmate import system, windows  # noqa: E402
from benchmate.desktop import ControlError, Desktop  # noqa: E402
from benchmate.steps import parse_all  # noqa: E402

ROWS = "".join(
    f'<li><a href="#r{n}">Result number {n}</a> <span>Some words about result {n}</span> '
    f'<button>Save {n}</button></li>' for n in range(1, 401))
PAGE = f"""<!doctype html><title>Parts shop</title><h1>Parts shop</h1>
<input aria-label="Search parts" id=q> <button onclick="add()">Add part</button>
<button onclick="setTimeout(add, 700)">Add slowly</button>
<a href="/second">Second page</a> <a href="/late">Late page</a><p id=out>Nothing yet</p>
<ul>{ROWS}</ul><script>let n = 0;
function add() {{ out.textContent = 'Added ' + (++n) + ' ' + q.value }}</script>"""
SECOND = ("<!doctype html><title>Second page</title>"
          "<button onclick=\"out.textContent='Home we go'\">Go back home</button>"
          "<p id=out>You made it")


class Shop(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/never":
            time.sleep(60)
        if self.path == "/late":
            time.sleep(1.5)
        body = (PAGE if self.path == "/" else SECOND).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Shop)
threading.Thread(target=server.serve_forever, daemon=True).start()
SHOP = f"http://127.0.0.1:{server.server_port}"
desktop, times, failed = Desktop(), {}, 0


def step(place, name, job, wanted=""):
    global failed
    began = time.perf_counter()
    try:
        out = str(job())
        right = wanted in out
    except Exception as error:
        out, right = f"{type(error).__name__}: {error}", False
    took = time.perf_counter() - began
    times.setdefault(place, []).append(took)
    failed += not right
    print(f"{'PASS' if right else 'FAIL'} {took:6.2f}s  {place}: {name}"
          + ("" if right else f"  {out[:700]!r}"), flush=True)
    return out


def find(name, seconds=30):
    end = time.time() + seconds
    while True:
        try:
            return desktop.find(name)
        except ControlError:
            if time.time() > end:
                raise
            time.sleep(0.3)


def click(label):
    return lambda: desktop.click(desktop.named(label))


def steps(*lines):
    """What the AI does with one call."""
    def job():
        for one in parse_all(list(lines)):
            desktop.do(one, desktop.target(one))
        return desktop.shown()
    return job


def main():
    subprocess.Popen([windows._browser_path("edge"), "--no-first-run", "--new-window",
                      f"--user-data-dir={home / 'edge'}", SHOP])
    shop = find("Parts shop")
    time.sleep(4)
    step("browser", "look at a page with 800 things", lambda: desktop.use(shop), "Search parts")
    step("browser", "look again", desktop.read, "Search parts")
    step("browser", "fill in the search field",
         lambda: desktop.type(desktop.named("search parts"), "motor", False), "motor")
    step("browser", "click a button", click("add part"), "Added 1 motor")
    step("browser", "click it again", click("add part"), "Added 2 motor")
    step("browser", "click one that answers after 0.7 s", click("add slowly"), "Added 3 motor")
    step("browser", "follow a link", click("second page"), "You made it")
    step("browser", "press alt+left", lambda: desktop.press("alt+left"), "Search parts")
    step("browser", "follow a link to a slow page", click("late page"), "You made it")

    step("browser", "go back and do five steps in one go", steps(
        "press alt+left", 'type "wing" in search parts', "click add part", "scroll down",
        "click Save 60"), "Parts shop")
    step("browser", "press a shortcut without looking",
         lambda: desktop.press("ctrl+home", look=False))
    step("browser", "find something far down the page", click("Result number 390"), "Parts shop")

    folder = home / "Parts"
    folder.mkdir()
    for n in range(60):
        (folder / f"part {n:02}.txt").write_text("x")
    os.startfile(folder)
    parts = find("Parts - File Explorer")
    time.sleep(2)
    step("explorer", "look at a folder with 60 files", lambda: desktop.use(parts), "part 07")
    step("explorer", "select a file", click("part 07"), "part 07")
    step("explorer", "select another", click("part 09"), "part 09")

    subprocess.Popen(["notepad.exe"])
    pad = find("Notepad")
    step("notepad", "look at it", lambda: desktop.use(pad), "CAN USE")
    step("notepad", "type into it",
         lambda: desktop.type(desktop.named("text editor"), "The frame weighs 200 grams", False),
         "200 grams")
    step("notepad", "open the File menu", click("file"), "Save As")
    step("notepad", "close it again", lambda: desktop.press("esc"))

    os.startfile("ms-settings:about")
    settings = find("Settings")
    time.sleep(3)
    step("settings", "look at it", lambda: desktop.use(settings), "CAN USE")
    print()
    for place, took in times.items():
        print(f"MEDIAN {statistics.median(took):5.2f}s  worst {max(took):5.2f}s  {place}")
    every = [t for took in times.values() for t in took]
    print(f"ALL    {sum(every):5.1f}s for {len(every)} steps")
    for name in ("msedge.exe", "notepad.exe", "SystemSettings.exe"):
        subprocess.run(["taskkill", "/f", "/im", name], check=False, capture_output=True)
    print([w[1] for w in system.windows_open()])
    return failed


if __name__ == "__main__":
    code = main()
    print("All checks passed!" if not code else f"{code} failed")
    sys.stdout.flush()
    os._exit(1 if code else 0)
