"""A room with a synthetic person in it, who speaks to the real voice of Benchmate through a
pretend microphone in real time. No sound device is used."""

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from benchmate import models

home = Path(tempfile.mkdtemp()).resolve()
voice_files = models.folder()
os.environ["BENCHMATE_HOME"] = str(home / "data")
(home / "Documents").mkdir()
(home / "Documents" / "bracket.stl").write_text("solid")

from benchmate import brain as brain_module  # noqa: E402
from benchmate.app import App  # noqa: E402
from benchmate.config import Config  # noqa: E402
from benchmate.tools import Approval, Plan  # noqa: E402
from benchmate.voice import BLOCK, RATE, Microphone, Speaker, Voice  # noqa: E402

brain_module.vault.get = lambda name: ""


class Room(Microphone):
    """Quiet noise, and whatever the synthetic person says, at the speed of real time."""

    def __init__(self):
        super().__init__()
        self.pending, self.running, self.said_at = [], False, 0.0
        self.noise, self.loud = np.random.default_rng(1), 0.002

    def start(self):
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self.running = False

    def _run(self):
        due = time.monotonic()
        while self.running:
            block = self.noise.normal(0, self.loud, BLOCK).astype(np.float32)
            if self.pending:
                block += self.pending.pop(0)
                if not self.pending:
                    self.said_at = time.monotonic()
            self.blocks.put(block)
            due += BLOCK / RATE
            time.sleep(max(0, due - time.monotonic()))

    def hear(self, sound, rate):
        n = int(len(sound) * RATE / rate)
        sound = np.interp(np.arange(n) * rate / RATE, np.arange(len(sound)), sound)
        sound = np.pad(sound, (0, -len(sound) % BLOCK)).astype(np.float32)
        self.pending += list(sound.reshape(-1, BLOCK))


class Ear:
    """Takes as long as speaking would, and notes when each sentence began."""

    def __init__(self):
        self.began, self.loud = [], 0.0

    def play(self, sound, rate, stopped, level):
        self.began.append(time.monotonic())
        end = time.monotonic() + len(sound) / rate
        if self.loud:  # the microphone hears it too, as on a laptop
            walls = np.random.default_rng(0).normal(0, 0.25, 1600) * np.exp(-np.arange(1600) / 250)
            walls[0] = 1
            walls = np.concatenate([np.zeros(2400), walls])  # 0.15 s late
            size = int(len(sound) * RATE / rate)
            sound = np.interp(np.arange(size) * rate / RATE, np.arange(len(sound)), sound)
            room.hear(np.convolve(sound, walls)[:size + 2400] * self.loud, RATE)
        while time.monotonic() < end and not stopped():
            level(0.2)
            time.sleep(0.02)
        if self.loud and stopped():
            room.pending.clear()


room, ear, events = Room(), Ear(), []
config = Config(folders=[str(home / "Documents")], url="http://127.0.0.1:9/v1", name="Sam")
app = App(config, lambda e: events.append(e) if e["kind"] != "level" else None,
          make_voice=lambda *a, **k: Voice(*a, **k | {"microphone": room, "loudspeaker": ear}))
models.ready = lambda: False  # start the voice here, not in the background


def plan_message(person, text):
    who = app.brain.choose(f"Which {person}?", [("Ravi Kumar", ""), ("Ravi Shah", "")])
    return Plan(lambda: f"Sent to {who}.", Approval(
        "Send this on WhatsApp?", f"To: {who}\n{text}", careful=True,
        spoken=f"Send it to {who}?"))


app.brain.toolbox.tools["send_whatsapp"].plan = plan_message
models.folder = lambda: voice_files
began = time.time()
app.start()
app._start_voice()
if app.voice:
    aloud = app.voice.say
    app.voice.say = lambda text, **more: (events.append({"kind": "said", "text": text}),
                                          aloud(text, **more))[1]
else:
    sys.exit(f"The voice did not start: {app.voice_note}")
print(f"voice ready in {time.time() - began:.1f}s")
person = Speaker(voice_files / "voice", "Nora", 1.0)


def until(done, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if done():
            return True
        time.sleep(0.02)
    return False
