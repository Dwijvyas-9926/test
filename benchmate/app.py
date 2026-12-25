"""Connects the brain, the voice and the screen.

The screen (ui.html) calls the public actions here by name and receives small events back. Nothing
in this file knows about windows, so it is tested without one.
"""

from __future__ import annotations

import dataclasses
import itertools
import random
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import __version__, helping, leaving, local_ai, models, rules, system, update, vault, windows
from .brain import BACKGROUND, Brain, Question
from .choosing import Choice, which
from .commands import BESIDE, find, is_complete, tidy
from .config import PROVIDERS, Config, data_dir
from .context import POINTS_BACK
from .links import linked_name
from .names import CORRECTS
from .tools import ToolError, printable
from .voice import VOICES, Microphone, is_called, microphones, speakable
from .workshop.asked import MEANWHILE, recognise

YES = re.compile(r"(yes|yeah|yep|yup|sure|ok(ay)?|go ahead|do it|send it|approved?|confirm(ed)?"
                 r"|correct|right|haan)([ ,]+(yes|please|go ahead|do it|send it))*", re.I)
NO = re.compile(r"(no|nope|nah|don'?t|do not|cancel|stop|decline|never ?mind|leave it|nahi)"
                r"([ ,]+(no|thanks|thank you|don'?t|cancel|do (it|that)|send( it)?|stop))*", re.I)
STOP = re.compile(r"(stop|stop it|stop that|cancel|cancel that|never ?mind|be quiet|quiet|shut up"
                  r"|enough|that'?s enough|stop talking)", re.I)
# After the wake phrase one word is easily heard wrong: "Jarvis, stop" came as "Obvious stop"
SPOKEN_STOP = re.compile(r"(?!.*\b(?:do not|don't|never|bus|full|pit|non|first|last|next)\b)"
                         r"(?:[\w']+[ ,]+){0,2}stop(?:[ ,]+(?:it|that|now|please|working|stop))*"
                         r"|stopped", re.I)
DOING = re.compile(r"(?:what are you (?:doing|working on|up to)(?: now| right now)?"
                   r"|what'?s happening|are you (?:done|finished|ready|there)(?: yet)?"
                   r"|is it (?:done|finished)(?: yet)?"
                   r"|how long(?: will it take| more)?|how much longer|what'?s (?:next|the status)"
                   r"|status)", re.I)
DONE = re.compile(r"(thanks|thank you|thank you so much|thanks a lot|that'?s (all|it)|bye|goodbye"
                  r"|nothing|nothing else|no thanks|no thank you|go away|okay thanks|ok thanks)",
                  re.I)
# Questions and research need no window, so other things can go on meanwhile
ALONE = re.compile(
    r"(?:(?:please|can you|could you|now|also) )*(?:re?sea?rch|find out|look up|look into|compare"
    r"|explain|analy[sz]e|tell me about|write (?:me )?(?:a|an) (?:\w+ ){0,3}(?:report|essay|story"
    r"|poem|summary|comparison)|what|who|why|how|which|when|where|is|are|does)\b.*", re.I | re.S)
RESEARCH = re.compile(r"(?:(?:please|can you|could you|now|also|do(?: a)?) )*re?sea?rch\b", re.I)
HANDS = re.compile(
    r"\b(?:open|click|press|type|paste|send|message|whats ?app|e-?mail|screen|window|chrome|edge"
    r"|firefox|browser|notepad|word|excel|powerpoint|fusion|bambu|kicad|arduino|spotify|clipboard"
    r"|this|here|then|after that|print|play|close)\b", re.I)
END = re.compile(r"(?:please )?(?:stop|cancel|end|abort|forget)(?: (?:the|my|that))? (.+)", re.I)
PAUSE = re.compile(r"(?:please )?(?:pause|hold)(?: (?:the|my|that|it))*(?: (.+))?", re.I)
RESUME = re.compile(r"(?:please )?(?:resume|unpause|continue|go on|carry on)(?: with)?"
                    r"(?: (?:the|my|that|it))*(?: (.+))?", re.I)
FIRST = re.compile(r"(?:please )?(?:prioriti[sz]e|do|finish)(?: (?:the|my|that))? (.+?)(?: first)?",
                   re.I)
TWICE = re.compile(r"(?:please )?(?:add|remind|send|make|create|note|write|order|schedule|set up"
                   r"|draft|e-?mail|message)\b", re.I)
AT_ONCE = 3  # requests to an AI side by side
WAITING = ("On it.", "One moment.", "Let me see.", "Working on it.")
SAME_CONVERSATION = 15 * 60
MAX_TURNS = 8  # without the wake word, so a TV in the room cannot keep it talking
SETTINGS = (
    "name", "place", "wake_words", "voice", "microphone", "voice_name", "voice_speed", "follow_up",
    "timeline",
    "clipboard_history",
    "provider", "model", "url", "folders", "blocked_folders", "projects", "websites",
    "email_address", "email_server", "hotkey", "web", "browser",
)


class Narrator:
    """Speaks an answer while it is still being written, one finished sentence at a time."""

    def __init__(self, say: Callable[[str], None], limit: int = 320):
        self.say, self.limit = say, limit
        self.waiting = ""
        self.said = 0
        self.full = False

    def feed(self, piece: str) -> None:
        self.waiting += piece
        while not self.full and (end := re.search(r"[.!?](?=\s)|\n", self.waiting)):
            sentence, self.waiting = self.waiting[:end.end()], self.waiting[end.end():]
            self._speak(sentence)

    def step(self) -> None:
        self.waiting = ""

    def finish(self, reply: str) -> None:
        if self.said == 0 and not self.full:
            text = speakable(reply)
            if text:
                self.say(text)
        elif not self.full:
            self._speak(self.waiting)
        self.waiting = ""

    def _speak(self, sentence: str) -> None:
        text = speakable(sentence, limit=10_000)
        if not re.search(r"\w", text):
            return
        if self.said and self.said + len(text) > self.limit:
            self.full = True
            text = "The rest is on screen."
        self.said += len(text)
        self.say(text)


class App:
    def __init__(self, config: Config, send: Callable[[dict], None],
                 make_voice: Callable[..., object] | None = None):
        self.config = config
        self.send = send
        self.make_voice = make_voice
        self.voice = None
        self.voice_note = ""
        self.make_microphone = Microphone
        self.hotkey = config.hotkey  # the one that works, which can be another
        self.stop_key = ""
        self._helper = ""  # another microphone that stands in, once the user was told
        self.questions: dict[int, Question] = {}
        self.spoken: dict[int, Narrator] = {}  # tasks that were asked for aloud
        self._numbers = itertools.count(1)
        self._next: list[tuple[str, int | None, bool]] = []  # asked for while it was working
        self._current: tuple[int, float] = (0, 0.0)  # the conversation and when it was last used
        self._turns = 0
        self._checking = False
        self.newer = ""
        self._downloading = False
        self._installing = False
        self._next_aloud = False
        self._asked: tuple[float, str] = (0.0, "")
        self._voice_lock = threading.Lock()
        self.greeted = threading.Event()  # the page is there and has asked for its contents
        self.shell = None  # the windows, when there are any
        self.brain = Brain(config, self._emit)

    def start(self) -> None:
        self.brain.start()
        if self.config.voice and models.ready() and not self.voice:
            self.voice_note = "Getting ready to listen. This takes a few seconds."
            threading.Thread(target=self._start_voice, daemon=True).start()
        if not self._checking:
            self._checking = True
            threading.Thread(target=self._look_for_update, daemon=True).start()

    def close(self) -> None:
        if self.voice:
            self.voice.close()
        self.brain.close()

    # What the screen can ask for

    ACTIONS = (
        "hello", "ask", "stop", "answer", "pick", "listen", "hush", "mute", "lists", "change",
        "settings", "save_settings", "test_ai", "get_voice", "save_routine", "pick_folder",
        "open_data", "connect_claude", "finish_setup", "try_voice", "open_link", "open_window",
        "update", "save_key", "test_microphone", "get_ai", "tasks", "task_do", "open_made",
    )

    def call(self, name: str, arguments: list) -> object:
        if name not in self.ACTIONS:
            raise ValueError(f"unknown action {name}")
        return getattr(self, name)(*arguments)

    def hello(self) -> dict:
        self.greeted.set()
        return {
            "version": __version__, "ready": self.config.ready, "name": self.config.name,
            "wake": self.config.wake_words[0] if self.config.wake_words else "",
            "voice": self.voice_state(), "voice_note": self.voice_note, "help": helping.rows(),
            "voice_ready": models.ready(), "hotkey": self.hotkey, "newer": self.newer,
            "stop_key": self.stop_key,
        }

    def voice_state(self) -> str:
        if not self.voice:
            return "off"
        return "muted" if self.voice.muted else self.voice.state

    def ask(self, text: str, task_id: int | None = None, aloud: bool = False) -> int:
        """Typed or spoken. One thing at a time: what comes while it works is done after that."""
        text = text.strip()
        if not text:
            return 0
        parts = MEANWHILE.split(text)
        if len(parts) > 1 and all(self._apart(tidy(p)) or find(self.brain, tidy(p)) for p in parts):
            return [self.ask(part, task_id if not n else None, aloud)
                    for n, part in enumerate(parts)][0]
        current, used = self._current
        task = self.brain.tasks.get(task_id or current)
        if task and (task.busy or (not task_id and time.time() - used > SAME_CONVERSATION)):
            task = None
        chosen = task.id if task else None
        if self.voice and not self._working():
            self.voice.hush()
        for number, question in list(self.questions.items()):
            if isinstance(question, Choice) and not aloud and task_id is None and (
                    question.options or not STOP.fullmatch(text)) and question.say(text):
                self._settled(number)
                return question.task_id
        said = tidy(text)
        working = self._working()
        if STOP.fullmatch(said) or working and aloud and SPOKEN_STOP.fullmatch(said):
            # not one more thing to do, but the end of all of it
            self.stop()
            return working[0].id if working else current
        if (told := self._about_a_task(said)) is not None:
            self.send({"kind": "notice", "text": told})
            if aloud:
                self._say(told, listen=False)
            return current
        if self._twice(said):
            self.send({"kind": "notice", "text": "You said that twice, so I do it once."})
            return current
        if (working := self._working() or self._busy()) and DOING.fullmatch(said):
            answer = self._doing(working[0])
            for other in self._busy():
                if other is not working[0]:
                    answer += f" Next to that: \"{other.request}\"."
            self.send({"kind": "notice", "text": answer})
            if aloud:
                self._say(answer, listen=False)
            return working[0].id
        if (working := self._in_the_way(said)) and not BACKGROUND.search(text):
            if CORRECTS.fullmatch(said):  # "no, I said Avion": what it is doing is wrong
                self._next.insert(0, (text, None, aloud))
                for task in working:
                    self.brain.stop(task.id)
            else:
                self._next.append((text, task_id, aloud))
                self.send({"kind": "notice", "text": f"Next, when this is done: {text}"})
                if aloud:
                    first = next(iter(self.questions.values()), None)
                    self._say("I'll do that next." if not isinstance(first, Question) else
                              f"That comes next. First, {first.request.spoken or 'please answer'}",
                              listen=bool(first))
            if not self._in_the_way(said):  # it finished in this very moment
                self._go_on()
            return working[0].id
        # Known before it starts, because an instant command answers before submit returns.
        self._next_aloud = aloud
        self._asked = (time.monotonic(), said)
        task = self.brain.submit(text, chosen, self._apart(said) or self._alone(said))
        self._current = (task.id, time.time())
        return task.id

    def _busy(self) -> list:
        return [t for t in list(self.brain.tasks.values()) if t.busy]

    def _working(self) -> list:
        """What has to be finished first. Work the user sent to the background does not count."""
        return [t for t in list(self.brain.tasks.values())
                if t.busy and not t.apart and not BACKGROUND.search(t.request)]

    def _apart(self, said: str) -> bool:
        """Work at the bench: it needs neither the screen nor the AI."""
        wish = recognise(said)
        return bool(wish and wish.do not in ("print", "open", "show", "stock")
                    and self.brain.bench.find(said))

    def _alone(self, said: str) -> bool:
        """A question or research that the AI can work on without a window."""
        return bool(ALONE.fullmatch(said) and not HANDS.search(said)
                    and (RESEARCH.match(said) or not find(self.brain, said)))

    def _in_the_way(self, said: str) -> list:
        """The tasks that have to be finished before this one can begin."""
        if self._beside(said):
            return []
        if POINTS_BACK.search(said) and (busy := self._busy()):
            return busy  # "send it to Ravi": what "it" is comes out of the work
        working = self._working()
        if not self._alone(said):
            return working
        asking = [t for t in self._busy() if t.agent or not t.apart]
        return asking if len(asking) >= AT_ONCE else []

    def _twice(self, said: str) -> bool:
        """The same thing again while it is being done, or within a moment. Loud, louder: that is
        meant. Two entries on a list are not."""
        at, before = self._asked
        if any(tidy(t.request) == said for t in self._busy() if t.thread) and TWICE.match(said):
            return True
        if any(tidy(text) == said for text, *_ in self._next):
            return True
        return said == before and time.monotonic() - at < 1.5 and bool(TWICE.match(said))

    def _meant(self, words: str, among: list) -> object | None:
        """The one task that these words are about."""
        words = re.sub(r"\b(?:task|job|one|request|operation|thing|work|now|first)\b", " ",
                       words or "", flags=re.I)
        wanted = {w[:5].lower() for w in re.findall(r"\w{3,}", words)}
        if not wanted:
            return among[-1] if among and not words.strip() else None
        fits = [t for t in among if wanted <= {
            w[:5].lower() for w in re.findall(r"\w{3,}", t.request)}]
        return fits[-1] if len(fits) == 1 else None

    def _about_a_task(self, said: str) -> str | None:
        """Pause, continue, cancel or prefer one of the tasks that are running. None if it is
        about something else, such as the music."""
        busy = self._busy()
        if not busy:
            return None
        held = [t for t in busy if t.hold.is_set()]
        if (m := RESUME.fullmatch(said)) and held and (task := self._meant(m[1], held)):
            return self.task_do(task.record, "resume")
        if (m := PAUSE.fullmatch(said)) and (task := self._meant(m[1], busy)):
            return self.task_do(task.record, "pause")
        if (m := END.fullmatch(said)) and (task := self._meant(m[1], busy)):
            return self.task_do(task.record, "cancel")
        if (m := END.fullmatch(said)) or (m := FIRST.fullmatch(said)):
            for n, (text, *_) in enumerate(self._next):
                words = {w[:5].lower() for w in re.findall(r"\w{3,}", m[1])} - {"first", "task"}
                if words and words <= {w[:5].lower() for w in re.findall(r"\w{3,}", text)}:
                    item = self._next.pop(n)
                    if END.fullmatch(said):
                        return f"Okay, I won't do that: {text}"
                    self._next.insert(0, item)
                    return f"That comes first now: {text}"
        if len(busy) > 1 and (m := FIRST.fullmatch(said)) and (task := self._meant(m[1], busy)):
            return self.task_do(task.record, "first")
        return None

    # The list of tasks

    def tasks(self, count: int = 30) -> list[dict]:
        """Every task with its steps, for the page that shows them."""
        busy, out = {t.record: t for t in self._busy()}, []
        for row in self.brain.ledger.tasks(count):
            task, steps = busy.get(row["id"]), self.brain.ledger.steps(row["id"])
            out.append({
                "id": row["id"], "request": printable(row["request"]), "state": row["state"],
                "began": row["created"], "ended": row["ended"], "plan": row["plan"],
                "answer": printable(row["answer"] or ""), "running": bool(task),
                "now": printable(task.now) if task else "",
                "files": self.brain.ledger.artifacts(row["id"]),
                "steps": [{
                    "what": s["tool"].replace("_", " ").capitalize(),
                    "status": s["status"], "looks": s["risk"] == "looks",
                    "attempts": s["attempts"], "evidence": s["evidence"],
                    "seconds": round((s["ended"] or time.time()) - s["started"], 1),
                    "problem": printable(s["error"] or "")} for s in steps],
            })
        return out + [{"id": 0, "request": printable(text), "state": "queued", "steps": []}
                      for text, *_ in self._next]

    def task_do(self, record: int, what: str) -> str:
        """pause, resume, cancel or first, for a running task. forget, for one that is over."""
        busy = self._busy()
        task = next((t for t in busy if t.record == record), None)
        if what == "forget" and not task:
            self.brain.ledger.forget(task=record)
            return "Forgotten."
        if not task:
            return "That is finished already."
        if what == "cancel":
            task.hold.clear()
            self.stop(task.id)
            return f"Stopped: {task.request}"
        if what == "first":
            for other in busy:
                if other is not task:
                    other.hold.set()
                    other.behind = task.id
            self.brain.ledger.prefer(record, 1)
            what = "resume"
        (task.hold.set if what == "pause" else task.hold.clear)()
        return (f"Paused after this step: {task.request}" if what == "pause"
                else f"Going on with: {task.request}")

    def open_made(self, path: str) -> str:
        """Open a file that a task made, and nothing else."""
        if path not in {p for t in self.brain.ledger.tasks(200)
                        for p in self.brain.ledger.artifacts(t["id"])}:
            return "I did not make that file."
        try:
            return self.brain.tool("open_path", {"path": path})
        except ToolError as error:
            return str(error)

    def _beside(self, said: str) -> bool:
        """What can be done at once without getting in the way of the work: the volume, the time,
        a sum, a reminder. It needs neither the AI nor a program on the screen."""
        return is_complete(said) or self._apart(said) or bool(
            BESIDE.fullmatch(said) and find(self.brain, said))

    def _doing(self, task) -> str:
        """The answer to "what are you doing", given at once and not after the work."""
        out = f"I'm on \"{task.request}\""
        out += f", at this step: {printable(task.now)[:100]}." if task.now else "."
        if self._next:
            out += " After that: " + ", ".join(f"\"{text}\"" for text, *_ in self._next) + "."
        return out

    def _go_on(self) -> None:
        if self._next and not self._in_the_way(tidy(self._next[0][0])):
            self.ask(*self._next.pop(0))

    def busy(self) -> bool:
        return any(t.busy for t in list(self.brain.tasks.values()))

    def stop(self, task_id: int = 0) -> None:
        waiting = [] if task_id else [text for text, *_ in self._next]
        if not task_id:
            self._next.clear()
        stopped = [t for t in list(self.brain.tasks.values()) if t.busy and task_id in (0, t.id)]
        if stopped:
            self.brain.left = ""
            self.brain.unfinished = (
                time.time(), stopped[0], [*(t.request for t in stopped), *waiting])
        for task in stopped:
            self.brain.stop(task.id)
        if self.voice and not task_id:  # silent at once, and not one more word about it
            for task in stopped:
                self.spoken.pop(task.id, None)
            self.voice.hush()
            self.voice.rest()

    def answer(self, number: int, approved: bool, always: bool = False) -> None:
        if question := self.questions.pop(number, None):
            question.answer(bool(approved), bool(always))
            self._asked = (0.0, "")
            self.send({"kind": "answered", "id": number, "approved": bool(approved)})

    def pick(self, number: int, option: int, always: bool = False) -> None:
        """One of the options of a question was clicked."""
        question = self.questions.get(number)
        if isinstance(question, Choice):
            question.pick(int(option), bool(always))
            self._settled(number)

    def _settled(self, number: int) -> None:
        if self.questions.pop(number, None):
            self._asked = (0.0, "")  # after an answer, the same words again are meant
            self.send({"kind": "answered", "id": number, "approved": True})

    def listen(self) -> None:
        if self.voice:
            self.voice.muted = False
            self._turns = 0
            self.voice.hush()
            self.voice.listen()

    def hush(self) -> None:
        if self.voice:
            self.voice.hush()

    def mute(self, on: bool) -> str:
        if self.voice:
            self.voice.muted = bool(on)
            if on:
                self.voice.hush()
        self.send({"kind": "voice", "state": self.voice_state()})
        return self.voice_state()

    def lists(self) -> dict:
        """Everything the Today, Memory and Routines pages show."""
        brain, companion = self.brain, self.brain.companion
        return {
            "todos": [{"id": i, "text": t, "due": d} for i, t, d in companion.todos()],
            "reminders": [{"id": i, "at": a, "text": t} for i, a, t in companion.reminders()],
            "notes": [{"id": i, "text": t, "time": m} for i, t, m in companion.notes("", 60)],
            "facts": [{"id": i, "text": t} for i, t in brain.memory.facts()],
            "jobs": [
                {"id": i, "at": a, "days": d, "text": r} for i, a, d, r in brain.store.rows(
                    "SELECT id, at, days, request FROM jobs ORDER BY at")
            ],
            "routines": brain.routine_names(),
            "allowed": [k for (k,) in brain.store.rows("SELECT key FROM allowed ORDER BY key")],
            "today": companion.day(), "strip": companion.strip(), "laptop": brain.laptop_status(),
            "timeline": self.config.timeline,
            "links": [{"id": [a, b], "a": linked_name(a), "b": linked_name(b)}
                      for a, b in brain.links.strongest(12)],
            "clipboard_history": self.config.clipboard_history,
        }

    def change(self, what: str, value) -> object:
        """Small edits made by clicking on those pages."""
        brain, companion = self.brain, self.brain.companion
        actions = {
            "add_todo": companion.add_todo, "todo_done": lambda n: companion.finish_todo(str(n)),
            "todo_remove": companion.remove_todo, "reminder_remove": companion.cancel_reminder,
            "add_note": companion.add_note, "note_remove": companion.forget_note,
            "add_fact": brain.memory.remember, "fact_remove": brain.memory.forget,
            "job_remove": brain.schedule.remove, "routine_remove": brain.remove_routine,
            "allowed_remove": brain.memory.disallow, "link_remove": brain.links.cut,
            "forget_activity": lambda _: companion.forget_activity(),
        }
        out = actions[what](value)
        self.send({"kind": "changed"})
        return out

    def save_routine(self, name: str, task_id: int) -> str:
        task = self.brain.tasks.get(task_id)
        if not task or not task.steps:
            raise ToolError("That task has no steps that can be repeated.")
        return self.brain.save_routine(name, task.steps)

    def open_data(self) -> None:
        windows.open_with_default(data_dir())

    def open_link(self, url: str) -> None:
        if url not in ("https://console.groq.com/keys", "https://openrouter.ai/keys",
                       "https://platform.claude.com/settings/keys",
                       "https://myaccount.google.com/apppasswords"):
            raise ValueError("not a link of this window")
        windows.open_url(url)

    def pick_folder(self) -> str:
        return self.shell.pick_folder() if self.shell else ""

    def open_window(self) -> None:
        if self.shell:
            self.shell.open_window()

    def update(self) -> None:
        """Only runs when Update is clicked."""
        try:
            update.install()
        except update.UpdateError as error:
            raise ToolError(str(error)) from error
        if self.shell:
            self.shell.restart()

    def _look_for_update(self) -> None:
        while True:
            time.sleep(45)
            if found := update.newer():
                self.newer = found
                self.send({"kind": "update", "version": found})
            time.sleep(24 * 3600)

    def connect_claude(self) -> str:
        from . import mcp_server
        return mcp_server.connect()

    # Settings

    def settings(self) -> dict:
        values = {name: getattr(self.config, name) for name in SETTINGS}
        return values | {
            "keys": {p: bool(vault.get(p)) for p in PROVIDERS if p != "local"},
            "email_ready": bool(vault.get("email")), "startup": windows.starts_with_windows(),
            "company": rules.summary(), "leaves": leaving.rules(self.config),
            "left": self.brain.leaving.today(),
            "voices": list(VOICES), "microphones": microphones(), "local_ai": local_ai.is_running(),
            "local_ready": local_ai.is_ready(), "local_size": local_ai.what_fits()[1],
        }

    def save_settings(self, given: dict) -> str:
        """Returns what is wrong, or '' if it was saved."""
        if self.busy():
            return "Wait for running tasks to finish."
        values = {k: v for k, v in given.items() if k in SETTINGS}
        if name := rules.against(values):
            return f"Your company has set the {name}, so it stays as it is."
        for name in ("folders", "projects"):
            missing = [p for p in values.get(name, []) if not Path(p).expanduser().is_dir()]
            if missing:
                return f"This folder does not exist: {missing[0]}"
        if values.get("provider", "local") not in PROVIDERS:
            return "Choose an AI from the list."
        words = [" ".join(re.sub(r"[^A-Za-z' ]", "", w).lower().split())
                 for w in values.get("wake_words", self.config.wake_words)]
        if not all(4 <= len(w) <= 30 and " " in w for w in words):
            return "The wake phrase needs two words or more, like \"hey jarvis\"."
        values["wake_words"] = words
        try:
            if "hotkey" in values:
                windows.parse_hotkey(values["hotkey"])
            for name, secret in (given.get("secrets") or {}).items():
                if name in (*PROVIDERS, "email") and secret:
                    vault.save(name, secret.strip().replace(" ", ""))
            if windows.IS_WINDOWS and "startup" in given:
                windows.start_with_windows(bool(given["startup"]))
        except Exception as error:  # keyring backends raise many different types
            return f"Could not save: {error}"
        config = dataclasses.replace(self.config, **values)
        rules.fixed(config)
        self._replace(config)
        return ""

    def finish_setup(self, given: dict) -> str:
        problem = self.save_settings(given)
        if not problem:
            self.config.ready = True
            self.config.save()
        return problem

    def _replace(self, config: Config) -> None:
        config.save()
        self.brain.close()
        # Loading the voice takes seconds, so it only starts again if that is needed.
        same = all(getattr(config, k) == getattr(self.config, k)
                   for k in ("voice", "wake_words", "microphone"))
        with self._voice_lock:
            if self.voice and not same:
                self.voice.close()
                self.voice = None
            elif self.voice:
                self.voice.hush()
                self.voice.rest()
        self.config, told = config, self.brain.told
        self.questions.clear()
        self.spoken.clear()
        self._next.clear()
        self._current = (0, 0.0)
        self.brain = Brain(config, self._emit)
        self.brain.told = told
        if self.voice:
            self._join_voice()
            self._voice_changed()
        self.start()
        self.send({"kind": "settings"})
        self.send({"kind": "voice", "state": self.voice_state(), "note": self.voice_note})

    def save_key(self, name: str, secret: str) -> str:
        """As soon as it is typed or pasted, so it cannot be lost by closing the window."""
        if name not in (*PROVIDERS, "email") or not secret.strip():
            return ""
        try:
            vault.save(name, secret.strip().replace(" ", ""))
        except Exception as error:  # keyring backends raise many different types
            return f"Windows did not save it: {error}"
        return "" if vault.get(name) else "Windows did not keep it. Paste it again."

    def test_ai(self, provider: str, key: str = "", model: str = "", url: str = "") -> str:
        from .agent import AgentError
        from .chat import ChatClient

        config = dataclasses.replace(self.config, provider=provider, model=model, url=url)
        began = time.time()
        try:
            if provider == "claude":
                from .claude import ClaudeClient
                client = ClaudeClient(config, key or vault.get(provider))
            else:
                client = ChatClient(config, key or vault.get(provider))
            client.ask("Say hello in five words.")
        except (AgentError, ImportError, ValueError) as error:
            return str(error)
        return f"It works. It answered in {time.time() - began:.1f} seconds."

    # Voice

    def get_voice(self) -> None:
        """Download the voice in the background, then start it."""
        if self._downloading:
            return
        self._downloading = True

        def work():
            last = [0.0]

            def progress(part: float) -> None:
                if part - last[0] > 0.004 or part >= 1:
                    last[0] = part
                    self.send({"kind": "download", "part": part})
            try:
                models.download(progress)
                self.send({"kind": "download", "part": 1})
                self._start_voice()
            except OSError as error:
                self.send({"kind": "download", "error": f"The download stopped: {error}"})
            finally:
                self._downloading = False
        threading.Thread(target=work, daemon=True).start()

    def get_ai(self) -> None:
        """Install the AI that runs on this laptop, in the background."""
        if self._installing:
            return
        self._installing = True

        def tell(what: str, part: float | None) -> None:
            self.send({"kind": "install", "what": what, "part": part})

        def work():
            try:
                local_ai.install(tell)
                self.send({"kind": "install", "done": True})
            except local_ai.NotInstalled as error:
                self.send({"kind": "install", "error": str(error)})
            finally:
                self._installing = False
        threading.Thread(target=work, daemon=True).start()

    def _start_voice(self) -> None:
        with self._voice_lock:
            if not self.voice and self.config.voice:
                self._make_voice()
        self.send({"kind": "voice", "state": self.voice_state(), "note": self.voice_note})

    def _make_voice(self) -> None:
        make = self.make_voice
        if make is None:
            from .voice import Voice as make
        try:
            self.voice = make(
                models.folder(), self.heard,
                on_state=lambda state: self.send({"kind": "voice", "state": state}),
                on_partial=lambda text: self.send({"kind": "partial", "text": text}),
                on_level=lambda value: self.send({"kind": "level", "value": round(value, 3)}),
                on_wake=self._woken, on_ears=self._ears, wake_words=self.config.wake_words,
                voice=self.config.voice_name, speed=self.config.voice_speed,
                microphone=self.make_microphone(self.config.microphone),
            )
            self._join_voice()
            self.voice.start()
            self.voice_note = ""
        except Exception as error:  # no microphone, or Windows does not allow using it
            self.voice = None
            self.voice_note = (
                "I can't use the microphone. Check that one is connected, and that Windows allows "
                f"it under Settings > Privacy > Microphone. ({type(error).__name__})"
            )

    def _join_voice(self) -> None:
        self.voice.quick = self._needs_no_more
        self.voice.notes = None
        self.brain.hear_everything = self._hear_everything
        self.brain.voice_changed = self._voice_changed
        self.brain.pause_listening = self._pause_listening

    def test_microphone(self) -> str:
        """Ask the user to say the wake phrase first. Says what arrived, in plain words."""
        if not self.voice:
            return self.voice_note or "Listening is off. Tick \"Listen and speak\" and save."
        if self.voice.muted:
            return "The microphone is paused. Click \"Resume\" first."
        name = self.config.microphone or "Your microphone"
        if system.microphone_blocked():
            return system.BLOCKED
        if self.voice.lost:
            return f"{name} does not answer. ({self.voice.problem or 'It sends nothing'})"
        loudest, words = self.voice.test_sound()
        if loudest < 1e-5:
            return (f"{name} sends no sound at all. Look for a microphone key on the keyboard, "
                    "often F4 or F8, and allow desktop apps in Windows Settings > Privacy > "
                    "Microphone. Or choose another one above.")
        quiet = " It is very quiet. Turn it up in Windows Settings > System > Sound > Input." \
            if loudest < 0.03 else ""
        if not words:
            return f"{name} works, but I heard no words. Speak right after you click.{quiet}"
        phrase = self.config.wake_words[0] if self.config.wake_words else ""
        if is_called(words, self.config.wake_words):
            return f"{name} works, and I heard my name: \"{words}\".{quiet}"
        return (f"{name} works. I understood \"{words}\". To call me, begin with "
                f"\"{phrase}\".{quiet}")

    def _voice_changed(self) -> None:
        """By a spoken or typed request. The answer to it already sounds new."""
        if self.voice:
            self.voice.speaker.use(self.config.voice_name, self.config.voice_speed)

    def _pause_listening(self) -> None:
        self.voice.muted = True  # without a hush, so the answer to it can still be heard
        self.send({"kind": "voice", "state": self.voice_state()})

    def _ears(self, found: str) -> None:
        """found: "silent" if no microphone gives any sound, the name of another one if the usual
        one was silent and that one works, and "" once the usual one works."""
        blocked = found in ("silent", "lost") and system.microphone_blocked()
        self.voice_note = system.BLOCKED if blocked else (
            "The microphone went away. I keep trying to reach it.") if found == "lost" else (
            "None of your microphones is sending any sound. Look for a microphone key on the "
            "keyboard, often F4 or F8 with a small light, and check Windows Settings > System > "
            "Sound > Input.") if found == "silent" else ""
        self.send({"kind": "voice", "state": self.voice_state(), "note": self.voice_note})
        if found not in ("", "silent", "lost", self._helper):
            self._helper = found
            self.send({"kind": "notice", "text": f"Your usual microphone is silent, so I'm "
                       f"listening through {found}."})

    def _hear_everything(self, listener) -> None:
        if self.voice:
            self.voice.notes = listener
        self.send({"kind": "taking_notes", "on": bool(listener)})

    def _needs_no_more(self, text: str) -> bool:
        """True for words that are complete as they are, so there is no wait for a longer pause."""
        said = tidy(text) or text
        if self.questions and (YES.fullmatch(said) or NO.fullmatch(said)):
            return True
        waiting = next(iter(self.questions.values()), None)
        if isinstance(waiting, Choice) and waiting.options and which(said, waiting.options) is not (
                None):
            return True
        return bool(STOP.fullmatch(said) or DONE.fullmatch(said) or is_complete(said))

    def try_voice(self, name: str, speed: float) -> None:
        if self.voice:
            self.voice.sample(name, float(speed))

    def _woken(self) -> bool:
        """The wake word was heard. Refused while the laptop is locked."""
        if system.locked():
            return False
        self._turns = 0
        self.send({"kind": "wake"})
        return True

    def heard(self, text: str) -> None:
        """One finished spoken sentence."""
        text = self.brain.names.fix(text)
        said = tidy(text) or text
        self._turns += 1
        if self.questions:
            number, question = next(iter(self.questions.items()))
            if isinstance(question, Choice):
                return self._heard_choice(number, question, text, said)
            if YES.fullmatch(said):
                if question.request.careful:
                    self._say("This one needs a click on Approve.", listen=False)
                else:
                    self.answer(number, True)
                return
            if NO.fullmatch(said):
                self.answer(number, False)
                return
        if STOP.fullmatch(said) or self._working() and SPOKEN_STOP.fullmatch(said):
            self.stop()
            return
        if DONE.fullmatch(said) and not self.brain.teacher.watching:
            self._say(random.choice(("Any time.", "Anytime.", "I'm here if you need me.")),
                      listen=False)
            return
        self.ask(text, aloud=True)

    def _heard_choice(self, number: int, question: Choice, text: str, said: str) -> None:
        if question.options and question.say(text):  # first, as "no" can be one of the options
            self._settled(number)
        elif STOP.fullmatch(said) or question.options and (
                NO.fullmatch(said) or re.fullmatch(r"(?:none|neither)(?: of (?:them|these|those))?",
                                                   said, re.I)):
            self.answer(number, False)
        elif question.say(text):
            self._settled(number)
        else:
            self._turns = 0
            self._say("I didn't get which one. Say its name, or first, second and so on. "
                      "Or say cancel.")

    def _say(self, text: str, listen: bool = True) -> None:
        if self.voice:
            more = listen and self.config.follow_up and self._turns < MAX_TURNS
            self.voice.say(text, follow_up=more)

    # Events from the brain

    def _emit(self, kind: str, task_id: int, value) -> None:
        handler = getattr(self, f"_on_{kind}", None)
        event = {"kind": kind, "task": task_id}
        if handler:
            extra = handler(task_id, value)
            if extra is None:
                return
            event |= extra
        elif value is not None:
            event["text"] = printable(str(value))
        self.send(event)

    def _on_busy(self, task_id: int, text: str) -> dict:
        aloud, self._next_aloud = self._next_aloud, False
        if aloud and self.voice:
            self.voice.working = True
            self.spoken[task_id] = Narrator(lambda words: self.voice and self.voice.say(words))
            threading.Thread(target=self._reassure, args=(task_id, self.spoken[task_id]),
                             daemon=True).start()
        else:
            self.spoken.pop(task_id, None)
        return {"text": text, "aloud": aloud}

    def _reassure(self, task_id: int, narrator: Narrator) -> None:
        """If the answer takes a moment, say so instead of leaving a silence."""
        for wait, words in ((1.3, random.choice(WAITING)), (20, "Still working on it.")):
            time.sleep(wait)
            if self.spoken.get(task_id) is not narrator or narrator.said or self.questions:
                return
            self.voice.say(words)

    def _on_text(self, task_id: int, piece: str) -> dict:
        if narrator := self.spoken.get(task_id):
            narrator.feed(piece)
        return {"text": printable(piece)}

    def _on_step(self, task_id: int, text: str) -> dict:
        if narrator := self.spoken.get(task_id):
            narrator.step()
        return {"text": printable(text)}

    def _on_reply(self, task_id: int, text: str) -> dict:
        self._finish(task_id, text)
        task = self.brain.tasks.get(task_id)
        return {"text": printable(text), "repeatable": bool(task and task.steps)}

    def _on_error(self, task_id: int, text: str) -> dict:
        self._finish(task_id, text)
        return {"text": printable(text)}

    def _finish(self, task_id: int, text: str) -> None:
        narrator = self.spoken.pop(task_id, None)
        if narrator:
            narrator.finish(text)
            if self.voice:
                more = self.config.follow_up and self._turns < MAX_TURNS
                self.voice.finish(listen=more and not self.spoken and not self._next)
        self.send({"kind": "changed"})

    def _on_idle(self, task_id: int, _) -> None:
        self._current = (self._current[0], time.time())
        for task in self._busy():
            if task.behind == task_id:  # the one that was to come first is done
                task.behind = 0
                task.hold.clear()
        self.send({"kind": "idle", "task": task_id})
        self._go_on()

    def _on_approval(self, task_id: int, question: Question) -> dict:
        number, request = next(self._numbers), question.request
        self.questions[number] = question
        question.number = number
        if task_id in self.spoken:
            asked = request.spoken or request.title
            self._turns = 0  # an answer is expected
            self._say(asked + (" Please click Approve or Decline." if request.careful else ""),
                      listen=not request.careful)
        return {
            "id": number, "title": request.title, "detail": printable(request.detail),
            "always": bool(request.remember) and not request.always_ask,
            "careful": request.careful,
        }

    def _on_choice(self, task_id: int, question: Choice) -> dict:
        number = next(self._numbers)
        self.questions[number] = question
        question.number = number
        if task_id in self.spoken:
            self._turns = 0
            self._say(question.spoken)
        return {
            "id": number, "title": printable(question.title), "remember": question.remember,
            "options": [{"label": printable(o.label), "detail": printable(o.detail)}
                        for o in question.options],
        }

    def _on_withdraw(self, task_id: int, question: Question) -> dict:
        number = getattr(question, "number", 0)
        self.questions.pop(number, None)
        return {"id": number}

    def _on_update(self, task_id: int, version: str) -> dict:
        self.newer = version
        return {"version": version}

    def _on_page(self, task_id: int, name: str) -> dict:
        self.open_window()
        return {"name": name}

    def _on_reminder(self, task_id: int, text: str) -> dict:
        if self.voice and not self.voice.muted:
            self.voice.say(text)
        return {"text": printable(text)}
