"""A whole spoken conversation with the real voice models: wake word, hearing, acting, answering.

A synthetic person speaks into a pretend microphone in real time. Needs the voice files
(python -m benchmate.models). No sound device is used. Not part of pytest.
"""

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
        self.noise = np.random.default_rng(1)

    def start(self):
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self.running = False

    def _run(self):
        due = time.monotonic()
        while self.running:
            block = self.noise.normal(0, 0.002, BLOCK).astype(np.float32)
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
failed = 0


def until(done, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if done():
            return True
        time.sleep(0.02)
    return False


def talk(words, expect, seconds=25, kind="reply"):
    """Say something and check what comes back. Prints how long the silence before it was."""
    global failed
    # Polite: wait until it has finished talking.
    until(lambda: app.voice.state in ("listening", "asleep") and not app.voice.busy_speaking, 20)
    time.sleep(0.6)
    mark, spoken = len(events), len(ear.began)
    if app.voice.state == "asleep" and "Jarvis" not in words:
        print("      (it had stopped listening)")
        words = "Hey Jarvis, " + words
    room.hear(*person.sound(words))
    until(lambda: not room.pending, 30)
    def came():
        return any(e["kind"] == kind and expect.lower() in str(e).lower() for e in events[mark:])

    def asked():
        return any("Did you mean" in str(e) for e in events[mark:])
    until(lambda: came() or asked(), seconds)
    if asked() and not came():  # a word was misheard, and it noticed
        print("      (it asked whether it heard that right: yes)")
        until(lambda: app.voice.state == "listening" and not app.voice.busy_speaking, 20)
        room.hear(*person.sound("Yes."))
    fine = until(came, seconds)
    until(lambda: len(ear.began) > spoken, 6)
    wait = f"{ear.began[spoken] - room.said_at:.1f}s" if len(ear.began) > spoken else "no answer"
    heard = [e["text"] for e in events[mark:] if e["kind"] == "partial" and e["text"]]
    failed += not fine
    print(f"{'PASS' if fine else 'FAIL'} {wait:>9}  said {words!r}, heard {heard[-1:]}")
    if not fine:
        print("     ", [e for e in events[mark:] if e["kind"] not in ("partial",)][-6:])


def quiet():
    until(lambda: app.voice.state == "asleep" and not app.voice.busy_speaking, 30)


def pitch(sound, app_rate):
    """How high a voice is: the usual repeat rate over many short pieces, in Hz."""
    size, found = app_rate // 20, []
    for start in range(0, len(sound) - size, size // 2):
        piece = sound[start:start + size] * np.hanning(size)
        again = np.fft.irfft(np.abs(np.fft.rfft(piece, 2 * size)) ** 2)[:size]
        low, high = app_rate // 350, app_rate // 65
        best = low + int(np.argmax(again[low:high]))
        if again[best] > 0.4 * again[0] > 0.01:  # a vowel, not a hiss or a pause
            found.append(app_rate / best)
    return float(np.median(found))


def conversation():
    global serious, failed
    talk("Hey Jarvis, what is fifteen percent of eight hundred?", "120")
    talk("Add order propellers to my list.", "propellers")
    talk("Remind me in twenty minutes to check the print.", "print")  # one small word off is fine
    talk("Message Ravi on WhatsApp saying I will be ten minutes late.", "Which Ravi", kind="choice")
    talk("The second one.", "To: Ravi Shah", kind="approval")
    # Sending needs a click. A spoken yes is not enough, whoever says it.
    asked = next(e for e in reversed(events) if e["kind"] == "approval")
    talk("Yes, send it.", "needs a click", kind="said")
    sent = any("Sent to" in str(e) for e in events)
    failed += sent
    print("FAIL" if sent else "PASS", "          nothing was sent by voice alone")
    app.answer(asked["id"], True)
    fine = until(lambda: any("Sent to Ravi Shah" in str(e) for e in events), 10)
    failed += not fine
    print("PASS" if fine else "FAIL", "          sent after the click")
    talk("Thank you.", "asleep", kind="voice")
    quiet()
    mark = len(events)
    room.hear(*person.sound(
        "So I told them the lecture was moved to Friday, open the window please."))
    until(lambda: not room.pending, 20)
    time.sleep(3)
    ignored = not any(e["kind"] in ("wake", "busy") for e in events[mark:])
    serious = serious or not ignored
    print("PASS" if ignored else "FAIL", "          ignored talk that was not for it")
    talk("Hey Jarvis.", "listening", kind="voice")
    talk("What is on my list?", "propellers")
    quiet()

    # Another voice and speed: measured in the sound itself, and changed by asking for it
    speaker = app.voice.speaker
    sizes = {v: len(speaker.sound("This is how fast I speak to you now.", ("Nora", v))[0])
             for v in (0.7, 1.1, 1.6)}
    adam, nora = (speaker.sound("This is how I sound.", (n, 1.1))[0] for n in ("Adam", "Nora"))
    app_rate = speaker.sound("Yes.")[1]
    different = sizes[0.7] > 1.25 * sizes[1.1] and sizes[1.1] > 1.2 * sizes[1.6]
    print("PASS" if different else "FAIL", "          speed:",
          {v: f"{n / app_rate:.2f}s" for v, n in sizes.items()})
    higher = pitch(nora, app_rate) > 1.2 * pitch(adam, app_rate)
    print("PASS" if higher else "FAIL",
          f"          Adam {pitch(adam, app_rate):.0f} Hz, Nora {pitch(nora, app_rate):.0f} Hz")
    talk("Hey Jarvis, change your voice to Nora.", "Nora")
    talk("Speak faster.", "how fast")
    quiet()
    kept = Config.load()
    changed = ((speaker.voice, kept.voice_name) == (1, "Nora")
               and speaker.speed == kept.voice_speed > 1.2)
    print("PASS" if changed else "FAIL", "          the new voice and speed are in use and saved")
    serious = serious or not (different and higher and changed)


def second_ear():
    global serious
    # A voice that the small wake word model misses: the second ear has to notice it by the words
    app.voice.wake.heard = lambda block: False
    talk("Hey Jarvis, add order propellers to my list.", "propellers")
    quiet()
    talk("Hey Jarvis.", "listening", kind="voice")
    talk("What is on my list?", "propellers")
    quiet()
    mark = len(events)
    for line in ("Please open the window, it is warm in here.", "Hey Jennifer, what time is it?"):
        room.hear(*person.sound(line))
        until(lambda: not room.pending, 20)
        time.sleep(2)
    ignored = not any(e["kind"] in ("wake", "busy") for e in events[mark:])
    print("PASS" if ignored else "FAIL",
          "          the second ear ignored talk that was not for it")
    serious = serious or not ignored
    threading.Timer(0.3, lambda: room.hear(*person.sound("Hey Jarvis."))).start()
    heard = app.test_microphone()
    print("PASS" if "heard my name" in heard else "FAIL", "          microphone check:", heard)
    serious = serious or "heard my name" not in heard


LONG = ("The motors arrived on Monday and all four of them were tested on the bench. "
        "The second one runs a little warmer than the others, so check its bearings. "
        "After that the frame can be printed, which takes about six hours in one piece.")


def over(word):
    """Mix a word into what the microphone hears right now, on top of its own voice."""
    sound, rate = person.sound(word)
    size = int(len(sound) * RATE / rate)
    sound = np.interp(np.arange(size) * rate / RATE, np.arange(len(sound)), sound)
    blocks = np.pad(sound, (0, -size % BLOCK)).astype(np.float32).reshape(-1, BLOCK)
    for i, block in enumerate(blocks):
        if i < len(room.pending):
            room.pending[i] = room.pending[i] + block
        else:
            room.pending.append(block)
    return time.monotonic() + len(blocks) * BLOCK / RATE


def interrupt():
    """Cutting in while it talks, with its own voice in the microphone, and how fast it wakes."""
    global failed
    voice, ear.loud = app.voice, 0.3
    voice.speaker.sound(LONG)
    voice.say(LONG)
    until(lambda: voice.state == "speaking", 20)
    whole = until(lambda: voice.state == "asleep" and not voice.busy_speaking, 40)
    fine = whole and len(ear.began) == 3
    failed += not fine
    print("PASS" if fine else "FAIL", "          its own voice does not interrupt it")
    for word, state in (("Stop.", "asleep"), ("Wait.", "listening"), ("Hey Jarvis.", "listening")):
        time.sleep(1)
        ear.began.clear()
        voice.say(LONG)
        until(lambda: ear.began, 20)
        time.sleep(1.2)
        end = over(word)
        fine = until(lambda s=state: voice.state == s and not voice.busy_speaking, 6)
        print("PASS" if fine else "FAIL", f"{time.monotonic() - end:9.1f}s  "
              f"after {word!r} over its own voice it is {voice.state}")
        failed += not fine
        room.pending.clear()
        voice.hush()
        quiet()
    ear.loud = 0
    for name in ("Nora", "Adam", "Maya", "Theo"):
        time.sleep(1.5)
        person.use(name, 1.1)
        mark = len(events)
        room.hear(*person.sound("Hey Jarvis."))
        fine = until(lambda m=mark: any(e["kind"] == "wake" for e in events[m:]), 6)
        until(lambda: not room.pending, 5)
        wait = max(0, time.monotonic() - room.said_at)
        print("PASS" if fine else "FAIL", f"{wait:9.1f}s  until {name} had woken it")
        failed += not fine
        quiet()


serious, parts = False, sys.argv[1:] or ["conversation", "second_ear", "interrupt"]
for part in parts:
    {"conversation": conversation, "second_ear": second_ear, "interrupt": interrupt}[part]()
app.close()
# One line may be misheard: these are synthetic voices, and people repeat themselves too. Answering
# talk that was not for it may not happen.
lines = 12 * ("conversation" in parts) + 3 * ("second_ear" in parts) + 8 * ("interrupt" in parts)
print(f"{lines - failed} of {lines} heard and answered" + (", but see FAIL" if serious else ""))
sys.exit(1 if failed > 1 or serious else 0)
