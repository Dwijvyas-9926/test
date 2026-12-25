"""The tools beyond files and programs. Each one is a thin, checked wrapper around a module."""

from __future__ import annotations

import contextlib
import re
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from . import clips, shell, sites, system, windows
from .browser import BrowserError
from .companion import parse_when
from .core import facts
from .core.contracts import contract
from .desktop import IMPORT_KEYS, SAFE_FIELD, looks_risky, needs_care, needs_yes
from .fusion import FORMATS
from .links import app_name
from .mail import MailError
from .schedule import ScheduleError
from .steps import GRAMMAR, Step, do, parse_all
from .system import ControlError, NeedsYou, Several
from .tools import Approval, Plan, Tool, ToolError, documents_in, site_name
from .web import MAX_DOWNLOAD, WebError, fetch, save_table

if TYPE_CHECKING:
    from .brain import Brain

STEPS = {
    "type": "array", "items": {"type": "string"},
    "description": f"Each one of: {GRAMMAR}. NAME is what the screen says, or an item's number.",
}
CALM = {"notepad", "notepad++", "winword", "excel", "powerpnt", "code", "wordpad", "calculatorapp"}
TEXT = {"type": "string"}  # programs where the Enter key above only starts a new line or cell
NUMBER = {"type": "integer"}


def _guard(action):
    """Turn each module's own errors into the one kind the AI is shown."""
    def run():
        try:
            return action()
        except (WebError, MailError, BrowserError, ScheduleError, ControlError) as error:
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
            lambda **given: Plan(_guard(lambda: action(**given)), expect=(
                documents_in if contract(name).check == "facts" else [])), group, repeatable,
        )

    def find_tool(need):
        """For an AI that is only shown some of the tools."""
        from .chat import CORE, in_short, pick_tools
        names = [n for n in pick_tools(brain.toolbox, need, most=12) if n not in CORE]
        return "These can be used now:\n" + "\n".join(
            in_short(brain.toolbox.tools[n]) for n in names)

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

    def do_research(topic, words=0, file=""):
        return brain.research(topic, words, file)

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
            _guard(run), Approval("Save these tables as spreadsheets?", f"{url}\n\n{detail}"),
            expect=[facts.there(f) for f in files],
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
        # A web page that says "not found" is a file too, so it has to open as what it is named
        return Plan(_guard(run), Approval("Download this file?", f"{url}\n  -> {target}"),
                    expect=[facts.opens_well(target)])

    # Working in pages and programs. The user agrees to each site or program once. After that,
    # ordinary clicks just happen, and anything that sends, buys, deletes or confirms still asks.

    def press_approval(label, place, read=False):
        if not (looks_risky(label) if read else needs_yes(label)):
            return None
        return Approval(
            f"Press this in {place}?", label, always_ask=True, careful=needs_care(label),
            spoken=f"Press {label}?",
        )

    # Inside programs and web pages, several steps at a time

    def plan_steps(lines, place, where, program=""):
        """What to do after the page or program is there, and the approval it needs, if any.

        What was typed or chosen because of what the screen showed is only right this once, so it
        is not kept as the way to do it."""
        try:
            steps = parse_all(lines or [])
        except ValueError as error:
            raise ToolError(str(error)) from error
        given, risky, typed, again, once = {}, [], [], [], []
        for step in steps:
            label, kind = step.what, ""
            if step.number:
                try:
                    found = given[id(step)] = place.numbered(step.number)
                except (ControlError, BrowserError) as error:
                    raise ToolError(str(error)) from error
                label, kind = found.label, found.kind
            again.append(str(replace(step, what=label)))
            if step.kind == "type":
                if kind == "password" or re.search(r"\bpassword|\bpin\b|passcode", label, re.I):
                    raise ToolError("Passwords are for the user to type. Ask them to do that.")
                if kind not in ("", "field", "seen"):
                    raise ToolError(f"Item {step.number} is a {kind}, not a text field.")
                typed.append(step.text)
                if not brain.user_said(Approval("", "", typed=step.text)):
                    once.append(step.text)
                if step.enter and not SAFE_FIELD.search(label) and program not in CALM:
                    risky.append(f"press enter in {label or 'the field'}")
            elif step.kind == "press" and program not in CALM and re.search(
                    r"enter|return|del|f4|space", step.what, re.I):
                risky.append(again[-1])
            elif step.kind in ("click", "double", "right") and (
                    looks_risky(label) if kind == "seen" else needs_yes(label)):
                risky.append(label)
        listed = "\n".join(f"{n}. {step}" for n, step in enumerate(again, 1))

        def one(step):
            found = given.get(id(step))
            for _ in range(3):
                if found or not step.what or step.kind in ("press", "scroll", "wait"):
                    break
                try:
                    found = place.target(step)
                except Several as several:
                    step = replace(step, what=brain.choose(f"Which {step.what}?", several.found))
            if found and step.kind != "type" and not step.number and found.label not in risky:
                # It is called something else than it was asked for, like "Next: pay" for "next"
                request = press_approval(found.label, where, found.kind == "seen")
                if request and not (needs_yes(step.what) or brain.approve(request)):
                    raise ToolError("The user said no to this step. Stop here.")
            if found and found.kind in ("item", "link", "seen") and not brain.user_said(
                    Approval("", "", named=found.label)):
                once.append(found.label)
            brain.step(str(replace(step, what=found.label if found else step.what)))
            place.do(step, found)

        def run():
            text, fine = do(steps, one, place.shown, (ControlError, BrowserError, ToolError))
            if not fine:
                raise ToolError(text)
            return text

        approval = None
        if risky:
            approval = Approval(
                f"Do this in {where}?", listed, always_ask=True,
                careful=any(needs_care(r) or r.startswith("press ") for r in risky),
                spoken=f"In {where}: {', '.join(risky)[:200]}. Is that okay?")
        elif typed:
            approval = Approval(f"Do this in {where}?", listed, typed=" ".join(typed),
                                spoken=f'Type "{typed[0][:80]}" in {where}?')
        return steps, run, approval, again, lambda: not once

    def plan_page(url="", steps=()):
        from urllib.parse import urlsplit

        from .web import clean
        host = "the page"
        if url:
            try:
                host = urlsplit(clean(url)).hostname
            except WebError as error:
                raise ToolError(str(error)) from error
        parsed, go_on, approval, again, lasting = plan_steps(steps, brain.browser, host)

        def run():
            if url:
                shown = brain.browser.open(url, not parsed)
            else:
                shown = "" if parsed else brain.browser.read()
            return go_on() if parsed else shown
        if approval is None and url:
            approval = Approval(
                "Let Benchmate open and use this page?", url, f"site:{host}",
                named=site_name(url), spoken=f"Can I open and use {host}?")
        return Plan(_guard(run), approval, {"url": url, "steps": again} if url else None,
                    lambda: bool(url) and lasting())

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
        with contextlib.suppress(MailError):  # a draft may also go without an address
            to = brain.email_address(to)
        return Plan(
            _guard(lambda: brain.mail.save_draft(to, subject, text)),
            Approval(
                "Save this email draft? It is not sent.",
                f"To: {to}\nSubject: {subject}\n\n{text}",
            ),
        )

    def plan_send(to, subject, text, attach=""):
        file = None
        if attach:
            file = policy.check(attach)
            if not file.is_file() or file.stat().st_size > 20 * 2**20:
                raise ToolError(f"{file} is missing or too large to email (20 MB).")
        try:
            address = brain.email_address(to)
        except MailError as error:
            raise ToolError(str(error)) from error
        added = f"\nAttached: {file}" if file else ""
        return Plan(
            _guard(lambda: brain.mail.send(address, subject, text, file)),
            Approval(
                "Send this email?", f"To: {address}\nSubject: {subject}{added}\n\n{text}",
                careful=True, spoken=f"Send this to {address}? Subject: {subject}. {text[:200]}",
            ),
        )

    def plan_whatsapp(person, text="", files=()):
        attached = [policy.check(f) for f in files]
        missing = [str(f) for f in attached if not f.is_file()]
        if missing:
            raise ToolError(f"These files do not exist: {', '.join(missing)}")
        if not text and not attached:
            raise ToolError("Give a text, files or both.")
        try:
            title = brain.open_whatsapp(person)
        except ControlError as error:
            raise ToolError(str(error)) from error

        def run():
            brain.desktop.send_chat(title, text, attached)
            return f"Sent to {title}."
        listed = "".join(f"\nFile: {f}" for f in attached)
        what = " and ".join(
            ([f'"{text[:200]}"'] if text else []) + [f.name for f in attached]
        )
        return Plan(_guard(run), Approval(
            "Send this on WhatsApp?", f"To: {title}{listed}" + (f"\n\n{text}" if text else ""),
            careful=True, spoken=f"Send {what} to {title}?",
        ))

    # Inside programs, and the laptop itself

    def plan_use(name="", steps=()):
        window = brain.desktop.chosen()
        if name:
            try:
                window = brain.desktop.find(name)
            except ControlError as error:
                if "off-limits" in str(error):
                    raise ToolError(str(error)) from error
                window = None
        elif not window:
            raise ToolError("Say the name of the program too.")
        program = window[2] if window else name.lower()
        where = name or app_name(program, window[1]).title()
        parsed, go_on, approval, again, lasting = plan_steps(
            steps, brain.desktop, where, program.lower().removesuffix(".exe"))

        def run():
            found = window
            if found is None:
                brain.toolbox.plan("start_app", {"name": name}).run()
                found = brain.wait_for_window(name)
            shown = brain.desktop.use(found, look=not parsed)
            return go_on() if parsed else shown
        return Plan(_guard(run), approval or Approval(
            "Let Benchmate work in this program?", window[1] if window else name,
            f"work:{program}", named=f"{name} {window[1] if window else ''}",
            spoken=f"Can I work in {where}?",
        ), {"name": name or program.removesuffix(".exe"), "steps": again}, lasting)

    def plan_open_in(path, app):
        file = policy.check(path)
        if not file.is_file():
            raise ToolError(f"{file} is not a file.")
        program = brain.toolbox.program(app)
        if not program:
            raise ToolError(f"No installed program matches {app}.")
        exe = re.split(r"[\\/]", program["Target"])[-1].lower()

        def run():
            running = [w for w in system.windows_open() if w[2].lower() == exe]
            if not running:
                windows.start_with_file(program["Target"], file)
                return f"Opening {file.name} in {program['Name']}."
            keys = IMPORT_KEYS.get(exe.removesuffix(".exe"), "ctrl+o")
            try:
                return brain.desktop.open_file(running[0], file, keys)
            except NeedsYou:
                raise
            except ControlError:  # no such dialog: most programs take the file this way too
                windows.start_with_file(program["Target"], file)
                return f"Opening {file.name} in {program['Name']}."
        return Plan(_guard(run), Approval(
            "Open this file in this program?", f"{file}\n{program['Name']}",
            f"work:{exe}", named=program["Name"],
            spoken=f"Open {file.name} in {program['Name']}?",
        ))

    def do_fusion(action, design="", format="step"):
        if action == "list_open":
            return "\n".join(brain.fusion.open_designs(brain.stopped)) or "Nothing is open."
        design = re.sub(r"\b(design|model|file|the)\b", "", design, flags=re.I).strip()
        if action == "picture":
            return f"Saved {brain.fusion.picture(design, brain.stopped)}"
        return f"Saved {brain.fusion.export(design, format, brain.stopped)}"

    def plan_put(app, text):
        window = brain.writing_window(app)

        def run():
            with brain.desktop.quietly():
                return brain.desktop.put_text(window, text)
        return Plan(_guard(run), Approval(
            "Put this text into this window?", f"{window[1]}\n\n{text}", named=f"{app} {window[1]}",
            spoken=f"Put it into {app}?",
        ))

    def plan_clipboard(action, **given):
        # What was copied can be anything, so a web page must not be able to talk the AI into it.
        return Plan(_guard(lambda: do_clipboard(action, **given)), Approval(
            "Look at what you copied?", "Everything copied lately" if action == "history" else
            "Your clipboard", named="clipboard copied copy paste",
        ) if action in ("read", "history") else None)

    def do_clipboard(action, text="", files=()):
        if action == "write":
            clips.write(text)
            return "It is on the clipboard."
        if action == "files":
            system.copy_files([policy.check(f) for f in files])
            return f"{len(files)} on the clipboard."
        return brain.clips.describe(text) if action == "history" else brain.clipboard_text()

    def do_journal(action, text="", project=""):
        if action == "log":
            return brain.log(text, project)
        if action == "report":
            return brain.project_report(project)
        name = brain.project(project).folder.name if brain.projects else "Lab"
        return brain.journal.read(name, brain.toolbox.read_chars) or "The journal is empty."

    def plan_edit(path, action, find="", text=""):
        file = policy.check_change(policy.check(path))
        if not file.is_file():
            raise ToolError(f"{file} does not exist.")
        words = {"replace": f"\"{find}\" becomes \"{text}\"", "remove": f"Without \"{find}\"",
                 "add": text + (f"\n\nunder \"{find}\"" if find else "")}[action]
        return Plan(_guard(lambda: brain.edit_file(file, action, find, text)), Approval(
            f"Change {file.name}? A backup is kept.", f"{file}\n\n{words}", named=file.stem),
            expect=[facts.other_than_now(file), facts.opens_well(file)])

    def plan_pdf(action, paths, pages="", name=""):
        files = [policy.check_change(policy.check(p)) for p in paths]
        return Plan(_guard(lambda: brain.edit_pdf(action, files, pages, name)),
                    expect=documents_in)

    def plan_document(title, text, format="word"):
        from . import office, wordfile
        folder = brain.config.output_dir / "Documents"
        name = re.sub(r"[^\w -]+", "", title).strip()[:80] or "Document"
        path = office.free(folder / f"{name}.docx")

        def run():
            folder.mkdir(parents=True, exist_ok=True)
            if format == "pdf":
                with tempfile.TemporaryDirectory() as aside:
                    draft = Path(aside) / f"{name}.docx"
                    wordfile.write(draft, title, text)
                    target = office.free(folder / f"{name}.pdf")
                    shutil.move(office.pdf(draft), target)
                return made(target)
            wordfile.write(path, title, text)
            return f"Saved {path}"
        return Plan(_guard(run), expect=documents_in)

    def place_for(name, ending):
        from . import office
        name = re.sub(r"[^\w -]+", "", re.sub(rf"\{ending}$", "", name)).strip()[:80] or "New"
        folder = brain.config.output_dir / "Documents"
        folder.mkdir(parents=True, exist_ok=True)
        return office.free(folder / f"{name}{ending}")

    def made(path):
        return f"Saved {path}{brain.show_made(path)}"

    def do_sheet(name, rows, total=False):
        from . import sheets
        rows = sheets.table(rows, total)
        if not rows:
            raise ToolError("There is nothing to put in it. Ask the user what it should hold.")
        path = place_for(name, ".xlsx")
        sheets.write(path, rows)
        return made(path)

    def do_slides(title, slides):
        from . import slides as deck
        for slide in slides:
            if slide.get("picture"):
                slide["picture"] = str(brain.policy.check(slide["picture"]))
        path = place_for(title, ".pptx")
        deck.write(path, title, slides)
        return made(path)

    def do_pdf(path):
        from . import office
        target = office.pdf(policy.check_change(policy.check(path)))
        brain.just_made(target)
        return f"Saved {target}"

    def do_zip(paths, name=""):
        from . import office
        given = [policy.check_change(policy.check(p)) for p in paths]
        if not given:
            raise ToolError("No files were given.")
        name = re.sub(r"[^\w -]+", "", name.removesuffix(".zip")) or given[0].stem
        target = office.archive(given, given[0].parent / f"{name}.zip")
        brain.just_made(target)
        return f"Saved {target}"

    def plan_step(program, action, label, text=""):
        """Repeat something the user showed with "watch me"."""
        def run():
            try:
                window = next(w for w in system.windows_open()
                              if w[2].lower().removesuffix(".exe") == program)
            except StopIteration:
                brain.toolbox.plan("start_app", {"name": program}).run()
                window = brain.wait_for_window(program)
            step = Step({"keys": "press", "type": "type"}.get(action, "click"), label, text)
            brain.desktop.use(brain.desktop.find_exactly(window), look=False)
            # The next page or dialog may still be opening
            brain.desktop.do(step, brain.desktop.target(step, 6))
            return f"{action} {label}"
        risky = press_approval(label, program) if action == "click" else None
        return Plan(_guard(run), risky or Approval(
            "Repeat this step?", f"{action} {label} in {program}\n{text}".strip()))

    def plan_control(action, value=0, name=""):
        actions = {
            "volume": lambda: system.set_volume(value),
            "brightness": lambda: system.set_brightness(value),
            "mute": lambda: system.mute(True), "unmute": lambda: system.mute(False),
            "play_pause": lambda: system.media("play"), "next": lambda: system.media("next"),
            "previous": lambda: system.media("previous"), "lock": system.lock,
            "sleep": lambda: system.power("sleep"), "shut_down": lambda: system.power("shut down"),
            "restart": lambda: system.power("restart"),
            "dark_mode": lambda: system.dark_mode(True),
            "light_mode": lambda: system.dark_mode(False),
            "screenshot": lambda: system.screenshot(
                brain.config.output_dir / "Screenshots", name),
            "read_clipboard": brain.clipboard_text,  # for older routines
        }
        if action in ("shut_down", "restart"):
            word = action.replace("_", " ")
            return Plan(_guard(actions[action]), Approval(
                f"{word.capitalize()} the laptop?", "Unsaved work in open programs may be lost.",
                always_ask=True, spoken=f"{word.capitalize()} the laptop? Save your work first.",
            ))
        return Plan(_guard(actions[action]))

    def arrange(action, name=""):
        if action == "list":
            return "\n".join(f"{t} ({p})" for _, t, p in system.windows_open()) or "None."
        return brain.arrange(name, action)

    def plan_command(command, folder=""):
        place = policy.check(folder) if folder else next(iter(policy.roots), Path.home())
        try:
            parts, looks = shell.parse(command, policy.check)
        except shell.NotAllowed as error:
            raise ToolError(str(error)) from error

        def run():
            try:
                return shell.run(parts, place)
            except shell.NotAllowed as error:
                raise ToolError(str(error)) from error
        return Plan(run, None if looks else Approval(
            "Run this command?", f"{' '.join(parts)}\n\nin {place}", careful=True,
            spoken="I need to run a command that changes something."))

    def todo(action="", text=""):
        action = action or ("add" if text else "list")
        if action == "add":
            return brain.companion.add_todo(text)
        if action == "finish":
            return brain.companion.finish_todo(text) or "That is not on the list."
        return brain.companion.describe_todos()

    def remind(when, text):
        found = parse_when(when if re.match(r"\s*(in|at|on|tomorrow|tonight|today)\b", when, re.I)
                           else f"at {when}")
        if not found:
            raise ToolError("Say when like 'in 20 minutes', 'at 17:30' or 'tomorrow at 9'.")
        return brain.companion.remind(found[0], text)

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
        simple(
            "find_tool", "Shows more tools, if none of yours fits.",
            {"need": {"type": "string", "description": "What you want to do."}}, ["need"],
            find_tool, "few",
        ),
        simple("web_search", "Search the web.", {"query": TEXT}, ["query"], search, "web"),
        simple(
            "weather", "Weather now, today or tomorrow, and whether a small drone can fly.",
            {"place": {"type": "string", "description": "Only if the user named one."},
             "day": {"type": "string", "enum": ["today", "tomorrow"]},
             "flying": {"type": "boolean"}}, [],
            lambda place="", day="", flying=False: brain.weather(
                place, int(day == "tomorrow"), flying), "web",
        ),
        simple(
            "read_web_page", "Read a page or online PDF found by web_search or given by the user.",
            {"url": url, "part": NUMBER}, ["url"], read_page, "web",
        ),
        simple(
            "research",
            "Research a topic on the web and write a report with sources: searches, reads several "
            "pages and compares them. Use for 'research X', comparisons and any report about "
            "something that is not in the user's files. It also makes and opens the file.",
            {"topic": TEXT, "words": {"type": "integer", "description": "If they said how long."},
             "file": {"type": "string", "enum": ["", "word", "pdf"],
                      "description": "If they want it as a document."}},
            ["topic"], do_research, "web", True,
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
            "Use a website in Benchmate's own browser window: open it, do steps on it (written as "
            "for use_app) and see what it shows then. To only read a page, use read_web_page.",
            {"url": {"type": "string", "description": "Leave out to go on in the open page."},
             "steps": STEPS}, [], plan_page, "browser", True,
        ),
        simple(
            "check_email", "List unread email.", {"days": NUMBER}, [], unread, "mail", True,
        ),
        simple(
            "read_email", "Read one email by its number from check_email.", {"number": NUMBER},
            ["number"], read_email, "mail",
        ),
        Tool(
            "send_email",
            "Send an email. The user checks it first. `to` may be a name they have email from. "
            "`attach` is the full path of a file to send with it.",
            {"to": TEXT, "subject": TEXT, "text": TEXT, "attach": TEXT},
            ["to", "subject", "text"], plan_send, "mail",
        ),
        Tool(
            "send_whatsapp",
            "Send a WhatsApp message to a contact, with files if needed. The user checks it first.",
            {"person": TEXT, "text": TEXT, "files": {
                "type": "array", "items": TEXT, "description": "Full paths."}},
            ["person"], plan_whatsapp, "mail",
        ),
        simple(
            "fusion",
            "Autodesk Fusion 360: export a design to a file, or take a clean picture of it. Finds "
            "the design by name, open or not. Returns the path of the new file.",
            {"action": {"type": "string", "enum": ["export", "picture", "list_open"]},
             "design": {"type": "string", "description": "Leave out for the one in front."},
             "format": {"type": "string", "enum": list(FORMATS)}}, ["action"], do_fusion,
            "desktop", True,
        ),
        Tool(
            "use_app",
            "Work inside a program or the user's own browser (chrome, edge). Brings it up, "
            "starting it if needed, does all the steps in one go and shows what can be used then. "
            "Without steps it only looks.",
            {"name": {"type": "string", "description": "The program."}, "steps": STEPS},
            ["name"], plan_use, "desktop", True,
        ),
        Tool(
            "open_file_in_app",
            "Load a file into a program: an STL into Bambu Studio, a sketch into Arduino IDE.",
            {"path": path, "app": TEXT}, ["path", "app"], plan_open_in, "desktop", True,
        ),
        Tool(
            "control_laptop",
            "Change the laptop itself. Volume and brightness take a value 0-100. Screenshot takes "
            "the name of a program to picture only its window, and returns the file's path.",
            {"action": {"type": "string", "enum": [
                "volume", "brightness", "mute", "unmute", "play_pause", "next", "previous",
                "lock", "sleep", "shut_down", "restart", "dark_mode", "light_mode", "screenshot",
            ]}, "value": NUMBER, "name": TEXT}, ["action"], plan_control, "desktop", True,
        ),
        Tool(
            "clipboard",
            "Read the clipboard (also the text in a copied picture), write text to it, put files "
            "on it, or list what was copied earlier.",
            {"action": {"type": "string", "enum": ["read", "write", "files", "history"]},
             "text": TEXT, "files": {"type": "array", "items": TEXT}}, ["action"], plan_clipboard,
            "desktop",
        ),
        simple(
            "windows", "List open windows, or arrange one.",
            {"action": {"type": "string", "enum": [
                "list", "switch", "close", "minimise", "maximise", "left", "right",
            ]}, "name": TEXT}, ["action"], arrange, "desktop", True,
        ),
        Tool(
            "run_command",
            f"Run one of these commands, without pipes, if no other tool can do it: {shell.KNOWN}.",
            {"command": TEXT, "folder": {"type": "string", "description": "Where to run it."}},
            ["command"], plan_command, "desktop",
        ),
        simple(
            "todo", "The user's to-do list. One call for each thing. Put a date in the text only "
                    "if "
            "the user gave one.",
            {"action": {"type": "string", "enum": ["add", "finish", "list"]}, "text": TEXT},
            [], todo, "brain",
        ),
        simple(
            "remind", "Remind the user once.",
            {"when": {"type": "string", "description": "Like 'in 20 minutes', 'tomorrow at 9'."},
             "text": TEXT}, ["when", "text"], remind, "brain",
        ),
        simple(
            "note", "Save a note for the user.", {"text": TEXT}, ["text"],
            lambda text: brain.companion.add_note(text), "brain",
        ),
        simple(
            "journal",
            "The lab journal of a project: log a result or event, read it, or make a Word report "
            "from it.",
            {"action": {"type": "string", "enum": ["log", "read", "report"]}, "text": TEXT,
             "project": TEXT}, ["action"], do_journal, "project",
        ),
        simple(
            "tell_me_when", "Watch a program or download and tell the user when it is finished.",
            {"what": {"type": "string", "description": "Program name, or 'download'."}}, ["what"],
            lambda what: brain.tell_me_when(what), "desktop",
        ),
        simple(
            "ask_user", "Ask the user one short question and get the answer. Give options if there "
            "are a few to choose from.",
            {"question": TEXT, "options": {"type": "array", "items": TEXT}}, ["question"],
            brain.asked_by_ai, "brain",
        ),
        simple(
            "read_chat", "Read the latest WhatsApp messages with a contact, in the background.",
            {"person": TEXT, "count": NUMBER}, ["person"],
            lambda person, count=5: brain.read_chat(person, count), "mail",
        ),
        Tool(
            "put_text",
            "Write text into another open program or web page, such as Notepad or the message "
            "box of a chat. It is not sent.",
            {"app": TEXT, "text": TEXT}, ["app", "text"], plan_put, "desktop",
        ),
        Tool(
            "write_document",
            "Create a Word document or a PDF. Text may use '## ' headings, '- ' lists and "
            "| tables |.",
            {"title": TEXT, "text": TEXT, "format": {"type": "string", "enum": ["word", "pdf"]}},
            ["title", "text"], plan_document, "brain",
        ),
        Tool(
            "edit_file",
            "Change a Word, Excel, PowerPoint or text file that exists. replace: `find` becomes "
            "`text` (in Excel, find may be a cell like B3). add: puts `text` at the end, or under "
            "the heading in `find`; in Excel one row, cells split by |; in PowerPoint a slide, "
            "title first. remove: the paragraph, section, row or slide with `find`.",
            {"path": path, "action": {"type": "string", "enum": ["replace", "add", "remove"]},
             "find": TEXT, "text": TEXT}, ["path", "action"], plan_edit, "brain",
        ),
        Tool(
            "edit_pdf",
            "Make a new PDF out of others: merge them, or keep, remove or rotate `pages` "
            "(\"2-5\", \"1, 3\"), split into single pages, or take the text into Word.",
            {"action": {"type": "string",
                        "enum": ["merge", "keep", "remove", "rotate", "split", "word"]},
             "paths": {"type": "array", "items": TEXT}, "pages": TEXT, "name": TEXT},
            ["action", "paths"], plan_pdf, "brain",
        ),
        simple(
            "write_spreadsheet", "Create an Excel file and open it. Each row is a list with one "
            "value per cell, the headings first: [[\"Item\", \"Cost\"], [\"Rent\", \"5000\"]]. "
            "total=true adds the sums below, so leave them out of the rows.",
            {"name": TEXT, "rows": {"type": "array", "items": {"type": "array", "items": TEXT}},
             "total": {"type": "boolean"}},
            ["name", "rows"], do_sheet, "brain",
        ),
        simple(
            "make_presentation", "Create a PowerPoint file and open it. A slide has 2 to 6 short "
            "points, and may have a picture: the path of an image or graph.",
            {"title": TEXT, "slides": {"type": "array", "items": {
                "type": "object", "properties": {
                    "title": TEXT, "points": {"type": "array", "items": TEXT}, "picture": TEXT},
                "required": ["title"]}}},
            ["title", "slides"], do_slides, "brain",
        ),
        simple(
            "convert_to_pdf", "Make a PDF of a Word, Excel, PowerPoint, text or picture file.",
            {"path": TEXT}, ["path"], do_pdf, "brain", True,
        ),
        simple(
            "zip_files", "Pack files or folders into one zip file next to them.",
            {"paths": {"type": "array", "items": TEXT}, "name": TEXT}, ["paths"], do_zip, "brain",
            True,
        ),
        Tool(
            "app_step", "One step of a job the user showed.",
            {"program": TEXT, "action": TEXT, "label": TEXT, "text": TEXT},
            ["program", "action", "label"], plan_step, "routine", True,
        ),
        Tool(
            "draft_email", "Save an email draft without sending it.",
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
                lambda: brain.memory.remember(text),
                Approval("Remember this?", text, typed=text)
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
