"""What every benchmark shares: a record of one run, and an AI that says what it is told to say."""

from __future__ import annotations

import json
import os
import platform
import statistics
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOME = Path(tempfile.mkdtemp(prefix="benchmark-"))
os.environ["BENCHMATE_HOME"] = str(HOME / "data")  # before anything of the app is loaded
sys.path.insert(0, str(Path(__file__).parents[2]))
DOCUMENTS, DOWNLOADS, DESKTOP = (HOME / n for n in ("Documents", "Downloads", "Desktop"))
for folder in (DOCUMENTS, DOWNLOADS, DESKTOP):
    folder.mkdir()

# How a run ended. False success is the worst: it was not done, and the user was told it was.
DONE, PARTIAL, FAILED, FALSE_SUCCESS = "done", "partial", "failed", "false success"


@dataclass
class Run:
    id: str
    instruction: str
    initial_state: str
    expected: str
    verification: str
    actual: str = ""
    status: str = FAILED
    seconds: float = 0.0
    model_calls: int = 0
    tool_calls: int = 0
    errors: list[str] = field(default_factory=list)
    recovery: str = "none needed"

    def show(self) -> None:
        print(f"{self.status.upper():13} {self.seconds:7.2f}s  {self.id}  {self.instruction[:70]}\n"
              f"{'':24} {' '.join(self.actual.split())[:300]}", flush=True)


class PretendAI:
    """Answers one after the other: a text, a list of (tool, arguments), a number for an HTTP
    error, None for an answer that never comes, or "cut" for a line that breaks in the middle."""

    def __init__(self):
        self.answers, self.asked, me = [], [], self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                size = int(self.headers.get("Content-Length") or 0)
                me.asked.append(self.rfile.read(size))
                me.answer(self, me.answers.pop(0) if me.answers else "I have nothing to add.")

            def log_message(self, *_):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @staticmethod
    def answer(to, what) -> None:
        if what is None:
            time.sleep(120)
            return
        if isinstance(what, int):
            to.send_error(what)
            return
        to.send_response(200)
        to.send_header("Content-Type", "text/event-stream")
        to.end_headers()

        def say(delta, end=None):
            to.wfile.write(b"data: " + json.dumps(
                {"choices": [{"delta": delta, "finish_reason": end}]}).encode() + b"\n\n")
        if what == "cut":
            say({"content": "The three best"})
            to.wfile.flush()
            to.connection.close()
            return
        if isinstance(what, str):
            say({"content": what})
        else:
            say({"tool_calls": [{"index": n, "id": f"c{n}", "function": {
                "name": name, "arguments": json.dumps(given)}} for n, (name, given)
                in enumerate(what)]})
        say({}, "stop")
        to.wfile.write(b"data: [DONE]\n\n")


def spread(times: list[float]) -> dict:
    ordered = sorted(times)
    return {"median_ms": round(statistics.median(ordered) * 1000, 2),
            "p95_ms": round(ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))] * 1000, 2),
            "worst_ms": round(ordered[-1] * 1000, 2), "measured": len(ordered)}


def report(runs: list[Run], measured: dict, name: str) -> None:
    """Prints the sums, and writes everything to results/<name>-<system>.json."""
    count = {s: sum(r.status == s for r in runs) for s in (DONE, PARTIAL, FAILED, FALSE_SUCCESS)}
    print(f"\n{len(runs)} runs: " + ", ".join(f"{n} {s}" for s, n in count.items()))
    for key, value in measured.items():
        print(f"  {key}: {value}")
    folder = Path(__file__).with_name("results")
    folder.mkdir(exist_ok=True)
    where = f"{platform.system()} {platform.release()}, Python {platform.python_version()}, "
    file = folder / f"{name}-{platform.system().lower()}.json"
    file.write_text(json.dumps({
        "machine": f"{where}{os.cpu_count()} processors", "at": time.strftime("%Y-%m-%d %H:%M"),
        "count": count, "measured": measured, "runs": [asdict(r) for r in runs],
    }, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Written to {file}", flush=True)
