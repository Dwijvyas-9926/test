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
from difflib import SequenceMatcher, get_close_matches
from pathlib import Path

from . import clips, seeing, system
from .chats import Message, Piece, messages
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
MAX_ITEMS, MAX_SECONDS = 90, 4.0

IMPORT_KEYS = {  # programs whose way to bring in a file is not Ctrl+O
    "bambu-studio": "ctrl+i", "orca-slicer": "ctrl+i", "orcaslicer": "ctrl+i",
    "prusa-slicer": "ctrl+i", "superslicer": "ctrl+i",
}
SAFE_FIELD = re.compile(r"search|find|address|url|filter|query|go to|look up", re.I)
_CARE = (r"pay|buy|purchase|order|checkout|check out|transfer|subscribe|donate|uninstall|format"
         r"|erase")
_YES = (
    r"send|submit|post|publish|share|delete|remove|discard|confirm|agree|accept|install|reset"
    r"|update|upgrade|upload|print|log ?out|sign ?out|block|unsubscribe|allow|grant|enable|disable"
    r"|yes|ok|okay|continue|proceed|apply|overwrite|replace|don.?t save|reply|call|invite|merge"
    r"|deploy|commit|clear|empty|restart|shut down|turn off|join|book|reserve"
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


def _holds(item: dict) -> str:
    """What a field already contains, so the AI can check its own typing."""
    if item["kind"] != "field":
        return ""
    try:
        pattern = item["control"].GetValuePattern()
        text = " ".join((pattern.Value or "").split()) if pattern else ""
    except Exception:
        return ""
    return f' (holds "{text[:120]}")' if text and text != item["label"] else ""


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


def _plain(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


class _Place:
    """Where one task is working, so tasks running side by side don't mix up their windows."""

    def __init__(self):
        self.window = None  # (handle, title, program)
        self.items: list[dict] = []
        self.texts: list[str] = []
        self.quiet = False  # leave the user's window in front
        self.borrowed = 0  # the window to give back when a step needed the front after all


def _of_place(name: str) -> property:
    return property(lambda self: getattr(self._place(), name),
                    lambda self, value: setattr(self._place(), name, value))


class Desktop:
    """Everything runs on one thread, because Windows ties this interface to the thread using it."""

    _window, _items, _texts = _of_place("window"), _of_place("items"), _of_place("texts")
    quiet, _borrowed = _of_place("quiet"), _of_place("borrowed")

    def __init__(self):
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._places: dict[int, _Place] = {}
        self._working: _Place | None = None
        self.owner: Callable[[], int] = lambda: 0  # the number of the task that is asking

    def _place(self) -> _Place:
        if threading.current_thread() is self._thread:
            return self._working
        return self._places.setdefault(self.owner(), _Place())

    @contextlib.contextmanager
    def quietly(self):
        """Work behind the user's window for a while."""
        before, self.quiet = self.quiet, True
        try:
            yield
        finally:
            self.quiet = before

    def _call(self, job: Callable):
        if not IS_WINDOWS:
            raise ControlError("This only works on Windows.")
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True, name="desktop")
            self._thread.start()
        done, box = threading.Event(), {}
        self._jobs.put((job, done, box, self._place()))
        if not done.wait(40):
            raise ControlError("That program is not responding.")
        if "error" in box:
            if isinstance(box["error"], ControlError):
                raise box["error"]
            raise ControlError(f"That did not work: {box['error']}") from box["error"]
        return box["result"]

    def _loop(self) -> None:
        import uiautomation as ui

        with ui.UIAutomationInitializerInThread():
            ui.SetGlobalSearchTimeout(2)
            while True:
                job, done, box, self._working = self._jobs.get()
                try:
                    box["result"] = job(ui)
                except Exception as error:
                    box["error"] = error
                if self._borrowed:
                    system.bring_forward(self._borrowed)
                    self._borrowed = 0
                done.set()

    def find(self, name: str) -> tuple[int, str, str]:
        """The open window with this name, if Benchmate may work in it."""
        return self.find_exactly(system.find_window(name))

    def use(self, window: tuple[int, str, str]) -> str:
        self._window = window

        def job(ui):
            if self.quiet:
                system.show_behind(window[0])
            else:
                system.bring_forward(window[0])
            return self._describe(ui)
        return self._call(job)

    def read(self) -> str:
        return self._call(self._describe)

    def peek(self, handle: int) -> str | None:
        """What a window says, without bringing it to the front. None if it was closed."""
        def job(ui):
            if handle not in {w[0] for w in system.windows_open()}:
                return None
            self._window = (handle, "", "")
            if system.minimised(handle):
                return ""
            items = self._scan(ui)
            words = [self._root(ui).Name, *(i["label"] + _holds(i) for i in items), *self._texts]
            if len(" ".join(words)) < 400:  # it draws its own window, so read the picture
                with contextlib.suppress(ImportError, OSError, ControlError):
                    seen = [text for text, _ in seeing.read(seeing.window(handle))]
                    if not seen:  # a browser stops drawing a window that is fully covered
                        return ""
                    words += seen
            return "\n".join(words)
        return self._call(job)

    def label(self, number: int) -> dict:
        if not 1 <= number <= len(self._items):
            raise ControlError(f"There is no item {number}. Look at the window again.")
        return {k: self._items[number - 1][k] for k in ("kind", "label")}

    def click(self, number: int) -> str:
        expected = self.label(number)

        def job(ui):
            control = self._same(ui, number, expected)
            self._activate(ui, control)
            time.sleep(0.8)
            return self._describe(ui)
        return self._call(job)

    def type(self, number: int, text: str, enter: bool) -> str:
        expected = self.label(number)

        def job(ui):
            control = self._same(ui, number, expected)
            if isinstance(control, tuple):
                self._activate(ui, control)
                control = ui.GetFocusedControl()
            if control.IsPassword:
                raise ControlError("Passwords are for you to type.")
            if not self.quiet:
                control.SetFocus()
            pattern = control.GetPattern(ui.PatternId.ValuePattern)
            if pattern and not pattern.IsReadOnly:
                pattern.SetValue(text)
            ignored = (not pattern or pattern.IsReadOnly
                       or " ".join(pattern.Value.split()) != " ".join(text.split()))
            if self.quiet and (ignored or enter):
                self._front(ui)
                control.SetFocus()
            if ignored:
                # Many programs ignore the direct way, so paste as a person would.
                with clips.borrowed(text):
                    control.SendKeys("{Ctrl}a{Ctrl}v", waitTime=0.3)
            if enter:
                control.SendKeys("{Enter}", waitTime=0.8)
            time.sleep(0.3)
            return self._describe(ui)
        return self._call(job)

    def press(self, keys: str) -> str:
        sequence = key_string(keys)

        def job(ui):
            self._front(ui)
            ui.SendKeys(sequence, waitTime=0.6)
            return self._describe(ui)
        return self._call(job)

    def scroll(self, down: bool) -> str:
        def job(ui):
            root = self._front(ui)
            box = root.BoundingRectangle
            ui.SetCursorPos((box.left + box.right) // 2, (box.top + box.bottom) // 2)
            (ui.WheelDown if down else ui.WheelUp)(wheelTimes=6, waitTime=0.4)
            return self._describe(ui)
        return self._call(job)

    def use_front(self) -> str:
        """Choose whichever program the user has in front, leaving Benchmate's own window out."""
        everything = system.windows_open()
        if not everything:
            raise ControlError("No window is open.")
        self.use(self.find_exactly(everything[0]))
        return everything[0][1]

    def find_exactly(self, window: tuple[int, str, str]) -> tuple[int, str, str]:
        if window[2].lower().removesuffix(".exe") in OFF_LIMITS:
            raise ControlError(f"{window[1]} is off-limits for me. Please do that yourself.")
        return window

    def named(self, label: str) -> int:
        """The number of the item that a spoken label such as "save" or "file menu" means."""
        wanted = _plain(re.sub(r"\b(the|button|link|tab|menu|field|box|icon|option)\b", "",
                               label.lower()))
        best, score = [], 0.0
        for number, item in enumerate(self._items, 1):
            name = _plain(item["label"])
            points = (3 if name == wanted else 2 if name.startswith(wanted) else
                      1.5 if wanted and wanted in name else
                      SequenceMatcher(None, wanted, name).ratio())
            if wanted and points and points >= score:
                best, score = [*best, number] if points == score else [number], points
        if score < 0.75 and not any(i.get("kind") == "seen" for i in self._items):
            if self._call(self._look):
                return self.named(label)
        if score < 0.75:
            raise ControlError(f"I don't see \"{label}\" in this window.")
        labels = {n: self._items[n - 1]["label"] for n in best}
        if score in (1.5, 2) and len({_plain(t) for t in labels.values()}) > 1:
            # A row such as "Ravi, see you, 9:10" is called Ravi, and nothing else is.
            rows = [n for n in best if self._items[n - 1]["kind"] == "item"]
            if rows:
                first = self._call(lambda ui: {
                    n: _plain(_first_text(self._items[n - 1]["control"])) for n in rows})
                if whole := [n for n in rows if first[n] == wanted]:
                    return whole[0]
            raise system.Several(label, [
                (t, self._items[n - 1]["kind"]) for n, t in labels.items()])
        return best[0]

    def open_file(self, window: tuple[int, str, str], file: Path, keys: str) -> str:
        """Bring a file into a running program through its own Open or Import dialog."""
        self._window = self.find_exactly(window)

        def job(ui):
            root = self._front(ui)
            if system.waits_for_answer(window[0]):
                raise system.NeedsYou(
                    f"{window[1]} is waiting for an answer in one of its own windows, such as a "
                    f"first-time setup. Finish that, then ask me again to load {file.name}.")
            ui.SendKeys(key_string(keys), waitTime=0.3)
            dialog, name = self._open_dialog(ui, root)
            name.GetValuePattern().SetValue(str(file))
            name.SendKeys("{Enter}", waitTime=0.5)
            for _ in range(20):
                if not dialog.Exists(0.2, 0.1):
                    time.sleep(1.5)
                    if window[0] not in {w[0] for w in system.windows_open()}:
                        raise system.NeedsYou(
                            f"{window[1]} closed itself while loading {file.name}.")
                    return f"Loaded {file.name} into {window[1]}."
                time.sleep(0.2)
            raise ControlError(f"{window[1]} did not accept {file.name}.")
        return self._call(job)

    def save_as(self, window: tuple[int, str, str], file: Path, keys: str) -> str:
        """Save what a program has open under a new name, and look whether the file is there."""
        self._window = self.find_exactly(window)

        def job(ui):
            root = self._front(ui)
            ui.SendKeys(key_string(keys), waitTime=0.3)
            dialog, name = self._open_dialog(ui, root, ("1001",))
            # A save window ignores a name that was not typed or pasted, and keeps its own.
            name.SetFocus()
            with clips.borrowed(str(file)):
                name.SendKeys("{Ctrl}a{Ctrl}v", waitTime=0.3)
            name.SendKeys("{Enter}", waitTime=0.5)
            for turn in range(40):
                if file.exists():
                    return f"Saved {file}"
                if turn == 8 and (save := dialog.ButtonControl(AutomationId="1")).Exists(0.2, 0.1):
                    save.Click(simulateMove=False, waitTime=0.2)
                time.sleep(0.25)
            if dialog.Exists(0.2, 0.1):
                dialog.SendKeys("{Esc}", waitTime=0.2)
            raise ControlError(f"{window[1]} did not save {file.name}.")
        return self._call(job)

    @staticmethod
    def _open_dialog(ui, root, ids=("1148",)):
        """The Open dialog and its file name box. Other dialogs, such as a welcome wizard, are of
        the same kind, so the box is what tells them apart."""
        until = time.time() + 10
        while time.time() < until:
            for control, _ in ui.WalkControl(root, maxDepth=3):
                if control.ClassName != "#32770":
                    continue
                for box in [b for i in ids for b in (
                        control.EditControl(AutomationId=i),
                        control.ComboBoxControl(AutomationId=i).EditControl())]:
                    if box.Exists(0.2, 0.1):
                        return control, box
            time.sleep(0.2)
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
        self._paste(ui, box, person)
        time.sleep(1.5)
        rows = self._one_chat(self._chat_rows(ui, person), person, exact)
        if rows:
            self._activate(ui, rows[0])
        elif exact:
            raise system.Gone(f"I no longer see the chat with {person}, so nothing was sent.")
        else:
            box.SendKeys("{Enter}", waitTime=0.2)
        time.sleep(1.2)
        return self._chat_title(ui, person, exact=bool(exact))

    def _chat_rows(self, ui, person: str) -> list[tuple[str, str, object]]:
        """Rows in the list of chats that can be this person: name, the rest of the row, control."""
        wanted, found = _plain(person), []
        for item in self._scan(ui):
            if item["kind"] not in ("item", "button", "link"):
                continue
            label = item["label"]
            name = _first_text(item["control"])
            if not name or f" {wanted} " not in f" {_plain(name)} ":
                if not f"{_plain(label)} ".startswith(f"{wanted} "):
                    continue
                name = label  # the row is one text, with the name in front
            detail = label[len(name):] if label.startswith(name) else label
            found.append((name[:60], " ".join(detail.split())[:80], item["control"]))
        return found

    @staticmethod
    def _one_chat(rows: list, person: str, exact: tuple[str, str] | None) -> list:
        """The controls of the chat that is meant. Raises Several if the user has to say which."""
        if exact:
            same = [r for r in rows if _plain(r[0]) == _plain(exact[0])]
            return [r[2] for r in sorted(same, key=lambda r: r[1] != exact[1])]
        different = {_plain(r[0]): r for r in reversed(rows)}
        wanted = _plain(person)
        # "Mum" is Mum, also with a group called "For Mum". But "Ravi" can also be Ravi Kumar.
        if wanted in different and (" " in wanted or not any(
                re.match(rf"{re.escape(wanted)}\s+\w", r[0].lower()) for r in rows)):
            return [different[wanted][2]]
        if len(different) > 1:
            keep = [r for r in rows if different[_plain(r[0])] is r]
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
                more = [i for i in self._scan(ui) if re.fullmatch(
                    r"(read|show) more", i["label"], re.I)]
                if more:
                    self._activate(ui, more[-1]["control"])
                    time.sleep(0.6)
                    found = self._messages(ui, title)
            return title, found
        return self._call(job)

    def _chat_from_behind(self, ui, person: str, exact: tuple[str, str] | None) -> str:
        """Open the chat without coming to the front, if the program allows it."""
        rows = self._one_chat(self._chat_rows(ui, person), person, exact)
        with contextlib.suppress(ControlError):
            return self._chat_title(ui, person, 1, bool(exact))
        if not rows:  # not in the list on screen, so search without taking the keyboard
            seen = []
            with contextlib.suppress(Exception), self._unseen():
                self._field(ui, r"search", 1).GetValuePattern().SetValue(person)
                time.sleep(1.5)
                seen = self._chat_rows(ui, person)
            rows = self._one_chat(seen, person, exact)
        for row in rows[:1]:
            box = row.BoundingRectangle
            for way in (lambda: self._invoke(ui, row), lambda: system.click_behind(
                    self._window[0], (box.left + box.right) // 2, (box.top + box.bottom) // 2)):
                with self._unseen():
                    way()
                    time.sleep(1.2)
                with contextlib.suppress(ControlError):
                    return self._chat_title(ui, person, 1, bool(exact))
        return self._search_chat(ui, person, exact)

    def _messages(self, ui, title: str) -> list[Message]:
        frame = self._root(ui).BoundingRectangle
        field = self._field(ui, r"^type |message")
        box = field.BoundingRectangle
        edge, ceiling = box.left - frame.width() * 0.12, frame.top + frame.height() * 0.08
        pieces, waiting, end = [], [self._root(ui)], time.time() + MAX_SECONDS
        while waiting and time.time() < end:  # in reading order
            control = waiting.pop()
            try:
                area, kind = control.BoundingRectangle, control.ControlTypeName
                name = control.Name or ""
                if area.right <= edge or name.lower().startswith("quoted message"):
                    continue
                if kind == "EditControl" and area.top >= box.top - 4:
                    continue  # the message box, with what the user is writing
                below = area.top >= box.top - 4 and not control.IsOffscreen
                if area.left >= edge and area.bottom > ceiling and name.strip() and not below:
                    sort = {"TextControl": "text", "ImageControl": "picture",
                            "ButtonControl": "button"}.get(kind, "")
                    if name.strip().endswith(":") and sort != "text" and len(name) < 62:
                        sort = "label"
                    if sort and _plain(name) != _plain(title):
                        pieces.append(Piece(sort, name, area.left, area.right, area.top))
                waiting.extend(reversed(control.GetChildren()))
            except Exception:
                continue
        return messages(pieces, int(edge), frame.right)

    def put_text(self, window: tuple[int, str, str], text: str) -> str:
        """Add text to the message box of a window and stop there. It is never sent."""
        self._window = window

        def job(ui):
            if self.quiet:
                system.show_behind(window[0])
            field = self._writing_place(ui)
            pattern = field.GetValuePattern()
            before = (pattern.Value or "").strip() if pattern else ""
            if _plain(before) in ("", _plain(field.Name or "")):
                before = ""  # only the grey hint
            wanted = " ".join(text.split())
            if pattern and not pattern.IsReadOnly and not before:
                with self._unseen():
                    pattern.SetValue(text)
                    time.sleep(0.5)
                if wanted in " ".join((pattern.Value or "").split()):
                    return f"Put it in {window[1]}. It is not sent."
            # Something is written there already, or it only accepts pasting.
            self._front(ui)
            field.SetFocus()
            with clips.borrowed(text):
                field.SendKeys("{Ctrl}{End}" + ("{Shift}{Enter}" if before else "") + "{Ctrl}v",
                               waitTime=0.5)
            if pattern and wanted not in " ".join((pattern.Value or "").split()):
                raise ControlError(f"{window[1]} did not take the text.")
            return f"Put it in {window[1]}. It is not sent."
        return self._call(job)

    def _writing_place(self, ui):
        for _ in range(3):
            fields = [i for i in self._scan(ui) if i["kind"] == "field"
                      and not SAFE_FIELD.search(i["label"])]
            likely = [i for i in fields if re.search(
                r"message|prompt|write|ask|reply|chat|type|text editor", i["label"], re.I)]
            if fields:
                return (likely or fields)[-1]["control"]
            time.sleep(1)
        raise ControlError("I could not find a place to write in that window.")

    def send_chat(self, title: str, text: str, files: list[Path] | None = None) -> None:
        def job(ui):
            self._front(ui)
            if self._chat_title(ui, title) != title:
                raise ControlError("The chat changed in the meantime, so nothing was sent.")
            if text:
                box = self._field(ui, r"^type |message")
                self._paste(ui, box, text)
                box.SendKeys("{Enter}", waitTime=0.6)
            if files:
                box = self._field(ui, r"^type |message")
                with clips.borrowed():
                    system.copy_files(files)
                    box.SetFocus()
                    box.SendKeys("{Ctrl}v", waitTime=0.5)
                    self._send_attached(ui, len(files))
        self._call(job)

    def _send_attached(self, ui, count: int) -> None:
        """Pasted files open a preview with its own Send button. Wait for it, then press it."""
        for _ in range(20):
            buttons = [i for i in self._scan(ui) if i["kind"] == "button"
                       and re.match(r"send\b", i["label"], re.I)]
            if buttons:
                self._activate(ui, buttons[-1]["control"])
                time.sleep(1)
                return
            time.sleep(0.5)
        raise ControlError(f"The {count} file(s) did not attach, so they were not sent.")

    def _field(self, ui, label: str, tries: int = 3):
        for attempt in range(tries):
            fields = [i for i in self._scan(ui) if i["kind"] == "field"
                      and re.search(label, i["label"], re.I)]
            if fields:
                # The message box is the last one on the screen, below any search box.
                found = fields[-1] if "message" in label else fields[0]
                return found["control"]
            if attempt < tries - 1:
                time.sleep(1.5)  # still loading
        raise ControlError("I could not find where to type. Is it signed in and fully loaded?")

    def _paste(self, ui, control, text: str) -> None:
        with clips.borrowed(text):
            control.SetFocus()
            time.sleep(0.2)
            control.SendKeys("{Ctrl}a{Ctrl}v", waitTime=0.3)

    def _chat_title(self, ui, person: str, tries: int = 3, exact: bool = False) -> str:
        """The name shown above the open conversation. A message is never sent without it."""
        frame = self._root(ui).BoundingRectangle
        box = self._field(ui, r"^type |message", tries).BoundingRectangle
        wanted = f" {_plain(person)} "
        waiting, end = [self._root(ui)], time.time() + MAX_SECONDS
        while waiting and time.time() < end:
            control = waiting.pop(0)
            try:
                area, name = control.BoundingRectangle, " ".join((control.Name or "").split())
                above = area.top < frame.top + frame.height() * 0.3 and area.bottom < box.top
                beside = area.left >= box.left - frame.width() * 0.12
                # A comma means the list of people in a group, which is not this person's chat.
                if (name and len(name) < 60 and "," not in name and above and beside
                        and (wanted == f" {_plain(name)} " if exact
                             else wanted in f" {_plain(name)} ")):
                    return name
                waiting.extend(control.GetChildren())
            except Exception:
                continue
        raise ControlError(f"I could not find a chat with {person}, so nothing was sent.")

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

    def _root(self, ui):
        if self._window is None:
            raise ControlError("No program is chosen yet. Use use_app first.")
        root = ui.ControlFromHandle(self._window[0])
        if root is None or not root.Exists(0.5):
            raise ControlError("That window was closed.")
        return root

    @contextlib.contextmanager
    def _unseen(self):
        """Some programs, browsers above all, come forward when they are used from behind.
        Do it in a pause of the user's typing, and give the front back at once."""
        front, target = system.in_front(), self._window[0]
        if not self.quiet or self._borrowed or front == target:
            yield
            return
        end = time.time() + 5
        while system.idle_seconds() < 0.6 and time.time() < end:
            time.sleep(0.1)
        over = threading.Event()

        def keep():
            while not over.wait(0.01):
                if system.in_front() == target:
                    system.bring_forward(front, 0.01)  # and at once again if it did not work
        guard = threading.Thread(target=keep, daemon=True, name="front")
        guard.start()
        try:
            yield
            time.sleep(0.3)
        finally:
            over.set()
            guard.join()

    def _front(self, ui):
        root = self._root(ui)
        if self.quiet and not self._borrowed and system.in_front() != self._window[0]:
            # This step cannot be done from behind. Wait until the user's hands are still.
            end = time.time() + 15
            while system.idle_seconds() < 1.5 and time.time() < end:
                time.sleep(0.2)
            self._borrowed = system.in_front()
        system.bring_forward(self._window[0])
        front = ui.GetForegroundControl()
        if front is None or front.GetTopLevelControl().NativeWindowHandle != self._window[0]:
            if front is None or front.ProcessId != root.ProcessId:
                raise ControlError("Another window came in front, so I stopped.")
        return root

    def _look(self, ui=None) -> int:
        """Add the text that is visible in the window, for programs that hide their controls."""
        self._front(ui)
        box = self._root(ui).BoundingRectangle
        known = {_plain(i["label"]) for i in self._items}
        try:
            lines = seeing.screen((box.left, box.top, box.right, box.bottom))
        except (ImportError, OSError, ControlError):
            return 0
        found = [
            {"kind": "seen", "label": text[:80], "control": None, "box": place}
            for text, place in lines if _plain(text) and _plain(text) not in known
        ]
        self._items += found[:120]
        return len(found)

    def _activate(self, ui, control) -> None:
        if isinstance(control, tuple):  # text that was read from the screen
            self._front(ui)
            ui.Click((control[0] + control[2]) // 2, (control[1] + control[3]) // 2, waitTime=0.1)
            return
        if not self._invoke(ui, control):
            self._front(ui)
            control.Click(simulateMove=False)

    def _invoke(self, ui, control) -> bool:
        """Use a control directly, which also works in a window that is behind others."""
        ids = ui.PatternId
        ways = [
            (ids.InvokePattern, "Invoke"), (ids.TogglePattern, "Toggle"),
            (ids.SelectionItemPattern, "Select"), (ids.ExpandCollapsePattern, "Expand"),
        ]
        if self._window[2].lower() == "explorer.exe" and control.ControlTypeName in (
                "ListItemControl", "DataItemControl"):
            ways.insert(0, ways.pop(2))  # there Invoke opens the file, while a click selects it
        for pattern, action in ways:
            found = control.GetPattern(pattern)
            if found:
                with self._unseen():
                    getattr(found, action)()
                return True
        return False

    def _scan(self, ui) -> list[dict]:
        root = self._root(ui)
        frame, end = root.BoundingRectangle, time.time() + MAX_SECONDS
        items, texts, waiting = [], [], [root]
        # Breadth first, so a huge web page still shows its main controls before time runs out.
        roots = [w for w in ui.GetRootControl().GetChildren()
                 if w.ProcessId == root.ProcessId and w.ClassName in ("#32768", "#32770")]
        waiting = roots + waiting  # open menus and dialogs come first
        while waiting and len(items) < MAX_ITEMS and time.time() < end:
            control = waiting.pop(0)
            try:
                kind = USABLE.get(control.ControlTypeName)
                name = " ".join((control.Name or "").split())[:80]
                box = control.BoundingRectangle
                shown = box.width() > 0 and box.height() > 0 and not control.IsOffscreen
                inside = box.right > frame.left and box.left < frame.right
                if kind and shown and inside and control.IsEnabled:
                    if kind == "field":
                        name = name or control.AutomationId or "text"
                        kind = "password" if control.IsPassword else kind
                    if name:
                        items.append({"kind": kind, "label": name, "control": control})
                elif control.ControlTypeName == "TextControl" and shown and name:
                    texts.append(name)
                if shown or control is root:
                    waiting.extend(control.GetChildren())
            except Exception:  # controls disappear while we look at them
                continue
        self._items, self._texts = items, texts
        return items

    def _same(self, ui, number: int, expected: dict):
        """The window may have changed while the user was deciding. Never act on something else."""
        item = self._items[number - 1]
        if item["kind"] == "seen":
            before = item["box"]
            self._items = [i for i in self._items if i["kind"] != "seen"]
            self._look(ui)
            for now in self._items:
                if now["kind"] == "seen" and now["label"] == expected["label"] and max(
                        abs(a - b) for a, b in zip(now["box"], before, strict=True)) < 12:
                    return now["box"]
            raise ControlError("The window changed in the meantime. Look at it again.")
        control = item["control"]
        try:
            name = " ".join((control.Name or "").split())[:80]
            if control.Exists(0.5) and (name or control.AutomationId or "text") == expected[
                "label"]:
                return control
        except Exception:
            pass
        items = self._scan(ui)
        if len(items) >= number and {
            k: items[number - 1][k] for k in ("kind", "label")
        } == expected:
            return items[number - 1]["control"]
        raise ControlError("The window changed in the meantime. Look at it again.")

    def _describe(self, ui) -> str:
        items = self._scan(ui)
        title = self._root(ui).Name
        frame = {"minimize", "maximize", "restore", "close", "system", "minimise", "maximise"}
        if len([i for i in items if i["label"].lower() not in frame]) < 6 and len(
                " ".join(self._texts)) < 200:
            self._look(ui)
        numbered = "\n".join(
            f"{n}. {'text' if i['kind'] == 'seen' else i['kind']}: {i['label']}{_holds(i)}"
            for n, i in enumerate(self._items, 1))
        text = re.sub(r"(.+)(\n\1)+", r"\1", "\n".join(self._texts))[:2500]
        return f"WINDOW: {title}\n\nCAN USE:\n{numbered or 'nothing found'}\n\nTEXT:\n{text}"
