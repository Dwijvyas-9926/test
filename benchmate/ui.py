"""The windows: the main one, the small bar shown over other programs, and the tray icon.

Both show the same page, screen/ui.html, in the browser engine that is part of Windows. All
decisions are made in app.py. This file only carries messages back and forth.
"""

from __future__ import annotations

import base64
import ctypes
import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import windows
from .app import App
from .config import Config, data_dir

SCREEN = Path(__file__).with_name("screen")
BAR = (470, 176)
SHOWS_BAR = {"wake", "approval", "reminder", "notice"}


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
            title, html=page(view), js_api=Bridge(call), background_color="#F8F9F7",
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
            except Exception:  # the window is closing
                return

    @property
    def handle(self) -> int:
        native = self.window.native
        return native.Handle.ToInt64() if native else 0


class Shell:
    def __init__(self, webview, config: Config, hidden: bool):
        self.webview = webview
        self.quitting = False
        self.tray = None
        self.idle_since = time.time()
        self.app = App(config, self.send)
        self.app.shell = self
        user32 = ctypes.windll.user32
        user32.SetProcessDPIAware()
        scale = user32.GetDpiForSystem() / 96
        width, height = (user32.GetSystemMetrics(i) / scale for i in (0, 1))
        self.main = Screen(
            webview, "Benchmate", "main", self.app.call, width=int(min(1080, width * 0.94)),
            height=int(min(760, height * 0.86)),
            min_size=(420, 520), hidden=hidden,
        )
        self.main.window.events.closing += self._closing
        self.bar = Screen(
            webview, "Benchmate bar", "bar", self.app.call, width=BAR[0], height=BAR[1],
            min_size=(200, 80), hidden=True, frameless=True, on_top=True, focus=False,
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
        self._tray()
        try:
            windows.listen_for_hotkey(self.app.config.hotkey, self._hotkey)
        except (OSError, ValueError) as error:
            self.send({"kind": "notice", "text": f"The hotkey is off: {error}"})
        threading.Thread(target=self._hide_bar_when_done, daemon=True).start()
        threading.Thread(target=self._opened_again, daemon=True).start()

    # From the app to the windows

    def send(self, event: dict) -> None:
        self.main.events.put(event)
        self.bar.events.put(event)
        if event["kind"] in SHOWS_BAR and not self.in_front():
            self.show_bar()

    def in_front(self) -> bool:
        user32 = ctypes.windll.user32
        return user32.GetForegroundWindow() == self.main.handle

    def show_bar(self) -> None:
        """Bottom centre, above the taskbar, without taking the keyboard from what you do."""
        from ctypes import wintypes

        self.idle_since = time.time()
        user32, area, box = ctypes.windll.user32, wintypes.RECT(), wintypes.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
        user32.GetWindowRect(self.bar.handle, ctypes.byref(box))
        x = (area.left + area.right - (box.right - box.left)) // 2
        y = area.bottom - (box.bottom - box.top) - 16
        # Always on top, no resize, do not activate, show.
        user32.SetWindowPos(wintypes.HWND(self.bar.handle), wintypes.HWND(-1), x, y, 0, 0, 0x0051)

    def hide_bar(self) -> None:
        ctypes.windll.user32.ShowWindowAsync(self.bar.handle, 0)

    def _hide_bar_when_done(self) -> None:
        while not self.quitting:
            time.sleep(0.5)
            voice, brain = self.app.voice, self.app.brain
            active = voice and voice.state in ("listening", "speaking", "thinking")
            working = any(t.id in self.app.spoken for t in list(brain.tasks.values()) if t.busy)
            if not self.bar.handle:
                continue
            if active or working or self.app.questions:
                self.idle_since = time.time()
            if self.in_front() or time.time() - self.idle_since > 7:
                self.hide_bar()

    # Things the page asks of the windows

    def open_window(self) -> None:
        from . import system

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

    def _hotkey(self) -> None:
        if not self.app.voice:
            self.open_window()
            return
        self.app.listen()
        if not self.in_front():
            self.show_bar()

    def _closing(self) -> bool | None:
        if self.quitting:
            return None
        threading.Thread(target=self.main.window.hide, daemon=True).start()
        if not self.app.config.ready:
            self.app.config.ready = True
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
