"""Sets up the free AI that runs on this laptop: python -m benchmate.local_ai

Ollama runs the model. Its usual memory setting is too short for an assistant, so this makes a
copy called "benchmate" with a longer one. The copy shares the download and takes no extra space.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psutil

CONTEXT = 16384
# These models can only pick up again at a saved point, and Ollama saves one a batch before the end.
# With its usual batch, a thousand words of instructions were read again for every request.
BATCH = 128
SMALL, NORMAL = ("qwen3.5:2b", "1.9 GB"), ("qwen3.5:4b", "3.4 GB")


def pick_model(memory_gb: float) -> tuple[str, str]:
    return NORMAL if memory_gb > 9 else SMALL


def find_ollama() -> str | None:
    installed = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return shutil.which("ollama") or (str(installed) if installed.is_file() else None)


def is_running() -> bool:
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/version", timeout=3).close()
        return True
    except OSError:
        return False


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
                           text=True, encoding="utf-8", errors="replace").stdout
    return re.search(rf"num_batch\s+{BATCH}\b", shown) is not None


def make_model(ollama: str, base: str, download: bool = True) -> None:
    if download:
        subprocess.run([ollama, "pull", base], check=True)
    with tempfile.TemporaryDirectory() as folder:
        recipe = Path(folder) / "Modelfile"
        recipe.write_text(
            f"FROM {base}\nPARAMETER num_ctx {CONTEXT}\nPARAMETER num_batch {BATCH}\n",
            encoding="utf-8")
        subprocess.run([ollama, "create", "benchmate", "-f", str(recipe)], check=True)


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
    base, size = pick_model(memory)
    print(f"\nThis laptop has {memory:.0f} GB of memory. The free AI that fits is {base} ({size}).")
    if "--yes" not in sys.argv:
        answer = input("Download and install it now? You can also pick a web AI later. [Y/n] ")
        if answer.strip().lower() not in ("", "y", "yes"):
            print("Skipped. Choose an AI in Benchmate's Settings, or run setup.bat again.")
            return
    if not ollama:
        print("Installing Ollama, the program that runs it...")
        subprocess.run(
            ["winget", "install", "-e", "--id", "Ollama.Ollama", "--accept-source-agreements",
             "--accept-package-agreements"], check=False,
        )
        ollama = find_ollama()
        if not ollama:
            raise SystemExit("Install Ollama from https://ollama.com and run setup.bat again.")
        start(ollama)
    make_model(ollama, base)
    print("The AI on this laptop is ready.")


if __name__ == "__main__":
    main()
