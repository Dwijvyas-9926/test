"""Windows itself: sound, screen, windows on the desktop, media keys, power."""

from __future__ import annotations

import contextlib
import ctypes
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import stopping
from .windows import IS_WINDOWS, _require_windows

KEYS = {
    "volume up": 0xAF, "volume down": 0xAE, "mute": 0xAD, "next": 0xB0, "previous": 0xB1,
    "stop": 0xB2, "play": 0xB3,
}
NOT_WINDOWS = {"Program Manager", "Benchmate", "Benchmate bar", "Windows Input Experience"}
SETTINGS = {
    "wifi": "network-wifi", "wi-fi": "network-wifi", "bluetooth": "bluetooth",
    "display": "display", "sound": "sound", "battery": "powersleep", "update": "windowsupdate",
    "updates": "windowsupdate", "apps": "appsfeatures", "storage": "storagesense",
    "notifications": "notifications", "microphone": "privacy-microphone",
    "background": "personalization-background", "keyboard": "typing", "network": "network",
    "date": "dateandtime", "privacy": "privacy", "accounts": "yourinfo",
}


def make_way(x: int, y: int) -> None:
    """The mouse is about to be used here. Set by the window, whose small bar may be in the way."""


class ControlError(Exception):
    """Windows could not do it. The message says why."""


class NeedsYou(ControlError):
    """Trying another way would not help or could do harm. The user has to look first."""


class Several(ControlError):
    """The name fits more than one. Holds them as (name, what tells it apart)."""

    def __init__(self, name: str, found: list[tuple[str, str]]):
        super().__init__(f"{name} can mean: " + ", ".join(n for n, _ in found))
        self.name, self.found = name, found


class Gone(ControlError):
    """What the user once chose is no longer there."""


def waits_for_answer(handle: int) -> bool:
    """True when a dialog in front of this window has to be answered first."""
    return sys.platform == "win32" and not ctypes.windll.user32.IsWindowEnabled(handle)


def _press(code: int) -> None:
    _require_windows()
    user32 = ctypes.windll.user32
    user32.keybd_event(code, 0, 0, 0)
    user32.keybd_event(code, 0, 2, 0)


def _endpoint():
    _require_windows()
    from pycaw.pycaw import AudioUtilities

    try:
        import comtypes
        comtypes.CoInitialize()  # each thread that uses Windows audio has to do this once
        return AudioUtilities.GetSpeakers().EndpointVolume
    except Exception as error:
        raise ControlError("No speakers were found.") from error


def set_volume(percent: int) -> str:
    percent = max(0, min(100, percent))
    speakers = _endpoint()
    speakers.SetMasterVolumeLevelScalar(percent / 100, None)
    speakers.SetMute(percent == 0, None)
    return f"Volume is at {percent}%."


def volume() -> tuple[int, bool]:
    """(percent, muted)"""
    speakers = _endpoint()
    return round(speakers.GetMasterVolumeLevelScalar() * 100), bool(speakers.GetMute())


def change_volume(by: int) -> str:
    return set_volume(round(_endpoint().GetMasterVolumeLevelScalar() * 100) + by)


def mute(on: bool) -> str:
    _endpoint().SetMute(on, None)
    return "Muted." if on else "Sound is on."


def media(action: str) -> str:
    _press(KEYS[action])
    return {"play": "OK.", "next": "Next one.", "previous": "Going back.", "stop": "Stopped."}[
        action]


def _powershell(script: str) -> str:
    _require_windows()
    try:
        done = stopping.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script], 30,
            creationflags=subprocess.CREATE_NO_WINDOW, text=True)
    except subprocess.TimeoutExpired:
        raise ControlError("Windows did not answer in half a minute.") from None
    if done.returncode:
        raise ControlError((done.stderr or "Windows refused.").strip().splitlines()[0][:200])
    return done.stdout.strip()


def set_brightness(percent: int | None = None, by: int = 0) -> str:
    try:
        if percent is None:
            now = _powershell(
                "(Get-CimInstance -Namespace root/WMI WmiMonitorBrightness -ErrorAction Stop)"
                ".CurrentBrightness"
            )
            percent = int(now.split()[0]) + by
        percent = max(5, min(100, int(percent)))
        _powershell(
            "$ErrorActionPreference='Stop';"
            "Invoke-CimMethod -InputObject (Get-CimInstance -Namespace root/WMI "
            "WmiMonitorBrightnessMethods) -MethodName WmiSetBrightness "
            f"-Arguments @{{Timeout=[uint32]1;Brightness=[byte]{percent}}}"
        )
    except (ControlError, IndexError, ValueError) as error:
        raise ControlError("This screen's brightness cannot be changed from here.") from error
    return f"Brightness is at {percent}%."


def lock() -> str:
    _require_windows()
    ctypes.windll.user32.LockWorkStation()
    return "Locked."


BLOCKED = ("Windows does not let desktop programs use the microphone. Open Windows Settings > "
           "Privacy & security > Microphone and turn on \"Let desktop apps access your "
           "microphone\". Say or type \"open microphone settings\" and I'll take you there.")


def microphone_blocked() -> bool:
    """Whether Windows itself keeps the sound from us. The microphone then only sends silence."""
    if not IS_WINDOWS:
        return False
    import winreg
    path = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for place in ("microphone", r"microphone\NonPackaged"):
            with contextlib.suppress(OSError), winreg.OpenKey(root, rf"{path}\{place}") as key:
                if winreg.QueryValueEx(key, "Value")[0] == "Deny":
                    return True
    return False


def empty_bin() -> str:
    """Only after the user agreed: nothing in there can be brought back afterwards."""
    _require_windows()
    ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 1 | 2 | 4)  # no questions of its own
    return "The Recycle Bin is empty."


def locked() -> bool:
    """True on the lock screen. Someone else could be talking to the laptop then."""
    if not IS_WINDOWS:
        return False
    user32 = ctypes.windll.user32
    user32.OpenInputDesktop.restype = ctypes.c_void_p
    desktop = user32.OpenInputDesktop(0, False, 0x0100)
    if desktop:
        user32.CloseDesktop(ctypes.c_void_p(desktop))
    return not desktop


def idle_seconds() -> float:
    """How long since the user last touched the keyboard or mouse."""
    if not IS_WINDOWS:
        return 0

    class Last(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]
    last = Last(ctypes.sizeof(Last))
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last))
    return ((ctypes.windll.kernel32.GetTickCount() - last.time) & 0xFFFFFFFF) / 1000


def power(action: str, seconds: int = 20) -> str:
    _require_windows()
    if action == "sleep":
        ctypes.windll.powrprof.SetSuspendState(0, 0, 0)
        return "Good night."
    flag = {"shut down": "/s", "restart": "/r"}[action]
    subprocess.run(["shutdown", flag, "/t", str(seconds)], check=True)
    return f"The laptop will {action} in {seconds} seconds. Say \"cancel shutdown\" to stop it."


def screen_off() -> str:
    """Only the screen. A key or the mouse turns it on again."""
    _require_windows()
    ctypes.windll.user32.PostMessageW(ctypes.c_void_p(0xFFFF), 0x112, 0xF170, 2)
    return "The screen is off. Move the mouse to turn it on."


def settle(before: int, seconds: float = 6) -> None:
    """Wait until a window that was just opened is in front, so that the next step reaches it."""
    end = time.time() + seconds
    while in_front() in (before, 0) and time.time() < end:
        stopping.sleep(0.05)
    stopping.sleep(0.25)


def cancel_shutdown() -> str:
    _require_windows()
    done = subprocess.run(["shutdown", "/a"], capture_output=True)
    return "Cancelled." if done.returncode == 0 else "Nothing was shutting down."


def in_front() -> int:
    return ctypes.windll.user32.GetForegroundWindow() if IS_WINDOWS else 0


def exists(handle: int) -> bool:
    return bool(ctypes.windll.user32.IsWindow(handle)) if IS_WINDOWS else True


def area_of(handle: int) -> tuple[int, int, int, int]:
    """left, top, right, bottom on the screen."""
    from ctypes import wintypes

    area = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(handle, ctypes.byref(area))
    return area.left, area.top, area.right, area.bottom


def process_of(handle: int) -> int:
    from ctypes import wintypes

    process = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(handle, ctypes.byref(process))
    return process.value


def show_behind(handle: int) -> None:
    """A minimised window does not draw or load. Open it behind all others, without focus."""
    user32 = ctypes.windll.user32
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 4)
        user32.SetWindowPos(handle, 1, 0, 0, 0, 0, 0x13)  # bottom, same place, no focus
        stopping.sleep(0.6)


def click_behind(handle: int, x: int, y: int) -> None:
    """Hand a click to a window directly. The user's own mouse does not move."""
    from ctypes import wintypes

    user32, target = ctypes.windll.user32, handle

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(child, _):
        nonlocal target
        name = ctypes.create_unicode_buffer(80)
        user32.GetClassNameW(child, name, 80)
        if name.value == "Chrome_RenderWidgetHostHWND" and user32.IsWindowVisible(child):
            target = child
            return False
        return True
    user32.EnumChildWindows(handle, each, 0)
    point = wintypes.POINT(x, y)
    user32.ScreenToClient(target, ctypes.byref(point))
    place = (point.y & 0xFFFF) << 16 | point.x & 0xFFFF
    for message, buttons in ((0x200, 0), (0x201, 1), (0x202, 0)):
        user32.PostMessageW(target, message, buttons, place)
        time.sleep(0.05)


def minimised(handle: int) -> bool:
    return bool(ctypes.windll.user32.IsIconic(handle))


def screenshot(folder: Path, window: str = "") -> str:
    """The whole screen, or one program's window."""
    from PIL import ImageGrab

    area, name = None, "Screenshot"
    if window:
        handle, title, _ = find_window(window)
        bring_forward(handle)
        time.sleep(0.4)
        from ctypes import wintypes

        frame = wintypes.RECT()
        # The visible frame. GetWindowRect would include an invisible border.
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            handle, 9, ctypes.byref(frame), ctypes.sizeof(frame))
        area = (frame.left, frame.top, frame.right, frame.bottom)
        name = re.sub(r"[^\w -]+", "", title)[:40].strip() or name

    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{name} {datetime.now():%Y-%m-%d %H%M%S}.png"
    ImageGrab.grab(area, all_screens=True).save(file)
    return f"Saved {file}"


def open_settings(name: str) -> str:
    _require_windows()
    page = SETTINGS.get(name.lower().strip(), "")
    os.startfile(f"ms-settings:{page}")
    return f"Opened {name} settings." if page else "Opened Settings."


def radio(name: str, on: bool) -> str:
    """Turn Wi-Fi or Bluetooth on or off, and look whether it worked."""
    _require_windows()
    wanted, kind = ("Bluetooth", 3) if "blue" in name.lower() else ("Wi-Fi", 1)
    try:
        import asyncio

        from winrt.windows.devices.radios import Radio, RadioAccessStatus, RadioState

        async def switch() -> bool:
            if await Radio.request_access_async() != RadioAccessStatus.ALLOWED:
                return False
            state = RadioState.ON if on else RadioState.OFF
            found = [r for r in await Radio.get_radios_async() if int(r.kind) == kind]
            for one in found:
                await one.set_state_async(state)
            return bool(found) and all(r.state == state for r in found)
        if asyncio.run(switch()):
            return f"{wanted} is {'on' if on else 'off'}."
    except (ImportError, OSError, RuntimeError):
        pass
    open_settings(wanted.lower())
    return f"Windows did not let me switch {wanted}, so I opened its settings for you."


def dark_mode(on: bool) -> str:
    _require_windows()
    import winreg

    path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 0 if on else 1)
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "ImmersiveColorSet", 2, 500, None)
    return "Dark mode is on." if on else "Light mode is on."


def copy_files(files: list[Path]) -> None:
    """Put files on the clipboard, like Ctrl+C in Explorer."""
    paths = ",".join("'" + str(f).replace("'", "''") + "'" for f in files)
    _powershell(f"Set-Clipboard -LiteralPath {paths}")


def selected_files() -> list[str]:
    """What is selected in the File Explorer window nearest to the front."""
    for handle, _, program in windows_open():
        if program.lower() == "explorer.exe":
            out = _powershell(
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                "(New-Object -ComObject Shell.Application).Windows() | "
                f"Where-Object HWND -eq {handle} | "
                "ForEach-Object { $_.Document.SelectedItems() } | ForEach-Object Path")
            return [line.strip() for line in out.splitlines() if line.strip()]
    return []


def removable_drives() -> list[str]:
    import psutil
    return [p.mountpoint for p in psutil.disk_partitions() if "removable" in p.opts]


# Windows on the desktop


def windows_open() -> list[tuple[int, str, str]]:
    """Every normal window, front to back, as (handle, title, program)."""
    if not IS_WINDOWS:
        return []
    from ctypes import wintypes

    import psutil

    user32, dwm, found = ctypes.windll.user32, ctypes.windll.dwmapi, []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(handle, _):
        if not user32.IsWindowVisible(handle) or user32.GetWindow(handle, 4):
            return True
        hidden = ctypes.c_int()
        dwm.DwmGetWindowAttribute(handle, 14, ctypes.byref(hidden), 4)  # cloaked store apps
        title = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(handle, title, 300)
        if hidden.value or not title.value or title.value in NOT_WINDOWS:
            return True
        process = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(process))
        try:
            name = psutil.Process(process.value).name()
        except psutil.Error:
            name = ""
        found.append((handle, title.value, name))
        return True

    user32.EnumWindows(each, 0)
    return found


# Made for writing, so starting one to write in it is fine
WRITERS = re.compile(r"notepad(?:\+\+| plus plus)?|wordpad", re.I)
PROGRAMS = {"edge": "msedge", "microsoft edge": "msedge", "vs code": "code", "word": "winword",
            "microsoft word": "winword", "microsoft excel": "excel", "files": "explorer",
            "file explorer": "explorer", "powerpoint": "powerpnt", "google chrome": "chrome",
            "fusion": "fusion360", "autodesk fusion": "fusion360"}


def windows_of(name: str) -> list[tuple[int, str, str]]:
    """The open windows of one program, the front one first. A page or folder that only has the
    name in its title does not count."""
    def plain(text: str) -> str:
        return re.sub(r"[\W_]+", "", text.lower())
    wanted = {plain(name), PROGRAMS.get(name.lower().strip(), "")} - {""}

    def fits(title: str, program: str) -> bool:
        if plain(program.removesuffix(".exe")) in wanted:
            return True
        return program != "explorer.exe" and (
            plain(re.split(r" [-\u2013\u2014] ", title)[-1]) in wanted)
    return [w for w in windows_open() if fits(w[1], w[2].lower())]


def find_window(name: str) -> tuple[int, str, str]:
    """The window that best fits a spoken name such as "chrome" or "arduino". The front one wins."""
    return fitting(name)[0]


def fitting(name: str) -> list[tuple[int, str, str]]:
    """All windows that fit a name equally well, the front one first."""
    def plain(text: str) -> str:
        return re.sub(r"[\W_]+", " ", text.lower()).strip()
    wanted = plain(name)
    best, score = [], 0
    everything = windows_open()
    for window in everything:
        title, program = plain(window[1]), window[2].lower().removesuffix(".exe")
        points = 0
        if program == PROGRAMS.get(wanted, wanted):
            points = 4
        elif wanted and wanted in title:
            points = 3
        elif wanted and wanted.replace(" ", "") in plain(program).replace(" ", ""):
            points = 2
        elif wanted and all(w in title or w in program for w in wanted.split()):
            points = 1
        if points and points >= score:
            best, score = [*best, window] if points == score else [window], points
    if not best:
        names = ", ".join(sorted({w[1][:40] for w in everything})) or "none"
        raise ControlError(f"No open window matches {name}. Open windows: {names}")
    return best


def not_answering(handle: int) -> bool:
    return bool(IS_WINDOWS and ctypes.windll.user32.IsHungAppWindow(handle))


def bring_forward(handle: int, settle: float = 0.15) -> None:
    user32 = ctypes.windll.user32
    if user32.GetForegroundWindow() == handle and not user32.IsIconic(handle):
        return
    # The Async kind never waits for a program that hangs.
    if user32.IsIconic(handle):
        user32.ShowWindowAsync(handle, 9)
    _press(0xE8)  # Windows only lets the program with the last key press switch windows
    user32.SetForegroundWindow(handle)
    end = time.time() + settle
    while user32.GetForegroundWindow() != handle and time.time() < end:
        time.sleep(0.01)
    time.sleep(min(settle, 0.03))


def arrange(name: str, how: str, window: tuple[int, str, str] | None = None) -> str:
    """how: switch, close, minimise, maximise, left or right."""
    _require_windows()
    user32 = ctypes.windll.user32
    if window:
        pass
    elif name in ("", "this", "it", "window", "this window", "the window"):
        everything = windows_open()
        if not everything:
            raise ControlError("No window is open.")
        window = everything[0]
    else:
        window = find_window(name)
    handle, title, _ = window
    if how == "close":
        user32.PostMessageW(handle, 0x10, 0, 0)  # the same as clicking X, so it can ask to save
        return f"Closed {title}."
    if how == "minimise":
        user32.ShowWindowAsync(handle, 6)
        return f"Minimised {title}."
    bring_forward(handle)
    if how == "maximise":
        user32.ShowWindowAsync(handle, 3)
    elif how in ("left", "right"):
        from ctypes import wintypes

        area = wintypes.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
        width = (area.right - area.left) // 2
        user32.ShowWindow(handle, 9)
        left = area.left + (width if how == "right" else 0)
        user32.MoveWindow(handle, left, area.top, width, area.bottom - area.top, True)
    return f"{title} is in front." if how == "switch" else f"Done: {title}."


def show_desktop() -> str:
    _require_windows()
    user32 = ctypes.windll.user32
    for code, up in ((0x5B, 0), (0x44, 0), (0x44, 2), (0x5B, 2)):
        user32.keybd_event(code, 0, up, 0)
    return "Here is your desktop."
