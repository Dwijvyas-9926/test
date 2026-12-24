"""The tools beyond files and programs. Each one is a thin, checked wrapper around a module."""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import sites
from .browser import BrowserError
from .mail import MailError
from .research import research
from .schedule import ScheduleError
from .tools import Approval, Plan, Tool, ToolError
from .web import MAX_DOWNLOAD, WebError, fetch, save_table

if TYPE_CHECKING:
    from .brain import Brain

TEXT = {"type": "string"}
NUMBER = {"type": "integer"}


def _guard(action):
    """Turn each module's own errors into the one kind the AI is shown."""
    def run():
        try:
            return action()
        except (WebError, MailError, BrowserError, ScheduleError) as error:
            raise ToolError(str(error)) from error
        except FileExistsError as error:
            raise ToolError("A file with that name already exists.") from error
    return run


def build(brain: Brain) -> list[Tool]:
    policy, web = brain.policy, brain.web

    def simple(name, description, properties, required, action, group, repeatable=False):
        """A tool that only looks, or only changes Benchmate's own data: no approval."""
        return Tool(
            name, description, properties, required,
            lambda **given: Plan(_guard(lambda: action(**given))), group, repeatable,
        )

    # Web

    def search(query):
        found = web.search(query)
        return "\n\n".join(f"{r['title']}\n{r['url']}\n{r['text']}" for r in found) or "No results."

    def read_page(url, part=1):
        page = web.read(url)
        size = brain.toolbox.read_chars
        pieces = [page.text[i:i + size] for i in range(0, len(page.text), size)] or [""]
        if not 1 <= part <= len(pieces):
            raise ToolError(f"This page has {len(pieces)} part(s).")
        more = f"\n[Part {part} of {len(pieces)}]" if len(pieces) > 1 else ""
        return f"{page.title}\n{page.url}\n\n{pieces[part - 1]}{more}"

    def do_research(topic):
        return research(
            topic, web, brain.ask_ai, brain.config.output_dir / "Research",
            brain.step, brain.stopped,
        )

    def plan_tables(url, path):
        target = policy.check_change(path)
        if target.suffix.lower() != ".csv":
            raise ToolError("Save tables to a file ending in .csv.")
        try:
            tables = web.tables(url)
        except WebError as error:
            raise ToolError(str(error)) from error
        if not tables:
            raise ToolError("That page has no tables.")
        files = [target] + [
            target.with_stem(f"{target.stem} {n}") for n in range(2, len(tables) + 1)
        ]

        def run():
            target.parent.mkdir(parents=True, exist_ok=True)
            for rows, file in zip(tables, files):
                save_table(rows, file)
            return "Saved " + ", ".join(f"{f} ({len(t)} rows)" for t, f in zip(tables, files))
        detail = "\n".join(f"{f}  ({len(t)} rows)" for t, f in zip(tables, files))
        return Plan(
            _guard(run), Approval("Save these tables as spreadsheets?", f"{url}\n\n{detail}")
        )

    def plan_download(url, path):
        target = policy.check_change(path)
        try:
            web.allow(url)
        except WebError as error:
            raise ToolError(str(error)) from error
        if target.exists():
            raise ToolError(f"{target} already exists.")

        def run():
            body, kind, _ = fetch(url, MAX_DOWNLOAD, timeout=60)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(body)
            return f"Downloaded {target} ({len(body) // 1024} KB, {kind})."
        return Plan(_guard(run), Approval("Download this file?", f"{url}\n  -> {target}"))

    # Inside web pages

    def plan_visit(url):
        from urllib.parse import urlsplit

        from .web import clean
        try:
            host = urlsplit(clean(url)).hostname
        except WebError as error:
            raise ToolError(str(error)) from error
        return Plan(
            _guard(lambda: brain.browser.open(url)),
            Approval("Let Benchmate open and use this page?", url, f"site:{host}"),
        )

    def plan_click(number):
        try:
            item = brain.browser.label(number)
        except BrowserError as error:
            raise ToolError(str(error)) from error
        run = _guard(lambda: brain.browser.click(number))
        if item["kind"] == "link":
            return Plan(run)
        return Plan(run, Approval("Click this on the page?", item["label"]))

    def plan_type(number, text, press_enter=False):
        try:
            item = brain.browser.label(number)
        except BrowserError as error:
            raise ToolError(str(error)) from error
        if item["kind"] == "password":
            raise ToolError("Passwords are for the user to type. Ask them to sign in themselves.")
        if item["kind"] != "field":
            raise ToolError(f"Item {number} is a {item['kind']}, not a text field.")
        after = "\n\nThen press Enter." if press_enter else ""
        return Plan(
            _guard(lambda: brain.browser.type(number, text, press_enter)),
            Approval("Type this into the page?", f"{item['label']}:\n{text}{after}"),
        )

    # Email and websites

    def unread(days=3):
        messages = brain.mail.unread(days)
        return "\n\n".join(
            f"{m.number}. {m.subject}\nFrom {m.sender}, {m.date}\n{m.text}" for m in messages
        ) or "No unread email."

    def read_email(number):
        m = brain.mail.read(str(number))
        return f"From: {m.sender}\nDate: {m.date}\nSubject: {m.subject}\n\n{m.text}"

    def plan_draft(to, subject, text):
        return Plan(
            _guard(lambda: brain.mail.save_draft(to, subject, text)),
            Approval(
                "Save this email draft? It is not sent.",
                f"To: {to}\nSubject: {subject}\n\n{text}",
            ),
        )

    def check_websites():
        if not brain.config.websites:
            return "No websites are set up yet. Add them in Settings."
        return "\n".join(sites.check(url)[1] for url in brain.config.websites)

    def plan_schedule(time, request, days=""):
        days = brain.days_meant(days)
        return Plan(
            _guard(lambda: brain.schedule.add(time, days, request)),
            Approval("Schedule this?", f"{time} {days or 'every day'}\n{request}"),
        )

    # Projects and boards

    def what_changed(project=""):
        return brain.project(project).what_changed()

    def mark_working(project="", note=""):
        return brain.project(project).mark_working(note)

    def restore(project=""):
        return brain.project(project).restore_copy()

    def record_serial(port="", baud=115200):
        return brain.start_serial(port, baud)

    def read_serial():
        lines = brain.serial_tail()
        return "\n".join(lines[-60:]) or "No serial output has been recorded recently."

    url, path = TEXT, {"type": "string", "description": "Full path."}
    project = {"type": "string", "description": "Name, if the user has several projects."}
    return [
        simple("web_search", "Search the web.", {"query": TEXT}, ["query"], search, "web"),
        simple(
            "read_web_page", "Read a page or online PDF found by web_search or given by the user.",
            {"url": url, "part": NUMBER}, ["url"], read_page, "web",
        ),
        simple(
            "research",
            "Research a topic properly: searches, reads several sources, compares them and saves "
            "a report. Takes minutes. Use for comparisons, decisions and 'research X'.",
            {"topic": TEXT}, ["topic"], do_research, "web", True,
        ),
        Tool(
            "save_web_tables", "Collect the tables on a web page into spreadsheet (.csv) files.",
            {"url": url, "path": path}, ["url", "path"], plan_tables, "web",
        ),
        Tool(
            "download_file", "Download a file from the web.", {"url": url, "path": path},
            ["url", "path"], plan_download, "web",
        ),
        Tool(
            "browser_open",
            "Open a page in Benchmate's own browser window to use it: click, fill in forms. To "
            "only read a page, use read_web_page.",
            {"url": url}, ["url"], plan_visit, "browser",
        ),
        simple(
            "browser_read", "See the current page in Benchmate's browser again.", {}, [],
            lambda: brain.browser.read(), "browser",
        ),
        Tool(
            "browser_click", "Click a numbered item on the page.", {"number": NUMBER}, ["number"],
            plan_click, "browser",
        ),
        Tool(
            "browser_type", "Fill in a numbered field on the page.",
            {"number": NUMBER, "text": TEXT, "press_enter": {"type": "boolean"}},
            ["number", "text"], plan_type, "browser",
        ),
        simple(
            "check_email", "List unread email.", {"days": NUMBER}, [], unread, "mail", True,
        ),
        simple(
            "read_email", "Read one email by its number from check_email.", {"number": NUMBER},
            ["number"], read_email, "mail",
        ),
        Tool(
            "draft_email", "Save an email draft for the user to check and send.",
            {"to": TEXT, "subject": TEXT, "text": TEXT}, ["to", "subject", "text"], plan_draft,
            "mail",
        ),
        simple(
            "check_websites", "Check that the user's own websites are up and have no broken links.",
            {}, [], check_websites, "project", True,
        ),
        simple(
            "what_changed",
            "Say what changed in a project since it last worked: code, libraries, boards and "
            "serial output. Use when something stopped working.",
            {"project": project}, [], what_changed, "project", True,
        ),
        simple(
            "mark_working", "Save the project as it is now as the last working version.",
            {"project": project, "note": TEXT}, [], mark_working, "project",
        ),
        simple(
            "restore_last_good",
            "Put a copy of the last working version next to the project. The project stays as is.",
            {"project": project}, [], restore, "project",
        ),
        simple(
            "record_serial",
            "Start recording a board's serial output to a log and spreadsheet. Without a port, "
            "picks the only one or lists them.",
            {"port": {"type": "string", "description": "For example COM5."}, "baud": NUMBER}, [],
            record_serial, "project", True,
        ),
        simple("read_serial", "Read the latest serial output.", {}, [], read_serial, "project"),
        simple(
            "stop_serial", "Stop recording serial output and save it.", {}, [],
            lambda: brain.serial.stop(), "project",
        ),
        simple(
            "laptop_status", "Battery, disk space, memory and the programs using the most.", {}, [],
            brain.laptop_status, "basic", True,
        ),
        Tool(
            "remember", "Keep a lasting fact about the user or their work.", {"text": TEXT},
            ["text"], lambda text: Plan(
                lambda: brain.memory.remember(text), Approval("Remember this?", text)
            ), "brain",
        ),
        simple(
            "recall", "Look up what was done in earlier tasks.", {"query": TEXT}, ["query"],
            brain.recall, "brain",
        ),
        Tool(
            "schedule", "Do something at a set time, each day or on certain days.",
            {
                "time": {"type": "string", "description": "24-hour, like 07:30."},
                "days": {"type": "string", "description": "Like mon,wed. Leave out for "
                         "every day or every morning."},
                "request": {"type": "string", "description": "What to do, in the user's words."},
            },
            ["time", "request"], plan_schedule, "brain",
        ),
        simple(
            "run_routine", "Run a routine the user saved. Without a name, lists them.",
            {"name": TEXT}, [], brain.run_routine, "brain",
        ),
    ]
