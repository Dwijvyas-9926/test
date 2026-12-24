"""What the laptop is doing right now: asked before the AI thinks, and answered at once."""

from __future__ import annotations

import contextlib
import ctypes
import re
import socket
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import psutil

from . import stopping, system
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


KNOWN = NAMES | {
    "ollama": "the free AI on this laptop", "ollama_llama_server": "the free AI on this laptop",
    "llama-server": "the free AI on this laptop", "benchmate": "Benchmate",
    "pythonw": "Python (Benchmate runs in it)", "python": "Python",
    "msmpeng": "the virus scanner of Windows", "searchindexer": "Windows search",
    "tiworker": "Windows Update", "trustedinstaller": "Windows Update", "dwm": "the Windows "
                                                                               "desktop",
    "msedgewebview2": "web pages inside programs", "onedrive": "OneDrive", "system": "Windows",
    "svchost": "Windows services", "bambu-studio": "Bambu Studio", "whatsapp": "WhatsApp"}
IDLE = {"system idle process", "memory compression", "memcompression", "registry", ""}


def _said(name: str) -> str:
    name = re.sub(r"\.exe$", "", name, flags=re.I)
    return KNOWN.get(name.lower(), "") or name


def busy(wait: float = 1.0, about: str = "") -> str:
    """What makes the laptop slow: measured over a second, the likely cause first. about: only
    who uses most "memory" or does most "work"."""
    there = []
    for one in psutil.process_iter(["name", "memory_info"]):
        with contextlib.suppress(psutil.Error, OSError):
            one.cpu_percent()
            there.append(one)
    psutil.cpu_percent()
    stopping.sleep(wait)
    whole, cores = psutil.cpu_percent(), psutil.cpu_count() or 1
    working, room = {}, {}
    for one in there:
        name = one.info["name"] or ""
        if one.pid == 0 or name.lower().removesuffix(".exe") in IDLE:
            continue
        name = _said(name)
        with contextlib.suppress(psutil.Error, OSError):
            working[name] = working.get(name, 0) + one.cpu_percent() / cores
        if one.info["memory_info"]:
            room[name] = room.get(name, 0) + one.info["memory_info"].rss
    if about == "memory":
        return "Most memory: " + _most(room, 0, _gigabytes, 5) + "."
    if about:
        return ("Working hardest right now: " + _most(working, 0.5, _percent, 5) + "."
                if max(working.values(), default=0) >= 0.5 else "Nothing works hard right now.")
    return verdict(whole, working, psutil.virtual_memory(), room, free_space(), battery(),
                   (time.time() - psutil.boot_time()) / 86400)


def _percent(value: float) -> str:
    return f"{value:.0f}%"


def _gigabytes(value: float) -> str:
    return f"{value / 2**30:.1f} GB" if value >= 2**29 else f"{value / 2**20:.0f} MB"


def _most(of: dict[str, float], least: float, shown: Callable[[float], str], count: int = 3) -> str:
    top = sorted(of.items(), key=lambda item: -item[1])[:count]
    return ", ".join(f"{name} {shown(value)}" for name, value in top if value >= least)


def verdict(whole: float, working: dict[str, float], memory, room: dict[str, int], free: int,
            power: tuple[int, bool] | None, days: float) -> str:
    """whole: percent of the processor in use. working: by program. room: bytes by program."""
    found, first = [], ""
    top, large = _most(working, 3, _percent), _most(room, 2**28, _gigabytes)
    if memory.percent >= 85:
        name = max(room, key=room.get) if room else ""
        first = f"The memory is nearly full, {memory.percent:.0f}%."
        found.append(f"Closing {name} helps most." if name and name not in KNOWN.values() else
                     "Closing what you do not need helps most.")
    if whole >= 70:
        name = max(working, key=working.get) if working else ""
        first = f"{first} The processor is at {whole:.0f}%" + (
            f", mostly {name}." if name else ".")
    if free < 10:
        found.append(f"Only {free} GB are free on the disk. Windows needs about 10.")
    if days > 7:
        found.append(f"It has been on for {days:.0f} days. Restarting often helps.")
    if power and not power[1]:
        found.append("It runs on battery, and Windows is slower then." if power[0] > 20 else
                     "The battery is low, and Windows is slower then.")
    start = first.strip() or "Nothing is overloaded right now."
    return "\n".join(filter(None, (
        " ".join([start, *found]),
        f"Processor {whole:.0f}%" + (f": {top}" if top else ""),
        f"Memory {memory.percent:.0f}% of {memory.total / 2**30:.0f} GB"
        + (f": {large}" if large else ""))))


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
