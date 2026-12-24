"""How long Stop takes, whatever Benchmate is doing at that moment, and what a program that hangs
does to it. The AI is a pretend one, so that every run is the same.

    python evals/stop.py
"""

import http.server
import json
import os
import subprocess
import sys
import threading
import time

import speed  # sets the folder for Benchmate's own data before anything of it is loaded

from benchmate import system, web, windows
from benchmate.brain import Brain
from benchmate.config import Config

SLOW = 0.5  # seconds after which Stop is not "at once" any more
HANGS = """import time, tkinter
window = tkinter.Tk(); window.title("Hanging program"); window.geometry("400x300")
tkinter.Button(window, text="Press me").pack(); window.update()
window.after(3000, lambda: time.sleep(90)); window.mainloop()"""
failed = 0


class PretendAI(http.server.BaseHTTPRequestHandler):
    """Says what is in .next, one call or sentence for each request. Silent if there is none."""
    next: list = []

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if not self.next:
            time.sleep(60)
            return
        say = self.next.pop(0)
        delta = {"content": say} if isinstance(say, str) else {"tool_calls": [{
            "index": 0, "id": "1", "function": {"name": say[0], "arguments": json.dumps(say[1])}}]}
        body = f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\ndata: [DONE]\n\n".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.send_error(404)

    def log_message(self, *_):
        pass


def check(name, fine, more=""):
    global failed
    failed += not fine
    print("PASS" if fine else "FAIL", name, more, flush=True)


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), PretendAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    events = []

    def front_end(kind, task, value):
        events.append((kind, value))
        if kind == "approval":
            value.answer(True, True)
    folder = speed.home / "Documents"
    (folder / "Parts").mkdir(parents=True)
    with (folder / "movie.bin").open("wb") as movie:
        for _ in range(48):
            movie.write(os.urandom(2**20) * 64)
    brain = Brain(Config(folders=[str(folder)], model="pretend",
                         url=f"http://127.0.0.1:{server.server_port}/v1"), front_end)
    brain.index.refresh()

    def stop_it(name, request, after, *ai, still=None):
        """Ask for something, stop it after some seconds, and look if anything still happens."""
        PretendAI.next[:] = ai
        events.clear()
        task = brain.submit(request)
        time.sleep(after)
        if not task.busy:
            check(f"stop: {name}", False, f"was over before that: {events[-3:]!r}"[:400])
            return
        began = time.perf_counter()
        brain.stop(task.id)
        task.thread.join(20)
        took = time.perf_counter() - began
        said = next((v for k, v in events[::-1] if k in ("reply", "error")), "")
        check(f"stop: {name} ({took:.2f}s)", not task.busy and took < SLOW, repr(str(said)[:90]))
        if still:
            time.sleep(1.5)
            check(f"  and nothing goes on afterwards: {name}", not still())

    stop_it("the AI says nothing", "tell me a story", 1.5)
    web.clean = lambda url: url  # the slow website is on this laptop
    real, web._engine = web._engine, lambda *given: time.sleep(30) or []
    stop_it("search engines that do not answer", "look it up please", 1.5,
            ("web_search", {"query": "drone frames"}))
    web._engine = real
    stop_it("a website that does not answer", "read that page please", 1.5,
            ("read_web_page", {"url": f"{speed.SHOP}/never"}))
    stop_it("a command that runs for a minute", "ping my own laptop please", 3,
            ("run_command", {"command": "ping -n 60 127.0.0.1"}),
            still=lambda: b"PING.EXE" in subprocess.run(
                ["tasklist"], capture_output=True, check=False).stdout)
    copy = folder / "Parts" / "movie.bin"
    stop_it("copying 3 GB", "make a copy of that movie please", 0.4, ("move_files", {
        "moves": [{"source": str(folder / "movie.bin"), "destination": str(copy)}],
        "copy": True}),
        still=copy.exists)

    subprocess.Popen([windows._browser_path("edge"), "--no-first-run", "--new-window",
                      f"--user-data-dir={speed.home / 'edge'}", speed.SHOP])
    speed.find("Parts shop")
    time.sleep(3)
    stop_it("waiting for something in a program", "use the shop please", 2,
            ("use_app", {"name": "Parts shop", "steps": ["wait for Unicorn"]}))
    stop_it("in the middle of many steps", "use the shop once more please", 2,
            ("use_app", {"name": "Parts shop", "steps": ["click Add slowly"] * 20}))
    time.sleep(1)  # the last click is answered after 0.7 s
    count = brain.desktop.peek(system.find_window("Parts shop")[0])
    time.sleep(2)
    check("  and no more clicks come after it",
          count == brain.desktop.peek(system.find_window("Parts shop")[0]))
    stop_it("a page of its own browser that does not answer", "open that page please", 4,
            ("browser_open", {"url": f"{speed.SHOP}/never"}))

    hanging = subprocess.Popen([sys.executable, "-c", HANGS])
    speed.find("Hanging program")
    time.sleep(4)  # from now on it answers nobody
    PretendAI.next[:] = [("use_app", {"name": "Hanging program", "steps": ["click Press me"]}),
                         "It hangs."]
    began = time.perf_counter()
    task = brain.submit("press the button in the hanging program")
    task.thread.join(60)
    took = time.perf_counter() - began
    check(f"a program that hangs is given up ({took:.1f}s)", not task.busy and took < 12)
    began = time.perf_counter()
    text = brain.desktop.use(brain.desktop.find("Parts shop"))
    took = time.perf_counter() - began
    check(f"and the others can still be used ({took:.1f}s)", "Add part" in text and took < 3)
    hanging.kill()
    print("All checks passed!" if not failed else f"{failed} failed", flush=True)
    os._exit(1 if failed else 0)


if __name__ == "__main__":
    main()
