"""What is known about every tool before it runs: how risky it is, how long it may take, what it
needs for itself, and who can tell that it worked. A tool that is not in here cannot be used."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Risk(str, Enum):
    LOOKS = "looks"  # changes nothing
    CHANGES = "changes"  # something that can be undone, or that only this laptop sees
    SENSITIVE = "sensitive"  # deletes, overwrites, installs, uploads
    COMMITS = "commits"  # to other people, or with money


class Status(str, Enum):
    VERIFIED = "verified"  # something other than the tool has looked
    PARTLY = "partially_verified"
    UNVERIFIED = "unverified"  # no problem was reported, and nobody has looked
    FAILED = "failed"
    DECLINED = "declined"  # the user said no
    STOPPED = "stopped"

    @property
    def done(self) -> bool:
        return self in (Status.VERIFIED, Status.PARTLY, Status.UNVERIFIED)


class Contract(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str  # what it is called outside, like filesystem.move
    risk: Risk
    seconds: float = 60  # it is given up after this, without the time the user needs to answer
    attempts: int = 1  # only for what does no harm twice
    needs: tuple[str, ...] = ()  # what only one task at a time may use
    # facts: the tool says what must be true, and that is looked up afterwards.
    # itself: the tool asks the other side, and fails if that does not confirm it.
    # none: nobody looks yet, so it is called "not checked".
    check: Literal["facts", "itself", "none", "-"] = "-"
    how: str = ""  # with "itself": who confirms it


def _looks(name: str, seconds: float = 60, attempts: int = 1, needs: tuple = ()) -> Contract:
    return Contract(name=name, risk=Risk.LOOKS, seconds=seconds, attempts=attempts, needs=needs)


def _does(name: str, check: str, seconds: float = 60, risk: Risk = Risk.CHANGES, how: str = "",
          needs: tuple = ()) -> Contract:
    return Contract(name=name, risk=risk, seconds=seconds, check=check, how=how, needs=needs)


SCREEN = ("screen",)
SAVED = "the database has it"
CONTRACTS = {
    "search_files": _looks("filesystem.search", 30),
    "list_folder": _looks("filesystem.list", 30),
    "read_file": _looks("filesystem.read", 90),
    "make_folder": _does("filesystem.create_folder", "facts", 30),
    "move_files": _does("filesystem.move", "facts", 1800),
    "sort_folder": _does("filesystem.sort", "facts", 1800),
    "write_text_file": _does("filesystem.write", "facts"),
    "recycle_files": _does("filesystem.recycle", "facts", 300, Risk.SENSITIVE),
    "zip_files": _does("filesystem.zip", "facts", 900),
    "open_path": _does("windows.open", "none", 45),
    "start_app": _does("windows.start", "facts", 60),
    "open_url": _does("windows.open_url", "none", 45),
    "windows": _does("windows.arrange", "none", 30, needs=SCREEN),
    "control_laptop": _does("windows.control", "none", 60),
    "clipboard": _does("windows.clipboard", "none", 45, needs=SCREEN),
    "laptop_status": _looks("windows.status", 30),
    "run_command": _does("windows.command", "itself", 1800, how="the program reported no error"),
    "use_app": _does("desktop.use", "none", 240, needs=SCREEN),
    "app_step": _does("desktop.step", "none", 120, needs=SCREEN),
    "open_file_in_app": _does("desktop.open_file", "none", 120, needs=SCREEN),
    "put_text": _does("desktop.put_text", "none", 120, needs=SCREEN),
    "fusion": _does("fusion360.do", "none", 420),
    "find_tool": _looks("tools.find", 10),
    "web_search": _looks("browser.search_web", 45, attempts=2),
    "read_web_page": _looks("browser.read_page", 60, attempts=2),
    "weather": _looks("web.weather", 45, attempts=2),
    "browser_open": _does("browser.use", "none", 240, needs=("browser",)),
    "research": _does("research.report", "facts", 420),
    "save_web_tables": _does("web.save_tables", "facts", 90),
    "download_file": _does("web.download", "facts", 600),
    "check_email": _looks("mail.unread", 60),
    "read_email": _looks("mail.read", 60),
    "draft_email": _does("mail.draft", "itself", 90, how="the mail server took it"),
    "send_email": _does("mail.send", "itself", 180, Risk.COMMITS, "the mail server took it"),
    "send_whatsapp": _does("whatsapp.send", "itself", 180, Risk.COMMITS,
                           "WhatsApp emptied the message box", SCREEN),
    "read_chat": _looks("whatsapp.read", 120, needs=SCREEN),
    "todo": _does("lists.todo", "itself", 10, how=SAVED),
    "remind": _does("lists.remind", "itself", 10, how=SAVED),
    "note": _does("lists.note", "itself", 10, how=SAVED),
    "remember": _does("memory.remember", "itself", 10, how=SAVED),
    "recall": _looks("memory.recall", 30),
    "schedule": _does("tasks.schedule", "itself", 10, how=SAVED),
    "tell_me_when": _does("tasks.watch", "none", 60),
    "run_routine": _does("tasks.routine", "none", 3600),
    "ask_user": _looks("user.ask", 60),
    "write_document": _does("documents.write", "facts", 180),
    "write_spreadsheet": _does("documents.spreadsheet", "facts", 120),
    "make_presentation": _does("documents.presentation", "facts", 120),
    "convert_to_pdf": _does("documents.to_pdf", "facts", 240),
    "edit_file": _does("documents.edit", "facts", 120, Risk.SENSITIVE),
    "edit_pdf": _does("documents.edit_pdf", "facts", 180),
    "journal": _does("project.journal", "none", 30),
    "what_changed": _looks("project.changes", 120),
    "check_websites": _looks("project.websites", 60),
    "mark_working": _does("project.mark", "none", 120),
    "restore_last_good": _does("project.restore", "none", 300, Risk.SENSITIVE),
    "record_serial": _does("serial.record", "none", 30),
    "read_serial": _looks("serial.read", 30),
    "stop_serial": _does("serial.stop", "none", 30),
    "calculate": _looks("engineering.calculate", 20),
    "formula": _looks("engineering.formula", 20),
    "engineering_table": _looks("engineering.table", 20),
    "check_3d_file": _looks("printing.check_model", 180),
    "analyse_data": _does("engineering.analyse", "none", 180),
    "workbench": _does("engineering.workbench", "none", 3600),
    "datasheet": _looks("procurement.datasheet", 180),
}

# Without a check so far. Each phase takes some out, and none may be added: tests/test_core.py
UNCHECKED = frozenset(n for n, c in CONTRACTS.items() if c.check == "none")


class NoContract(TypeError):
    """Somebody added a tool and did not say how risky it is and how to tell that it worked."""


def contract(tool: str) -> Contract:
    try:
        return CONTRACTS[tool]
    except KeyError:
        raise NoContract(f"{tool} has no contract in core/contracts.py") from None
