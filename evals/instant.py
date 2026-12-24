"""Everyday requests in the user's own words, on real Windows, timed from the request to the answer.
None of them may need the AI, except for writing the report.

    python evals/instant.py
"""

import http.server
import os
import re
import subprocess
import threading
import time

import speed  # sets the folder for Benchmate's own data before anything of it is loaded
from stop import PretendAI

from benchmate import system, windows
from benchmate.brain import Brain
from benchmate.config import Config
from benchmate.workshop import solids

failed = 0
REPORT = """# Shapes of drone frames
X frames are the most common [1]. ## Details
- H frames have more room [2]."""


def titles():
    return "\n".join(f"{w[1]} ({w[2]})" for w in system.windows_open())


def main():
    global failed
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), PretendAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    events = []

    def front_end(kind, task, value):
        events.append((kind, value))
        if kind == "approval":
            value.answer(True, True)
        elif kind == "choice":
            threading.Thread(target=lambda: value.pick(0) if value.options else value.say("yes")
                             ).start()
    folder = speed.home / "Documents"
    folder.mkdir()
    (folder / "flight notes.txt").write_text("The frame weighs 200 grams.")
    config = Config(folders=[str(folder)], model="pretend",
                    url=f"http://127.0.0.1:{server.server_port}/v1")
    brain = Brain(config, front_end)
    brain.index.refresh()

    def ask(request, most, wanted, seen=titles, *ai):
        """most: seconds the answer may take. wanted: must be seen soon after it."""
        global failed
        PretendAI.next[:] = ai
        events.clear()
        began = time.perf_counter()
        task = brain.submit(request)
        task.thread.join(most * 3 + 5)
        took, end = time.perf_counter() - began, time.monotonic() + 6
        if task.busy:
            brain.stop(task.id)
        while not (there := re.search(wanted, seen() or "", re.I)) and time.monotonic() < end:
            time.sleep(0.2)
        ended = time.perf_counter() - began
        said = next((v for k, v in events[::-1] if k in ("reply", "error")), "")
        fine = bool(there) and took < most
        failed += not fine
        print(f"{'PASS' if fine else 'FAIL'} {took:5.2f}s (seen after {ended:5.2f}s)  {request}"
              f"  -> {str(said)[:110]!r}", flush=True)
        if not fine:
            print("     steps:", [v for k, v in events if k == "step"][-8:])
            print("     it shows:", repr((seen() or "")[:500]))

    def page(name):
        def seen():
            try:
                return brain.desktop.peek(system.find_window(name)[0])
            except Exception as error:
                return str(error)
        return seen

    ask("Open chrome browser.", 6, r"\(chrome\.exe\)")
    ask("Open chrome browser.", 1, r"\(chrome\.exe\)")
    ask("open the calculator application", 6, "Calculator")
    ask("open notepad and type The frame weighs 200 grams", 8, "200 grams", page("Notepad"))
    ask("in notepad press ctrl a and then press ctrl c", 3, ".", titles)
    subprocess.Popen([windows._browser_path("edge"), "--no-first-run", "--new-window",
                      f"--user-data-dir={speed.home / 'edge'}", speed.SHOP])
    speed.find("Parts shop")
    time.sleep(3)
    ask("type motor in the search parts box", 3, 'motor', page("Parts shop"))
    ask("in edge click add part and then click add part", 3, "Added 2 motor", page("Parts shop"))
    ask("click on add slowly", 3, "Added 3 motor", page("Parts shop"))
    ask("find result number 40 on this page", 3, "Result number 40", page("Parts shop"))
    ask("click second page", 3, "Second page")
    ask("go back", 2, "Parts shop")
    ask("open settings and go to bluetooth", 5, "Settings")
    ask("open flight notes", 4, "flight notes")
    ask("search diffrent shapes of drone frames and prepare a 100 word report in word", 25,
        r"Shapes of drone frames\.docx",
        lambda: "\n".join(p.name for p in folder.rglob("*.docx")), REPORT)
    # The engineering part: tables, a 3D file, measurements
    solids.write(solids.box(100, 60, 5), folder / "bracket.stl")
    (folder / "flight log.csv").write_text("time (s),voltage (V)\n" + "\n".join(
        f"{i},{16.8 - i / 100:.2f}" for i in range(300)))
    brain.index.refresh()

    def answer():
        return str(next((v for k, v in events[::-1] if k in ("reply", "error")), ""))
    ask("what is the tap drill for M5", 1, r"^4\.2 mm", answer)
    ask("check bracket.stl for my A1 mini", 2, "fits the A1 Mini", answer)
    ask("plot voltage over time from the flight log", 6, r"flight log(?:\.png)? - ")
    ask("make a lab report from flight log.csv", 6, r"flight log.*\.docx",
        lambda: "\n".join(p.name for p in folder.rglob("*.docx")))
    for name in ("msedge.exe", "notepad.exe", "chrome.exe", "SystemSettings.exe",
                 "CalculatorApp.exe"):
        subprocess.run(["taskkill", "/f", "/im", name], check=False, capture_output=True)
    print("All checks passed!" if not failed else f"{failed} failed", flush=True)
    os._exit(1 if failed else 0)


if __name__ == "__main__":
    main()
