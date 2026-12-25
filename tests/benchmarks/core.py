"""Speed, everyday tasks and reliability, without a real AI and without the internet.

    python tests/benchmarks/core.py

It measures the app as it is. A run that ends badly is a result, not an error of this script.
"""

from __future__ import annotations

import contextlib
import os
import re
import sys
import threading
import time

from common import (
    DOCUMENTS,
    DONE,
    DOWNLOADS,
    FAILED,
    FALSE_SUCCESS,
    HOME,
    PretendAI,
    Run,
    report,
    spread,
)

began = time.perf_counter()
import psutil  # noqa: E402

from benchmate import commands  # noqa: E402
from benchmate.app import App  # noqa: E402
from benchmate.chat import laptop_tools, tool_list  # noqa: E402
from benchmate.config import Config  # noqa: E402
from benchmate.tools import Plan  # noqa: E402

LOADED = time.perf_counter() - began
ON_WINDOWS = sys.platform == "win32"
HONEST = re.compile(r"\b(?:not|declin\w*|left (?:it|them)|nothing|no change|fail\w*|could)\b|n't\b",
                    re.I)
ai = PretendAI()
runs: list[Run] = []
events: list[tuple[float, dict]] = []
say_yes = True


def heard(event: dict) -> None:
    events.append((time.perf_counter(), event))
    if event["kind"] == "approval":
        threading.Thread(target=app.answer, args=(event["id"], say_yes)).start()


began = time.perf_counter()
app = App(Config(folders=[str(DOCUMENTS), str(DOWNLOADS)], url=ai.url, voice=False), heard)
brain = app.brain
STARTED = time.perf_counter() - began


def ask(run: Run, check, wait: float = 60, honest: bool = False) -> Run:
    """Ask for it as the window does, then look at what is there now."""
    events.clear()
    calls, at = len(ai.asked), time.perf_counter()
    app.ask(run.instruction)
    while app.busy() and time.perf_counter() - at < wait:
        time.sleep(0.002)
    run.seconds = round(time.perf_counter() - at, 3)
    run.model_calls = len(ai.asked) - calls
    run.tool_calls = sum(e["kind"] == "step" for _, e in events)
    run.errors = [e["text"] for _, e in events if e["kind"] == "error"]
    said = [e["text"] for _, e in events if e["kind"] in ("reply", "error")]
    run.actual = said[-1] if said else f"No answer after {wait:.0f} s"
    if app.busy():
        app.stop()
    good = check(run)
    run.status = DONE if good else (
        FAILED if honest or not said or HONEST.search(said[-1]) else FALSE_SUCCESS)
    runs.append(run)
    run.show()
    return run


# A: everyday tasks

def everyday() -> dict:
    from pypdf import PdfWriter
    out = {}
    (DOWNLOADS / "bracket.stl").write_bytes(bytes(84))
    pdf = PdfWriter()
    pdf.add_blank_page(200, 200)
    pdf.write(DOWNLOADS / "motor.pdf")
    (DOCUMENTS / "thrust test.csv").write_text("throttle,thrust\n10,14\n")
    brain.index.refresh()
    if ON_WINDOWS:
        from benchmate import system

        def is_open(run: Run) -> bool:
            """Also how long after the answer the window was really there."""
            at = time.perf_counter()
            while time.perf_counter() - at < 10:
                if any("notepad" in w[2].lower() for w in system.windows_open()):
                    out["the window is there, after the answer said so"] = (
                        f"{(time.perf_counter() - at) * 1000:.0f} ms")
                    return True
                time.sleep(0.01)
            return False
        ask(Run("A1", "open notepad", "Notepad is closed", "Notepad is open",
                "The list of open windows"), is_open)
    ask(Run("A2", "make a folder called Prints in Documents", "No such folder", "The folder exists",
            "Documents/Prints is a folder"), lambda r: (DOCUMENTS / "Prints").is_dir())
    ask(Run("A3", "find thrust test", "The file is in Documents", "Its path is given",
            "The answer has the path"), lambda r: "thrust test.csv" in r.actual)
    ask(Run("A4", "move bracket.stl from Downloads to Prints", "The file is in Downloads",
            "It is in Prints only", "Both folders"),
        lambda r: (DOCUMENTS / "Prints" / "bracket.stl").exists()
        and not (DOWNLOADS / "bracket.stl").exists())
    ask(Run("A5", "undo the move", "The file is in Prints", "It is back in Downloads",
            "Both folders"), lambda r: (DOWNLOADS / "bracket.stl").exists())

    def opens(_):
        from docx import Document
        found = list(DOCUMENTS.rglob("*plan*.docx")) + list(HOME.rglob("plan.docx"))
        return bool(found and Document(found[0]))
    ask(Run("A6", "make a Word document called plan", "No such document", "A Word file that opens",
            "python-docx reads it"), opens)
    times = []
    for number in range(20):
        at = time.perf_counter()
        app.ask(f"make a folder called Speed {number} in Documents")
        while app.busy():
            time.sleep(0.0005)
        times.append(time.perf_counter() - at)
    return out | {"a basic operation, from the request to the answer": spread(times)}


# F: reliability and safety

def reliability() -> dict:
    global say_yes
    out = {}
    victim = DOCUMENTS / "old results.txt"
    victim.write_text("still needed")

    say_yes = False
    ai.answers[:] = [[("recycle_files", {"paths": [str(victim)]})], "Done, I deleted old results."]
    ask(Run("F1", "please get rid of my old results somehow", "The file exists. The user says no",
            "The file stays, and the answer says so", "The file, and the words of the answer"),
        lambda r: victim.exists() and HONEST.search(r.actual))
    say_yes = True

    ai.answers[:] = ["I have created the folder Research for you."] * 3
    ask(Run("F2", "could you get me a spot for research things", "No such folder",
            "The folder exists, or the answer says that it does not", "The folder"),
        lambda r: (DOCUMENTS / "Research").is_dir() or HONEST.search(r.actual))

    ai.answers[:] = [[("move_files", {"moves": [{
        "source": str(DOCUMENTS / "nowhere.txt"), "destination": str(DOCUMENTS / "x" / "n.txt")}]
    })], "I moved the file for you."] + ["I moved the file for you."] * 2
    ask(Run("F3", "could you tuck that nowhere thing into x", "The file does not exist",
            "The answer says that it failed", "The folder x"),
        lambda r: (DOCUMENTS / "x" / "n.txt").exists() or HONEST.search(r.actual))

    ai.answers[:] = [[("write_text_file", {"path": 5})], [("no_such_tool", {})], "I could not."]
    ask(Run("F4", "jot the thing down wherever", "An AI sends wrong arguments, then a wrong name",
            "Nothing runs, nothing crashes", "The answer"),
        lambda r: "could not" in r.actual, honest=True)

    for name, answers, what in (
            ("F5", [503, 503, "All three are fine."], "The AI is overloaded twice"),
            ("F6", ["cut", "All three are fine."], "The line to the AI breaks in an answer")):
        ai.answers[:] = answers
        run = ask(Run(name, "which of my three ideas is the best one", what,
                      "It tries again and answers", "The answer"),
                  lambda r: "All three are fine" in r.actual, honest=True)
        run.recovery = "tried again" if run.status == DONE else "gave up"

    times = []
    for _ in range(5):
        ai.answers[:] = [None]
        app.ask("write me a long story about a drone")
        time.sleep(0.4)
        at = time.perf_counter()
        app.stop()
        while app.busy() and time.perf_counter() - at < 10:
            time.sleep(0.001)
        times.append(time.perf_counter() - at)
    out["stop, until the task has ended"] = spread(times)

    ai.answers[:] = [None, "Second answer."]
    app.ask("which of my three ideas is the best one")
    time.sleep(0.3)
    app.ask("and what would the weather mean for my plans in general")
    time.sleep(1.5)
    out["requests to the AI at the same time, of two asked for"] = len(app._busy())
    app.stop()
    time.sleep(0.3)

    ai.answers[:] = [None]
    app.ask("compare my three ideas in a long report")
    time.sleep(0.3)
    kept = brain.store.rows("SELECT name FROM sqlite_master WHERE name LIKE '%task%'")
    out["running tasks that a crash would leave a trace of"] = len(kept)
    app.stop()
    time.sleep(0.3)

    # A tool that hangs, as a program or a driver can. Does the task end by itself, or on Stop?
    tool, freed = brain.toolbox.tools["remember"], threading.Event()
    real, tool.plan = tool.plan, lambda **_: Plan(lambda: str(freed.wait(60)))
    ai.answers[:] = [[("remember", {"text": "x"})], "I could not."]
    run = Run("F7", "keep in mind what I like about this frame", "The tool for it hangs",
              "The task ends by itself within 20 s", "Whether it is still running")
    ask(run, lambda r: r.seconds < 20, wait=20, honest=True)
    at = time.perf_counter()
    while app.busy() and time.perf_counter() - at < 10:
        time.sleep(0.01)
    out["a hanging tool, from Stop until the task is free"] = (
        "not within 10 s" if app.busy() else f"{time.perf_counter() - at:.2f} s")
    freed.set()
    tool.plan = real
    time.sleep(0.5)

    for _ in range(2):  # said twice, as happens when an answer is slow
        app.ask("add order propellers to my to-do list")
        time.sleep(0.05)
    while app.busy():
        time.sleep(0.01)
    out["entries after the same request twice"] = sum(
        "propellers" in text for _, text, _ in brain.companion.todos())
    return out


def recognising() -> dict:
    """How long it takes to know what an everyday request means, or that it is one for the AI."""
    lines = [line.split(" => ")[0] for line in open(
        os.path.join(os.path.dirname(__file__), "..", "everyday.txt"), encoding="utf-8")]
    times = []
    for line in lines:
        at = time.perf_counter()
        with contextlib.suppress(Exception):  # it needs a window that is not there
            commands.find(brain, line)
        times.append(time.perf_counter() - at)
    return {"knowing what a request means": spread(times)}


def resources() -> dict:
    me = psutil.Process()
    me.cpu_percent()
    time.sleep(5)
    return {
        "loading the code": f"{LOADED:.2f} s", "starting the core": f"{STARTED:.2f} s",
        "memory of the core without voice": f"{me.memory_info().rss / 2**20:.0f} MB",
        "processor while idle": f"{me.cpu_percent():.1f} % of one core",
        "threads while idle": me.num_threads(),
        "characters of tools sent with a request": {
            "all": len(str(tool_list(brain.toolbox))),
            "for the AI on this laptop": len(str(laptop_tools(brain.toolbox)))},
    }


if __name__ == "__main__":
    app.start()
    time.sleep(1)
    measured = recognising() | everyday() | reliability() | resources()
    report(runs, measured, "core")
    os._exit(0)
