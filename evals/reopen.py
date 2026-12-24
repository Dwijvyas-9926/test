"""Starts the real Benchmate with its real voice, closes it, opens it again and talks each time.

Only the sound card is pretend: a microphone that says what this script wants. Windows only."""

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve()


def run(home: Path) -> None:
    """The program itself, in its own process, with the pretend sound card."""
    import types

    noise, waiting = np.random.default_rng(1), []

    class Stream:
        def __init__(self, callback=None, blocksize=1600, samplerate=16000, **options):
            self.callback, self.size, self.rate = callback, blocksize, samplerate
            self.open = False

        def start(self):
            self.open = True
            if self.callback:
                threading.Thread(target=self.feed, daemon=True).start()

        def feed(self):
            due = time.monotonic()
            while self.open:
                for file in sorted(home.glob("say-*.npy")):
                    waiting.extend(np.load(file).reshape(-1, self.size))
                    file.unlink()
                block = noise.normal(0, 0.002, self.size).astype(np.float32)
                if waiting:
                    block += waiting.pop(0)
                self.callback(block.reshape(-1, 1), self.size, None, None)
                due += self.size / self.rate
                time.sleep(max(0, due - time.monotonic()))

        def write(self, data):
            time.sleep(len(data) / self.rate)

        def close(self):
            self.open = False

        abort = stop = close

        def __enter__(self):
            self.start()
            return self

        def __exit__(self, *error):
            self.close()

    device = {"index": 0, "name": "Pretend", "hostapi": 0, "max_input_channels": 1}
    sys.modules["sounddevice"] = types.SimpleNamespace(
        InputStream=Stream, OutputStream=Stream, _terminate=lambda: None, _initialize=lambda: None,
        query_devices=lambda which=None, kind=None: device if kind else [device])
    from benchmate import models, ui

    models.folder = lambda: Path(os.environ["VOICE_FILES"])
    log, send = (home / "events.txt").open("a", encoding="utf-8"), ui.Shell.send

    def sent(self, event):
        if event["kind"] != "level":
            log.write(json.dumps({"at": round(time.time(), 1), **event}) + "\n")
            log.flush()
        send(self, event)

    def started(self, *given, start=ui.Shell._started):
        def orders():
            while True:
                time.sleep(0.2)
                for order in ("quit", "listen"):
                    if (home / order).exists():
                        (home / order).unlink()
                        self.quit() if order == "quit" else self.app.call("listen", [])
        threading.Thread(target=orders, daemon=True).start()
        start(self)
    ui.Shell.send, ui.Shell._started = sent, started
    ui.main()


if sys.argv[1:2] == ["run"]:
    run(Path(sys.argv[2]))
    sys.exit()

import ctypes  # noqa: E402

from benchmate import models  # noqa: E402
from benchmate.voice import Speaker  # noqa: E402

home = Path(tempfile.mkdtemp()).resolve()
files = models.folder()
os.environ |= {"BENCHMATE_HOME": str(home), "VOICE_FILES": str(files)}
for folder in range(100):  # enough files to keep a laptop busy while it starts
    (home / "Documents" / str(folder)).mkdir(parents=True)
    for file in range(60):
        (home / "Documents" / str(folder) / f"part {file}.stl").touch()
(home / "config.json").write_text(json.dumps({
    "folders": [str(home / "Documents")], "name": "Sam", "ready": True,
    "url": "http://127.0.0.1:9/v1"}))
person, failed = Speaker(files / "voice", "Nora", 1.0), 0
user32 = ctypes.windll.user32


def events():
    file = home / "events.txt"
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    return [json.loads(line) for line in lines if line.endswith("}")]


def until(done, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if done():
            return True
        time.sleep(0.2)
    return False


def check(name, fine, mark=0):
    global failed
    failed += not fine
    print("PASS" if fine else "FAIL", name, flush=True)
    if not fine:
        for event in events()[mark:][-15:]:
            print("     ", str(event)[:220], flush=True)


def say(words):
    sound, rate = person.sound(words)
    size = int(len(sound) * 16000 / rate)
    sound = np.interp(np.arange(size) * rate / 16000, np.arange(len(sound)), sound)
    sound = np.pad(sound, (0, -size % 1600)).astype(np.float32)
    np.save(home / "saying.npy", sound)
    (home / "saying.npy").rename(home / f"say-{time.time()}.npy")


def answers(name, words, right):
    time.sleep(1)
    mark = len(events())
    say(words)
    number = f"{right}0|{words.split()[-1][:-1]}"
    check(f"{name}: {words}", until(lambda: any(
        e["kind"] == "busy" and re.search(number, e["text"], re.I)
        for e in events()[mark:]), 25), mark)
    until(lambda: any(e["kind"] in ("reply", "error") for e in events()[mark:]), 10)
    got = [e for e in events()[mark:] if e["kind"] in ("busy", "reply", "error")]
    if not any(e["kind"] == "reply" and e["text"].strip(". ") == right for e in got):
        print("INFO not understood word for word:", [e["text"] for e in got], flush=True)
    until(lambda: [e for e in events() if e["kind"] == "voice"][-1]["state"] == "asleep", 25)


def start():
    return subprocess.Popen([sys.executable, str(HERE), "run", str(home)])


def ready(name):
    mark, began = len(events()), time.time()
    app = start()
    fine = until(lambda: any(
        e["kind"] == "voice" and e["state"] == "asleep" for e in events()[mark:]), 60)
    check(f"{name}: it listens after {time.time() - began:.0f}s", fine, mark)
    return app


def window():
    handle = user32.FindWindowW(None, "Benchmate")
    return handle if handle and user32.IsWindowVisible(handle) else 0


app = ready("first start")
answers("first start", "Hey Jarvis, what is ten percent of fifty?", "5")
user32.PostMessageW(ctypes.c_void_p(window()), 0x10, 0, 0)  # the X
check("closing hides it", until(lambda: not window(), 10))
answers("while closed", "Hey Jarvis, what is ten percent of ninety?", "9")
start().wait(30)
check("opening again shows the window", until(window, 10))
answers("opened again", "Hey Jarvis, what is ten percent of seventy?", "7")
for name in ("second start", "third start"):
    (home / "quit").touch()
    check("quitting ends it", until(lambda: app.poll() is not None, 20))
    app = ready(name)
    answers(name, "Hey Jarvis, what is ten percent of eighty?", "8")
for key in (0x11, 0x12, 0x20):  # Ctrl, Alt, Space
    user32.keybd_event(key, 0, 0, 0)
for key in (0x20, 0x12, 0x11):
    user32.keybd_event(key, 0, 2, 0)
answers("the keyboard shortcut", "What is ten percent of forty?", "4")
(home / "listen").touch()
answers("the microphone button", "What is ten percent of sixty?", "6")
(home / "quit").touch()
until(lambda: app.poll() is not None, 20)
app.kill()
sys.exit(1 if failed else 0)
