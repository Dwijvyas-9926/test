"""The app without windows and without sound: what is asked, shown and spoken."""

import hashlib
import io
import json
import sys
import threading
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from benchmate import update
from benchmate.app import App
from benchmate.config import Config
from benchmate.core.tasks import State
from benchmate.tools import Approval, Plan, ToolError
from benchmate.voice import speakable


class FakeVoice:
    def __init__(self, *given, **options):
        self.said, self.finished, self.state, self.muted = [], [], "asleep", False
        self.working, self.lost, self.problem = False, False, ""
        self.options = options
        self.speaker = SimpleNamespace(use=lambda *how: setattr(self, "how", how))

    def start(self):
        pass

    close = start

    def say(self, text, follow_up=False):
        self.said.append(text)

    def finish(self, listen):
        self.working, self.lost, self.problem = False, False, ""
        self.finished.append(listen)

    def hush(self):
        self.said.append("<quiet>")

    def sample(self, name, speed):
        self.said.append((name, speed))

    def rest(self):
        self.state = "asleep"

    def listen(self):
        self.state = "listening"


@pytest.fixture
def app(home, ai, monkeypatch):
    monkeypatch.setattr("benchmate.brain.vault.get", lambda name: "")
    monkeypatch.setattr("benchmate.app.vault.get", lambda name: "")
    monkeypatch.setattr("benchmate.app.models.ready", lambda: False)
    monkeypatch.setattr("benchmate.app.windows.start_with_windows", lambda on: None)
    monkeypatch.setattr("benchmate.app.random.choice", lambda options: options[0])
    events = []
    app = App(Config(folders=[str(home)], url=ai.url), events.append, FakeVoice)
    app.events = events
    app._start_voice()

    def until(done):
        for _ in range(500):
            if done():
                return
            time.sleep(0.01)
        raise AssertionError(events)

    def finished():
        until(lambda: events[-1]["kind"] in ("changed", "idle")
              and not any(t.busy for t in app.brain.tasks.values()))
    app.until, app.finished = until, finished
    app.kinds = lambda kind: [e for e in events if e["kind"] == kind]
    yield app
    app.close()


def test_spoken_answers_start_before_the_text_is_complete(app, ai):
    ai.replies.append("Hi. It is a sensor.")
    app.heard("What is a BMI270?")
    app.finished()
    assert app.voice.said == ["<quiet>", "Hi.", "It is a sensor."]
    assert app.voice.finished == [True]
    ai.replies.append("Second.")
    app.heard("And its price?")
    app.finished()
    assert len({e["task"] for e in app.kinds("reply")}) == 1  # the same conversation


def test_typed_requests_stay_silent(app, ai):
    ai.replies.append("Hello there.")
    app.call("ask", ["say hi"])
    app.finished()
    assert app.voice.said == ["<quiet>"]
    assert app.kinds("reply")[0]["text"] == "Hello there."


def give_tool(app, done, name="send_whatsapp", **options):
    app.brain.toolbox.tools[name].plan = lambda **given: Plan(
        lambda: done.append(1) or "Sent.", Approval("Send?", "To: Ravi", **options))


def test_yes_and_no_by_voice(app, ai):
    done = []
    give_tool(app, done, "write_text_file", always_ask=True, spoken="Make the file?")
    for word, count in (("Yes, please.", 1), ("No, don't.", 1)):
        ai.replies[:] = [[("write_text_file", {"path": "a.txt", "content": "hi"})], "Finished."]
        app.heard("put hi in a file in a nice way")
        app.until(lambda: app.questions)
        assert "Make the file?" in app.voice.said
        app.heard(word)
        app.finished()
        assert len(done) == count and not app.questions


def test_careful_things_need_a_click(app, ai):
    done = []
    give_tool(app, done, careful=True)
    ai.replies += [[("send_whatsapp", {"person": "Ravi", "text": "hi"})], "Finished."]
    app.heard("do that risky thing for me")
    app.until(lambda: app.questions)
    app.heard("yes")
    time.sleep(0.05)
    assert not done and "click" in app.voice.said[-1]
    app.call("answer", [next(iter(app.questions)), True])
    app.finished()
    assert done == [1]


def test_sending_cannot_happen_without_asking_for_a_click(app, ai):
    """Even if the tool itself forgets to ask, or asks for less."""
    done = []
    for options in ({}, {"always_ask": True}, {"remember": "chat:ravi"}):
        give_tool(app, done, **options)
        app.brain.memory.allow("chat:ravi")
        ai.replies += [[("send_whatsapp", {"person": "Ravi", "text": "hi"})], "Finished."]
        app.heard("tell ravi hi in a nice way")
        app.finished()
    assert not done and not app.questions


def test_the_stop_shortcut_starts_afresh_only_if_something_hangs(app, monkeypatch):
    from benchmate import ui
    window = SimpleNamespace(app=app, _stopped=-100.0)
    afresh = []
    monkeypatch.setattr(ui, "start_afresh", lambda: afresh.append(1))
    go_on = threading.Event()
    app.brain.quick = lambda text: go_on.wait(5) and "Done."  # does not look at Stop
    app.call("ask", ["hang please"])
    app.until(app.busy)
    ui.Shell._stop_key(window)
    assert not afresh
    ui.Shell._stop_key(window)
    assert afresh == [1]
    go_on.set()
    app.until(lambda: not app.busy())
    ui.Shell._stop_key(window)
    assert afresh == [1]


def test_which_one_by_voice_and_by_typing(app):
    picked = []
    names = [("Ravi Kumar", ""), ("Ravi Shah", "")]
    app.brain.quick = lambda text: picked.append(
        app.brain.choose("Which Ravi?", names, "person:ravi")) or "Done."

    def start(ask):
        ask()
        app.until(lambda: app.questions)
    start(lambda: app.heard("message ravi"))
    assert app.voice.said[-1] == "Which Ravi? One, Ravi Kumar. Two, Ravi Shah."
    assert app._needs_no_more("the second one") and not app._needs_no_more("ravi")
    app.heard("ravi")
    assert app.questions and "didn't get which one" in app.voice.said[-1]
    app.heard("Shah.")
    app.finished()
    start(lambda: app.call("ask", ["message ravi"]))
    app.call("ask", ["kumar"])  # typed, while the question is open
    app.finished()
    start(lambda: app.call("ask", ["message ravi"]))
    app.call("pick", [next(iter(app.questions)), 0, False])
    app.finished()
    assert picked == ["Ravi Shah", "Ravi Kumar", "Ravi Kumar"]
    start(lambda: app.heard("message ravi"))
    app.heard("none of them")
    app.finished()
    assert len(picked) == 3 and not app.questions
    assert app.kinds("reply")[-1]["text"] == "Okay, I left it."


def test_no_can_be_one_of_the_options(app):
    picked = []
    app.brain.quick = lambda text: picked.append(
        app.brain.choose("Glue it?", ["Yes", "No"])) or "Ok."
    app.heard("ask me")
    app.until(lambda: app.questions)
    app.heard("No.")
    app.finished()
    assert picked == ["No"]


def test_unclear_words_never_approve(app):
    for said in ("yesterday was nice", "no yes", "ok so what is this", "sure whatever that means"):
        from benchmate.app import YES
        assert not YES.fullmatch(said), said


def test_not_while_locked(app, monkeypatch):
    monkeypatch.setattr("benchmate.app.system.locked", lambda: True)
    assert app.voice.options["on_wake"]() is False
    assert not app.kinds("wake")


def test_long_answers_are_cut_short_aloud(app, ai):
    ai.replies.append(" ".join(f"This is sentence number {i} of the answer." for i in range(40)))
    app.heard("tell me everything about it")
    app.finished()
    assert app.voice.said[-1] == "The rest is on screen."
    assert sum(map(len, app.voice.said)) < 400


def test_pages_and_settings(app, ai, home):
    app.call("change", ["add_todo", "order propellers by tomorrow"])
    app.call("change", ["add_note", "use blue loctite"])
    lists = app.call("lists", [])
    json.dumps(lists)
    assert lists["todos"][0]["text"] == "Order propellers" and lists["notes"]
    app.brain.links.together("app:bambu studio", "person:Ravi Kumar")
    (link,) = app.call("lists", [])["links"]
    assert (link["a"], link["b"]) == ("Bambu Studio", "Ravi Kumar")
    app.call("change", ["link_remove", link["id"]])
    assert not app.call("lists", [])["links"]
    app.call("change", ["todo_done", lists["todos"][0]["id"]])
    assert not app.call("lists", [])["todos"]
    values = app.call("settings", [])
    json.dumps(values)
    assert "does not exist" in app.call("save_settings", [values | {"folders": ["/nope"]}])
    assert "two words" in app.call("save_settings", [values | {"wake_words": ["jarvis"]}])
    changed = values | {"name": "Sam", "wake_words": ["Hey Friday!"]}
    assert app.call("save_settings", [changed]) == ""
    assert Config.load().name == "Sam" and Config.load().wake_words == ["hey friday"]


def test_only_listed_actions_can_be_called(app):
    for name in ("brain", "_replace", "close", "heard", "send"):
        with pytest.raises(ValueError):
            app.call(name, [])
    with pytest.raises(ValueError):
        app.call("open_link", ["https://example.com"])


def test_spoken_text_leaves_out_what_only_eyes_can_use():
    said = speakable(
        "Saved C:\\Users\\me\\Documents\\AVION v12.step\nSee https://www.example.com/a?b=1")
    assert said == "Saved AVION v12.step. See example.com."


def published(monkeypatch, data, version="9.1", came=None, **more):
    """A release on GitHub. came: what arrives instead of what was published."""
    said = json.dumps({"tag_name": f"v{version}", "assets": [{
        "name": update.NAME, "size": len(data), "browser_download_url": f"{update.FILES}v9/x.zip",
        "digest": f"sha256:{hashlib.sha256(data).hexdigest()}"} | more]}).encode()
    monkeypatch.setattr(update, "_get", lambda url: (
        said if url == update.NEWEST else data if came is None else came))


def test_an_update_that_is_not_what_was_published_is_refused(tmp_path, monkeypatch):
    here = tmp_path / "install"
    (here / "benchmate").mkdir(parents=True)
    mine = here / "benchmate" / "__init__.py"
    mine.write_text('__version__ = "0.3.0"')

    def archive(version):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("benchmate/benchmate/__init__.py", f'__version__ = "{version}"')
        return data.getvalue()

    def refused(why):
        with pytest.raises(update.UpdateError, match=why):
            update.install(here, ["true"], ["true"])
        assert "0.3.0" in mine.read_text()
    good = archive("9.1")
    changed = bytearray(good)
    changed[len(changed) // 2] ^= 1
    published(monkeypatch, good, came=bytes(changed))
    refused("not the file that was published")
    published(monkeypatch, good, came=good[:-5])
    refused("not the file that was published")
    published(monkeypatch, archive("9.0"))
    refused("not Benchmate 9.1")
    published(monkeypatch, archive("0.1"), "0.1")
    refused("is the newest")
    published(monkeypatch, good, digest=None)  # nobody can tell, so it is not offered either
    refused("is the newest")
    assert update.newer() == ""
    published(monkeypatch, good, browser_download_url="https://example.com/x.zip")
    refused("is the newest")


def test_an_update_that_does_not_start_is_taken_back(tmp_path, monkeypatch):
    here = tmp_path / "install"
    (here / "benchmate").mkdir(parents=True)
    (here / "benchmate" / "__init__.py").write_text('__version__ = "0.3.0"')
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("benchmate/benchmate/__init__.py", '__version__ = "9.1"')
    published(monkeypatch, data.getvalue())
    ok, bad = [sys.executable, "-c", ""], [sys.executable, "-c", "raise SystemExit('broken')"]
    with pytest.raises(update.UpdateError, match="does not start: broken.*still in place"):
        update.install(here, ok, bad)
    assert "0.3.0" in (here / "benchmate" / "__init__.py").read_text()
    update.install(here, ok, ok)
    assert "9.1" in (here / "benchmate" / "__init__.py").read_text()


def test_update_replaces_files_or_puts_them_back(tmp_path, monkeypatch):
    here = tmp_path / "install"
    (here / "benchmate").mkdir(parents=True)
    (here / "benchmate" / "__init__.py").write_text('__version__ = "0.3.0"')
    archive = tmp_path / "new.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("benchmate/benchmate/__init__.py", '__version__ = "9.1"')
    published(monkeypatch, archive.read_bytes())
    assert update.newer() == "9.1"
    with pytest.raises(update.UpdateError, match="previous version"):
        update.install(here, [sys.executable, "-c", "raise SystemExit(1)"])
    assert "0.3.0" in (here / "benchmate" / "__init__.py").read_text()
    monkeypatch.setattr(update.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    update.install(here)
    assert "9.1" in (here / "benchmate" / "__init__.py").read_text()
    (here / ".git").mkdir()
    with pytest.raises(update.UpdateError, match="git"):
        update.install(here)


def test_problems_reach_the_page_as_words(app):
    with pytest.raises(ToolError, match="no steps"):
        app.call("save_routine", ["x", 99])


@pytest.mark.parametrize("set_to_deny, blocked", [
    ("", False), ("microphone", True), (r"microphone\NonPackaged", True)])
def test_windows_blocking_the_microphone(monkeypatch, set_to_deny, blocked):
    import contextlib
    import sys
    from types import SimpleNamespace

    from benchmate import system

    def open_key(root, path):
        if root == "machine" and path.endswith("NonPackaged"):
            raise FileNotFoundError
        return contextlib.nullcontext((root, path.split("ConsentStore\\")[1]))
    monkeypatch.setattr(system, "IS_WINDOWS", True)
    monkeypatch.setitem(sys.modules, "winreg", SimpleNamespace(
        HKEY_LOCAL_MACHINE="machine", HKEY_CURRENT_USER="user", OpenKey=open_key,
        QueryValueEx=lambda key, name: (
            "Deny" if key == ("user", set_to_deny) else "Allow", 1)))
    assert system.microphone_blocked() is blocked


def test_a_dead_microphone_is_noticed(app, monkeypatch):
    import numpy as np

    from benchmate.voice import BLOCK, RATE, Ears
    ears, nothing = Ears(), np.zeros(BLOCK, np.float32)
    seconds = lambda n: range(int(n * RATE / BLOCK))  # noqa: E731
    assert not any(ears.changed(nothing) for _ in seconds(9))
    assert sum(ears.changed(nothing) for _ in seconds(9)) == 1 and ears.deaf
    assert ears.changed(nothing + 1e-3) and not ears.deaf
    assert not any(ears.changed(nothing) for _ in seconds(60))  # just a silent room
    app.voice.options["on_ears"]("silent")
    assert "None of your microphones" in app.events[-1]["note"]
    monkeypatch.setattr("benchmate.system.microphone_blocked", lambda: True)
    app.voice.options["on_ears"]("silent")
    assert "Windows does not let" in app.events[-1]["note"]
    app.voice.options["on_ears"]("")
    assert app.events[-1]["note"] == ""


class Sound:
    """Stands in for sounddevice. Device 1 is the one chosen in Windows."""

    def __init__(self, loud=()):
        self.loud, self.open = set(loud), {}
        names = ["Headset", "Webcam", "Stereo Mix (Realtek)", "Broken", "Array"]
        self.devices = [{"index": i, "name": n, "hostapi": 0, "max_input_channels": 1}
                        for i, n in enumerate(names, 1)]

    def query_devices(self, which=None, kind=None):
        return self.devices[0] if kind else self.devices

    def InputStream(self, callback=None, device=None, **options):  # noqa: N802
        if device == 4:
            raise OSError("in use")
        number = device or 1
        self.open[number] = callback
        return SimpleNamespace(start=lambda: None, close=lambda: self.open.pop(number, None))

    def tick(self):
        """A tenth of a second. The chosen one comes last, so the others are ready."""
        import numpy as np

        from benchmate.voice import BLOCK
        for number in sorted(self.open, reverse=True):
            block = np.full((BLOCK, 1), number / 100 if number in self.loud else 0, np.float32)
            self.open[number](block, BLOCK, None, None)


@pytest.fixture
def listener(monkeypatch):
    import sys

    from benchmate import voice
    sound, heard = Sound(), []
    monkeypatch.setitem(sys.modules, "sounddevice", sound)
    made = voice.Voice.__new__(voice.Voice)
    made.on_ears, made.ears, made._asked = heard.append, voice.Ears(), False
    made.echo = voice.Echo()
    made.loudest, made.sound_test, made.microphone = 0.0, None, voice.Microphone()
    made.microphone.start()

    def run(seconds):
        for _ in range(int(seconds * 10)):
            sound.tick()
            last = made._next()
        return float(last.max())
    return SimpleNamespace(voice=made, sound=sound, told=heard, run=run)


def test_another_microphone_helps_only_while_the_chosen_one_is_silent(listener):
    listener.sound.loud = {2}
    assert listener.run(9) == 0
    assert listener.run(3) == pytest.approx(0.02) and listener.voice.microphone.helper == "Webcam"
    assert set(listener.sound.open) == {1, 2, 5}  # not what the laptop plays, not the broken one
    listener.sound.loud = {1, 2}  # it was only waiting for someone to speak
    assert listener.run(1) == pytest.approx(0.01) and set(listener.sound.open) == {1}
    assert listener.voice.microphone.helper == "" and listener.told == []
    listener.sound.loud = {2}
    assert listener.run(30) == 0 and set(listener.sound.open) == {1}  # a quiet room


def test_all_microphones_silent_is_said_once_and_taken_back(listener):
    listener.run(40)
    assert listener.told == ["silent"]
    listener.sound.loud = {1}
    listener.run(2)
    assert listener.told == ["silent", ""]


def test_the_microphone_from_settings_is_used(listener):
    from benchmate.voice import Microphone, microphones
    assert microphones() == ["Headset", "Webcam", "Broken", "Array"]
    listener.voice.microphone.stop()
    Microphone("Array").start()
    assert set(listener.sound.open) == {5}
    Microphone("Unplugged").start()
    assert set(listener.sound.open) == {5, 1}


@pytest.mark.parametrize("words, called", [
    ("Hey Jarvis, open Chrome", True), ("Hey, Jarvis.", True), ("Hay Charvis volume 30", True),
    ("Hi Jarvis", True), ("Heyjarvis open", True), ("Hey jar vis", True),
    ("A Jarvis what's up", True), ("Hey Harvis open", True),
    ("Hey Travis, how are you", False), ("Hey Jennifer", False), ("Hey Marvin", False),
    ("Hey Paris", False), ("Hey, service is slow", False),
    ("Jarvis.", True), ("Jarvis is a film", False), ("I told Jarvis about it", False),
    ("", False), ("Hey", False), ("They are here", False),
])
def test_the_name_is_recognised_in_words(words, called):
    from benchmate.voice import is_called
    assert is_called(words, ["hey jarvis"]) is called


def test_the_second_ear_keeps_the_soft_beginning_of_a_sentence():
    import numpy as np

    from benchmate.voice import BLOCK, SecondEar
    got = []

    class Words:
        def text(self, sound):
            got.append(sorted({int(v) for v in sound}))
            return "Hey Jarvis."
    for silence in range(8, 20):  # however long it was quiet before
        ear = SecondEar.__new__(SecondEar)
        ear.detector = SimpleNamespace(speech=lambda block: block[0] >= 50)
        ear.transcriber, ear.wake_words, ear.words = Words(), ["hey jarvis"], ""
        ear.pool = SimpleNamespace(submit=lambda f, x: SimpleNamespace(
            done=lambda r=f(x): True, result=lambda: "Hey Jarvis."))
        ear.reset()
        levels = [1] * silence + [30, 31, 32] + [60] * 7 + [2] * 5
        woke = [ear.heard(np.full(BLOCK, v, np.float32)) for v in levels]
        assert any(woke) and {30, 31, 32} <= set(got[-1]), silence


@pytest.fixture
def voice_with(monkeypatch):
    """A Voice without its models, on pretend sound devices."""
    import queue

    import numpy as np

    from benchmate import voice
    for part in ("WakeWord", "SpeechDetector", "Transcriber", "SecondEar"):
        monkeypatch.setattr(voice, part, lambda *a: SimpleNamespace(
            heard=lambda block: None, speech=lambda block: False, reset=lambda: None, words=""))
    monkeypatch.setattr(voice, "Speaker", lambda *a: SimpleNamespace(
        sound=lambda text, sample=None: (np.zeros(10, np.float32), 100)))
    made = []

    def make(play=lambda *a: None, start=lambda: None, **options):
        microphone = SimpleNamespace(blocks=queue.Queue(), start=start, stop=lambda: None)
        made.append(voice.Voice(Path(), lambda text: None, microphone=microphone,
                                loudspeaker=SimpleNamespace(play=play), **options))
        made[-1].quiet = lambda: microphone.blocks.put(np.full(voice.BLOCK, 0.01, np.float32))
        return made[-1]
    yield make
    for one in made:
        one.close()


def until(done, seconds=5):
    end = time.time() + seconds
    while not done() and time.time() < end:
        time.sleep(0.01)
    return done()


def test_a_loudspeaker_that_hangs_does_not_make_it_deaf(voice_with):
    hung = threading.Event()
    voice = voice_with(play=lambda *a: hung.wait(20))
    voice.start()
    voice.say("Less than 5 GB of disk space is left.")
    assert until(lambda: voice.state == "speaking") and voice.busy_speaking
    voice._late = 0  # its time is up
    voice.quiet()
    assert until(lambda: voice.state == "asleep" and not voice.busy_speaking)
    voice.listen()
    voice.quiet()
    assert until(lambda: voice.state == "listening")
    hung.set()


def test_one_error_does_not_end_listening(voice_with):
    voice = voice_with()
    broken = [True]

    def heard(block):
        if broken:
            broken.clear()
            raise RuntimeError("bad moment")
    voice.wake.heard = heard
    voice.start()
    voice.quiet()
    assert until(lambda: "bad moment" in voice.problem)
    voice.listen()
    voice.quiet()
    assert until(lambda: voice.state == "listening")


def test_a_microphone_that_goes_away_is_said_and_taken_back(voice_with):
    told = []
    voice = voice_with(on_ears=told.append)
    voice._silent_since = 0
    for _ in range(3):
        voice._silent_since = 0
        voice._hear_block(None)
    assert told == ["lost"] and voice.lost
    voice.wake.heard = lambda block: None
    voice._hear_block(np_block())
    assert told == ["lost", ""] and not voice.lost


def test_a_stuck_microphone_is_replaced(voice_with, monkeypatch):
    import queue
    monkeypatch.setattr("benchmate.voice.STUCK", 0.5)
    voice, hung = voice_with(), threading.Event()
    voice._silent_since = 0
    fresh = SimpleNamespace(blocks=queue.Queue(), start=lambda: None, stop=lambda: None)
    fresh.fresh = lambda: fresh
    voice.microphone.fresh = lambda: fresh
    voice.microphone.stop = lambda: hung.wait(20)
    voice.start()
    voice._silent_since = 0  # nothing arrives, so it closes the stuck one, and that hangs
    assert until(lambda: voice.microphone is fresh, 8)
    voice.listen()
    fresh.blocks.put(np_block())
    assert until(lambda: voice.state == "listening")
    hung.set()


def test_other_ways_to_the_microphone_are_tried(listener):
    ways = [{"name": "MME", "default_input_device": 1},
            {"name": "Windows DirectSound", "default_input_device": 2},
            {"name": "Windows WASAPI", "default_input_device": 5},
            {"name": "Windows WDM-KS", "default_input_device": 3},
            {"name": "ASIO", "default_input_device": -1}]
    listener.sound.query_hostapis = lambda: ways
    listener.sound.WasapiSettings = lambda auto_convert: auto_convert
    used = []
    for turn in range(1, 4):
        listener.voice.microphone.stop()
        listener.voice.microphone.another_way(turn)
        used += listener.sound.open
    assert used == [2, 5, 1]


def np_block():
    import numpy as np

    return np.zeros(1600, np.float32)


def test_it_skips_what_it_missed_while_the_laptop_was_busy(voice_with):
    voice = voice_with()
    for _ in range(90):
        voice.quiet()
    voice._silent_since = time.monotonic()
    voice._hear_block(voice._next())
    assert voice.microphone.blocks.qsize() == 10


def test_a_key_is_saved_at_once_and_not_shown(app, monkeypatch):
    kept = {}
    monkeypatch.setattr("benchmate.app.vault.save", kept.__setitem__)
    monkeypatch.setattr("benchmate.app.vault.get", lambda name: kept.get(name, ""))
    assert app.call("save_key", ["groq", " gsk 123 "]) == "" and kept == {"groq": "gsk123"}
    assert app.call("settings", [])["keys"]["groq"] is True
    assert "gsk123" not in str(app.call("settings", []))
    app.call("save_key", ["other", "x"])
    assert list(kept) == ["groq"]


def test_saving_settings_keeps_listening_and_does_not_repeat_warnings(app):
    voice = app.voice
    app.brain.notice("Less than 5 GB of disk space is left.", every=86400)
    app.call("save_settings", [{"name": "Sam", "voice_name": "Nora"}])
    app.brain.notice("Less than 5 GB of disk space is left.", every=86400)
    assert app.voice is voice and voice.how == ("Nora", 1.1)
    assert len(app.kinds("notice")) == 1
    app.call("save_settings", [{"wake_words": ["okay bench"]}])
    assert app.voice is not voice


@pytest.mark.parametrize("sound, says", [
    ((0.0, ""), "no sound at all"), ((0.3, ""), "heard no words"),
    ((0.3, "Hey Jarvis."), "heard my name"), ((0.3, "Open Chrome."), 'begin with "hey jarvis"'),
    ((0.01, "Hey Jarvis."), "very quiet"),
])
def test_the_microphone_check_says_what_to_do(app, sound, says):
    app.voice.test_sound = lambda: sound
    assert says in app.call("test_microphone", [])


def test_a_greeting_needs_no_ai(app, ai):
    app.call("ask", ["Hi"])
    app.finished()
    assert "What can I do" in app.kinds("reply")[-1]["text"] and not ai.seen


@pytest.mark.parametrize("said, voice, speed", [
    ("Change your voice to Nora.", "Nora", 1.1), ("use Leo's voice", "Leo", 1.1),
    ("use a female voice", "Clara", 1.1), ("change your voice", "Leo", 1.1),
    ("switch to a male voice", "Leo", 1.1), ("use another voice", "Leo", 1.1),
    ("speak faster", "Adam", 1.25), ("talk a bit slower please", "Adam", 0.95),
    ("speak much faster", "Adam", 1.4), ("you're speaking too fast", "Adam", 0.95),
    ("set your speaking speed to 1.5", "Adam", 1.5), ("set the voice speed to 90%", "Adam", 0.9),
    ("set the voice speed to 9", "Adam", 0.7), ("set voice speed to 3", "Adam", 1.6),
])
def test_voice_and_speed_change_by_asking(app, ai, said, voice, speed):
    app.call("ask", [said])
    app.finished()
    assert app.voice.how == (voice, speed) and not ai.seen
    from benchmate.config import Config
    kept = Config.load()
    assert (kept.voice_name, kept.voice_speed) == (voice, speed)


def test_unknown_voice_and_the_list(app):
    for said in ("change your voice to Morgan", "which voices do you have"):
        app.call("ask", [said])
        app.finished()
        assert "Clara, Nora, Maya" in app.kinds("reply")[-1]["text"]
    assert not hasattr(app.voice, "how")


def test_voice_from_settings_is_used_and_trying_one_changes_nothing(app):
    app.call("try_voice", ["Ivy", 1.4])
    assert app.voice.said[-1] == ("Ivy", 1.4) and app.config.voice_name == "Adam"
    assert app.call("save_settings", [{"voice_name": "Theo", "voice_speed": 0.8}]) == ""
    assert app.voice.how == ("Theo", 0.8)


def test_it_finishes_one_task_before_the_next(app, monkeypatch):
    began, go = [], threading.Event()

    def think(task, text):
        began.append(text)
        go.wait(5)
        return "Stopped." if task.stop.is_set() else f"Did {text}.", State.COMPLETED
    monkeypatch.setattr(app.brain, "_think", think)
    monkeypatch.setattr(app.brain, "quick", lambda text: "Done." if text == "mute" else None)
    app.heard("prepare the first plan")
    app.until(lambda: began)
    app.heard("then prepare the second plan")
    app.ask("prepare the third plan")
    app.heard("mute")  # an instant command need not wait
    app.until(lambda: any(e["text"] == "Done." for e in app.kinds("reply")))
    assert began == ["prepare the first plan"]
    assert len([e for e in app.kinds("notice") if e["text"].startswith("Next")]) == 2
    go.set()
    app.until(lambda: len(app.kinds("reply")) == 4)
    app.finished()
    assert began == ["prepare the first plan", "then prepare the second plan",
                     "prepare the third plan"]
    go.clear()
    app.ask("prepare the fourth plan")
    app.until(lambda: len(began) == 4)
    app.ask("prepare the fifth plan")
    app.heard("stop")  # ends this one and drops what was waiting
    go.set()
    app.finished()
    time.sleep(0.1)
    assert len(began) == 4


@pytest.mark.parametrize("word", ["stop", "Cancel", "never mind"])
def test_a_typed_stop_ends_everything_and_is_not_put_in_line(app, monkeypatch, word):
    began = []

    def think(task, text):
        began.append(text)
        task.stop.wait(5)
        return "Okay.", State.COMPLETED
    monkeypatch.setattr(app.brain, "_think", think)
    app.ask("prepare the first plan")
    app.until(lambda: began)
    app.ask("prepare the second plan")
    app.ask(word)
    app.finished()
    time.sleep(0.1)
    assert began == ["prepare the first plan"] and not app._next


def test_what_are_you_doing_and_continue(app, monkeypatch):
    began, hold = [], True

    def think(task, text):
        began.append(text)
        app.brain.step("reading the page")
        if hold:
            task.stop.wait(5)
        return "Half of it", State.COMPLETED
    monkeypatch.setattr(app.brain, "_think", think)
    app.heard("prepare the first plan")
    app.until(lambda: began)
    app.ask("prepare the second plan")
    app.heard("What are you doing?")
    assert app.kinds("notice")[-1]["text"] == (
        'I\'m on "prepare the first plan", at this step: reading the page. '
        'After that: "prepare the second plan".')
    app.heard("stop")
    app.finished()
    assert began == ["prepare the first plan"]
    hold = False
    app.heard("continue")
    app.finished()
    assert began[1:] == ["prepare the first plan", "prepare the second plan"]
    app.heard("what did you just do")
    app.finished()
    assert "prepare the second plan" in app.kinds("reply")[-1]["text"]


@pytest.mark.parametrize("said, stops", [
    ("Obvious stop.", True), ("Jarvis, stop!", True), ("just stop it now", True),
    ("Stop, stop.", True), ("don't stop", False), ("stop the music", False),
    ("find the bus stop", False), ("The stop.", True), ("Stopped.", True),
    ("the printer stopped", False), ("a stop", True),
    ("the bus stop", False), ("the last stop", False), ("what is a full stop", False)])
def test_a_stop_that_was_heard_badly_still_stops(said, stops):
    from benchmate.app import SPOKEN_STOP, tidy
    assert bool(SPOKEN_STOP.fullmatch(tidy(said))) == stops


def test_a_badly_heard_stop_is_not_put_in_line(app, monkeypatch):
    began = []

    def think(task, text):
        began.append(text)
        task.stop.wait(5)
        return "Okay.", State.COMPLETED
    monkeypatch.setattr(app.brain, "_think", think)
    app.heard("prepare the first plan")
    app.until(lambda: began)
    app.heard("Obvious stop.")
    app.finished()
    time.sleep(0.1)
    assert began == ["prepare the first plan"] and not app._next


def test_a_correction_stops_what_is_running_and_does_it_right(app, monkeypatch):
    began = []

    def think(task, text):
        began.append(text)
        if len(began) == 1:
            task.stop.wait(5)
        return "Okay.", State.COMPLETED
    monkeypatch.setattr(app.brain, "_think", think)
    app.heard("export the viome design")
    app.until(lambda: began)
    app.heard("No, I said Vyom.")
    app.until(lambda: len(began) == 2)
    app.finished()
    assert began[1] == "export the Vyom design"


@pytest.fixture
def slow(app, monkeypatch):
    """An AI that works until it is told to go on, and says at every step where it is."""
    app.began, app.go = [], threading.Event()

    def think(task, text):
        app.began.append(text)
        while not app.go.wait(0.02) and not task.stop.is_set():
            app.brain.step(f"reading for {text}")
        return ("Stopped." if task.stop.is_set() else f"Did {text}."), State.COMPLETED
    monkeypatch.setattr(app.brain, "_think", think)
    monkeypatch.setattr(app.brain, "quick", lambda text: None)
    app.state = lambda text: next(t["state"] for t in app.tasks() if t["request"] == text)
    return app


ONE, TWO = "research brushless motors for a drone", "explain how a buck converter works"


def test_two_questions_are_worked_on_side_by_side(slow):
    slow.ask(ONE)
    slow.ask(TWO)
    slow.until(lambda: len(slow.began) == 2)
    slow.ask("then open the report in word")  # it needs the screen, and points back
    time.sleep(0.05)
    assert len(slow.began) == 2 and slow.tasks()[-1]["state"] == "queued"
    slow.go.set()
    slow.until(lambda: len(slow.kinds("reply")) + len(slow.kinds("error")) == 3)
    slow.finished()


def test_one_of_two_is_cancelled_by_its_name(slow):
    slow.ask(ONE)
    slow.ask(TWO)
    slow.until(lambda: len(slow.began) == 2)
    slow.ask("cancel the motor research")
    slow.until(lambda: slow.state(ONE) == "cancelled")
    assert slow.state(TWO) == "running"
    slow.go.set()
    slow.finished()
    assert slow.state(TWO) == "completed"


def test_a_name_that_fits_neither_or_both_cancels_nothing(slow):
    slow.ask("research brushless motors")
    slow.ask("research motor drivers")
    slow.until(lambda: len(slow.began) == 2)
    assert slow._about_a_task("cancel the motor research") is None
    assert slow._about_a_task("cancel the shutdown") is None
    slow.go.set()
    slow.finished()


def test_pause_and_go_on(slow):
    slow.ask(ONE)
    slow.until(lambda: slow.began)
    slow.ask("pause the research")
    slow.until(lambda: slow.state(ONE) == "paused")
    slow.go.set()
    time.sleep(0.1)
    assert not slow.kinds("reply")
    slow.ask("continue")
    slow.finished()
    assert slow.state(ONE) == "completed" and slow.began == [ONE]


def test_a_paused_task_can_be_stopped(slow):
    slow.ask(ONE)
    slow.until(lambda: slow.began)
    slow.ask("pause")
    slow.until(lambda: slow.state(ONE) == "paused")
    slow.ask("stop")
    slow.finished()
    assert slow.state(ONE) == "cancelled"


def test_what_comes_first_makes_the_others_wait(slow):
    slow.ask(ONE)
    slow.ask(TWO)
    slow.until(lambda: len(slow.began) == 2)
    slow.ask("do the converter first")
    slow.until(lambda: slow.state(ONE) == "paused")
    assert slow.state(TWO) == "running"
    slow.go.set()
    slow.finished()
    assert slow.state(ONE) == slow.state(TWO) == "completed"


def test_the_same_request_twice_is_done_once(app):
    did = []
    app.brain.quick = lambda text: did.append(text) or "Done."
    app.ask("add milk to my list")
    app.ask("add milk to my list")
    app.finished()
    app.ask("volume up")
    app.finished()
    app.ask("volume up")
    app.finished()
    assert did == ["add milk to my list", "volume up", "volume up"]


def test_the_page_of_tasks_shows_steps_and_what_was_checked(app, home):
    app.ask("make a folder called Prints in Documents")
    app.finished()
    (task,) = app.tasks()
    assert task["state"] == "completed" and task["steps"][0]["status"] == "verified"
    assert task["steps"][0]["evidence"]
    assert app.call("open_made", ["C:/Windows/notepad.exe"]) == "I did not make that file."
    assert app.call("task_do", [task["id"], "forget"]) == "Forgotten." and not app.tasks()
