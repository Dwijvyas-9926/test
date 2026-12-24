"""Works inside any Windows program, including the user's own browser.

Windows describes every button, field and menu for screen readers. This reads the same description
and numbers what can be used, so the AI says "click 7" instead of guessing where to click.
"""

from __future__ import annotations

import contextlib
import queue
import re
import threading
import time
from collections.abc import Callable
from difflib import get_close_matches
from pathlib import Path
from typing import NamedTuple

from . import clips, reading, seeing, stopping, system
from .chats import Message, Piece, messages
from .reading import Found, View
from .steps import ADDRESS_BAR, Step, fitting, not_there, plain, wanted_name
from .system import ControlError
from .windows import IS_WINDOWS

USABLE = {
    "ButtonControl": "button", "SplitButtonControl": "button", "HyperlinkControl": "link",
    "EditControl": "field", "DocumentControl": "field", "ComboBoxControl": "field",
    "CheckBoxControl": "option", "RadioButtonControl": "option", "MenuItemControl": "menu",
    "TabItemControl": "tab", "ListItemControl": "item", "TreeItemControl": "item",
    "DataItemControl": "item", "SliderControl": "slider",
}
# These can run anything or hold every secret, so they stay in the user's own hands.
OFF_LIMITS = {
    "cmd", "powershell", "pwsh", "powershell_ise", "windowsterminal", "openconsole", "conhost",
    "wt", "regedit", "mmc", "taskmgr", "securityhealthui", "consent", "credentialuibroker",
    "wscript", "cscript", "bash", "wsl", "mintty", "keepass", "keepassxc", "1password",
    "bitwarden", "lastpass", "dashlane",
}
KEY_NAMES = {
    "ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift", "enter": "Enter",
    "return": "Enter", "tab": "Tab", "esc": "Esc", "escape": "Esc", "space": "Space",
    "backspace": "Back", "delete": "Del", "del": "Del", "home": "Home", "end": "End",
    "up": "Up", "down": "Down", "left": "Left", "right": "Right", "page up": "PageUp",
    "page down": "PageDown", "pageup": "PageUp", "pagedown": "PageDown",
} | {f"f{n}": f"F{n}" for n in range(1, 13)}
MAX_ITEMS = 90  # shown to the AI. The others are still found by name.
LOADING = 8.0  # seconds a page may take before it is described as it is

IMPORT_KEYS = {  # programs whose way to bring in a file is not Ctrl+O
    "bambu-studio": "ctrl+i", "orca-slicer": "ctrl+i", "orcaslicer": "ctrl+i",
    "prusa-slicer": "ctrl+i", "superslicer": "ctrl+i",
}
LINK = re.compile(r"\s*(?:https?://|www\.|[\w-]+(?:\.[\w-]+)+(?:/|\s*$))", re.I)
SAFE_FIELD = re.compile(r"search|find|address|url|filter|query|go to|look up", re.I)
# A click on the screen, never only a voice: this pays, sends, deletes, overwrites, installs, heats
# or prints.
_CARE = (r"pay|buy|purchase|order|checkout|check out|transfer|subscribe|donate|uninstall|format"
         r"|erase|send|submit|post|publish|delete|remove|discard|install|print|overwrite|replace"
         r"|don.?t save|book|reserve|deploy|heat|preheat|empty|upload")
_YES = (
    r"share|confirm|agree|accept|reset|update|upgrade|log ?out|sign ?out|block|unsubscribe|allow"
    r"|grant|enable|disable|yes|ok|okay|continue|proceed|apply|reply|call|invite|merge|commit"
    r"|clear|restart|shut down|turn off|join"
)


def needs_yes(label: str) -> bool:
    """Buttons that send, change or confirm something always need the user's yes."""
    return bool(re.search(rf"\b({_YES}|{_CARE})", label, re.I))


def looks_risky(label: str) -> bool:
    """For text read from the screen, where "Send" may have been read as "5end" or "Sencl"."""
    risky = [w for w in re.sub(r"[^a-z ]", " ", (_YES + "|" + _CARE).replace("|", " ")).split()
             if len(w) > 3]
    plain = re.sub(r"[^\w ]", " ", label.lower()).translate(str.maketrans("0158", "olsb"))
    words = plain.split() + plain.replace("cl", "d").split()
    return needs_yes(label) or any(get_close_matches(w, risky, 1, 0.74) for w in words)


def needs_care(label: str) -> bool:
    return bool(re.search(rf"\b({_CARE})", label, re.I))



def _inside(box, outer) -> bool:
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return (outer[0] <= x <= outer[2] and outer[1] <= y <= outer[3]
            and box[3] - box[1] >= (outer[3] - outer[1]) / 4)  # a big page can be one field


def key_string(keys: str) -> str:
    """'ctrl+shift+s' -> '{Ctrl}{Shift}s'. The Windows key is refused: it opens the Run box."""
    out = ""
    parts = [p.strip().lower() for p in keys.split("+")]
    for part in parts:
        if part in KEY_NAMES:
            out += "{" + KEY_NAMES[part] + "}"
        elif len(part) == 1 and part.isprintable() and part not in "{}()":
            out += part
        else:
            raise ControlError(f"I can't press {part!r}.")
    if len(parts) > 1 and any(p not in KEY_NAMES for p in parts[:-1]):
        raise ControlError("Give one shortcut at a time, like ctrl+s.")
    return out


def _value(control):
    """What a field holds, and the way to change it. None if a program has no such thing."""
    return control.GetPattern(10002)


def lasting_name(control, name: str) -> str:
    """What a row will still be called tomorrow: without its last message, time or size."""
    first = _first_text(control)
    return first if first and name.startswith(first) else name


def _first_text(control) -> str:
    """The first words inside a row of a list, which is the name in every chat program."""
    waiting, looked = [control], 0
    while waiting and looked < 40:
        looked, part = looked + 1, waiting.pop()
        try:
            name = " ".join((part.Name or "").split())
            if part.ControlTypeName == "TextControl" and re.search(r"[^\W\d_]{2}", name):
                return name
            waiting.extend(reversed(part.GetChildren()))
        except Exception:
            continue
    return ""


class Patience(NamedTuple):
    """What may come of a step."""
    most: float  # seconds until the window shows a reaction, if it does at all
    leaves: bool = False  # it leads to another page


class _Place:
    """Where one task is working, so tasks running side by side don't mix up their windows."""

    def __init__(self):
        self.window = None  # (handle, title, program)
        self.items: list[Found] = []
        self.view: View | None = None  # what the window showed last
        self.at = 0.0  # and when that was
        self.quiet = False  # leave the user's window in front
        self.borrowed = 0  # the window to give back when a step needed the front after all
        self.blind: set[int] = set()  # browser windows that do not tell what is on the page


class _Hands:
    """One thread that works in windows. Windows ties this interface to the thread using it. If a
    program hangs in the middle of a step, the thread is left behind and a new one takes over."""

    def __init__(self, desktop: Desktop):
        self.desktop, self.jobs = desktop, queue.Queue()
        self.over: threading.Event | None = None  # of the step that is running
        self.since = 0.0
        threading.Thread(target=self._loop, daemon=True, name="desktop").start()

    def stuck(self) -> bool:
        return bool((over := self.over) and over.is_set() and time.monotonic() - self.since > 2)

    def _loop(self) -> None:
        import uiautomation as ui

        ui.uiautomation._AutomationClient._instance = None  # belongs to the thread before
        here = self.desktop._here
        with ui.UIAutomationInitializerInThread():
            ui.SetGlobalSearchTimeout(2)
            while True:
                job, over, done, box, here.place = self.jobs.get()
                self.since, self.over = time.monotonic(), over
                with stopping.by(over):
                    try:
                        stopping.check()
                        box["result"] = job(ui)
                    except BaseException as error:
                        box["error"] = error
                if here.place.borrowed:
                    system.bring_forward(here.place.borrowed)
                    here.place.borrowed = 0
                self.over = None
                done.set()


def _of_place(name: str) -> property:
    return property(lambda self: getattr(self._place(), name),
                    lambda self, value: setattr(self._place(), name, value))


class Desktop:
    """Works in one window at a time, for one task at a time."""

    _window, _items, _view = _of_place("window"), _of_place("items"), _of_place("view")
    quiet, _borrowed = _of_place("quiet"), _of_place("borrowed")

    def __init__(self):
        self._here = threading.local()
        self._hands: _Hands | None = None
        self._lock = threading.Lock()
        self._places: dict[int, _Place] = {}
        self.owner: Callable[[], int] = lambda: 0  # the number of the task that is asking

    def _place(self) -> _Place:
        return getattr(self._here, "place", None) or self._places.setdefault(self.owner(), _Place())

    @contextlib.contextmanager
    def quietly(self):
        """Work behind the user's window for a while."""
        before, self.quiet = self.quiet, True
        try:
            yield
        finally:
            self.quiet = before

    def _call(self, job: Callable, most: float = 45):
        """Have a job done by the desktop thread. Stop does not wait for it."""
        if not IS_WINDOWS:
            raise ControlError("This only works on Windows.")
        stopping.check()
        with self._lock:
            if self._hands is None or self._hands.stuck():
                self._hands = _Hands(self)
            jobs = self._hands.jobs
        over, done, box, place = threading.Event(), threading.Event(), {}, self._place()
        jobs.put((job, over, done, box, place))
        end = time.monotonic() + most
        while not done.wait(stopping.LOOK):
            if stopping.asked() or time.monotonic() > end:
                over.set()
                stopping.check()
                raise ControlError(self._no_answer(place))
        error = box.get("error")
        if isinstance(error, (ControlError, stopping.Stopped)):
            raise error
        if error:
            if place.window and system.not_answering(place.window[0]):
                raise ControlError(self._no_answer(place)) from error
            raise ControlError(f"That did not work: {error}") from error
        return box["result"]

    @staticmethod
    def _no_answer(place: _Place) -> str:
        return f"{place.window[1] if place.window else 'That program'} is not responding right now."

    def chosen(self) -> tuple[int, str, str] | None:
        """The window this task works in, if it is still there."""
        return self._window if self._window and system.exists(self._window[0]) else None

    def find(self, name: str) -> tuple[int, str, str]:
        """The open window with this name, if Benchmate may work in it."""
        return self.find_exactly(system.find_window(name))

    def use(self, window: tuple[int, str, str], look: bool = True) -> str:
        self._window = window

        def job(ui):
            if self.quiet:
                system.show_behind(window[0])
            else:
                system.bring_forward(window[0])
            return self._describe(ui, self._arrive(ui)) if look else ""
        return self._call(job)

    def read(self) -> str:
        return self._call(lambda ui: self._describe(ui, self._arrive(ui)))

    def peek(self, handle: int) -> str | None:
        """What a window says, without bringing it to the front. None if it was closed."""
        def job(ui):
            if not system.exists(handle):
                return None
            self._window = (handle, "", "")
            if system.minimised(handle):
                return ""
            view = self._see(ui)
            words = [view.title, *(i.label + i.says() for i in view.items),
                     *(t for t, _ in view.texts)]
            if len(" ".join(words)) < 400:  # it draws its own window, so read the picture
                with contextlib.suppress(ImportError, OSError, ControlError):
                    seen = [text for text, _ in seeing.read(seeing.window(handle))]
                    if not seen:  # a browser stops drawing a window that is fully covered
                        return ""
                    words += seen
            return "\n".join(words)
        return self._call(job)

    def items(self) -> list[Found]:
        return list(self._items)

    def everything(self) -> list[Found]:
        """Also what is scrolled away."""
        self._call(self._deeper)
        return self._items

    def address(self) -> str:
        """Of the page, if this is a browser."""
        return self._view.address if self._view else ""

    def label(self, number: int) -> dict:
        found = self.numbered(number)
        return {"kind": found.kind, "label": found.label}

    def numbered(self, number: int) -> Found:
        if not 1 <= number <= len(self._items):
            raise ControlError(f"There is no item {number}. Look at the window again.")
        return self._items[number - 1]

    # One step each. They come back as soon as the window has reacted, not after a fixed time.
    # look=False: nobody needs to know what the window shows now.

    def click(self, number: int, look: bool = True) -> str:
        found = self.numbered(number)
        return self._after(lambda ui: self._click(ui, found), look)

    def type(self, number: int, text: str, enter: bool, look: bool = True) -> str:
        found = self.numbered(number)
        return self._after(lambda ui: self._type(ui, found, text, enter), look)

    def press(self, keys: str, look: bool = True) -> str:
        key_string(keys)
        return self._after(lambda ui: self._press(ui, keys), look)

    def scroll(self, down: bool, look: bool = True) -> str:
        return self._after(lambda ui: self._scroll(ui, down), look)

    def _after(self, act: Callable, look: bool) -> str:
        def job(ui):
            if not look:
                act(ui)
                return ""
            before = self._before(ui)
            return self._describe(ui, self._settle(ui, before, act(ui)))
        return self._call(job)

    # Several steps, from the AI or something it learnt

    def target(self, step: Step, patience: float = 5) -> Found | None:
        """What a step means. Something named may still have to appear, such as the next page."""
        if step.kind in ("press", "scroll", "wait"):
            return None
        if step.number and step.number <= len(self._items):
            return self._items[step.number - 1]
        field = step.kind == "type"
        if not step.what:
            return None
        begin = time.monotonic()
        end = begin + patience
        while True:
            try:
                found = self._items[self.named(step.what, field, time.monotonic() < end) - 1]
                # The search box of a page that is still loading, not the bar of the browser
                early = time.monotonic() < begin + 2 and not re.search(
                    r"address|url", step.what, re.I) and not LINK.match(step.text or "")
                if not (field and early and ADDRESS_BAR.search(plain(found.label))):
                    return found
            except ControlError as error:
                if isinstance(error, system.Several) or time.monotonic() > end:
                    raise
            stopping.sleep(0.1)
            self._call(lambda ui: self._see(ui))

    def do(self, step: Step, found: Found | None) -> None:
        """Carry out one step and wait until the window has reacted to it."""
        def job(ui):
            if step.kind == "wait":
                return self._wait(ui, step)
            before = self._before(ui)
            if step.kind == "press":
                patience = self._press(ui, step.what)
            elif step.kind == "scroll":
                for _ in range(step.times):
                    patience = self._scroll(ui, step.what != "up")
            elif step.kind == "type" and found is None:
                patience = self._type_here(ui, step.text, step.enter)
            elif step.kind == "type":
                patience = self._type(ui, found, step.text, step.enter)
            else:
                patience = self._click(ui, found, step.kind)
            self._settle(ui, before, patience)
        self._call(job, 90)

    def shown(self) -> str:
        """What the window shows after the last step, without looking again."""
        return self._call(lambda ui: self._describe(ui, self._view or self._see(ui)))

    def _wait(self, ui, step: Step) -> None:
        if not step.what:
            stopping.sleep(step.times)
            self._arrive(ui)
            return
        wanted, end = plain(step.what), time.monotonic() + 40
        while time.monotonic() < end:
            view = self._see(ui)
            if any(wanted in plain(t) for t in (
                    view.title, *(i.label for i in view.items), *(t for t, _ in view.texts))):
                return
            stopping.sleep(0.2)
        raise ControlError(f'"{step.what}" did not appear.')

    def use_front(self, look: bool = True) -> str:
        """Choose whichever program the user has in front, leaving Benchmate's own window out."""
        everything = system.windows_open()
        if not everything:
            raise ControlError("No window is open.")
        self.use(self.find_exactly(everything[0]), look)
        return everything[0][1]

    def find_exactly(self, window: tuple[int, str, str]) -> tuple[int, str, str]:
        if window[2].lower().removesuffix(".exe") in OFF_LIMITS:
            raise ControlError(f"{window[1]} is off-limits for me. Please do that yourself.")
        return window

    def named(self, label: str, field: bool = False, quick: bool = False) -> int:
        """The number of the item that a spoken label such as "save" or "file menu" means.

        field: something to write in. quick: only what is known already, without looking further.
        """
        title = self._window[1] if self._window else ""
        best, score = fitting(label, self._items, field, title)
        if score < 0.75 and not quick:
            for look in (self._deeper, self._look):  # scrolled away, or only a picture
                if any(i.kind == "seen" for i in self._items):
                    break
                if self._call(look):
                    best, score = fitting(label, self._items, field, title)
                    if score >= 0.75:
                        break
        if score < 0.75:
            raise ControlError(not_there(label, self._items, field, "in this window"))
        labels = {n: self._items[n - 1].label for n in best}
        if score in (1.5, 2) and len({plain(t) for t in labels.values()}) > 1:
            # A row such as "Ravi, see you, 9:10" is called Ravi, and nothing else is.
            wanted = wanted_name(label)
            whole = [n for n in best if self._items[n - 1].kind == "item" and plain(self._call(
                lambda ui, n=n: self._first_text(ui, self._items[n - 1]))) == wanted]
            if whole:
                return whole[0]
            raise system.Several(label, [
                (t, self._items[n - 1].kind) for n, t in labels.items()])
        return best[0]

    def open_file(self, window: tuple[int, str, str], file: Path, keys: str) -> str:
        """Bring a file into a running program through its own Open or Import dialog."""
        self._window = self.find_exactly(window)

        def job(ui):
            self._front(ui)
            if system.waits_for_answer(window[0]):
                raise system.NeedsYou(
                    f"{window[1]} is waiting for an answer in one of its own windows, such as a "
                    f"first-time setup. Finish that, then ask me again to load {file.name}.")
            stopping.check()
            ui.SendKeys(key_string(keys), waitTime=0)
            dialog, name = self._file_dialog(ui)
            _value(name).SetValue(str(file), waitTime=0)
            stopping.check()
            name.SendKeys("{Enter}", waitTime=0)
            end = time.monotonic() + 12
            while system.exists(dialog):
                if time.monotonic() > end:
                    raise ControlError(f"{window[1]} did not accept {file.name}.")
                stopping.sleep(0.05)
            for _ in range(10):
                stopping.sleep(0.1)
                if not system.exists(window[0]):
                    raise system.NeedsYou(f"{window[1]} closed itself while loading {file.name}.")
            return f"Loaded {file.name} into {window[1]}."
        return self._call(job)

    def save_as(self, window: tuple[int, str, str], file: Path, keys: str) -> str:
        """Save what a program has open under a new name, and look whether the file is there."""
        self._window = self.find_exactly(window)

        def job(ui):
            self._front(ui)
            stopping.check()
            ui.SendKeys(key_string(keys), waitTime=0)
            dialog, name = self._file_dialog(ui, ("1001",))
            # A save window ignores a name that was not typed or pasted, and keeps its own.
            self._paste(ui, name, str(file))
            stopping.check()
            name.SendKeys("{Enter}", waitTime=0)
            for turn in range(200):
                if file.exists():
                    return f"Saved {file}"
                if turn == 50 and system.exists(dialog) and (
                        save := self._reader(ui).find(dialog, "1", reading.BUTTON)):
                    save.Click(simulateMove=False, waitTime=0)
                stopping.sleep(0.05)
            if system.exists(dialog):
                ui.SendKeys("{Esc}", waitTime=0)
            raise ControlError(f"{window[1]} did not save {file.name}.")
        return self._call(job)

    def _file_dialog(self, ui, ids=("1148",)) -> tuple[int, object]:
        """The Open dialog and its file name box. Other dialogs, such as a welcome wizard, are of
        the same kind, so the box is what tells them apart."""
        end, reader = time.monotonic() + 10, self._reader(ui)
        while time.monotonic() < end:
            for other in reading.popups(self._window[0]):
                for name in ids:
                    if box := reader.find(other, name, reading.EDIT):
                        return other, box
            stopping.sleep(0.05)
        raise ControlError("I did not see its file window.")

    # Messages, in WhatsApp or any chat program built the same way

    # exact: the user has said which one, as (name, what tells it apart). Without it, a name that
    # fits more than one chat raises Several, so that nobody gets a message meant for another.

    def open_chat(self, window: tuple[int, str, str], person: str,
                  exact: tuple[str, str] | None = None) -> str:
        """Find a chat by the person's name and open it. Returns the name on top of the chat."""
        self._window = window

        return self._call(lambda ui: self._search_chat(ui, person, exact))

    def _search_chat(self, ui, person: str, exact: tuple[str, str] | None = None) -> str:
        self._front(ui)
        box = self._field(ui, r"search")
        self._paste(ui, self._control(ui, box), person)
        rows = self._one_chat(self._found_chats(ui, person), person, exact)
        if rows:
            self._activate(ui, rows[0])
        elif exact:
            raise system.Gone(f"I no longer see the chat with {person}, so nothing was sent.")
        else:
            stopping.check()
            self._control(ui, box).SendKeys("{Enter}", waitTime=0)
        return self._chat_title(ui, person, 5, bool(exact))

    def _found_chats(self, ui, person: str) -> list[tuple[str, str, Found]]:
        """The rows once the search is over. They come in one by one, and a second Ravi that comes
        last must not be missed, so the list has to stay the same for a while."""
        rows, names, still, end = [], None, 0.0, time.monotonic() + 4
        while time.monotonic() < end:
            stopping.sleep(0.12)
            rows = self._chat_rows(ui, person)
            if (now := [r[:2] for r in rows]) != names:
                names, still = now, time.monotonic()
            elif time.monotonic() - still > (0.7 if rows else 1.5):
                break
        return rows

    def _chat_rows(self, ui, person: str) -> list[tuple[str, str, Found]]:
        """Rows in the list of chats that can be this person: name, the rest of the row, itself."""
        wanted, found = plain(person), []
        for item in self._see(ui).items:
            if item.kind not in ("item", "button", "link") or (
                    wanted.replace(" ", "") not in plain(item.label).replace(" ", "")):
                continue
            label, name = item.label, self._first_text(ui, item)
            if not name or f" {wanted} " not in f" {plain(name)} ":
                if not f"{plain(label)} ".startswith(f"{wanted} "):
                    continue
                name = label  # the row is one text, with the name in front
            detail = label[len(name):] if label.startswith(name) else label
            found.append((name[:60], " ".join(detail.split())[:80], item))
        return found

    def _first_text(self, ui, row: Found) -> str:
        try:
            return self._reader(ui).first_text(row)
        except Exception:  # the list was just drawn again
            return ""

    @staticmethod
    def _one_chat(rows: list, person: str, exact: tuple[str, str] | None) -> list:
        """The rows of the chat that is meant. Raises Several if the user has to say which."""
        if exact:
            same = [r for r in rows if plain(r[0]) == plain(exact[0])]
            return [r[2] for r in sorted(same, key=lambda r: r[1] != exact[1])]
        different = {plain(r[0]): r for r in reversed(rows)}
        wanted = plain(person)
        # "Mum" is Mum, also with a group called "For Mum". But "Ravi" can also be Ravi Kumar.
        if wanted in different and (" " in wanted or not any(
                re.match(rf"{re.escape(wanted)}\s+\w", r[0].lower()) for r in rows)):
            return [different[wanted][2]]
        if len(different) > 1:
            keep = [r for r in rows if different[plain(r[0])] is r]
            raise system.Several(person, [(r[0], r[1]) for r in keep])
        return [r[2] for r in rows]

    def read_chat(self, window: tuple[int, str, str], person: str,
                  exact: tuple[str, str] | None = None) -> tuple[str, list[Message]]:
        """The name on top of the chat and the messages in it. Stays behind when quiet."""
        self._window = window

        def job(ui):
            if self.quiet:
                system.show_behind(window[0])
            title = self._chat_from_behind(ui, person, exact)
            found = self._messages(ui, title)
            received = [m for m in found if not m.mine]
            if received and received[-1].cut:
                more = [i for i in self._see(ui).items if re.fullmatch(
                    r"(read|show) more", i.label, re.I)]
                if more:
                    before = self._view.mark()
                    self._activate(ui, more[-1])
                    self._settle(ui, before, Patience(1.5))
                    found = self._messages(ui, title)
            return title, found
        return self._call(job)

    def _chat_from_behind(self, ui, person: str, exact: tuple[str, str] | None) -> str:
        """Open the chat without coming to the front, if the program allows it."""
        rows = self._one_chat(self._chat_rows(ui, person), person, exact)
        with contextlib.suppress(ControlError):
            return self._chat_title(ui, person, 0, bool(exact))
        if not rows:  # not in the list on screen, so search without taking the keyboard
            seen = []
            with contextlib.suppress(Exception), self._unseen():
                box = self._control(ui, self._field(ui, r"search", 0))
                _value(box).SetValue(person, waitTime=0)
                seen = self._found_chats(ui, person)
            rows = self._one_chat(seen, person, exact)
        for row in rows[:1]:
            box = row.box
            for way in (lambda: self._invoke(ui, row), lambda: system.click_behind(
                    self._window[0], (box[0] + box[2]) // 2, (box[1] + box[3]) // 2)):
                with self._unseen():
                    way()
                    with contextlib.suppress(ControlError):
                        return self._chat_title(ui, person, 2, bool(exact))
        return self._search_chat(ui, person, exact)

    def _messages(self, ui, title: str) -> list[Message]:
        field = self._field(ui, r"^type |message").box
        root = self._reader(ui).tree(self._window[0])
        left, top, right, bottom = root.box
        edge, ceiling = field[0] - (right - left) * 0.12, top + (bottom - top) * 0.08
        pieces, waiting = [], [root]
        while waiting:  # in reading order
            part = waiting.pop()
            name, area, kind = part.name, part.box, part.kind
            if area[2] <= edge or name.lower().startswith("quoted message"):
                continue
            if kind == reading.EDIT and area[1] >= field[1] - 4:
                continue  # the message box, with what the user is writing
            below = area[1] >= field[1] - 4 and not part.hidden
            if area[0] >= edge and area[3] > ceiling and name.strip() and not below:
                sort = {reading.TEXT: "text", reading.IMAGE: "picture",
                        reading.BUTTON: "button"}.get(kind, "")
                if name.strip().endswith(":") and sort != "text" and len(name) < 62:
                    sort = "label"
                if sort and plain(name) != plain(title):
                    pieces.append(Piece(sort, name, area[0], area[2], area[1]))
            waiting.extend(reversed(part.children()))
        return messages(pieces, int(edge), right)

    def put_text(self, window: tuple[int, str, str], text: str) -> str:
        """Add text to the message box of a window and stop there. It is never sent."""
        self._window = window

        def job(ui):
            if self.quiet:
                system.show_behind(window[0])
            field = self._control(ui, self._writing_place(ui))
            pattern = _value(field)
            before = (pattern.Value or "").strip() if pattern else ""
            if plain(before) in ("", plain(field.Name or "")):
                before = ""  # only the grey hint
            wanted = " ".join(text.split())

            def there(most: float) -> bool:
                return self._until(lambda: wanted in " ".join((pattern.Value or "").split()), most)
            if pattern and not pattern.IsReadOnly and not before:
                with self._unseen():
                    stopping.check()
                    pattern.SetValue(text, waitTime=0)
                    if there(0.6):
                        return f"Put it in {window[1]}. It is not sent."
            # Something is written there already, or it only accepts pasting.
            self._front(ui)
            self._focus(field)
            stopping.check()
            with clips.borrowed(text):
                field.SendKeys("{Ctrl}{End}" + ("{Shift}{Enter}" if before else "") + "{Ctrl}v",
                               waitTime=0.3)
                if pattern and not there(1):
                    raise ControlError(f"{window[1]} did not take the text.")
            return f"Put it in {window[1]}. It is not sent."
        return self._call(job)

    @staticmethod
    def _until(true: Callable[[], bool], most: float) -> bool:
        end = time.monotonic() + most
        while not true():
            if time.monotonic() > end:
                return False
            stopping.sleep(0.05)
        return True

    def _writing_place(self, ui) -> Found:
        end = time.monotonic() + 4
        while time.monotonic() < end:
            fields = [i for i in self._see(ui).items if i.kind == "field"
                      and not SAFE_FIELD.search(i.label)]
            likely = [i for i in fields if re.search(
                r"message|prompt|write|ask|reply|chat|type|text editor", i.label, re.I)]
            if fields:
                return (likely or fields)[-1]
            stopping.sleep(0.1)
        raise ControlError("I could not find a place to write in that window.")

    def send_chat(self, title: str, text: str, files: list[Path] | None = None) -> None:
        def job(ui):
            self._front(ui)
            if self._chat_title(ui, title) != title:
                raise ControlError("The chat changed in the meantime, so nothing was sent.")
            if text:
                box = self._control(ui, self._field(ui, r"^type |message"))
                self._paste(ui, box, text)
                stopping.check()
                box.SendKeys("{Enter}", waitTime=0)
                pattern, wanted = _value(box), " ".join(text.split())
                if pattern and not self._until(lambda: " ".join(
                        (pattern.Value or "").split()) != wanted, 4):
                    raise ControlError("The message is written but was not sent. Please look.")
                stopping.sleep(0.2)
            if files:
                box = self._control(ui, self._field(ui, r"^type |message"))
                stopping.check()
                with clips.borrowed():
                    system.copy_files(files)
                    self._focus(box)
                    box.SendKeys("{Ctrl}v", waitTime=0.3)
                    self._send_attached(ui, len(files))
        self._call(job, 60)

    def _send_attached(self, ui, count: int) -> None:
        """Pasted files open a preview with its own Send button. Wait for it, then press it."""
        end = time.monotonic() + 12

        def buttons() -> list[Found]:
            return [i for i in self._see(ui).items if i.kind == "button"
                    and re.match(r"send\b", i.label, re.I)]
        while time.monotonic() < end:
            if there := buttons():
                stopping.check()
                self._activate(ui, there[-1])
                self._until(lambda: len(buttons()) < len(there), 3)
                return
            stopping.sleep(0.15)
        raise ControlError(f"The {count} file(s) did not attach, so they were not sent.")

    def wait_for_field(self, window: tuple[int, str, str], label: str, most: float = 30) -> None:
        """A program that was just started can be used from here on."""
        self._window = window
        self._call(lambda ui: self._field(ui, label, most), most + 5)

    def _field(self, ui, label: str, most: float = 4) -> Found:
        """most: seconds to wait for it, in a program that is still loading."""
        end = time.monotonic() + most
        while True:
            fields = [i for i in self._see(ui).items if i.kind == "field"
                      and re.search(label, i.label, re.I)]
            if fields:
                # The message box is the last one on the screen, below any search box.
                return max(fields, key=lambda i: i.box[1]) if "message" in label else fields[0]
            if time.monotonic() > end:
                raise ControlError(
                    "I could not find where to type. Is it signed in and fully loaded?")
            stopping.sleep(0.1)

    def _paste(self, ui, control, text: str) -> None:
        """Replace what is in a field, the way a person would."""
        stopping.check()
        with clips.borrowed(text):
            self._focus(control)
            control.SendKeys("{Ctrl}a{Ctrl}v", waitTime=0.05)
            pattern, wanted = _value(control), " ".join(text.split())
            # The old clipboard may only come back when the program has taken this one.
            if not pattern or not self._until(lambda: " ".join(
                    (pattern.Value or "").split()) == wanted, 0.6):
                stopping.sleep(0.25)

    def _chat_title(self, ui, person: str, most: float = 4, exact: bool = False) -> str:
        """The name shown above the open conversation. A message is never sent without it."""
        wanted, end = f" {plain(person)} ", time.monotonic() + most
        while True:
            box = self._field(ui, r"^type |message", most).box
            root = self._reader(ui).tree(self._window[0])
            left, top, right, bottom = root.box
            waiting, at = [root], 0
            while at < len(waiting):
                part, at = waiting[at], at + 1
                area, name = part.box, " ".join(part.name.split())
                above = area[1] < top + (bottom - top) * 0.3 and area[3] < box[1]
                beside = area[0] >= box[0] - (right - left) * 0.12
                # A comma means the list of people in a group, which is not this person's chat.
                if (name and len(name) < 60 and "," not in name and above and beside
                        and (wanted == f" {plain(name)} " if exact
                             else wanted in f" {plain(name)} ")):
                    return name
                waiting.extend(part.children())
            if time.monotonic() > end:
                raise ControlError(
                    f"I could not find a chat with {person}, so nothing was sent.")
            stopping.sleep(0.1)

    def write_here(self, text: str) -> None:
        """Dictation: put text wherever the user's cursor is."""
        def job(ui):
            target = ui.GetFocusedControl()
            if target is not None and target.ControlTypeName == "EditControl" and target.IsPassword:
                raise ControlError("I won't type into a password field.")
            with clips.borrowed(text):
                ui.SendKeys("{Ctrl}v", waitTime=0.3)
        self._call(job)

    # Inside the desktop thread

    def _reader(self, ui) -> reading.Reader:
        if not hasattr(self._here, "reader"):
            self._here.reader = reading.Reader(ui)
        return self._here.reader

    def _control(self, ui, found: Found):
        return self._reader(ui).control(found)

    def _see(self, ui, hidden: bool = False) -> View:
        """What the window shows right now."""
        if self._window is None:
            raise ControlError("No program is chosen yet. Use use_app first.")
        handle, _, program = self._window
        stopping.check()
        if not system.exists(handle):
            raise ControlError("That window was closed.")
        if system.not_answering(handle):
            raise ControlError(self._no_answer(self._place()))
        place, end = self._place(), time.monotonic() + 1.5
        while True:
            try:
                place.view = self._reader(ui).view(handle, program, hidden)
                break
            except Exception as error:  # a page that is just being replaced by another
                if not _gone(error) or time.monotonic() > end:
                    raise
                stopping.sleep(0.05)
        place.items, place.at = place.view.items, time.monotonic()
        return place.view

    def _before(self, ui) -> View:
        """What it shows before a step, to know when it has reacted."""
        place = self._place()
        fresh = place.view and time.monotonic() - place.at < 0.4
        return place.view if fresh else self._see(ui)

    def _coming(self, view: View) -> bool:
        """Whether a page should show up in this browser window any moment."""
        return view.empty() and self._window[0] not in self._place().blind

    def _arrive(self, ui) -> View:
        """A window that just opened, or a browser with a page that is still on its way."""
        begin, last = time.monotonic(), 0
        while True:
            view = self._see(ui)
            mark, waited = view.mark(), time.monotonic() - begin
            coming = self._coming(view)
            full = not coming and len(view.items) + len(view.texts) > 3
            if full and (mark == last or not self._in_browser()):
                return view
            if waited > (5 if coming else 0.6):
                if coming:
                    self._place().blind.add(self._window[0])
                return view
            last = mark
            stopping.sleep(0.06)

    def _settle(self, ui, before: View, patience: Patience) -> View:
        """Look until the window has reacted and stands still again."""
        begin, last, changed = time.monotonic(), 0, False
        mark_before, most = before.mark(), patience.most
        while True:
            stopping.sleep(0.04)
            view = self._see(ui)
            mark, waited = view.mark(), time.monotonic() - begin
            changed = changed or mark != mark_before
            coming = self._coming(view) or (
                patience.leaves and waited < most
                and (view.title, view.address) == (before.title, before.address))
            if changed and mark == last and not coming:
                return view
            # A page that never stands still, such as one with a clock, has to do as it is.
            if waited > (LOADING if coming else most + 1.5 if changed else most):
                return view
            last = mark

    def _in_browser(self) -> bool:
        return self._window[2].lower().removesuffix(".exe") in reading.BROWSERS

    def _point(self, ui, box, use) -> None:
        """The mouse goes to the middle of something. Benchmate's own small bar moves away."""
        self._front(ui)
        x, y = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
        system.make_way(x, y)
        use(x, y) if use is ui.SetCursorPos else use(x, y, waitTime=0)

    def _front(self, ui) -> None:
        handle, front = self._window[0], system.in_front()
        if front == handle and not system.minimised(handle):
            return
        if not system.exists(handle):
            raise ControlError("That window was closed.")
        if self.quiet and not self._borrowed:
            # This step cannot be done from behind. Wait until the user's hands are still.
            end = time.monotonic() + 15
            while system.idle_seconds() < 1.5 and time.monotonic() < end:
                stopping.sleep(0.1)
            self._borrowed = system.in_front()
        system.bring_forward(handle)
        front = system.in_front()
        if front != handle and system.process_of(front) != system.process_of(handle):
            raise ControlError("Another window came in front, so I stopped.")

    def _deeper(self, ui) -> int:
        """Also what is scrolled away. Using it brings it into view."""
        before = len(self._items)
        view = self._see(ui, True)
        return len(view.items) - before

    def _look(self, ui=None) -> int:
        """Add the text that is visible in the window, for programs that hide their controls."""
        self._front(ui)
        known = {plain(i.label) for i in self._items}
        try:
            lines = seeing.screen(system.area_of(self._window[0]))
        except (ImportError, OSError, ControlError):
            return 0
        # What is written in a field, like a name being searched for, is not a thing to click
        fields = [i.box for i in self._items if i.kind == "field" and i.box]
        found = [Found("seen", text[:80], place) for text, place in lines
                 if plain(text) and plain(text) not in known
                 and not any(_inside(place, box) for box in fields)]
        self._items = self._items + found[:120]
        return len(found)

    # The steps themselves. Each returns how long the window may take to show a reaction.

    def _patience(self, found: Found | None = None, enter: bool = False) -> Patience:
        if self._in_browser():
            here = self._view.address.split("#")[0] if self._view else ""
            if found and found.goes.startswith("http") and found.goes.split("#")[0] != here:
                return Patience(5, True)
            return Patience(4 if enter else 1.2)
        return Patience(1.5 if enter or found and found.kind == "menu" else 0.7)

    def _click(self, ui, found: Found, how: str = "click") -> Patience:
        found = self._now(ui, found)
        stopping.check()
        if how == "click":
            try:
                self._activate(ui, found)
            except Exception as error:
                if not _gone(error):
                    raise
                found = self._again(ui, found)
                try:
                    self._activate(ui, found)
                except Exception as again:  # it is there, but cannot be used directly
                    if not _gone(again):
                        raise
                    self._point(ui, found.box, ui.Click)
        else:
            self._front(ui)
            box = self._in_sight(ui, found).box
            self._point(ui, box, ui.RightClick if how == "right" else ui.Click)
            if how == "double":
                self._point(ui, box, ui.Click)
        return self._patience(found, how == "double")

    def _type(self, ui, found: Found, text: str, enter: bool) -> Patience:
        found = self._now(ui, found)
        try:
            self._fill(ui, found, text)
        except Exception as error:
            if not _gone(error):
                raise
            found = self._again(ui, found)  # pages are often built twice
            self._fill(ui, found, text)
        if enter:
            stopping.check()
            self._front(ui)
            if found.kind != "seen":
                self._focus(self._control(ui, found))
            ui.SendKeys("{Enter}", waitTime=0)
        return self._patience(None, enter)

    def _focus(self, control) -> None:
        """Put the cursor in a field. A page takes a moment for that, and keys that are sent in the
        meantime go nowhere."""
        for _ in range(2):
            if control.HasKeyboardFocus:
                return
            control.SetFocus()
            if self._until(lambda: control.HasKeyboardFocus, 0.25):
                return

    def _fill(self, ui, found: Found, text: str) -> None:
        if found.kind == "password":
            raise ControlError("Passwords are for you to type.")
        stopping.check()
        if found.kind == "seen":
            self._activate(ui, found)
            stopping.sleep(0.15)
            self._type_here(ui, text, False)
            return
        control = self._control(ui, found)
        if control.IsPassword:
            raise ControlError("Passwords are for you to type.")
        if not self.quiet:
            self._front(ui)
            self._focus(control)
        pattern, wanted = control.GetPattern(ui.PatternId.ValuePattern), " ".join(text.split())
        direct = pattern and not pattern.IsReadOnly
        if direct:
            pattern.SetValue(text, waitTime=0)
        done = direct and self._until(
            lambda: " ".join((pattern.Value or "").split()) == wanted, 0.25)
        if not done:  # many programs ignore the direct way, so paste as a person would
            if self.quiet:
                self._front(ui)
            self._paste(ui, control, text)

    def _type_here(self, ui, text: str, enter: bool) -> Patience:
        """Where the cursor is."""
        self._front(ui)
        control = ui.GetFocusedControl()
        if control is not None and control.ControlType == reading.EDIT and control.IsPassword:
            raise ControlError("Passwords are for you to type.")
        stopping.check()
        with clips.borrowed(text):
            ui.SendKeys("{Ctrl}v", waitTime=0.3)
        if enter:
            stopping.check()
            ui.SendKeys("{Enter}", waitTime=0)
        return self._patience(enter=enter)

    def _press(self, ui, keys: str) -> Patience:
        self._front(ui)
        stopping.check()
        ui.SendKeys(key_string(keys), waitTime=0)
        return self._patience(enter="enter" in keys.lower())

    def _scroll(self, ui, down: bool) -> Patience:
        self._front(ui)
        left, top, right, bottom = (
            self._view and self._view.page or system.area_of(self._window[0]))
        mouse = ui.GetCursorPos()
        stopping.check()
        self._point(ui, (left, top, right, bottom), ui.SetCursorPos)
        (ui.WheelDown if down else ui.WheelUp)(wheelTimes=6, interval=0.01, waitTime=0.05)
        ui.SetCursorPos(*mouse)
        return Patience(0.6)

    def _activate(self, ui, found: Found) -> None:
        if found.kind == "seen":  # text that was read from the screen
            self._point(ui, found.box, ui.Click)
        elif not self._invoke(ui, found):
            self._front(ui)
            self._point(ui, self._in_sight(ui, found).box, ui.Click)

    def _in_sight(self, ui, found: Found) -> Found:
        """Scroll until it can be seen, if it is not."""
        if found.kind == "seen":
            return found
        control = self._control(ui, found)
        if control.IsOffscreen and (pattern := control.GetPattern(ui.PatternId.ScrollItemPattern)):
            pattern.ScrollIntoView(waitTime=0)
            stopping.sleep(0.2)
        area = control.BoundingRectangle
        return Found(found.kind, found.label, (area.left, area.top, area.right, area.bottom),
                     found.element)

    def _invoke(self, ui, found: Found) -> bool:
        """Use a control directly, which also works in a window that is behind others."""
        ids, control = ui.PatternId, self._control(ui, found)
        ways = [
            (ids.InvokePattern, "Invoke"), (ids.TogglePattern, "Toggle"),
            (ids.SelectionItemPattern, "Select"), (ids.ExpandCollapsePattern, "Expand"),
        ]
        if found.kind == "field":
            ways = []  # a click puts the cursor there
        if self._window[2].lower() == "explorer.exe" and found.kind == "item":
            ways.insert(0, ways.pop(2))  # there Invoke opens the file, while a click selects it
        for pattern, action in ways:
            way = control.GetPattern(pattern)
            if way:
                with self._unseen():
                    stopping.check()
                    getattr(way, action)(waitTime=0)
                    return True
        return False

    def _now(self, ui, found: Found) -> Found:
        """The window may have changed while the user was deciding. Never act on something else."""
        if found.kind == "seen":
            before, self._items = found.box, [i for i in self._items if i.kind != "seen"]
            self._look(ui)
            for now in self._items:
                if now.kind == "seen" and now.label == found.label and _near(now.box, before):
                    return now
            raise ControlError("The window changed in the meantime. Look at it again.")
        return found if self._reader(ui).same(found) else self._again(ui, found)

    def _again(self, ui, found: Found) -> Found:
        """The same thing after the window was drawn anew."""
        for hidden in (False, True):
            same = [i for i in self._see(ui, hidden).items
                    if (i.kind, i.label) == (found.kind, found.label)]
            close = [i for i in same if _near(i.box, found.box)]
            if len(same) == 1 or close:
                return (close or same)[0]
        raise ControlError("The window changed in the meantime. Look at it again.")

    @contextlib.contextmanager
    def _unseen(self):
        """Some programs, browsers above all, come forward when they are used from behind.
        Do it in a pause of the user's typing, and give the front back at once."""
        front, target = system.in_front(), self._window[0]
        if not self.quiet or self._borrowed or front == target:
            yield
            return
        end = time.monotonic() + 5
        while system.idle_seconds() < 0.6 and time.monotonic() < end:
            stopping.sleep(0.1)
        over = threading.Event()

        def keep():
            while not over.wait(0.01):
                if system.in_front() == target:
                    system.bring_forward(front, 0.01)  # and at once again if it did not work
        guard = threading.Thread(target=keep, daemon=True, name="front")
        guard.start()
        try:
            yield
            stopping.sleep(0.3)
        finally:
            over.set()
            guard.join()

    def _describe(self, ui, view: View) -> str:
        items = [i for i in view.items if not i.minor]
        if len(items) < 6 and sum(len(t) for t, _ in view.texts) < 200:
            self._look(ui)
            items = [i for i in self._items if not i.minor]
        numbers = {id(i): n for n, i in enumerate(self._items, 1)}
        numbered = "\n".join(
            f"{numbers[id(i)]}. {'text' if i.kind == 'seen' else i.kind}: {i.label}{i.says()}"
            for i in items[:MAX_ITEMS])
        if len(items) > MAX_ITEMS:
            numbered += f"\n... and {len(items) - MAX_ITEMS} more, which can be used by name"
        # A button's own words are listed already
        known = {plain(i.label) for i in items}
        text = "\n".join(t for t, _ in view.texts if plain(t) not in known)
        text = re.sub(r"(.+)(\n\1)+", r"\1", text)[:2500]
        where = f"\nPAGE: {view.address[:200]}" if view.address else ""
        return (f"WINDOW: {view.title}{where}\n\nCAN USE:\n{numbered or 'nothing found'}\n\n"
                f"TEXT:\n{text}")


def _gone(error: Exception) -> bool:
    """Whether Windows says that the thing is not there any more."""
    return getattr(error, "hresult", 0) == -2147220991 or (
        bool(error.args) and error.args[0] == -2147220991)


def _near(one: tuple, other: tuple) -> bool:
    return max(abs(a - b) for a, b in zip(one, other, strict=True)) < 12
