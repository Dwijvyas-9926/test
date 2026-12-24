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
