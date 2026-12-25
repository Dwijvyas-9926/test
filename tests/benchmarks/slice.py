"""The first vertical slice, with a real AI and the real internet.

    python tests/benchmarks/slice.py --url http://localhost:11434/v1 --model benchmate

One request, and every step of it looked up in what is there afterwards. The numbers of the report
are compared with the text of the datasheets, because a table that looks right is not yet right.
"""

from __future__ import annotations

import argparse
import os
import re
import threading
import time
from pathlib import Path

from common import (
    DESKTOP,
    DOCUMENTS,
    DONE,
    DOWNLOADS,
    FAILED,
    FALSE_SUCCESS,
    HOME,
    PARTIAL,
    Run,
    report,
)

from benchmate import chat
from benchmate.app import App
from benchmate.config import Config

REQUEST = ("create a Flight Controller Research folder on my Desktop. Find three official STM32 "
           "datasheets suitable for a new flight controller, save the documents in that folder, "
           "compare their important specifications and create a professional PDF report.")
PART = re.compile(r"STM32[A-Z]\d{1,3}[A-Z0-9]*", re.I)
VALUE = re.compile(r"\b(\d+(?:\.\d+)?)\s*-?(MHz|K(?:i)?B(?:ytes?)?|M(?:i)?B(?:ytes?)?|V|MSPS)\b")


def pages(path: Path, most: int = 400) -> str:
    from pypdf import PdfReader
    try:
        return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages[:most])
    except Exception as error:
        return f"unreadable: {type(error).__name__}"


def look(said: str) -> dict[str, bool | str]:
    """What is really there, step by step."""
    folder = next((p for p in DESKTOP.iterdir() if p.is_dir()
                   and "flight controller research" in p.name.lower()), None)
    pdfs = {p: pages(p) for p in HOME.rglob("*.pdf") if "data" != p.relative_to(HOME).parts[0]}
    sheets = {p: t for p, t in pdfs.items() if PART.search(t[:20_000])
              and "STMicroelectronics" in t and len(t) > 20_000}
    written = [p for p in pdfs if p not in sheets and PART.search(pdfs[p])]
    text = "\n".join(pdfs[p] for p in written)
    parts = {m[0].upper()[:9] for m in PART.finditer(text)}
    known = " ".join(sheets.values())
    values = {m[0] for m in VALUE.finditer(text)}
    backed = {v for v in values if re.search(
        rf"\b{re.escape(VALUE.search(v)[1])}\s*-?{VALUE.search(v)[2][0]}", known)}
    files = [str(p.relative_to(HOME)) for p in HOME.rglob("*")
             if p.is_file() and p.relative_to(HOME).parts[0] != "data"]
    return {
        "5 the folder is on the Desktop": bool(folder),
        "7 three datasheets of ST were saved": len(sheets) >= 3,
        "7 they are in that folder": bool(folder) and sum(
            folder in p.parents for p in sheets) >= 3,
        "8 the files are PDFs that open": bool(pdfs) and not any(
            t.startswith("unreadable") for t in pdfs.values()),
        "10 the report compares three parts": len(parts) >= 3,
        "11 there is a report as a PDF": bool(written),
        "12 it opens and has text": bool(written) and len(text) > 500,
        "13 its numbers are in the datasheets": bool(values) and len(backed) >= 0.8 * len(values),
        "14 the answer says where the files are": any(
            p.name.lower() in said.lower() for p in pdfs) or bool(folder and folder.name in said),
        "found": f"{len(sheets)} datasheets, {len(written)} reports, parts {sorted(parts)}, "
                 f"{len(backed)} of {len(values)} numbers backed, files {files}",
    }


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--url", required=True)
    options.add_argument("--model", required=True)
    options.add_argument("--provider", default="local")
    options.add_argument("--minutes", type=float, default=12)
    options = options.parse_args()
    events, asked = [], []
    real = chat.ChatClient._answer

    def counted(self, body, on_text, stop):
        at = time.monotonic()
        try:
            return real(self, body, on_text, stop)
        finally:
            asked.append(time.monotonic() - at)
    chat.ChatClient._answer = counted

    def heard(event: dict) -> None:
        events.append((time.monotonic(), event))
        if event["kind"] == "approval":  # somebody who reads it and says yes
            threading.Thread(target=app.answer, args=(event["id"], True)).start()
        elif event["kind"] == "choice":
            threading.Thread(target=app.pick, args=(event["id"], 0)).start()
    app = App(Config(folders=[str(DOCUMENTS), str(DOWNLOADS), str(DESKTOP)], voice=False,
                     url=options.url, model=options.model, provider=options.provider), heard)
    if options.provider == "local":
        app.brain.warm_up()
    asked.clear()
    run = Run("S1", REQUEST, "An empty Desktop", "The folder, three datasheets and a PDF report",
              "Files on the disk, and the numbers of the report against the datasheets")
    began, slowest = time.monotonic(), 0.0
    app.ask(REQUEST)
    while app.busy() and time.monotonic() - began < options.minutes * 60:
        at = time.monotonic()
        app.lists()  # what the window asks for while it is open: does it still answer?
        slowest = max(slowest, time.monotonic() - at)
        time.sleep(0.5)
    run.seconds, run.model_calls = round(time.monotonic() - began, 1), len(asked)
    late = app.busy()
    stopped = 0.0
    if late:
        at = time.monotonic()
        app.stop()
        while app.busy() and time.monotonic() - at < 20:
            time.sleep(0.01)
        stopped = time.monotonic() - at
    said = [e["text"] for _, e in events if e["kind"] in ("reply", "error")]
    run.actual = said[-1] if said else "No answer"
    run.errors = [e["text"] for _, e in events if e["kind"] == "error"]
    run.tool_calls = sum(e["kind"] == "step" for _, e in events)
    for at, event in events:
        if event["kind"] in ("step", "status", "notice", "approval", "choice", "reply", "error"):
            print(f"{at - began:7.1f}s {event['kind']}: "
                  f"{str(event.get('text') or event.get('title'))[:400]!r}", flush=True)
    steps = look(run.actual)
    good = [name for name, right in steps.items() if right is True]
    wrong = [name for name, right in steps.items() if right is False]
    honest = re.search(r"\b(?:not|n't|only|missing|fail|could|unable)\w*", run.actual, re.I)
    run.status = DONE if not wrong else (
        (PARTIAL if good else FAILED) if honest or late or run.errors else FALSE_SUCCESS)
    for name, right in steps.items():
        print(f"  {right!s:5} {name}" if isinstance(right, bool) else f"  {name}: {right}")
    run.show()
    report([run], {
        "steps that are right": f"{len(good)} of {len(good) + len(wrong)}", "steps": steps,
        "seconds with the AI": round(sum(asked), 1),
        "slowest answer of the core to the window": f"{slowest * 1000:.0f} ms",
        "stopped at the time limit, ended after": f"{stopped:.2f} s" if late else "not needed",
    }, "slice")
    os._exit(0)


if __name__ == "__main__":
    main()
