"""What the laptop is doing right now: asked before the AI thinks, and answered at once."""

from __future__ import annotations

import ctypes
import re
import socket
from datetime import datetime
from pathlib import Path

import psutil

from . import system
from .windows import IS_WINDOWS

NAMES = {"winword": "Word", "powerpnt": "PowerPoint", "msedge": "Edge", "chrome": "Chrome",
         "explorer": "File Explorer", "code": "VS Code", "fusion360": "Fusion 360",
         "bambu-studio": "Bambu Studio", "excel": "Excel", "applicationframehost": ""}


def battery() -> tuple[int, bool] | None:
    """(percent, charging)"""
    found = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    return (round(found.percent), bool(found.power_plugged)) if found else None


def connected() -> bool:
    """Whether Windows has a network. Takes no time, but the internet behind it may be down."""
    if not IS_WINDOWS:
        return True
    return bool(ctypes.windll.wininet.InternetGetConnectedState(ctypes.byref(ctypes.c_ulong()), 0))


def online() -> bool:
    """Whether something on the internet answers. The address is the one Windows itself uses."""
    if not connected():
        return False
    try:
        socket.create_connection(("www.msftconnecttest.com", 80), 2.5).close()
        return True
    except OSError:
        return False


def programs() -> list[str]:
    """The open programs, the one in front first. Not their titles, as those can be private."""
    out = []
    for _, title, program in system.windows_open():
        name = re.sub(r"\.exe$", "", program, flags=re.I)
        out.append(NAMES.get(name.lower(), name) or title.split(" - ")[-1])
    return list(dict.fromkeys(filter(None, out)))


def windows_named() -> list[str]:
    """The open windows with their titles, for the AI on this laptop only."""
    out = []
    for _, title, program in system.windows_open():
        name = re.sub(r"\.exe$", "", program, flags=re.I)
        name = NAMES.get(name.lower(), name)
        out.append(f"\"{title[:70]}\" in {name}" if title and name else title or name)
    return list(dict.fromkeys(filter(None, out)))


def free_space() -> int:
    return psutil.disk_usage(Path.home().anchor).free // 10**9


def summary(titles: bool = False) -> str:
    """One line for the AI. titles: what the windows are called, which can be private."""
    parts = [f"{datetime.now():%A %d %B %Y, %H:%M}"]
    if power := battery():
        parts.append(f"battery {power[0]}%, {'charging' if power[1] else 'not charging'}")
    if not connected():
        parts.append("no internet")
    try:
        level, muted = system.volume()
        parts.append("sound muted" if muted else f"volume {level}%")
    except (system.ControlError, OSError):
        pass
    if free_space() < 10:
        parts.append(f"only {free_space()} GB of disk space free")
    if there := windows_named() if titles else programs():
        parts.append(f"in front: {there[0]}")
        if there[1:]:
            parts.append(f"also open: {', '.join(there[1:12])}")
    return "The laptop right now: " + "; ".join(parts)
