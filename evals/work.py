"""Whole jobs as an engineer would ask for them, with a real AI and real files and programs. Each
one is checked by looking at what came out of it, and timed.

    python evals/work.py --url http://localhost:11434/v1 --model benchmate [--only 3,7]

The key for a web AI is read from BENCHMATE_GROQ_KEY.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import speed  # sets the folder for Benchmate's own data before anything of it is loaded

from benchmate import chat, system, windows
from benchmate.brain import Brain
from benchmate.config import Config
from benchmate.workshop import solids

NOTES = """Test flight 14, Sunday
The quad weighs 650 grams with the 4S 1500 mAh battery.
Hover throttle was 38 percent. Flight time 7 minutes 20 seconds.
Motor 3 runs hot, 71 degrees after landing. The others are at 52 degrees.
The left front arm has a small crack near the motor mount.
To do before the next flight: swap motor 3, print a new arm, order propellers.
"""
documents_folder = speed.home / "Documents"
downloads = speed.home / "Downloads"
brain = None


def made(ending, *words):
    """A file with this ending that has all these words in it, wherever it was saved."""
    def check(said):
        for path in sorted(speed.home.rglob(f"*{ending}"), key=lambda p: -p.stat().st_mtime):
            if "data" in path.relative_to(speed.home).parts[:1]:
                continue
            try:
                text = brain.tool("read_file", {"path": str(path)})
            except Exception as error:
                text = f"{type(error).__name__}: {error}"
            if all(re.search(word, text, re.I) for word in words):
                return True
            print(f"       {path.name}: {text[:300]!r}")
        return False
    return check


def says(*words):
    return lambda said: all(re.search(word, said, re.I) for word in words)


def shows(window, *words):
    def check(said):
        try:
            seen = speed.desktop.peek(speed.find(window, 2)[0]) or ""
        except Exception as error:
            seen = f"{type(error).__name__}: {error}"
        if good := all(re.search(word, seen, re.I) for word in words):
            return good
        print("       it shows:", repr(seen[:400]))
        return False
    return check


def moved(said):
    return {p.name for p in (documents_folder / "Datasheets").glob("*")} == {"motor.pdf", "esc.pdf"}


def listed(said):
    todo = " ".join(t[1] for t in brain.companion.todos())
    print("       on the list:", todo)
    return says("motor", "arm|crack", "prop")(todo)


JOBS = [
    ("In Edge, search the parts shop for motor, add it, and then tell me what the page says.",
     lambda said: shows("Parts shop", r"Added \d motor")(said) and says("added")(said)),
    ("Read my flight notes and tell me what I have to do before the next flight.",
     says("motor 3", "arm", "propeller")),
    ("Read the flight notes and write the three things to do into Notepad.",
     shows("Notepad", "motor 3", "arm", "propeller")),
    ("Make an excel sheet with my drone parts: 4 motors at 1200 rupees each, one ESC at 2500, one "
     "frame at 900, and the total.", made(".xlsx", "motor", "1200", "2500", "900", "8200|=")),
    ("How much does a 30 cm long PLA beam bend at the end when it is 20 mm wide, 5 mm thick, and "
     "I hang 5 newtons on it?", says(r"6[12](?:\.\d+)? ?(?:mm|milli)|6\.[12]\d* ?(?:cm|centi)")),
    ("Put the two PDFs from my downloads into a new folder called Datasheets in documents.", moved),
    ("Look at the last message from Ravi Kumar on WhatsApp and write the motor size he wants into "
     "Notepad.", shows("Notepad", "2300")),
    ("Analyse the thrust test data and make a short Word report with the graph in it.",
     made(".docx", "thrust", "throttle")),
    ("Is the bracket good to print on an A1 mini, and what would it weigh in PETG?",
     says(r"\b3[4-9]|\b2\d", "fit|good|yes|ready")),
    ("Make three slides about my last test flight from the flight notes.",
     made(".pptx", "motor 3", "650")),
    ("Compare PLA, PETG and ASA for a drone arm and save it as a one page PDF.",
     made(".pdf", "PLA", "PETG", "ASA")),
    ("search diffrent shapes of drone frames on the web and prepare a 100 word report in word",
     made(".docx", "frame", r"\bX\b|hexa|quad")),
    # Added when 5, 9 and 11 stopped needing an AI. 250 mm of nylon bend 17.5 mm.
    ("I want an arm out of nylon for a 200 gram camera, 25 cm long, 18 mm wide and 6 mm thick. Is "
     "that stiff enough, and if not, what should I change?", says(r"\b1[78](?:\.\d+)? ?(?:mm|milli)",
                                                                 "thick|short|carbon|stiff")),
    ("Go through my flight notes and put every problem on my to do list.", listed),
    ("What is the highest thrust in my thrust test file, and at which throttle was it?",
     says(r"1,?400", "100")),
    ("Rename the two PDFs in my downloads so that their names start with drone.",
     lambda said: len(list(downloads.glob("drone*.pdf"))) == 2),
]


def prepare():
    documents_folder.mkdir()
    downloads.mkdir()
    (documents_folder / "flight notes.txt").write_text(NOTES)
    (documents_folder / "thrust test.csv").write_text("throttle (%),thrust (g)\n" + "\n".join(
        f"{t},{t * t * 0.14:.0f}" for t in range(10, 101, 5)))
    solids.write(solids.box(100, 60, 5), documents_folder / "bracket.stl")
    from pypdf import PdfWriter
    for name in ("motor.pdf", "esc.pdf"):
        pdf = PdfWriter()
        pdf.add_blank_page(200, 200)
        pdf.write(downloads / name)
    (downloads / "holiday.jpg").write_bytes(b"\xff\xd8\xff" + bytes(2000))
    edge = [windows._browser_path("edge"), "--no-first-run",
            f"--user-data-dir={speed.home / 'edge'}"]
    page = Path(__file__).with_name("chat_page.html").resolve().as_uri()
    subprocess.Popen([*edge, f"--app={page}"])
    speed.find("WhatsApp")
    subprocess.Popen([*edge, "--new-window", speed.SHOP])
    speed.find("Parts shop")
    subprocess.Popen(["notepad.exe"])
    speed.find("Notepad")
    time.sleep(4)


def probe(options):
    """What the AI sends back, before anything of Benchmate is between."""
    body = {"model": options.model, "stream": True, "max_tokens": 20,
            "messages": [{"role": "user", "content": "Say hello."}]}
    request = urllib.request.Request(f"{options.url}/chat/completions", json.dumps(body).encode(), {
        "Content-Type": "application/json", "User-Agent": "Benchmate",
        "Authorization": f"Bearer {os.environ.get('BENCHMATE_GROQ_KEY', '')}"})
    try:
        with urllib.request.urlopen(request, timeout=300) as answer:
            print("the AI:", answer.status, answer.headers.get("Content-Type"),
                  answer.read(1500), flush=True)
    except urllib.error.HTTPError as error:
        print("the AI:", error.code, error.read(1500), flush=True)


def main():
    global brain
    options = argparse.ArgumentParser()
    options.add_argument("--url", required=True)
    options.add_argument("--model", required=True)
    options.add_argument("--provider", default="local")
    options.add_argument("--only", default="")
    options = options.parse_args()
    events, passed, total = [], 0, 0.0
    began = time.monotonic()

    def front_end(kind, task, value):
        """Somebody who says yes to everything."""
        events.append((time.monotonic(), kind, value))
        if kind == "approval":
            threading.Thread(target=value.answer, args=(True, True)).start()
        elif kind == "choice":
            threading.Thread(target=lambda: value.pick(0) if value.options else value.say("yes")
                             ).start()

    asked = []  # how much the AI had to read, and how long it took, for every time it was asked
    real = chat.ChatClient._answer

    def counted(self, body, on_text, stop):
        at = time.monotonic()
        out = real(self, body, on_text, stop)
        asked.append((len(json.dumps([body["messages"], body.get("tools")])) // 4,
                      time.monotonic() - at,
                      [f'{c["function"]["name"]} {c["function"]["arguments"]}' for c in out[1]]))
        return out
    chat.ChatClient._answer = counted
    probe(options)
    prepare()
    brain = Brain(Config(folders=[str(documents_folder), str(downloads)], url=options.url,
                         model=options.model, provider=options.provider), front_end)
    brain.index.refresh()
    if options.provider == "local":
        at = time.monotonic()
        brain.warm_up()
        print(f"The AI read its instructions in {time.monotonic() - at:.0f}s", flush=True)
    only = [int(n) for n in options.only.split(",") if n]
    jobs = [(i, *job) for i, job in enumerate(JOBS, 1) if not only or i in only]
    for number, request, good in jobs:
        events.clear()
        asked.clear()
        began = time.monotonic()
        task = brain.submit(request)
        task.thread.join(300)
        took = time.monotonic() - began
        if task.busy:
            brain.stop(task.id)
        time.sleep(1)
        said = str(next((v for _, k, v in events[::-1] if k in ("reply", "error")), ""))
        fine = good(said) and took < 300
        passed, total = passed + fine, total + took
        print(f"{'PASS' if fine else 'FAIL'} {number:2} {took:6.1f}s  {request}\n"
              f"       asked {len(asked)} times, {sum(a[0] for a in asked)} tokens to read, "
              f"{sum(a[1] for a in asked):.1f}s", flush=True)
        for size, seconds, calls in asked:
            print(f"       {size} tokens, {seconds:.1f}s: {'; '.join(calls)[:500]}")
        for at, kind, value in events:
            if kind in ("step", "status", "reply", "error", "approval", "choice"):
                value = getattr(value, "request", value)
                value = value if isinstance(value, str) else getattr(value, "title", value)
                print(f"       {at - began:6.1f}s {kind}: {str(value)[:300]!r}")
        windows_open = [w[1] for w in system.windows_open()]
        if not fine:
            print("       open:", windows_open)
        sys.stdout.flush()
    print(f"{passed} of {len(jobs)} jobs, {total:.0f}s in all", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
