"""Sets up the free AI that runs on this laptop: python -m benchmate.local_ai, or a click on
Install in Settings > AI.

Ollama runs the model. Its usual memory setting is too short for an assistant, so this makes a
copy called "benchmate" with a longer one. The copy shares the download and takes no extra space.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

import psutil

URL = "http://127.0.0.1:11434"
CONTEXT = 16384
# These models can only pick up again at a saved point, and Ollama saves one a batch before the end.
# With its usual batch, a thousand words of instructions were read again for every request.
BATCH = 128
SMALL, NORMAL = ("qwen3.5:2b", "1.9 GB"), ("qwen3.5:4b", "3.4 GB")


class NotInstalled(RuntimeError):
    """Why the AI is not on the laptop, in plain words."""


def pick_model(memory_gb: float) -> tuple[str, str]:
    return NORMAL if memory_gb > 9 else SMALL


def find_ollama() -> str | None:
    installed = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return shutil.which("ollama") or (str(installed) if installed.is_file() else None)


def is_running() -> bool:
    try:
        urllib.request.urlopen(f"{URL}/api/version", timeout=3).close()
        return True
    except OSError:
        return False


def is_ready() -> bool:
    """Whether the model is there too, not only the program that runs it."""
    try:
        with urllib.request.urlopen(f"{URL}/api/tags", timeout=3) as answer:
            names = [m.get("name", "") for m in json.load(answer).get("models", [])]
    except (OSError, ValueError, AttributeError):
        return False
    return any(n.split(":")[0] == "benchmate" for n in names)


def what_fits() -> tuple[str, str]:
    """The model for this laptop, and how large the download is."""
    return pick_model(psutil.virtual_memory().total / 2**30)


def install(tell: Callable[[str, float | None], None]) -> None:
    """Everything for the AI on this laptop, after a click. tell(what is going on, which part of
    it is done). Raises NotInstalled."""
    ollama = find_ollama()
    if not ollama:
        tell("Installing Ollama, the program that runs it", None)
        ollama = get_ollama()
    tell("Starting Ollama", None)
    try:
        start(ollama)
    except SystemExit as error:
        raise NotInstalled("Ollama does not start. Open it from the Start menu, then try "
                           "again.") from error
    base, size = what_fits()
    said = f"Downloading the AI, {size}"
    tell(said, 0)
    try:
        for part in _pull(base):
            tell(said, part)
        tell("Getting it ready", None)
        make_model(ollama, base, download=False)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise NotInstalled(f"The download stopped: {error}. Click again to go on from "
                           "there.") from error


def _pull(base: str) -> Iterator[float]:
    """The download, as the part of it that is done. Ollama goes on where it stopped before."""
    request = urllib.request.Request(f"{URL}/api/pull", json.dumps({"model": base}).encode(),
                                     {"Content-Type": "application/json"})
    sizes, last = {}, 0.0
    with urllib.request.urlopen(request, timeout=300) as answer:
        for line in answer:
            said = json.loads(line)
            if said.get("error"):
                raise ValueError(said["error"])
            if said.get("total"):
                sizes[said.get("digest")] = (said.get("completed", 0), said["total"])
                part = sum(s[0] for s in sizes.values()) / sum(s[1] for s in sizes.values())
                if part - last > .004:
                    last = part
                    yield part
            elif said.get("status") == "success":
                return
    raise ValueError("it ended too early")


def get_ollama() -> str:
    try:
        subprocess.run(
            ["winget", "install", "-e", "--id", "Ollama.Ollama", "--accept-source-agreements",
             "--accept-package-agreements", "--silent"], check=False, stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), capture_output=True)
    except FileNotFoundError:
        pass  # Windows without winget
    if ollama := find_ollama():
        return ollama
    raise NotInstalled("Ollama could not be installed. Get it from https://ollama.com, then try "
                       "again.")


def start(ollama: str) -> None:
    if not is_running():
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        subprocess.Popen(
            [ollama, "serve"], creationflags=flags, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    for _ in range(60):
        if is_running():
            return
        time.sleep(1)
    raise SystemExit("Ollama did not start. Open it from the Start menu and run setup.bat again.")


def is_current(ollama: str) -> bool:
    shown = subprocess.run([ollama, "show", "benchmate", "--parameters"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return re.search(rf"num_batch\s+{BATCH}\b", shown) is not None


def make_model(ollama: str, base: str, download: bool = True) -> None:
    if download:
        subprocess.run([ollama, "pull", base], check=True)
    with tempfile.TemporaryDirectory() as folder:
        recipe = Path(folder) / "Modelfile"
        recipe.write_text(
            f"FROM {base}\nPARAMETER num_ctx {CONTEXT}\nPARAMETER num_batch {BATCH}\n",
            encoding="utf-8")
        subprocess.run([ollama, "create", "benchmate", "-f", str(recipe)], check=True,
                       creationflags=0 if sys.stdout else getattr(
                           subprocess, "CREATE_NO_WINDOW", 0))


def main() -> None:
    ollama = find_ollama()
    if ollama:
        start(ollama)
        listed = subprocess.run([ollama, "list"], capture_output=True, text=True).stdout
        if "benchmate:" in listed:
            if not is_current(ollama):  # made by an older version: change it, download nothing
                make_model(ollama, "benchmate", download=False)
            print("The AI on this laptop is ready.")
            return
    memory = psutil.virtual_memory().total / 2**30
    base, size = what_fits()
    print(f"\nThis laptop has {memory:.0f} GB of memory. The free AI that fits is {base} ({size}).")
    if "--yes" not in sys.argv:
        answer = input("Download and install it now? You can also pick a web AI later. [Y/n] ")
        if answer.strip().lower() not in ("", "y", "yes"):
            print("Skipped. Choose an AI in Benchmate's Settings, or run setup.bat again.")
            return
    if not ollama:
        print("Installing Ollama, the program that runs it...")
        try:
            ollama = get_ollama()
        except NotInstalled as error:
            raise SystemExit(str(error)) from error
        start(ollama)
    make_model(ollama, base)
    print("The AI on this laptop is ready.")


if __name__ == "__main__":
    main()
