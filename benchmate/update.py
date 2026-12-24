"""Updates Benchmate in place, after you click Update. Nothing is changed before that."""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import __version__, rules

REPOSITORY = "Dwijvyas-9926/test"
VERSION_AT = f"https://raw.githubusercontent.com/{REPOSITORY}/main/benchmate/__init__.py"
FILES_AT = f"https://github.com/{REPOSITORY}/archive/refs/heads/main.zip"
HOME = Path(__file__).resolve().parents[1]
SKIP = {".venv", ".git", ".github"}


class UpdateError(Exception):
    pass


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as answer:
        return answer.read()


def _version(text: str) -> tuple[int, ...]:
    found = re.search(r"__version__ = \"(\d+(?:\.\d+)*)\"", text)
    return tuple(map(int, found[1].split("."))) if found else ()


def newer() -> str:
    """The version waiting on GitHub if it is newer than this one, otherwise ''."""
    if rules.off("updates"):
        return ""
    try:
        return newest()
    except OSError:
        return ""


def newest() -> str:
    """The same, but it raises OSError if GitHub cannot be reached."""
    found = _version(_get(VERSION_AT).decode(errors="replace"))
    mine = tuple(map(int, __version__.split(".")))
    return ".".join(map(str, found)) if found > mine else ""


def install(home: Path = HOME, pip: list[str] | None = None) -> None:
    """Replace the program's files and its packages. On any problem the old files come back."""
    if rules.off("updates"):
        raise UpdateError(rules.SAID)
    if (home / ".git").exists():
        raise UpdateError("This copy is a git checkout. Update it with git pull.")
    with tempfile.TemporaryDirectory() as folder:
        new, old = Path(folder) / "new", Path(folder) / "old"
        try:
            zipfile.ZipFile(io.BytesIO(_get(FILES_AT))).extractall(new)
            (source,) = new.iterdir()
            if not _version((source / "benchmate" / "__init__.py").read_text(encoding="utf-8")):
                raise UpdateError("The download is not Benchmate.")
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            raise UpdateError(f"The download failed: {error}") from error
        old.mkdir()
        names = [p.name for p in source.iterdir() if p.name not in SKIP]
        for name in names:
            if (home / name).exists():
                _copy(home / name, old / name)
        try:
            for name in names:
                _copy(source / name, home / name)
            run = subprocess.run(
                pip or [str(Path(sys.executable).with_name("python.exe")), "-m", "pip", "install",
                        "--quiet", "--disable-pip-version-check", "-e", str(home)],
                capture_output=True, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if run.returncode:
                raise UpdateError(f"Installing failed: {run.stderr.strip()[-300:]}")
        except (OSError, UpdateError) as error:
            for name in names:
                if (old / name).exists():
                    _copy(old / name, home / name)
            raise UpdateError(f"{error} The previous version is still in place.") from error


def _copy(source: Path, target: Path) -> None:
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
    else:
        shutil.copy2(source, target)
