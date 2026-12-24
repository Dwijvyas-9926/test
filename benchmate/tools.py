"""What the assistant can do on the laptop.

Each tool has a `plan` step that checks its input and returns a Plan. If the plan carries an
approval, nothing happens until the user accepts exactly what the approval shows.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from send2trash import send2trash

from . import windows
from .index import Index
from .policy import VIEW_ONLY, Denied, Policy

MAX_READ_LINES = 400
MAX_READ_CHARS = 60_000
MAX_LISTED = 300


class ToolError(Exception):
    """The action could not be done. The message is shown to the model."""


@dataclass
class Approval:
    title: str
    detail: str


@dataclass
class Plan:
    run: Callable[[], str]
    approval: Approval | None = None


@dataclass
class Tool:
    name: str
    description: str
    properties: dict
    required: list[str]
    plan: Callable[..., Plan]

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


def validate(value, schema: dict, where: str = "input") -> None:
    """Check model-written input against the small part of JSON Schema used in this file."""
    kind = schema["type"]
    expected = {"string": str, "integer": int, "object": dict, "array": list}[kind]
    if not isinstance(value, expected) or isinstance(value, bool):
        raise ToolError(f"{where} must be a {kind}.")
    if "enum" in schema and value not in schema["enum"]:
        raise ToolError(f"{where} must be one of {schema['enum']}.")
    if kind == "array":
        for i, item in enumerate(value):
            validate(item, schema["items"], f"{where}[{i}]")
    if kind == "object":
        missing = [k for k in schema["required"] if k not in value]
        unknown = [k for k in value if k not in schema["properties"]]
        if missing or unknown:
            raise ToolError(f"{where}: missing {missing}, unknown {unknown}.")
        for key, item in value.items():
            validate(item, schema["properties"][key], key)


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
    def __init__(self, policy: Policy, index: Index, backups: Path):
        self.policy = policy
        self.index = index
        self.backups = backups
        self._apps: list[dict] | None = None
        path = {"type": "string", "description": "Full path."}
        self.tools = {t.name: t for t in (
            Tool(
                "search_files",
                "Search the user's files by name, folder and the text inside code and notes. "
                "PDF and Office files are found by name only. Use a few distinctive words.",
                {"query": {"type": "string"}}, ["query"], self._search,
            ),
            Tool(
                "list_folder", "List what is directly inside a folder, newest first.",
                {"path": path}, ["path"], self._list,
            ),
            Tool(
                "read_text_file",
                f"Read a text or code file, up to {MAX_READ_LINES} lines at a time.",
                {"path": path, "first_line": {"type": "integer", "description": "Default 1."}},
                ["path"], self._read,
            ),
            Tool(
                "open_path",
                "Open a folder in Explorer, or a file in its default program, on the user's "
                "screen. File types that can run code need the user's approval.",
                {"path": path}, ["path"], self._open,
            ),
            Tool(
                "start_app", "Start an installed program by its Start menu name.",
                {"name": {"type": "string"}}, ["name"], self._start_app,
            ),
            Tool(
                "open_url",
                "Open a web page in a browser on the user's screen. To read a page yourself, use "
                "web_fetch instead.",
                {
                    "url": {"type": "string"},
                    "browser": {"type": "string", "enum": ["default", *windows.BROWSERS]},
                },
                ["url"], self._open_url,
            ),
            Tool(
                "move_files",
                "Move or rename files and folders. Missing folders are created and nothing is "
                "ever overwritten. Put every move of one job in one call, so the user approves "
                "them together.",
                {"moves": {"type": "array", "items": {
                    "type": "object",
                    "properties": {
                        "source": path,
                        "destination": {
                            "type": "string", "description": "Full new path, with the file name.",
                        },
                    },
                    "required": ["source", "destination"],
                }}},
                ["moves"], self._move,
            ),
            Tool(
                "write_text_file",
                "Create a text file, or replace all of an existing one. A replaced file is "
                "backed up first.",
                {"path": path, "content": {"type": "string"}}, ["path", "content"], self._write,
            ),
            Tool(
                "recycle_files", "Send files or folders to the Recycle Bin.",
                {"paths": {"type": "array", "items": {"type": "string"}}}, ["paths"],
                self._recycle,
            ),
        )}

    def definitions(self) -> list[dict]:
        return [t.definition() for t in self.tools.values()]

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

    def _read(self, path: str, first_line: int = 1) -> Plan:
        file = self.policy.check(path)
        if not file.is_file():
            raise ToolError(f"{file} is not a file.")
        if first_line < 1:
            raise ToolError("first_line starts at 1.")

        def run():
            with file.open("rb") as f:
                if b"\0" in f.read(8192):
                    raise ToolError(f"{file.name} is not a text file.")
            lines, used, more = [], 0, False
            with file.open(encoding="utf-8", errors="replace") as f:
                for number, line in enumerate(f, 1):
                    if number < first_line:
                        continue
                    if len(lines) == MAX_READ_LINES or used >= MAX_READ_CHARS:
                        more = True
                        break
                    if len(line) > MAX_READ_CHARS:
                        line = line[:MAX_READ_CHARS] + " [rest of this long line not shown]\n"
                    used += len(line)
                    lines.append(line)
            text = "".join(lines)
            if more:
                text += f"\n[More follows. Continue with first_line={first_line + len(lines)}.]"
            return text or "[Nothing at that point in the file.]"
        return Plan(run)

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

    def _start_app(self, name: str) -> Plan:
        if self._apps is None:
            self._apps = windows.list_apps()
        wanted = name.strip().lower()
        matches = [a for a in self._apps if a["Name"].lower() == wanted]
        matches = matches or [a for a in self._apps if wanted and wanted in a["Name"].lower()]
        if not matches:
            raise ToolError(f"No Start menu program matches {name!r}.")
        if len(matches) > 1:
            names = ", ".join(a["Name"] for a in matches[:15])
            raise ToolError(f"Several programs match: {names}. Use the exact name.")
        app = matches[0]

        def run():
            windows.start_app(app["AppID"])
            return f"Started {app['Name']}."
        return Plan(run, Approval("Start this program?", f"{app['Name']}\n{app['AppID']}"))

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
        # Asks every time: an address can carry private data to whoever runs the site.
        return Plan(run, Approval(f"Open this page in the {browser} browser?", url))

    def _move(self, moves: list[dict]) -> Plan:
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
            shutil.move(source, destination)
        return Plan(
            lambda: self._each("Moved", pairs, move, lambda p: str(p[0])),
            Approval(
                f"Move {len(pairs)} item(s)?", "\n\n".join(f"{s}\n  -> {d}" for s, d in pairs)
            ),
        )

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
                self.backups.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                backup = self.backups / f"{stamp}-{file.name}"
                shutil.copy2(file, backup)
                note = f" The old version is saved at {backup}."
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
            return f"Wrote {file}.{note}"
        title = "Replace this file? A backup is kept." if replacing else "Create this file?"
        return Plan(run, Approval(title, f"{file}\n\n{content}"))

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
                f"Send {len(targets)} item(s) to the Recycle Bin?", "\n".join(map(str, targets))
            ),
        )

    @staticmethod
    def _each(verb: str, items: list, action: Callable, label: Callable) -> str:
        """Do every item, and report failures one by one instead of stopping halfway."""
        failed = []
        for item in items:
            try:
                action(item)
            except (OSError, ToolError) as error:
                failed.append(f"{label(item)}: {error}")
        summary = f"{verb} {len(items) - len(failed)} of {len(items)}."
        if failed:
            raise ToolError(f"{summary} Failed:\n" + "\n".join(failed))
        return summary
