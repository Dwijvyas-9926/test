"""The Windows-specific pieces: opening files, starting apps, and the global hotkey."""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

from . import stopping

IS_WINDOWS = sys.platform == "win32"

BROWSERS = {
    "chrome": "chrome.exe", "edge": "msedge.exe", "firefox": "firefox.exe",
    "brave": "brave.exe", "opera": "opera.exe",
}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MODIFIERS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
KEYS = {"space": 0x20, "enter": 0x0D, "tab": 0x09}


def _require_windows() -> None:
    if not IS_WINDOWS:
        raise OSError("This action only works on Windows.")


def open_with_default(path: Path) -> None:
    _require_windows()
    os.startfile(path)


def can_open(path: Path) -> bool:
    """Whether a program is set up for this kind of file. Without one, Windows would put up a
    question that is of no use to someone who only wanted a file made."""
    if not IS_WINDOWS or path.is_dir():
        return True
    size, unknown_is_no, executable = ctypes.c_ulong(0), 0x400, 2
    return ctypes.windll.shlwapi.AssocQueryStringW(
        unknown_is_no, executable, path.suffix, None, None, ctypes.byref(size)) in (0, 1)


def _object(name: str):
    """One of the objects Windows offers to programs, used right here. Asking through PowerShell
    takes seconds, and on a busy laptop up to a minute."""
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()  # not undone: objects may outlive this call
    return comtypes.client.CreateObject(name, dynamic=True)


def list_apps() -> list[dict]:
    """Everything in the Start menu, as {"Name", "AppID"}."""
    _require_windows()
    with contextlib.suppress(Exception):  # an unusual Windows: ask the slow way
        items = _object("Shell.Application").NameSpace("shell:AppsFolder").Items()
        found = [items.Item(i) for i in range(items.Count)]
        if apps := [{"Name": i.Name, "AppID": i.Path} for i in found if i.Name and i.Path]:
            return apps
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name,AppID)"
    )
    return _listed(script)


def _listed(script: str) -> list[dict]:
    done = stopping.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                        60, creationflags=NO_WINDOW)
    if done.returncode:
        raise OSError("Windows did not say which programs there are.")
    return json.loads(done.stdout.decode("utf-8-sig") or "[]")


def list_programs() -> list[dict]:
    """Start menu shortcuts with the program behind each, as {"Name", "Target"}."""
    _require_windows()
    with contextlib.suppress(Exception):
        shell, found = _object("WScript.Shell"), []
        for place in ("Programs", "AllUsersPrograms", "Desktop", "AllUsersDesktop"):
            for file in Path(shell.SpecialFolders(place)).rglob("*.lnk"):
                with contextlib.suppress(Exception):  # a broken shortcut
                    target = shell.CreateShortcut(str(file)).TargetPath
                    if target.lower().endswith(".exe"):
                        found.append({"Name": file.stem, "Target": target})
        if found:
            return found
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $w=New-Object -ComObject WScript.Shell;"
        "$d=[Environment]::GetFolderPath('Programs'),[Environment]::GetFolderPath("
        "'CommonPrograms'),[Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath("
        "'CommonDesktopDirectory');"
        "ConvertTo-Json -Compress @(Get-ChildItem $d -Recurse -Filter *.lnk -ErrorAction "
        "SilentlyContinue | ForEach-Object { $t=$w.CreateShortcut($_.FullName).TargetPath;"
        "if ($t -like '*.exe') {[pscustomobject]@{Name=$_.BaseName;Target=$t}} })"
    )
    return _listed(script)


def start_with_file(program: str, file: Path) -> None:
    _require_windows()
    subprocess.Popen([program, str(file)], cwd=str(Path(program).parent))


def run_command(command: str, folder: Path) -> str:
    """One PowerShell command. The user has always read and approved it first."""
    _require_windows()
    try:
        done = stopping.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command],
            120, cwd=folder, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "It was still running after two minutes, so it was stopped."
    text = (done.stdout + done.stderr).decode("utf-8", errors="replace").strip()
    return f"{text[:6000] or 'Finished with no output.'}" + (
        f"\n[exit code {done.returncode}]" if done.returncode else "")


def start_app(app_id: str) -> None:
    _require_windows()
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])


def open_url(url: str, browser: str = "default") -> None:
    _require_windows()
    if browser == "default":
        os.startfile(url)
    else:
        subprocess.Popen([_browser_path(browser), url])


def _browser_path(browser: str) -> str:
    import winreg

    key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{BROWSERS[browser]}"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            return winreg.QueryValue(hive, key).strip('"')
        except OSError:
            continue
    raise OSError(f"{browser} is not installed.")


def has_office(program: str) -> bool:
    """program: Word, Excel or PowerPoint."""
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, f"{program}.Application").Close()
    except OSError:
        return False
    return True


def printers() -> list[str]:
    """Browsers that can print a page to a PDF without showing a window. Edge is always there."""
    found = []
    for browser in ("edge", "chrome"):
        with contextlib.suppress(OSError, ImportError):
            found.append(_browser_path(browser))
    return found


def parse_hotkey(text: str) -> tuple[int, int]:
    """'ctrl+alt+space' -> (modifier flags, virtual key code)."""
    *modifiers, key = [part.strip().lower() for part in text.split("+")]
    if not modifiers or any(m not in MODIFIERS for m in modifiers):
        raise ValueError(f"Hotkey {text!r} needs ctrl, alt, shift or win, then a key.")
    if key in KEYS:
        code = KEYS[key]
    elif len(key) == 1 and key.isascii() and key.isalnum():
        code = ord(key.upper())
    else:
        raise ValueError(f"Unknown key in hotkey: {key!r}.")
    return sum({MODIFIERS[m] for m in modifiers}), code


def listen_for_hotkey(text: str, on_press) -> None:
    """Register the hotkey and call on_press from a background thread each time it is used.

    Raises OSError if another program (or another Benchmate) already owns the hotkey.
    """
    _require_windows()
    modifiers, key = parse_hotkey(text)
    ready = threading.Event()
    registered = []

    def loop():
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        registered.append(bool(user32.RegisterHotKey(None, 1, modifiers | 0x4000, key)))
        ready.set()
        message = wintypes.MSG()
        while registered[0] and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x0312:  # WM_HOTKEY
                with contextlib.suppress(Exception):  # the next press must still work
                    on_press()

    threading.Thread(target=loop, daemon=True, name="hotkey").start()
    ready.wait(5)
    if registered != [True]:
        raise OSError(f"{text} is already used by another program.")


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def starts_with_windows() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, "Benchmate")
        return True
    except OSError:
        return False


def start_with_windows(on: bool) -> None:
    _require_windows()
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            python = Path(sys.executable).with_name("pythonw.exe")
            command = f'"{python}" -m benchmate --hidden'
            winreg.SetValueEx(key, "Benchmate", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "Benchmate")
            except FileNotFoundError:
                pass
