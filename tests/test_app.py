"""The app without windows and without sound: what is asked, shown and spoken."""

import json
import time
import zipfile
from types import SimpleNamespace

import pytest

from benchmate import update
from benchmate.app import App
from benchmate.config import Config
from benchmate.tools import Approval, Plan, ToolError
from benchmate.voice import speakable


class FakeVoice:
    def __init__(self, *given, **options):
        self.said, self.finished, self.state, self.muted = [], [], "asleep", False
        self.working = False
        self.options = options
        self.speaker = SimpleNamespace(use=lambda *how: setattr(self, "how", how))

    def start(self):
        pass

    close = start

    def say(self, text, follow_up=False):
        self.said.append(text)

    def finish(self, listen):
        self.working = False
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


def give_tool(app, done, **options):
    app.brain.toolbox.tools["send_whatsapp"].plan = lambda **given: Plan(
        lambda: done.append(1) or "Sent.", Approval("Send?", "To: Ravi", **options))


def test_yes_and_no_by_voice(app, ai):
    done = []
    give_tool(app, done, always_ask=True, spoken="Send it to Ravi?")
    for word, count in (("Yes, send it.", 1), ("No, don't.", 1)):
        ai.replies += [[("send_whatsapp", {"person": "Ravi", "text": "hi"})], "Finished."]
        app.heard("tell ravi hi in a nice way")
        app.until(lambda: app.questions)
        assert "Send it to Ravi?" in app.voice.said
        app.heard(word)
        app.finished()
        assert len(done) == count and not app.questions


def test_careful_things_need_a_click(app, ai):
    done = []
    give_tool(app, done, always_ask=True, careful=True)
    ai.replies += [[("send_whatsapp", {"person": "Ravi", "text": "hi"})], "Finished."]
    app.heard("do that risky thing for me")
    app.until(lambda: app.questions)
    app.heard("yes")
    time.sleep(0.05)
    assert not done and "click" in app.voice.said[-1]
    app.call("answer", [next(iter(app.questions)), True])
    app.finished()
    assert done == [1]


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


def test_update_replaces_files_or_puts_them_back(tmp_path, monkeypatch):
    here = tmp_path / "install"
    (here / "benchmate").mkdir(parents=True)
    (here / "benchmate" / "__init__.py").write_text('__version__ = "0.3.0"')
    archive = tmp_path / "new.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("test-main/benchmate/__init__.py", '__version__ = "9.1"')
    monkeypatch.setattr(update, "_get", lambda url: (
        archive.read_bytes() if url.endswith(".zip") else b'__version__ = "9.1"'))
    assert update.newer() == "9.1"
    with pytest.raises(update.UpdateError, match="previous version"):
        update.install(here, ["false"])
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


def test_a_dead_microphone_is_noticed(app):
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
    app.voice.options["on_ears"]("")
    assert app.events[-1]["note"] == ""


@pytest.mark.parametrize("works, told", [(2, ["Webcam"]), (9, ["silent"]), (0, [])])
def test_a_silent_microphone_is_replaced_by_one_that_works(monkeypatch, works, told):
    """Device 1 is chosen in Windows. 0 stands for a chosen one that works."""
    import sys

    import numpy as np

    from benchmate import voice
    names = {1: "Headset", 2: "Webcam", 3: "Stereo Mix (Realtek)", 4: "Broken", 5: "Array"}
    devices = [{"index": i, "name": n, "hostapi": 0, "max_input_channels": 1}
               for i, n in names.items()]

    class Stream:
        def __init__(self, device=None, **options):
            if device == 4:
                raise OSError("in use")
            loud = (device or 1) == (works or 1)
            for _ in range(99):
                mic.blocks.put_nowait(np.full(voice.BLOCK, 0.01 if loud else 0, np.float32))

        start = close = lambda self: None
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(
        InputStream=Stream, query_devices=lambda which=None, kind=None: (
            devices[0] if kind else devices if which is None else devices[which - 1])))
    heard = []
    mic = voice.Microphone()
    listener = voice.Voice.__new__(voice.Voice)
    listener.microphone, listener.on_ears = mic, heard.append
    listener.ears, listener._other = voice.Ears(3), ""
    monkeypatch.setattr(voice.Ears, "__init__", lambda self, patience=3: self.__dict__.update(
        zeros=0.0, deaf=False, ever=False, patience=3))
    mic.start()
    for _ in range(700):
        if mic.blocks.empty():
            break
        listener._next()
    assert heard == told
    assert mic.device == (works if told and told != ["silent"] else None)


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
    app._start_voice()
    assert (app.voice.options["voice"], app.voice.options["speed"]) == ("Theo", 0.8)
