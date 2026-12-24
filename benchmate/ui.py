"""The windows: the main one, the small bar shown over other programs, and the tray icon.

Both show the same page, screen/ui.html, in the browser engine that is part of Windows. All
decisions are made in app.py. This file only carries messages back and forth.
"""

from __future__ import annotations

import base64
import contextlib
import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

from . import system, windows
from .app import App
from .config import Config, data_dir

SCREEN = Path(__file__).with_name("screen")
BAR = (470, 176)  # with something to read
AWAY = -20000  # The bar waits outside the screen. A hidden window is never drawn by WebView2.
PILL = (420, 64)  # only listening
SHORT = 46  # letters that fit into the small bar
SHOWS_BAR = {"approval", "choice", "reminder", "notice"}
GROWS_BAR = {"reply", "error", "text"}  # if it is on screen already


def background() -> str:
    """The page's own colour for the moment before it is drawn, so nothing flashes."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Microsoft\\Windows\\"
                            "CurrentVersion\\Themes\\Personalize") as key:
            light = winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
    except OSError:
        light = True
    return "#F8F9F7" if light else "#1A201D"


def page(view: str) -> str:
    font = base64.b64encode((SCREEN / "InstrumentSans.woff2").read_bytes()).decode()
    text = (SCREEN / "ui.html").read_text(encoding="utf-8").replace("FONT_DATA", font)
    return text.replace("<html ", f'<html data-view="{view}" ', 1)


def badge():
    from PIL import Image, ImageDraw

    picture = Image.new("RGBA", (256, 256))
    draw = ImageDraw.Draw(picture)
    draw.rounded_rectangle((0, 0, 255, 255), 56, fill="#0d6650")
    points = [(32, 136), (72, 136), (96, 80), (128, 192), (160, 56), (184, 136), (224, 136)]
    draw.line(points, fill="#f8f9f7", width=20, joint="curve")
    return picture


class Bridge:
    """What the page can reach: one function. App.call only accepts the actions in its list."""

    def __init__(self, call):
        self._call = call

    def ask(self, name: str, given: list) -> object:
        # Not called "call" or "arguments": pywebview makes JavaScript functions of these names.
        return self._call(name, given)


class Screen:
    """One window, and the events on their way to it."""

    def __init__(self, webview, title: str, view: str, call, **options):
        self.events: queue.Queue = queue.Queue()
        self.window = webview.create_window(
            title, html=page(view), js_api=Bridge(call), background_color=background(),
            text_select=True, **options,
        )
        threading.Thread(target=self._send, daemon=True, name=f"{view}-events").start()

    def _send(self) -> None:
        self.window.events.loaded.wait()
        while True:
            batch = [self.events.get()]
            time.sleep(0.03)  # streamed words arrive in many tiny pieces
            while not self.events.empty() and len(batch) < 200:
                batch.append(self.events.get())
            try:
                self.window.run_js(f"window.receive({json.dumps(batch)})")
            except Exception:  # the window is closing, or was too busy: then go on
                if self.window.events.closed.is_set():
                    return

    @property
    def handle(self) -> int:
        native = self.window.native
        try:
            return native.Handle.ToInt64() if native else 0
        except Exception:  # it was just closed
            return 0


class Shell:
    def __init__(self, webview, config: Config, hidden: bool):
        self.webview = webview
        self.quitting = False
        self._stopped = -100.0  # when the Stop shortcut was last pressed
        self.tray = None
        self.idle_since = time.time()
        self.small, self.shown = True, False
        self.enough = 0.8  # seconds it stays when nothing happens any more
        self._moving = threading.Lock()
        self.app = App(config, self.send)
        self.app.shell = self
        system.make_way = self.make_way
        user32 = ctypes.windll.user32
        user32.SetProcessDPIAware()
        self.scale = scale = user32.GetDpiForSystem() / 96
        width, height = (user32.GetSystemMetrics(i) / scale for i in (0, 1))
        self.main = Screen(
            webview, "Benchmate", "main", self.app.call, width=int(min(1080, width * 0.94)),
            height=int(min(760, height * 0.86)),
            min_size=(420, 520), hidden=hidden,
        )
        self.main.window.events.closing += self._closing
        self.bar = Screen(
            webview, "Benchmate bar", "bar", self.app.call, width=BAR[0], height=BAR[1],
            min_size=(200, 60), x=AWAY, y=0, frameless=True, on_top=True, focus=False,
            resizable=False,
        )

    def run(self) -> None:
        icon = data_dir() / "benchmate.ico"
        if not icon.exists():
            badge().save(icon, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (256, 256)])
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Benchmate")
        self.webview.start(self._started, icon=str(icon))

    def _started(self) -> None:
        self.app.greeted.wait(8)  # the window comes first, then the work in the background
        self.app.start()
        if windows.starts_with_windows():  # maybe with an older copy, from another folder
            windows.start_with_windows(True)
        from . import mcp_server
        mcp_server.follow()
        self._tray()
        self._register_hotkey()
        self._register_stop()
        threading.Thread(target=self._hide_bar_when_done, daemon=True).start()
        threading.Thread(target=self._opened_again, daemon=True).start()

    # From the app to the windows

    def send(self, event: dict) -> None:
        self.main.events.put(event)
        self.bar.events.put(event)
        kind = event["kind"]
        if kind == "wake" or kind == "partial" and event.get("text"):
            self.show_bar(small=True)  # wherever the user is, also in the main window
        elif self.in_front():
            return
        elif kind == "step":  # it works in another program, so it shows there what it does
            self.show_bar(small=True)
        elif kind in GROWS_BAR and self.shown:
            text = str(event.get("text", ""))
            self.show_bar(small=self.small and len(text) <= SHORT and "\n" not in text)
            self.enough = 2.5 if self.small else 7
        elif kind in SHOWS_BAR:
            self.show_bar()

    def in_front(self) -> bool:
        user32 = ctypes.windll.user32
        return user32.GetForegroundWindow() == self.main.handle

    def show_bar(self, small: bool = False) -> None:
        self.idle_since, self.enough = time.time(), 0.8 if small else 7
        if self.shown and self.small == small or not self.bar.handle:
            return
        if self.small != small:
            self.bar.events.put({"kind": "bar", "small": small})
        slide, self.small, self.shown = not self.shown, small, True
        threading.Thread(target=self._slide, args=(True, slide), daemon=True).start()

    def make_way(self, x: int, y: int) -> None:
        """Something below the bar is about to be clicked. The next step shows the bar again."""
        box, handle = (ctypes.c_long * 4)(), ctypes.c_void_p(self.bar.handle)
        if self.shown and ctypes.windll.user32.GetWindowRect(handle, box) and (
                box[0] <= x < box[2] and box[1] <= y < box[3]):
            self.shown = False
            ctypes.windll.user32.SetWindowPos(handle, None, AWAY, 0, 0, 0, 0x15)

    def hide_bar(self) -> None:
        if self.shown:
            self.shown = False
            threading.Thread(target=self._slide, args=(False, True), daemon=True).start()

    def _slide(self, up: bool, move: bool) -> None:
        """Bottom centre of the screen in use, above the taskbar and all windows. It never takes
        the keyboard from what the user does."""
        from ctypes import wintypes

        user32, handle = ctypes.windll.user32, wintypes.HWND(self.bar.handle)
        with self._moving:
            if up:
                # Rounded corners, where Windows has them (11).
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    handle, 33, ctypes.byref(ctypes.c_int(2)), 4)
            x, y, width, height = self._place()
            for step in range(1 if not move else 9):
                if up != self.shown:
                    return  # it was asked for, or sent away, in the meantime
                part = 1 if not move else (step + 1) / 9
                part = 1 - (1 - part) ** 3 if up else 1 - part ** 2
                # Above everything, not activated, shown, without waiting for the window.
                user32.SetWindowPos(handle, wintypes.HWND(-1), x,
                                    y + int((1 - part) * (height + 16)), width, height, 0x4050)
                time.sleep(0.014)
            if not up:
                user32.SetWindowPos(handle, wintypes.HWND(-1), AWAY, 0, width, height, 0x4010)

    def _place(self) -> tuple[int, int, int, int]:
        from ctypes import wintypes

        class Monitor(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT),
                        ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
        user32, info = ctypes.windll.user32, Monitor()
        info.size = ctypes.sizeof(info)
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        front = wintypes.HWND(user32.GetForegroundWindow())
        user32.GetMonitorInfoW(
            ctypes.c_void_p(user32.MonitorFromWindow(front, 1)), ctypes.byref(info))
        width, height = (int(n * self.scale) for n in (PILL if self.small else BAR))
        area = info.work
        return (area.left + area.right - width) // 2, area.bottom - height - 16, width, height

    def _hide_bar_when_done(self) -> None:
        before: list[int] = []
        while not self.quitting:
            time.sleep(0.3)
            voice, brain = self.app.voice, self.app.brain
            active = voice and voice.state in ("listening", "speaking", "thinking")
            working = any(t.busy for t in list(brain.tasks.values()))
            if not self.bar.handle:
                continue
            # A typed task that goes on in another program, even if it has nothing to say yet
            long = [t.id for t in self.app._working()]
            if not self.shown and long and long == before and not self.in_front():
                self.show_bar(small=True)
            before = long
            if active or working or self.app.questions:
                self.idle_since = time.time()
            # The main window shows answers itself. A pill that heard nothing goes away soon.
            if self.in_front() and (not self.small or working and not active) or \
                    time.time() - self.idle_since > self.enough:
                self.hide_bar()

    # Things the page asks of the windows

    def open_window(self) -> None:
        self.main.window.show()
        self.main.window.restore()
        try:
            system.bring_forward(self.main.handle)
        except (OSError, RuntimeError):
            pass

    def pick_folder(self) -> str:
        chosen = self.main.window.create_file_dialog(self.webview.FileDialog.FOLDER)
        return chosen[0] if chosen else ""

    def restart(self) -> None:
        self.quit(start_again=True)

    # Windows itself

    def _register_hotkey(self) -> None:
        """The chosen one, or the next that no other program has taken."""
        wanted = self.app.config.hotkey
        for keys in dict.fromkeys((wanted, "ctrl+alt+space", "ctrl+shift+space", "ctrl+alt+j")):
            try:
                windows.listen_for_hotkey(keys, self._hotkey)
            except (OSError, ValueError):
                continue
            self.app.hotkey = keys
            self.app.send({"kind": "hotkey", "keys": keys})
            if keys != wanted:
                self.app.send({"kind": "notice", "text": f"Another program uses {wanted}, so "
                               f"press {keys} to talk to me."})
            return
        self.app.hotkey = ""

    def _hotkey(self) -> None:
        if not self.app.voice:
            self.open_window()
            return
        self.app.listen()
        self.show_bar(small=True)

    def _register_stop(self) -> None:
        for keys in ("ctrl+alt+backspace", "ctrl+alt+end", "ctrl+shift+pause"):
            with contextlib.suppress(OSError, ValueError):
                windows.listen_for_hotkey(keys, self._stop_key)
                self.app.stop_key = keys
                self.app.send({"kind": "stop_key", "keys": keys})
                return

    def _stop_key(self) -> None:
        """Runs on a thread of its own, so it also works while an AI or a program hangs.

        If something still runs a moment after the first press, the second one starts afresh."""
        again = time.monotonic() - self._stopped < 15 and self.app.busy()
        self._stopped = time.monotonic()
        if again:
            start_afresh()
        self.app.stop()

    def _closing(self) -> bool | None:
        if self.quitting:
            return None
        threading.Thread(target=self.main.window.hide, daemon=True).start()
        return False

    def _tray(self) -> None:
        import pystray

        picture = badge().resize((64, 64))
        item = pystray.MenuItem
        self.tray = pystray.Icon("Benchmate", picture, "Benchmate", pystray.Menu(
            item("Open Benchmate", lambda: self.open_window(), default=True),
            item("Pause microphone", lambda: self.app.mute(not self._muted()),
                 checked=lambda _: self._muted(), enabled=lambda _: bool(self.app.voice)),
            item("Quit", lambda: self.quit()),
        ))
        self.tray.run_detached()

    def _muted(self) -> bool:
        return bool(self.app.voice and self.app.voice.muted)

    def _opened_again(self) -> None:
        """Starting Benchmate a second time shows the one that is already running."""
        while not self.quitting:
            if ctypes.windll.kernel32.WaitForSingleObject(OPENED, 1000) == 0:
                self.open_window()

    def quit(self, start_again: bool = False) -> None:
        self.quitting = True
        if self.tray:
            self.tray.stop()
        self.app.close()
        if start_again:
            ctypes.windll.kernel32.CloseHandle(OPENED)
            subprocess.Popen([sys.executable, "-m", "benchmate"], cwd=Path(__file__).parents[1])
        self.bar.window.destroy()
        self.main.window.destroy()


def start_afresh() -> None:
    """End at once, whatever hangs, and come back."""
    if OPENED:
        ctypes.windll.kernel32.CloseHandle(OPENED)
    subprocess.Popen([sys.executable, "-m", "benchmate"], cwd=Path(__file__).parents[1])
    os._exit(1)


OPENED = None


def first_one() -> bool:
    """False if Benchmate already runs. That one is then asked to show its window."""
    global OPENED
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateEventW.restype = ctypes.c_void_p
    handle = kernel32.CreateEventW(None, False, False, "Local\\BenchmateOpen")
    if ctypes.get_last_error() == 183:  # it exists already
        kernel32.SetEvent(ctypes.c_void_p(handle))
        return False
    OPENED = ctypes.c_void_p(handle)
    return True


def main() -> None:
    if not windows.IS_WINDOWS:
        raise SystemExit("The window needs Windows. Try: python -m benchmate.cli")
    if not first_one():
        return
    with contextlib.suppress(psutil.Error, OSError):
        # A slicer or CAD program that uses the whole processor must not make it deaf.
        psutil.Process().nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
    try:
        import webview

        Shell(webview, Config.load(), hidden="--hidden" in sys.argv).run()
    except Exception as error:
        # pythonw has no console, so a problem would otherwise go unseen.
        ctypes.windll.user32.MessageBoxW(
            None, f"{error}\n\nSettings: {data_dir()}", "Benchmate could not start", 0x10)
        raise


if __name__ == "__main__":
    main()
