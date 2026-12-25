"""What the assistant can do on the laptop.

Each tool has a `plan` step that checks its input and returns a Plan. If the plan carries an
approval, nothing happens until the user accepts exactly what the approval shows.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlsplit

from send2trash import send2trash

from . import documents, rules, stopping, system, windows
from .actionlog import ActionLog
from .core import facts
from .core.contracts import Risk, Status, contract
from .core.facts import Fact
from .core.runtime import Runtime, TimedOut
from .core.tasks import Ledger
from .index import Index
from .memory import Memory
from .policy import VIEW_ONLY, Denied, Policy

MAX_LISTED = 150
APPEARS = 2.0  # seconds a program gets to show its window before the answer says it is starting


KINDS = {
    "Pictures": ".jpg .jpeg .png .gif .webp .bmp .svg .heic",
    "Documents": ".pdf .doc .docx .ppt .pptx .txt .md .odt .rtf",
    "Data": ".csv .xls .xlsx .json .log .mat .db",
    "Code": ".py .ino .c .cpp .h .v .sv .m .js .html .css .ipynb",
    "Designs": ".stl .step .stp .f3d .dxf .gcode .3mf .kicad_pcb .kicad_sch .brd .sch",
    "Archives": ".zip .rar .7z .tar .gz",
    "Installers": ".exe .msi .msix .iso",
    "Audio and video": ".mp3 .wav .m4a .mp4 .mkv .mov .avi",
}
KIND_OF = {ending: kind for kind, endings in KINDS.items() for ending in endings.split()}


class ToolError(Exception):
    """The action could not be done. The message is shown to the model."""


@dataclass
class Approval:
    title: str
    detail: str
    remember: str = ""  # if set, the user may choose to always allow this
    named: str = ""  # an app or site: no need to ask if the user named it themselves
    typed: str = ""  # text to enter: no need to ask if the user said exactly these words
    always_ask: bool = False  # ask every time, such as before sending a message
    careful: bool = False  # needs a click, every time. A spoken yes is not enough.
    spoken: str = ""  # how to ask aloud, if not the title

    def __post_init__(self):
        self.always_ask = self.always_ask or self.careful


@dataclass
class Plan:
    run: Callable[[], str]
    approval: Approval | None = None
    again: dict | None = None  # how to ask for the same thing another day, if not the same way
    lasting: Callable[[], bool] = lambda: True  # after it ran: would that still be right then?
    # What must be true afterwards. A function gets what the tool said, for names it chose itself.
    expect: list[Fact] | Callable[[str], list[Fact]] = field(default_factory=list)
    # The same for what is not on the disk: what is right and what is wrong, in words.
    check: Callable[[str], tuple[list[str], list[str]]] | None = None


@dataclass
class Tool:
    name: str
    description: str
    properties: dict
    required: list[str]
    plan: Callable[..., Plan]
    group: str = "basic"  # small models are only shown the groups a request needs
    repeatable: bool = False  # makes sense in a saved routine, on another day

    def definition(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": self.properties,
                "required": self.required,
                "additionalProperties": False,
            },
        }


@dataclass
class Result:
    text: str
    ok: bool
    outcome: str
    again: dict | None = None  # as in Plan
    lasting: bool = True
    status: Status = Status.FAILED
    evidence: list[str] = field(default_factory=list)  # what was looked up to be sure


# "Saved C:\\Reports\\Motors.pdf", which is how every tool that writes a document names it
SAVED = re.compile(r"^(?:Saved |Made )(.+?)\.?$|^((?:[A-Z]:\\|/).+\.\w{2,5})$", re.M)


def saved(said: str) -> list[Path]:
    return [Path(named or alone) for named, alone in SAVED.findall(said)]


def documents_in(said: str) -> list[Fact]:
    """The files that a tool says it saved can be opened."""
    paths = saved(said)
    return [facts.opens_well(p) for p in paths if p.is_absolute()]


# An AI can put it right by itself, or a second try can: the connection, a file in use
PASSING = (TimeoutError, ConnectionError)


def validate(value, schema: dict, where: str = "input") -> None:
    """Check model-written input against the small part of JSON Schema used in this file."""
    kind = schema["type"]
    expected = {"string": str, "integer": int, "object": dict, "array": list, "boolean": bool}
    if not isinstance(value, expected[kind]) or (isinstance(value, bool) and kind != "boolean"):
        raise ToolError(f"{where} must be a {kind}.")
    if "enum" in schema and value not in schema["enum"]:
        raise ToolError(f"{where} must be one of {schema['enum']}.")
    if kind == "array":
        for i, item in enumerate(value):
            validate(item, schema["items"], f"{where}[{i}]")
    if kind == "object" and "properties" in schema:  # otherwise any names are fine
        missing = [k for k in schema.get("required", []) if k not in value]
        unknown = [k for k in value if k not in schema["properties"]]
        if missing or unknown:
            raise ToolError(f"{where}: missing {missing}, unknown {unknown}.")
        for key, item in value.items():
            validate(item, schema["properties"][key], key)


def tidied(value, schema: dict):
    """Input as the tool wants it, where an AI only got the form wrong: a list or a number written
    as text, or an empty field that it need not fill in."""
    kind = schema["type"]
    if kind != "string" and isinstance(value, str):
        with contextlib.suppress(ValueError):
            value = json.loads(value)
    if kind == "string" and isinstance(value, int | float) and not isinstance(value, bool):
        return str(value)
    if kind == "integer" and isinstance(value, float) and value == int(value):
        return int(value)
    if kind == "array":
        if isinstance(value, str) and value or isinstance(value, dict):
            value = [value]  # one thing where a list was asked for
        if isinstance(value, list):
            return [tidied(item, schema["items"]) for item in value]
    if kind == "object" and isinstance(value, dict):
        wanted, known = schema.get("required", []), schema.get("properties") or {}
        return {k: tidied(v, known[k]) if k in known else v for k, v in value.items()
                if k in wanted or v not in (None, "", [], {})}
    return value


# Whatever else changes in the code, these never happen without a click on the screen.
CLICK = {"send_email", "send_whatsapp", "recycle_files"}


class Unclear(ToolError):
    """The name fits several things. Only the user knows which."""

    def __init__(self, text: str, names: list[str]):
        super().__init__(text)
        self.names = names


ANOTHER = re.compile(r"(?:(?:a|one) )?(?:new|another|second|one more) (?=\w)", re.I)


def best_match(name: str, choices: list[dict]) -> dict:
    """The program a typed or spoken name means. "bamboo studio" finds Bambu Studio."""
    wanted = _squash(name)
    if not wanted:
        raise ToolError("Which program?")
    scored = []
    for choice in choices:
        shown = choice["Name"].lower()
        if re.search(r"\b(uninstall|readme|help|release notes|website)\b", shown):
            continue
        have = _squash(shown)
        score = SequenceMatcher(None, wanted, have).ratio()
        if have == wanted:
            score = 3.0
        elif re.search(rf"\b{re.escape(name.strip().lower())}\b", shown):
            score += 1
        elif len(wanted) > 2 and wanted in have:  # "x" is not Excel
            score += 0.8
        elif score < 0.75:
            continue
        scored.append((score, choice))
    scored.sort(key=lambda item: -item[0])
    if not scored:
        raise ToolError(f"No Start menu program matches {name!r}.")
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.05 and (
            scored[0][1]["Name"] != scored[1][1]["Name"]):
        close = [c["Name"] for score, c in scored if scored[0][0] - score < 0.3][:8]
        names = list(dict.fromkeys(close if scored[0][0] >= 1 else []))
        text = f"Several programs match: {', '.join(close)}. Use the exact name."
        raise Unclear(text, names) if names else ToolError(text)
    return scored[0][1]


def site_name(url: str) -> str:
    """The word people use for a site: amazon for https://www.amazon.co.uk/. Empty if the address
    is long enough to be carrying something out."""
    parts = urlsplit(url)
    labels = (parts.hostname or "").split(".")
    if parts.query or parts.fragment or len(parts.path) > 60 or len(labels) < 2:
        return ""
    short = labels[-2] in ("co", "com", "org", "net", "ac", "gov", "edu") and len(labels) > 2
    return labels[-3] if short else labels[-2]


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def printable(text: str) -> str:
    """Show control and direction-changing characters as escapes, so names cannot disguise."""
    return "".join(
        c if c.isprintable() or c in "\n\t" else c.encode("unicode_escape").decode() for c in text
    )


def _size(count: int) -> str:
    size = float(count)
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def _when(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")


class Toolbox:
    def __init__(
        self, policy: Policy, index: Index, backups: Path, log: ActionLog,
        memory: Memory | None = None, read_chars: int = 60_000,
    ):
        self.policy = policy
        self.index = index
        self.backups = backups
        self.log = log
        self.memory = memory
        self.read_chars = read_chars
        self.moved: list[tuple[Path, Path]] = []  # the last move, so it can be undone
        self.programs_file: Path | None = None  # keeps the two lists below between starts
        self._apps: list[dict] | None = None
        self._programs: list[dict] | None = None
        self.met: Callable | None = None  # told about people the user wrote to
        self.done: Callable | None = None  # told about every tool that worked
        self.choose: Callable | None = None  # asks the user which one is meant
        self.runtime = Runtime()
        self.ledger: Ledger | None = None  # where every step is written down
        self.waits: Callable[[str], None] = lambda text: None  # told what a step waits for
        path = {"type": "string", "description": "Full path."}
        self.tools = {t.name: t for t in (
            Tool(
                "search_files",
                "Find files on this laptop by name, folder or the text inside them. Use one to "
                "three distinctive words.",
                {"query": {"type": "string"}}, ["query"], self._search,
            ),
            Tool(
                "list_folder", "List what is directly inside a folder, newest first.",
                {"path": path}, ["path"], self._list,
            ),
            Tool(
                "read_file",
                "Read a text, code, PDF, Word, Excel or PowerPoint file. Long files come in parts.",
                {"path": path, "start": {
                    "type": "integer", "description": "First line, or first page of a PDF.",
                }},
                ["path"], self._read,
            ),
            Tool(
                "open_path",
                "Open a folder in Explorer, or a file in its default program, on the user's "
                "screen. File types that can run code need the user's approval.",
                {"path": path}, ["path"], self._open, repeatable=True,
            ),
            Tool(
                "start_app", "Open an installed program by its Start menu name. If it is open "
                "already, that window comes to the front. Say \"new Notepad\" for one more window.",
                {"name": {"type": "string"}}, ["name"], self._start_app,
                repeatable=True,
            ),
            Tool(
                "open_url",
                "Show the user a web page in their own browser. This does not let you read it.",
                {
                    "url": {"type": "string"},
                    "browser": {"type": "string", "enum": ["default", *windows.BROWSERS]},
                },
                ["url"], self._open_url, repeatable=True,
            ),
            Tool(
                "sort_folder",
                "Tidy a messy folder: move its loose files into subfolders by type (Pictures, "
                "Documents, Code and so on). Use this to sort or organise a folder.",
                {"path": path, "older_than_days": {
                    "type": "integer", "description": "Leave newer files alone. Default 0.",
                }},
                ["path"], self._sort, repeatable=True,
            ),
            Tool(
                "move_files",
                "Move, rename or copy files and folders. Missing folders are created and "
                "nothing is ever overwritten. Put every move of one job in one call, so the "
                "user approves them together.",
                {"moves": {"type": "array", "items": {
                    "type": "object",
                    "properties": {
                        "source": path,
                        "destination": {
                            "type": "string", "description": "Full new path, with the file name.",
                        },
                    },
                    "required": ["source", "destination"],
                }}, "copy": {"type": "boolean", "description": "Keep the originals."}},
                ["moves"], self._move,
            ),
            Tool(
                "make_folder", "Make a new folder. Folders above it are made too.",
                {"path": path}, ["path"], self._make_folder,
            ),
            Tool(
                "write_text_file",
                "Create a text or code file, or replace all of an existing one.",
                {"path": path, "content": {"type": "string"}}, ["path", "content"], self._write,
            ),
            Tool(
                "recycle_files", "Send files or folders to the Recycle Bin.",
                {"paths": {"type": "array", "items": {"type": "string"}}}, ["paths"],
                self._recycle,
            ),
        )}

    def add(self, tools: list[Tool]) -> None:
        for tool in tools:
            contract(tool.name)  # how risky it is and who checks it has to be known first
        self.tools |= {t.name: t for t in tools}

    def definitions(self, groups: set[str] | None = None) -> list[dict]:
        return [
            t.definition() for t in self.tools.values()
            if t.group not in ("routine", "few") and (groups is None or t.group in groups)
        ]

    def execute(
        self, name: str, arguments, approve: Callable[[Approval], bool], trusted: bool = False,
    ) -> Result:
        """Plan, ask if needed, act, look whether it worked, and write all of it down. Never
        raises for a tool that fails.

        trusted: the user already approved this exact step, or typed the command themselves.
        """
        text, ok, outcome, plan = "", False, "failed", None
        status, evidence, step = Status.FAILED, [], 0
        try:
            if rules.off(name):
                raise ToolError(rules.SAID)
            plan = self.plan(name, arguments)
            request = plan.approval
            allowed = not request or not request.always_ask and (
                trusted or self.memory is not None and self.memory.is_allowed(request.remember)
            )
            if name in CLICK and not (plan.approval and plan.approval.careful):
                raise ToolError(f"{name} did not ask for a click, so it was not done.")
            if not allowed and not approve(request):
                outcome, text = "declined", "The user declined this."
                status = Status.DECLINED
                step = self._begin(name, arguments, plan)
            else:
                step = self._begin(name, arguments, plan)
                text = self._carry_out(name, plan, step)
                status, evidence, wrong = self._look(name, plan, text)
                if wrong:
                    raise ToolError(f"{text} But that is not so: {'; '.join(wrong[:5])}.")
                ok, outcome = True, "done"
                if self.done:
                    with contextlib.suppress(Exception):  # only notes: the job itself is done
                        self.done(name, arguments, text)
                if name == "send_whatsapp" and self.met:
                    self.met(str(arguments.get("person", "")))
        except ToolError as error:
            outcome, text = "refused or failed", str(error) + self._hint(arguments)
            if step and isinstance(plan.expect, list) and plan.expect:
                evidence, wrong = facts.look(plan.expect)
                status = Status.PARTLY if evidence and wrong else Status.FAILED
        except stopping.Stopped:
            self.log.write(name, "stopped", arguments if isinstance(arguments, dict) else {})
            if self.ledger:
                self.ledger.finish(step, Status.STOPPED, "", [], "stopped in the middle")
            raise
        except TimedOut as error:
            text = f"{name.replace('_', ' ')} {error}. It is not known whether it was done."
        except Exception as error:  # one broken tool must not lose the conversation
            text = f"{type(error).__name__}: {error}"
        details = arguments if isinstance(arguments, dict) else {"input": str(arguments)}
        self.log.write(name, outcome, details | ({} if ok else {"error": text}))
        if self.ledger:
            if not step and name in self.tools:
                step = self._begin(name, arguments, plan)  # refused before it could start
            self.ledger.finish(step, status, text if ok else "", evidence, "" if ok else text)
            if ok and contract(name).risk is not Risk.LOOKS:
                for path in saved(text):
                    if path.is_file():
                        self.ledger.made(path, step)
        return Result(text, ok, outcome, plan.again if plan else None,
                      bool(ok and plan and plan.lasting()), status, evidence)

    def _begin(self, name: str, arguments, plan: Plan | None) -> int:
        expects = plan.expect if plan and isinstance(plan.expect, list) else []
        return self.ledger.begin(name, contract(name), arguments, expects) if self.ledger else 0

    def _carry_out(self, name: str, plan: Plan, step: int) -> str:
        """Within the limits of its contract, and once more if that does no harm."""
        about = contract(name)
        needs = [*about.needs, *(
            f"file {f.path.lower()}" for f in (plan.expect if isinstance(plan.expect, list) else ())
            if about.risk is not Risk.LOOKS)]
        for left in reversed(range(about.attempts)):
            try:
                return self.runtime.run(name, plan.run, about.seconds, needs, lambda what: (
                    self.waits(f"waiting until {what} is free")))
            except (*PASSING, TimedOut) as error:
                if not left:
                    raise
                if self.ledger:
                    self.ledger.again(step, str(error))
        raise AssertionError("unreachable")

    @staticmethod
    def _look(name: str, plan: Plan, said: str) -> tuple[Status, list[str], list[str]]:
        """Whether it is true, what shows that, and what shows the opposite."""
        about = contract(name)
        if about.risk is Risk.LOOKS:
            return Status.VERIFIED, [], []  # what it found is the result
        expected = plan.expect(said) if callable(plan.expect) else plan.expect
        if expected or plan.check:
            right, wrong = facts.look(expected)
            if plan.check:
                more, not_so = plan.check(said)
                right, wrong = right + more, wrong + not_so
            return (Status.FAILED if wrong else Status.VERIFIED if right else Status.UNVERIFIED,
                    right, wrong)
        if about.check == "itself":
            return Status.VERIFIED, [about.how], []
        return Status.UNVERIFIED, [], []

    def tidied(self, name: str, arguments):
        tool = self.tools.get(name)
        return tidied(arguments, tool.definition()["input_schema"]) if tool else arguments

    def _hint(self, arguments) -> str:
        """The AI may have the right name in the wrong place. Say where that file really is."""
        path = arguments.get("path") if isinstance(arguments, dict) else None
        name = re.split(r"[\\/]", path)[-1] if isinstance(path, str) else ""
        found = [p for p in self.index.named(name) if p != path] if name else []
        return f"\nFiles with that name: {', '.join(found[:5])}" if found else ""

    def plan(self, name: str, arguments: dict) -> Plan:
        if name not in self.tools:
            raise ToolError(f"There is no tool called {name}.")
        tool = self.tools[name]
        validate(arguments, tool.definition()["input_schema"])
        try:
            return tool.plan(**arguments)
        except Denied as error:
            raise ToolError(str(error)) from error

    # Looking things up: no approval needed inside the approved folders.

    def _search(self, query: str) -> Plan:
        def run():
            hits = self.index.search(query)
            if not hits:
                return "No matches. The index covers only the approved folders."
            return "\n".join(
                f"{h['path']} ({_size(h['size'])}, {_when(h['modified'])})"
                + (f"\n    {h['match']}" if h["match"] else "")
                for h in hits
            )
        return Plan(run)

    def _list(self, path: str) -> Plan:
        folder = self.policy.check(path)
        if not folder.is_dir():
            raise ToolError(f"{folder} is not a folder.")

        def run():
            rows = []
            for item in folder.iterdir():
                try:
                    self.policy.check(item)
                    stat = item.stat()
                except (Denied, OSError):
                    continue
                size = "folder" if item.is_dir() else _size(stat.st_size)
                rows.append((stat.st_mtime, f"{item.name} ({size}, {_when(stat.st_mtime)})"))
            rows.sort(reverse=True)
            lines = [text for _, text in rows[:MAX_LISTED]]
            if len(rows) > MAX_LISTED:
                lines.append(f"[{len(rows) - MAX_LISTED} older items not shown]")
            return "\n".join(lines) or "The folder is empty."
        return Plan(run)

    def _read(self, path: str, start: int = 1) -> Plan:
        file = self.policy.check(path)
        if not file.is_file():
            raise ToolError(f"{file} is not a file.")
        if start < 1:
            raise ToolError("start begins at 1.")

        def run():
            kind = file.suffix.lower()
            try:
                if kind == ".pdf":
                    pages = documents.pdf_pages(file)
                    parts = [f"[page {n}]\n{t}\n" for n, t in enumerate(pages, 1)]
                    if not any(pages):
                        raise ToolError("This PDF is scanned pictures, with no text to read.")
                elif (text := documents.office_text(file)) is not None:
                    parts = text.splitlines(keepends=True)
                else:
                    with file.open("rb") as f:
                        if b"\0" in f.read(8192):
                            raise ToolError(f"{file.name} is not a text file.")
                    with file.open(encoding="utf-8", errors="replace") as f:
                        parts = f.readlines()
            except documents.Unreadable as error:
                raise ToolError(str(error)) from error
            return self._part(parts, start)
        return Plan(run)

    def _part(self, parts: list[str], start: int) -> str:
        """As many whole lines or pages as fit, and how to get the rest."""
        chosen, used = [], 0
        for part in parts[start - 1:]:
            if chosen and used + len(part) > self.read_chars:
                break
            if len(part) > self.read_chars:
                part = part[:self.read_chars] + " [rest of this part not shown]\n"
            used += len(part)
            chosen.append(part)
        following = start + len(chosen)
        text = "".join(chosen) or "[Nothing at that point in the file.]"
        if following <= len(parts):
            text += f"\n[{len(parts) - following + 1} more. Continue with start={following}.]"
        return text

    # Acting on the laptop.

    def _open(self, path: str) -> Plan:
        target = self.policy.check(path)
        if not target.exists():
            raise ToolError(f"{target} does not exist.")

        def run():
            windows.open_with_default(target)
            return f"Opened {target}."
        if target.is_dir() or target.suffix.lower() in VIEW_ONLY:
            return Plan(run)
        return Plan(run, Approval("Open this file? This type can run code.", str(target)))

    def apps(self) -> list[dict]:
        if self._apps is None:
            self._apps = self._kept("apps") or stopping.unless(windows.list_apps)
        return self._apps

    def _kept(self, what: str) -> list[dict]:
        """The list as it was the last time, so that the first request after a start is quick."""
        try:
            return json.loads(self.programs_file.read_text(encoding="utf-8"))[what]
        except (AttributeError, OSError, ValueError, KeyError, TypeError):
            return []

    def look_for_programs(self) -> None:
        """Ahead of time and now and then, so that opening something never waits for it."""
        if windows.IS_WINDOWS:
            self._apps = windows.list_apps()
            self._programs = windows.list_programs()
            if self.programs_file:
                self.programs_file.write_text(json.dumps(
                    {"apps": self._apps, "programs": self._programs}), encoding="utf-8")

    def _start_app(self, name: str) -> Plan:
        another = ANOTHER.match(name)
        name = re.sub(r" window$", "", name[another.end():]) if another else name
        name = re.sub(r"(?<=\w) (?:web )?(?:app|browser|application|program)$", "", name.strip(),
                      flags=re.I)
        if not another and (there := system.windows_of(name)):  # needs no list and no yes
            def show():
                system.bring_forward(there[0][0])
                shown = name[:1].upper() + name[1:]
                return f"{shown} is open already, so I brought it to the front."
            return Plan(show, check=lambda said: (["its window is there"], []))
        app = self._which(name, self.apps())
        before = {w[0] for w in system.windows_open()}

        def run():
            if not another and (there := system.windows_of(app["Name"])):
                system.bring_forward(there[0][0])
                return f"{app['Name']} is open already, so I brought it to the front."
            windows.start_app(app["AppID"])
            if not self._appears(app["Name"], before):
                return f"{app['Name']} is starting. Its window is not there yet."
            return f"Started {app['Name']}."
        return Plan(run, Approval(
            "Start this program?", f"{app['Name']}\n{app['AppID']}", f"app:{app['AppID']}",
            named=app["Name"], spoken=f"Start {app['Name']}?",
        ), check=lambda said: ([] if "not there yet" in said else ["its window is there"], []))

    @staticmethod
    def _appears(name: str, before: set[int]) -> bool:
        """Whether a new window comes up, or one with this name."""
        if not windows.IS_WINDOWS:
            return True
        end = time.monotonic() + APPEARS
        while True:
            if any(w[0] not in before for w in system.windows_open()) or system.windows_of(name):
                return True
            if time.monotonic() > end:
                return False
            stopping.sleep(0.03)

    def _which(self, name: str, choices: list[dict]) -> dict:
        """The one program that is meant. Asks the user if the name fits several."""
        try:
            return best_match(name, choices)
        except Unclear as unclear:
            if not self.choose:
                raise
            picked = self.choose(f"Which {name.strip()}?", unclear.names, f"program:{name}")
            return next(c for c in choices if c["Name"] == picked)

    def program(self, name: str) -> dict | None:
        """The program file behind a spoken name, as {"Name", "Target"}."""
        if self._programs is None:
            try:
                self._programs = self._kept("programs") or stopping.unless(windows.list_programs)
            except (OSError, ValueError, subprocess.SubprocessError):
                return None
        try:
            return self._which(name, self._programs)
        except Unclear:
            raise
        except ToolError:
            return None

    def _open_url(self, url: str, browser: str = "default") -> Plan:
        try:
            parts = urlsplit(url)
            valid = parts.scheme in ("http", "https") and parts.hostname
        except ValueError:
            valid = False
        if not valid or any(c.isspace() for c in url):
            raise ToolError("Only plain http and https addresses can be opened.")

        def run():
            windows.open_url(url, browser)
            return f"Opened {url} in the {browser} browser."
        # Asks for each new site: an address can carry private data to whoever runs the site.
        return Plan(run, Approval(
            f"Open this page in the {browser} browser?", url, f"site:{parts.hostname}",
            named=site_name(url), spoken=f"Open {parts.hostname}?",
        ))

    def _move(self, moves: list[dict], copy: bool = False) -> Plan:
        if not moves:
            raise ToolError("No moves were given.")
        pairs = [
            (self.policy.check_change(m["source"]), self.policy.check_change(m["destination"]))
            for m in moves
        ]
        taken: set[Path] = set()
        for source, destination in pairs:
            if not source.exists():
                raise ToolError(f"{source} does not exist.")
            if destination.exists() or destination in taken:
                raise ToolError(f"{destination} already exists. Nothing was moved.")
            if destination.is_relative_to(source):
                raise ToolError(f"{source} cannot be moved into itself.")
            taken.add(destination)

        def move(pair):
            source, destination = pair
            if destination.exists():
                raise ToolError(f"{destination} already exists.")
            destination.parent.mkdir(parents=True, exist_ok=True)
            try:
                if copy and source.is_dir():
                    shutil.copytree(source, destination, copy_function=stopping.copy)
                elif copy:
                    stopping.copy(source, destination)
                else:
                    shutil.move(source, destination, copy_function=stopping.copy)
            except stopping.Stopped:  # nothing is taken away before all of it is copied
                if source.exists() and destination.is_dir():
                    shutil.rmtree(destination, ignore_errors=True)
                raise
            if copy:
                return
            self.moved.append(pair)

        def run():
            if not copy:
                self.moved = []
            return self._each("Copied" if copy else "Moved", pairs, move, lambda p: str(p[0]))
        listed = "\n\n".join(f"{s}\n  -> {d}" for s, d in pairs)
        expect = [facts.as_large_as(d, s) for s, d in pairs]
        if not copy:
            expect += [facts.gone(s) for s, _ in pairs]
        return Plan(run, Approval(f"{'Copy' if copy else 'Move'} {len(pairs)} item(s)?", listed),
                    expect=expect)

    def _sort(self, path: str, older_than_days: int = 0) -> Plan:
        folder = self.policy.check(path)
        if not folder.is_dir():
            raise ToolError(f"{folder} is not a folder.")
        moves, taken = [], set()
        for item in sorted(folder.iterdir()):
            kind = KIND_OF.get(item.suffix.lower())
            try:
                self.policy.check(item)
                age = time.time() - item.stat().st_mtime
            except (Denied, OSError):
                continue
            # Files changed in the last two minutes may still be downloading.
            if not kind or not item.is_file() or age < max(120, older_than_days * 86400):
                continue
            target, number = folder / kind / item.name, 2
            while target.exists() or target in taken:
                target = folder / kind / f"{item.stem} ({number}){item.suffix}"
                number += 1
            taken.add(target)
            moves.append({"source": str(item), "destination": str(target)})
        if not moves:
            return Plan(lambda: f"{folder} is already tidy.")
        return self._move(moves)

    def _make_folder(self, path: str) -> Plan:
        folder = self.policy.check_change(path)
        if folder.is_file():
            raise ToolError(f"{folder} is a file.")

        def run():
            if folder.is_dir():
                return f"{folder} is already there."
            folder.mkdir(parents=True)
            return f"Made {folder}."
        return Plan(run, expect=[facts.folder(folder)])  # nothing is lost by it, so no question

    def _write(self, path: str, content: str) -> Plan:
        file = self.policy.check_change(path)
        if file.is_dir():
            raise ToolError(f"{file} is a folder.")
        replacing = file.exists()

        def run():
            note = ""
            if file.exists():
                if not replacing:
                    raise ToolError(f"{file} appeared after approval, so it was left alone.")
                note = f" The old version is saved at {self.keep(file)}."
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
            return f"Wrote {file}.{note}"
        title = "Replace this file? A backup is kept." if replacing else "Create this file?"
        return Plan(run, Approval(title, f"{file}\n\n{content}", careful=replacing), expect=[
            facts.holds(file, content.replace("\n", os.linesep).encode("utf-8"))])

    def keep(self, file: Path) -> Path:
        """Put a copy aside before a file is changed."""
        self.backups.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        return Path(shutil.copy2(file, self.backups / f"{stamp}-{file.name}"))

    def _recycle(self, paths: list[str]) -> Plan:
        if not paths:
            raise ToolError("No paths were given.")
        targets = [self.policy.check_change(p) for p in paths]
        for target in targets:
            if not target.exists():
                raise ToolError(f"{target} does not exist.")
        return Plan(
            lambda: self._each("Recycled", targets, lambda t: send2trash(str(t)), str),
            Approval(
                f"Send {len(targets)} item(s) to the Recycle Bin?",
                "\n".join(map(str, targets)), careful=True,
            ),
            expect=[facts.gone(t) for t in targets],
        )

    @staticmethod
    def _each(verb: str, items: list, action: Callable, label: Callable) -> str:
        """Do every item, and report failures one by one instead of stopping halfway."""
        failed = []
        for item in items:
            stopping.check()
            try:
                action(item)
            except (OSError, ToolError) as error:
                failed.append(f"{label(item)}: {error}")
        summary = f"{verb} {len(items) - len(failed)} of {len(items)}."
        if failed:
            raise ToolError(f"{summary} Failed:\n" + "\n".join(failed))
        return summary
