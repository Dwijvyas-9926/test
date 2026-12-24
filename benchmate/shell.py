"""The commands Benchmate may run, and nothing else.

There is no shell behind this. A command is one known program with arguments that fit, so there is
nothing to chain, redirect or hide. What only looks runs at once. What installs, changes or uploads
something waits for a click.
"""

from __future__ import annotations

import contextlib
import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import psutil

from . import stopping
from .windows import NO_WINDOW

WORD = r"[\w.@:/=,+~-]+"
NAME = r"[A-Za-z0-9][\w.-]*"  # never starts with a dash, so it is not an option
PORT = r"(?:COM\d+|/dev/tty\w+)"
LOOKS = {  # these only show something
    "ipconfig": r"(?:/all)?", "hostname": r"", "whoami": r"", "getmac": r"", "systeminfo": r"",
    "tasklist": r"(?:/svc|/v)?", "netstat": r"(?:-[abno]+)?", "arp": r"-a", "driverquery": r"",
    "ping": rf"(?:-n \d{{1,3}} )?{NAME}|{NAME} -n \d{{1,3}}", "nslookup": NAME,
    "tracert": rf"(?:-h \d+ )?{NAME}", "where": NAME, "nvidia-smi": r"",
    "git": r"(?:status|log|diff|show)(?: (?!--ext|--output|--exec|-c\b)[\w.-]+)*"
           r"|branch(?: -[avr]+)?|remote(?: -v)?|tag(?: -l)?",
    "port": r"\d{1,5}",
    "python": r"(?:--version|-V|-m pip (?:list|check|--version))",
    "py": r"(?:--version|-0p?|-m pip (?:list|check))",
    "pip": rf"(?:list|check|--version|show {NAME})", "node": r"(?:--version|-v)",
    "npm": r"(?:--version|-v|list)", "java": r"-version", "gcc": r"--version",
    "ollama": r"(?:list|ps|--version)", "docker": r"(?:ps|images|--version)",
    "code": r"(?:--version|--list-extensions)", "winget": rf"(?:list|search {NAME}|show {NAME})",
    "arduino-cli": rf"(?:version|(?:board|core|lib) (?:list|listall|search)(?: {NAME})?"
                   rf"|lib examples {NAME})",
    "platformio": r"(?:device list|--version|system info)", "kicad-cli": r"(?:version|--version)",
}
CHANGES = {  # these wait for a click
    "pip": rf"(?:install|uninstall -y)(?: {NAME}(?:==[\w.]+)?)+", "npm": rf"install {NAME}",
    "winget": rf"(?:install|upgrade|uninstall)(?: -e)?(?: --id)? {NAME}",
    "arduino-cli": rf"(?:core|lib) (?:install|upgrade|uninstall|update-index)(?: {WORD})?"
                   rf"|compile (?:--fqbn {WORD} )?(?P<path1>.+)"
                   rf"|upload -p {PORT} (?:--fqbn {WORD} )?(?P<path2>.+)",
    "platformio": rf"run(?: -t upload)?(?: --upload-port {PORT})?",
    "git": r"add (?:-A|\.)|commit -m .+|pull|push|init|stash(?: pop)?",
    "python": r"(?P<path3>[^-].*\.py)",
}
SAME = {"python3": "python", "pio": "platformio", "tracert.exe": "tracert"}
KNOWN = ("port NUMBER (who uses it), ipconfig, ping, netstat, tasklist, systeminfo, git, python "
         "and pip, npm, winget, arduino-cli and platformio")


class NotAllowed(ValueError):
    pass


def parse(command: str, check: Callable[[str], Path]) -> tuple[list[str], bool]:
    """The program with its arguments, and whether it only looks at something.

    check: says whether a file may be used, and returns where it is."""
    command = command.strip()
    if re.search(r"[|&;<>`$%^\n\r(){}]", re.sub(r'"[^"]*"', "", command)) or re.search(
            r'"[^"]*[`$%\n\r][^"]*"', command):
        raise NotAllowed("I run one plain command at a time, without anything chained to it.")
    try:
        parts = [p.strip('"') for p in shlex.split(command, posix=False)]
    except ValueError as error:
        raise NotAllowed(f"That command is not complete: {error}.") from error
    if not parts:
        raise NotAllowed("Which command?")
    program = parts[0].lower().removesuffix(".exe")
    program, rest = SAME.get(program, program), parts[1:]
    text = " ".join(rest)
    if program in LOOKS and re.fullmatch(LOOKS[program], text, re.I):
        return [program, *rest], True
    if program in CHANGES and (match := re.fullmatch(CHANGES[program], text, re.I)):
        for path in filter(None, match.groupdict().values()):
            start = text.index(path)
            count = len(text[:start].split())
            rest = [*rest[:count], str(check(path))]
        return [program, *rest], False
    raise NotAllowed(f"I may not run that. The ones I can run are {KNOWN}. For anything else, "
                     "open a terminal and run it yourself.")


def find(program: str, folder: Path) -> str:
    """Where the program is. One that lies in the folder itself could be planted there."""
    before = os.environ.get("NoDefaultCurrentDirectoryInExePath")
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
    try:
        found = shutil.which(program)
    finally:
        if before is None:
            os.environ.pop("NoDefaultCurrentDirectoryInExePath")
        else:
            os.environ["NoDefaultCurrentDirectoryInExePath"] = before
    if not found or Path(found).resolve().parent == folder.resolve():
        raise NotAllowed(f"{program} is not installed on this laptop.")
    return found


def who_uses(port: int) -> str:
    """The programs that hold a network port."""
    found = {}
    for one in psutil.net_connections("inet"):
        if one.laddr and one.laddr.port == port and one.pid:
            with contextlib.suppress(psutil.Error):
                found[one.pid] = f"{psutil.Process(one.pid).name()} (number {one.pid})" + (
                    ", which waits for connections" if one.status == psutil.CONN_LISTEN else "")
    return f"Port {port} is used by {'; '.join(found.values())}." if found else (
        f"Nothing uses port {port}.")


def run(parts: list[str], folder: Path) -> str:
    if parts[0] == "port":
        return who_uses(int(parts[1]))
    try:
        done = stopping.run([find(parts[0], folder), *parts[1:]], 300, cwd=folder,
                            creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "It was still running after five minutes, so it was stopped."
    text = (done.stdout + done.stderr).decode("utf-8", errors="replace").strip()
    return f"{text[:6000] or 'Finished with no output.'}" + (
        f"\n[It failed, exit code {done.returncode}]" if done.returncode else "")
