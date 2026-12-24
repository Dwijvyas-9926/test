"""Works inside any Windows program, including the user's own browser.

Windows describes every button, field and menu for screen readers. This reads the same description
and numbers what can be used, so the AI says "click 7" instead of guessing where to click.
"""

from __future__ import annotations

import queue
import re
import threading
import time
from collections.abc import Callable
from difflib import SequenceMatcher
from pathlib import Path

from . import system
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


def _plain(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


class Desktop:
    """Everything runs on one thread, because Windows ties this interface to the thread using it."""

    def __init__(self):
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._window = None  # (handle, title, program)
        self._items: list[dict] = []

    def _call(self, job: Callable):
        if not IS_WINDOWS:
            raise ControlError("This only works on Windows.")
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True, name="desktop")
            self._thread.start()
        done, box = threading.Event(), {}
        self._jobs.put((job, done, box))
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
                job, done, box = self._jobs.get()
                try:
                    box["result"] = job(ui)
                except Exception as error:
                    box["error"] = error
                done.set()

    def find(self, name: str) -> tuple[int, str, str]:
        """The open window with this name, if Benchmate may work in it."""
        return self.find_exactly(system.find_window(name))

    def use(self, window: tuple[int, str, str]) -> str:
        self._window = window

        def job(ui):
            system.bring_forward(window[0])
            return self._describe(ui)
        return self._call(job)

    def read(self) -> str:
        return self._call(self._describe)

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
            if control.IsPassword:
                raise ControlError("Passwords are for you to type.")
            control.SetFocus()
            pattern = control.GetPattern(ui.PatternId.ValuePattern)
            if pattern and not pattern.IsReadOnly:
                pattern.SetValue(text)
            if not pattern or pattern.IsReadOnly or pattern.Value.strip() != text.strip():
                # Many programs ignore the direct way, so paste as a person would.
                old = ui.GetClipboardText()
                ui.SetClipboardText(text)
                control.SendKeys("{Ctrl}a{Ctrl}v", waitTime=0.2)
                ui.SetClipboardText(old)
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
        best, score = 0, 0.0
        for number, item in enumerate(self._items, 1):
            name = _plain(item["label"])
            points = (3 if name == wanted else 2 if name.startswith(wanted) else
                      1.5 if wanted and wanted in name else
                      SequenceMatcher(None, wanted, name).ratio())
            if wanted and points > score:
                best, score = number, points
        if score < 0.75:
            raise ControlError(f"I don't see \"{label}\" in this window.")
        return best

    def open_file(self, window: tuple[int, str, str], file: Path, keys: str) -> str:
        """Bring a file into a running program through its own Open or Import dialog."""
        self._window = self.find_exactly(window)

        def job(ui):
            root = self._front(ui)
            ui.SendKeys(key_string(keys), waitTime=0.3)
            dialog = root.WindowControl(searchDepth=2, ClassName="#32770")
            if not dialog.Exists(8, 0.3):
                raise ControlError(f"{window[1]} did not show an Open window for {keys}.")
            name = dialog.EditControl(AutomationId="1148")
            if not name.Exists(3):
                raise ControlError("I could not find the file name box.")
            name.GetValuePattern().SetValue(str(file))
            name.SendKeys("{Enter}", waitTime=0.5)
            for _ in range(20):
                if not dialog.Exists(0.2, 0.1):
                    return f"Loaded {file.name} into {window[1]}."
                time.sleep(0.2)
            raise ControlError(f"{window[1]} did not accept {file.name}.")
        return self._call(job)

    # Messages, in WhatsApp or any chat program built the same way

    def open_chat(self, window: tuple[int, str, str], person: str) -> str:
        """Find a chat by the person's name and open it. Returns the name on top of the chat."""
        self._window = window

        def job(ui):
            self._front(ui)
            box = self._field(ui, r"search")
            self._paste(ui, box, person)
            time.sleep(1.5)
            wanted = _plain(person)
            rows = [i for i in self._scan(ui) if i["kind"] in ("item", "button", "link")
                    and _plain(i["label"]).startswith(wanted)]
            if rows:
                self._activate(ui, rows[0]["control"])
            else:
                box.SendKeys("{Enter}", waitTime=0.2)
            time.sleep(1.2)
            return self._chat_title(ui, person)
        return self._call(job)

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

    def _field(self, ui, label: str):
        for _ in range(3):
            fields = [i for i in self._scan(ui) if i["kind"] == "field"
                      and re.search(label, i["label"], re.I)]
            if fields:
                # The message box is the last one on the screen, below any search box.
                found = fields[-1] if "message" in label else fields[0]
                return found["control"]
            time.sleep(1.5)  # still loading
        raise ControlError("I could not find where to type. Is it signed in and fully loaded?")

    def _paste(self, ui, control, text: str) -> None:
        old = ui.GetClipboardText()
        ui.SetClipboardText(text)
        control.SetFocus()
        time.sleep(0.2)
        control.SendKeys("{Ctrl}a{Ctrl}v", waitTime=0.3)
        ui.SetClipboardText(old)

    def _chat_title(self, ui, person: str) -> str:
        """The name shown above the open conversation. A message is never sent without it."""
        frame = self._root(ui).BoundingRectangle
        box = self._field(ui, r"^type |message").BoundingRectangle
        wanted = _plain(person)
        waiting, end = [self._root(ui)], time.time() + MAX_SECONDS
        while waiting and time.time() < end:
            control = waiting.pop(0)
            try:
                area, name = control.BoundingRectangle, " ".join((control.Name or "").split())
                above = area.top < frame.top + frame.height() * 0.3 and area.bottom < box.top
                beside = area.left >= box.left - frame.width() * 0.12
                if name and len(name) < 60 and above and beside and wanted in _plain(name):
                    return name
                waiting.extend(control.GetChildren())
            except Exception:
                continue
        raise ControlError(f"I could not open a chat with {person}, so nothing was sent.")

    def write_here(self, text: str) -> None:
        """Dictation: put text wherever the user's cursor is."""
        def job(ui):
            target = ui.GetFocusedControl()
            if target is not None and target.ControlTypeName == "EditControl" and target.IsPassword:
                raise ControlError("I won't type into a password field.")
            old = ui.GetClipboardText()
            ui.SetClipboardText(text)
            ui.SendKeys("{Ctrl}v", waitTime=0.2)
            ui.SetClipboardText(old)
        self._call(job)

    # Inside the desktop thread

    def _root(self, ui):
        if self._window is None:
            raise ControlError("No program is chosen yet. Use use_app first.")
        root = ui.ControlFromHandle(self._window[0])
        if root is None or not root.Exists(0.5):
            raise ControlError("That window was closed.")
        return root

    def _front(self, ui):
        root = self._root(ui)
        system.bring_forward(self._window[0])
        front = ui.GetForegroundControl()
        if front is None or front.GetTopLevelControl().NativeWindowHandle != self._window[0]:
            if front is None or front.ProcessId != root.ProcessId:
                raise ControlError("Another window came in front, so I stopped.")
        return root

    def _activate(self, ui, control) -> None:
        ids = ui.PatternId
        for pattern, action in (
            (ids.InvokePattern, "Invoke"), (ids.TogglePattern, "Toggle"),
            (ids.SelectionItemPattern, "Select"), (ids.ExpandCollapsePattern, "Expand"),
        ):
            found = control.GetPattern(pattern)
            if found:
                getattr(found, action)()
                return
        self._front(ui)
        control.Click(simulateMove=False)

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
        control = self._items[number - 1]["control"]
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
        numbered = "\n".join(f"{n}. {i['kind']}: {i['label']}" for n, i in enumerate(items, 1))
        text = re.sub(r"(.+)(\n\1)+", r"\1", "\n".join(self._texts))[:2500]
        return f"WINDOW: {title}\n\nCAN USE:\n{numbered or 'nothing found'}\n\nTEXT:\n{text}"
