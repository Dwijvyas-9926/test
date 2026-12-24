"""Takes Benchmate off this laptop: python -m benchmate.remove. Windows' own list of programs and
remove.bat run it. With --quiet it asks nothing and keeps the memory, unless --forget is there."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import vault, windows
from .config import PROVIDERS, data_dir
from .fusion import NAME, Fusion
from .local_ai import find_ollama


def yes(question: str) -> bool:
    if "--quiet" in sys.argv:
        return "--forget" in sys.argv
    try:
        return input(f"{question} (y/N) ").strip().lower().startswith("y")
    except EOFError:
        return False


def from_claude() -> None:
    from .mcp_server import claude_folders

    for folder in claude_folders():
        path = folder / "claude_desktop_config.json"
        with contextlib.suppress(OSError, ValueError):
            settings = json.loads(path.read_text(encoding="utf-8-sig"))
            if settings.get("mcpServers", {}).pop("benchmate", None):
                path.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def main() -> None:
    windows.start_with_windows(False)
    link = Path(os.environ["APPDATA"], "Microsoft/Windows/Start Menu/Programs/Benchmate.lnk")
    link.unlink(missing_ok=True)
    from_claude()
    shutil.rmtree(Fusion.addins() / NAME, ignore_errors=True)
    print("Benchmate no longer starts, and is gone from the Start menu, Claude and Fusion.\n")
    if yes("Also delete what it remembers, its settings, routines and saved keys?"):
        for name in ("email", *PROVIDERS):
            vault.save(name, "")
        folder = data_dir()
        shutil.rmtree(folder, ignore_errors=True)
        print(f"Deleted {folder}" if not folder.exists() else f"Please delete {folder} yourself.")
    if (ollama := find_ollama()) and yes("Also delete its AI model? Ollama itself stays."):
        subprocess.run([ollama, "rm", "benchmate"], check=False)
    print("\nYour files in Documents\\Benchmate stay."
          + ("" if "--quiet" in sys.argv else " You can now delete this folder."))


if __name__ == "__main__":
    main()
