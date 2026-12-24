"""The brain: runs tasks side by side, answers simple commands without AI, and keeps watch.

It reports to whatever is in front of it (the window or the terminal) through one function,
emit(kind, task_id, value). Kinds: text, step, reply, error, busy, idle, approval, withdraw,
notice, status.
"""

from __future__ import annotations

import itertools
import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import psutil

from . import abilities, schedule, sites, vault, windows
from .actionlog import ActionLog
from .agent import Agent, AgentError
from .browser import Browser
from .chat import ChatAgent, ChatClient
from .config import Config, data_dir
from .index import Index
from .mail import Mail, MailError
from .memory import Memory
from .policy import Denied, Policy
from .project import Project, when
from .schedule import Schedule
from .serialport import SerialLogger, ports
from .store import Store
from .tools import Approval, Toolbox, ToolError
from .web import Web

HELP = """\
Ask for anything in your own words. These also work instantly, without AI:

find NAME\tfind files by name or contents
open NAME\topen a folder, program, file or web address
it works\tsave your project as working (add a note if you like)
what changed\twhat is different since it last worked
briefing\temail, websites, projects and laptop at a glance
remember FACT\tkeep something for later
memories / forget NUMBER\tsee or delete what I remember
every day at 8:00 REQUEST\tdo something on a schedule
schedule / cancel NUMBER\tsee or stop scheduled jobs
routines / run NAME\tsee or run your saved routines"""

DOMAIN = re.compile(
    r"https?://\S+|[\w-]+(\.[\w-]+)*\.(com|org|net|io|in|dev|app|edu|gov|co)(/\S*)?", re.I
)
WORKS = re.compile(r"(?:it works|works now|it'?s working)(?:[ ,:-]+(.+))?", re.I)
FIND = re.compile(r"(?:find|where is|where are|locate) (?:my |the )?(.+)", re.I)
IN_BROWSER = re.compile(rf"(\S+) (?:in|on|with) ({'|'.join(windows.BROWSERS)})", re.I)


@dataclass
class Task:
    id: int
    title: str
    request: str = ""  # what the user typed last
    agent: Agent | None = None
    busy: bool = False
    thread: threading.Thread | None = None
    stop: threading.Event = field(default_factory=threading.Event)
    lock: threading.Lock = field(default_factory=threading.Lock)
    steps: list[tuple[str, dict]] = field(default_factory=list)  # can be saved as a routine


class Brain:
    def __init__(self, config: Config, emit: Callable[[str, int, object], None]):
        self.config = config
        self.emit = emit
        home = data_dir()
        self.store = Store(home / "brain.db")
        self.memory = Memory(self.store)
        self.schedule = Schedule(self.store)
        self.policy = Policy(config)
        self.index = Index(home / "index.db", self.policy)
        self.web = Web()
        for url in config.websites:
            self.web.learn(url)
        self.mail = Mail(config.email_server, config.email_address, vault.get("email"))
        self.browser = Browser(config.browser, home / "browser")
        self.serial = SerialLogger(config.output_dir / "Serial", self._board_crashed)
        self.projects = [
            Project(Path(p).expanduser(), self.store, home / "blobs", self.serial_tail)
            for p in config.projects
        ]
        self.toolbox = Toolbox(
            self.policy, self.index, home / "backups", ActionLog(home / "actions.jsonl"),
            self.memory, read_chars=6000 if config.is_local else 40_000,
        )
        self.toolbox.add(abilities.build(self))
        if not config.web:
            for name in [n for n, t in self.toolbox.tools.items() if t.group in ("web", "browser")]:
                del self.toolbox.tools[name]
        self.tasks: dict[int, Task] = {}
        self._numbers = itertools.count(1)
        self._here = threading.local()  # which task the current thread is working for
        self._ai = None
        self._ai_lock = threading.Lock()
        self._closing = threading.Event()
        self._told: dict[str, float] = {}

    # Tasks

    def submit(self, text: str, task_id: int | None = None) -> Task:
        """Start a request, in an existing conversation or as a new task."""
        task = self.tasks.get(task_id) if task_id else None
        if task is None:
            task = Task(next(self._numbers), " ".join(text.split())[:60])
            self.tasks[task.id] = task
        task.request = text
        task.busy = True
        task.stop.clear()
        self.emit("busy", task.id, text)
        task.thread = threading.Thread(target=self._work, args=(task, text), daemon=True)
        task.thread.start()
        return task

    def stop(self, task_id: int) -> None:
        task = self.tasks[task_id]
        task.stop.set()
        if task.agent:
            task.agent.stop.set()

    def _work(self, task: Task, text: str) -> None:
        with task.lock:
            self._here.task = task
            try:
                self.web.learn(text)
                reply = self.quick(text)
                if reply is None:
                    reply = self._think(task, text)
                self.memory.add_history(text, reply)
                self.emit("reply", task.id, reply)
            except (AgentError, ToolError, MailError, Denied) as error:
                self.emit("error", task.id, str(error))
            except Exception as error:
                self.emit("error", task.id, f"Unexpected problem: {type(error).__name__}: {error}")
            finally:
                self._here.task = None
                task.busy = False
                self.emit("idle", task.id, None)

    def _think(self, task: Task, text: str) -> str:
        if task.agent is None:
            options = {
                "on_step": self.step, "facts": self.memory.facts_for(text),
                "on_text": lambda piece: self.emit("text", task.id, piece),
            }
            ai = self._client()
            if isinstance(ai, ChatClient):
                task.agent = ChatAgent(ai, self.toolbox, self.approve, **options)
            else:
                from .claude import ClaudeAgent
                task.agent = ClaudeAgent(ai, self.toolbox, self.approve, **options)
            task.agent.stop = task.stop
        reply = task.agent.ask(text)
        task.steps = [
            (name, arguments) for name, arguments in task.agent.done
            if self.toolbox.tools[name].repeatable
        ]
        if self.memory.note_habit(text, task.steps):
            self.notice("You've done this three times now. \"Save as routine\" makes it one click.")
        return reply

    def _client(self):
        with self._ai_lock:
            if self._ai is None:
                key = vault.get(self.config.provider)
                if self.config.provider == "claude":
                    try:
                        from .claude import ClaudeClient
                    except ImportError as error:
                        raise AgentError(
                            "Claude support is not installed. Run: "
                            r".venv\Scripts\pip install anthropic"
                        ) from error
                    self._ai = ClaudeClient(self.config, key)
                else:
                    if not key and not self.config.is_local:
                        raise AgentError(f"Add your {self.config.provider} key in Settings first.")
                    self._ai = ChatClient(self.config, key)
            return self._ai

    def ask_ai(self, prompt: str) -> str:
        """One question without tools, for steps such as summarising a page."""
        task = self._current()
        return self._client().ask(prompt, stop=task.stop if task else None)

    def _current(self) -> Task | None:
        return getattr(self._here, "task", None)

    def days_meant(self, days: str) -> str:
        """Small models invent days for "every morning". Keep only days the user talked about."""
        task = self._current()
        named = r"\b(mon|tue|wed|thu|fri|sat|sun|week)"
        return days if not task or re.search(named, task.request, re.I) else ""

    def step(self, text: str) -> None:
        task = self._current()
        self.emit("step", task.id if task else 0, text)

    def stopped(self) -> bool:
        task = self._current()
        return bool(task and task.stop.is_set())

    def approve(self, request: Approval) -> bool:
        """Ask the user and wait. The front end answers through the Question."""
        task = self._current()
        question = Question(request, task.id if task else 0)
        self.emit("approval", question.task_id, question)
        while not question.answered.wait(0.2):
            if self._closing.is_set() or self.stopped():
                self.emit("withdraw", question.task_id, question)
                return False
        if question.always and request.remember:
            self.memory.allow(request.remember)
        return question.approved

    def notice(self, text: str, every: float = 0) -> None:
        """Tell the user something they did not ask for, at most once per `every` seconds."""
        if every and time.time() - self._told.get(text, 0) < every:
            return
        self._told[text] = time.time()
        self.emit("notice", 0, text)

    # Commands that need no AI

    def quick(self, text: str) -> str | None:
        """Answer directly if this is a known command, or return None to let the AI handle it."""
        words = text.strip().rstrip(".!?")
        lower = words.lower()
        simple = {
            "help": lambda: HELP,
            "briefing": self.briefing,
            "memories": self._memories,
            "schedule": self.schedule.describe,
            "routines": self.run_routine,
        }
        if lower in simple:
            return simple[lower]()
        if lower in self._routine_names():
            return self.run_routine(lower)

        if match := WORKS.fullmatch(words):
            return self.project().mark_working(match[1] or "")
        if match := re.fullmatch(r"what(?:'s| has|s)? changed(?: in (.+))?", words, re.I):
            return self.project(match[1] or "").what_changed()
        if match := re.fullmatch(r"remember (?:that )?(.+)", words, re.I | re.S):
            return self.memory.remember(match[1])
        if match := re.fullmatch(r"forget #?(\d+)", lower):
            return self.memory.forget(int(match[1]))
        if match := re.fullmatch(r"cancel #?(\d+)", lower):
            return self.schedule.remove(int(match[1]))
        if match := re.fullmatch(r"run (.+)", lower):
            if match[1] in self._routine_names():
                return self.run_routine(match[1])
        if planned := schedule.parse(text):
            try:
                return self.schedule.add(*planned)
            except schedule.ScheduleError as error:
                return str(error)
        if match := FIND.fullmatch(words):
            if len(match[1].split()) <= 4:
                result = self._tool("search_files", {"query": match[1]})
                if not result.startswith("No matches"):
                    return result
        if match := re.fullmatch(r"open (?:up )?(?:my |the )?(.+?)", words, re.I):
            return self._open(match[1])
        return None

    def _tool(self, name: str, arguments: dict, trusted: bool = False) -> str:
        result = self.toolbox.execute(name, arguments, self.approve, trusted)
        if not result.ok:
            raise ToolError(result.text)
        return result.text

    def _open(self, name: str) -> str | None:
        """Open something the user named exactly. Anything unclear goes to the AI."""
        browser = "default"
        if match := IN_BROWSER.fullmatch(name):
            name, browser = match[1], match[2].lower()
        if DOMAIN.fullmatch(name):
            url = name if "://" in name else f"https://{name}"
            return self._tool("open_url", {"url": url, "browser": browser}, trusted=True)
        if browser != "default":
            return None
        plain = re.sub(r"\s+(folder|app|program)$", "", name, flags=re.I)
        for root in self.policy.roots:
            if root.name.lower() == plain.lower():
                return self._tool("open_path", {"path": str(root)})
        if not name.lower().endswith(" folder"):
            try:
                return self._tool("start_app", {"name": plain}, trusted=True)
            except ToolError:
                pass
        folders = self.index.folders(plain)
        if len(folders) == 1:
            return self._tool("open_path", {"path": folders[0]})
        if folders:
            return "Which one?\n" + "\n".join(folders[:10])
        return None

    # Memory, routines and projects

    def _memories(self) -> str:
        facts = self.memory.facts()
        if not facts:
            return "Nothing yet. Tell me with: remember ..."
        return "\n".join(f"{number}. {text}" for number, text in facts)

    def recall(self, query: str) -> str:
        found = self.memory.recall(query)
        if not found:
            return "Nothing like that in earlier tasks."
        return "\n\n".join(f"{when(t)}: {request}\n{reply[:800]}" for request, reply, t in found)

    def _routine_names(self) -> list[str]:
        return [name for (name,) in self.store.rows("SELECT name FROM routines ORDER BY name")]

    def save_routine(self, name: str, steps: list[tuple[str, dict]]) -> str:
        name = " ".join(name.lower().split())
        if not name or not steps:
            raise ToolError("A routine needs a name and at least one step.")
        self.store.run(
            "INSERT OR REPLACE INTO routines VALUES (?,?,?)", name, json.dumps(steps), time.time()
        )
        return f"Saved. Type \"{name}\" to run it, or \"every day at 8:00 {name}\"."

    def run_routine(self, name: str = "") -> str:
        """Repeat saved steps exactly. No AI, and no approvals: the user approved them on saving."""
        name = " ".join(name.lower().split())
        rows = self.store.rows("SELECT steps FROM routines WHERE name=?", name)
        if not rows:
            names = self._routine_names()
            if not names:
                return "No routines yet. After a task you'd repeat, click \"Save as routine\"."
            return "Your routines: " + ", ".join(names)
        out = []
        for tool, arguments in json.loads(rows[0][0]):
            if self.stopped():
                return "\n".join([*out, "Stopped."])
            self.step(f"{tool.replace('_', ' ')}")
            result = self.toolbox.execute(tool, arguments, self.approve, trusted=True)
            out.append(result.text)
            if not result.ok:
                raise ToolError(
                    "\n".join(out) + f"\nThe routine stopped at: {tool.replace('_', ' ')}."
                )
        return "\n".join(out)

    def project(self, name: str = "") -> Project:
        if not self.projects:
            raise ToolError("No project is set up yet. Add its folder in Settings.")
        if name:
            for project in self.projects:
                if name.lower() in project.folder.name.lower():
                    return project
            names = ", ".join(p.folder.name for p in self.projects)
            raise ToolError(f"There is no project called {name}. Yours are: {names}.")
        # Without a name: the one worked on most recently.
        latest = self.store.rows(
            "SELECT project FROM snapshots GROUP BY project ORDER BY max(id) DESC"
        )
        by_key = {p.key: p for p in self.projects}
        return next((by_key[k] for (k,) in latest if k in by_key), self.projects[0])

    def start_serial(self, port: str = "", baud: int = 115200) -> str:
        found = ports()
        if not port:
            if len(found) != 1:
                listed = "\n".join(f"{p}: {d}" for p, d in found) or "none"
                raise ToolError(f"Which port? Connected boards:\n{listed}")
            port = found[0][0]
        elif port.upper() not in {p.upper() for p, _ in found}:
            raise ToolError(f"{port} is not connected. Found: {', '.join(p for p, _ in found)}")
        return self.serial.start(port, baud)

    def serial_tail(self) -> list[str]:
        """Recent serial lines, also when another Benchmate process is the one recording."""
        if self.serial.recent:
            return list(self.serial.recent)
        logs = sorted((self.config.output_dir / "Serial").glob("*.txt"))
        if not logs or time.time() - logs[-1].stat().st_mtime > 900:
            return []
        lines = logs[-1].read_text(encoding="utf-8", errors="replace").splitlines()[-300:]
        return [line.partition("  ")[2] for line in lines]

    def _board_crashed(self, line: str) -> None:
        self.notice(
            f"Your board just crashed: {line.strip()[:150]}\nType \"what changed\" to look."
        )

    # Status

    def laptop_status(self) -> str:
        battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        memory, disk = psutil.virtual_memory(), psutil.disk_usage(Path.home().anchor)
        out = [
            f"Disk: {disk.free // 10**9} GB free of {disk.total // 10**9} GB",
            f"Memory: {memory.percent:.0f}% used of {memory.total / 2**30:.0f} GB",
        ]
        if battery:
            state = "charging" if battery.power_plugged else "on battery"
            out.insert(0, f"Battery: {battery.percent:.0f}%, {state}")
        used: dict[str, int] = {}
        for process in psutil.process_iter(["name", "memory_info"]):
            if process.info["memory_info"]:
                name = process.info["name"] or "?"
                used[name] = used.get(name, 0) + process.info["memory_info"].rss
        top = sorted(used.items(), key=lambda item: -item[1])[:5]
        out.append("Using most memory: " + ", ".join(f"{n} ({b // 2**20} MB)" for n, b in top))
        return "\n".join(out)

    def briefing(self) -> str:
        parts = [f"{datetime.now():%A %d %B, %H:%M}"]
        if self.config.email_address:
            self.step("checking email")
            try:
                messages = self.mail.unread(days=1)
                listed = "\n".join(f"  {m.sender.split('<')[0].strip()}: {m.subject}"
                                   for m in messages)
                parts.append(f"EMAIL ({len(messages)} unread since yesterday)\n{listed}".rstrip())
            except MailError as error:
                parts.append(f"EMAIL\n  {error}")
        if self.config.websites:
            self.step("checking websites")
            checks = [sites.check(url)[1] for url in self.config.websites]
            parts.append("WEBSITES\n" + "\n".join(f"  {c}" for c in checks))
        for project in self.projects:
            parts.append(f"PROJECT {project.folder.name}\n  {project.status()}")
        parts.append("LAPTOP\n" + "\n".join(
            f"  {line}" for line in self.laptop_status().splitlines()
        ))
        jobs = self.schedule.describe()
        if not jobs.startswith("Nothing"):
            parts.append("SCHEDULED\n" + "\n".join(f"  {line}" for line in jobs.splitlines()))
        return "\n\n".join(parts)

    # Keeping watch

    def start(self) -> None:
        for name, seconds, job in (
            ("index", 300, self._refresh_index), ("schedule", 15, self._run_due),
            ("projects", 30, self._watch_projects), ("laptop", 120, self._watch_laptop),
            ("websites", 1800, self._watch_websites),
        ):
            threading.Thread(
                target=self._repeat, args=(job, seconds), daemon=True, name=name
            ).start()

    def _repeat(self, job: Callable, seconds: float) -> None:
        while not self._closing.is_set():
            try:
                job()
            except Exception as error:  # keep watching even if one round fails
                if not self._closing.is_set():
                    self.emit("status", 0, f"{job.__name__.strip('_')}: {error}")
            self._closing.wait(seconds)

    def _refresh_index(self) -> None:
        self.emit("status", 0, "Updating file search...")
        self.emit("status", 0, f"{self.index.refresh():,} files searchable")

    def _run_due(self) -> None:
        for request in self.schedule.due(datetime.now()):
            self.submit(request)

    def _watch_projects(self) -> None:
        for project in self.projects:
            if project.folder.is_dir():
                project.snapshot()

    def _watch_laptop(self) -> None:
        battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        if battery and not battery.power_plugged and battery.percent < 15:
            self.notice("Battery is low. Plug in soon.", every=1800)
        if psutil.disk_usage(Path.home().anchor).free < 5 * 10**9:
            self.notice("Less than 5 GB of disk space is left.", every=86400)

    def _watch_websites(self) -> None:
        for url in self.config.websites:
            healthy, text = sites.check(url)
            if not healthy:
                self.notice(text, every=6 * 3600)

    def close(self) -> None:
        self._closing.set()
        self.index.closing = True
        for task in self.tasks.values():
            self.stop(task.id)
        if self.serial.running:
            self.serial.stop()
        self.browser.close()


class Question:
    """An approval waiting for the user."""

    def __init__(self, request: Approval, task_id: int):
        self.request = request
        self.task_id = task_id
        self.answered = threading.Event()
        self.approved = False
        self.always = False

    def answer(self, approved: bool, always: bool = False) -> None:
        self.approved, self.always = approved, approved and always
        self.answered.set()
