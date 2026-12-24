"""Whole jobs inside real programs with a real AI model, timed from the request to the answer.

    python evals/jobs.py --url http://localhost:11434/v1 --model benchmate
"""

import argparse
import os
import subprocess
import sys
import threading
import time

import speed  # sets the folder for Benchmate's own data before anything of it is loaded

from benchmate import windows
from benchmate.brain import Brain
from benchmate.config import Config

JOBS = [  # request, what the window says when it is done
    ("in Edge, search the parts shop for motor and click add part", "Parts shop", "Added 1 motor"),
    ("in Edge, search the parts shop for motor and click add part", "Parts shop", "Added 2 motor"),
    ("in Edge, open the second page of the parts shop and press the go back home button",
     "Second page", "Home we go"),
    ("open the Windows settings and go to time and language", "Settings", "Date & time"),
]


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--url", required=True)
    options.add_argument("--model", required=True)
    options = options.parse_args()
    events, passed, total = [], 0, 0.0

    def front_end(kind, task, value):
        """Somebody who says yes to everything."""
        events.append((time.monotonic(), kind, value))
        if kind == "approval":
            threading.Thread(target=value.answer, args=(True, True)).start()
        elif kind == "choice":
            threading.Thread(target=lambda: value.pick(0) if value.options else value.say("yes")
                             ).start()

    folder = speed.home / "Documents"
    folder.mkdir()
    brain = Brain(Config(folders=[str(folder)], url=options.url, model=options.model), front_end)
    began = time.monotonic()
    brain.warm_up()
    print(f"The AI read its instructions in {time.monotonic() - began:.0f}s", flush=True)
    subprocess.Popen([windows._browser_path("edge"), "--no-first-run", "--new-window",
                      f"--user-data-dir={speed.home / 'edge'}", speed.SHOP])
    speed.find("Parts shop")
    time.sleep(4)
    for request, window, wanted in JOBS:
        events.clear()
        brain._here.task = None
        began = time.monotonic()
        task = brain.submit(request)
        task.thread.join(400)
        took = time.monotonic() - began
        if task.busy:
            brain.stop(task.id)
        time.sleep(1)
        try:
            seen = speed.desktop.peek(speed.find(window, 2)[0]) or ""
        except Exception as error:
            seen = f"{type(error).__name__}: {error}"
        good = wanted in seen and took < 400
        passed, total = passed + good, total + took
        print(f"{'PASS' if good else 'FAIL'} {took:6.1f}s  {request}", flush=True)
        for at, kind, value in events:
            if kind in ("step", "reply", "error", "approval"):
                print(f"       {at - began:6.1f}s {kind}: "
                      f"{str(getattr(getattr(value, 'request', None), 'title', value))[:150]!r}")
        if not good:
            print("       it shows:", repr(seen[:300]))
    print(f"{passed} of {len(JOBS)} jobs, {total:.0f}s in all", flush=True)
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
