"""Updates Benchmate in place, after you click Update. Nothing is changed before that.

Only a published release is installed, never what is on GitHub in between. GitHub itself works out
the checksum of every file of a release. A file that does not match it is refused, and so is one
that is older than this version or that does not start. This does not help if somebody takes over
the account that publishes: that needs a signature, with a key that is not on GitHub.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import NamedTuple

from . import __version__, rules

REPOSITORY = "Dwijvyas-9926/test"
NEWEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
FILES = f"https://github.com/{REPOSITORY}/releases/download/"
NAME = "benchmate.zip"
HOME = Path(__file__).resolve().parents[1]
SKIP = {".venv", ".git", ".github"}


class UpdateError(Exception):
    pass


class Release(NamedTuple):
    version: str
    url: str
    size: int
    sha256: str


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as answer:
        return answer.read()


def _version(text: str) -> tuple[int, ...]:
    found = re.search(r"__version__ = \"(\d+(?:\.\d+)*)\"", text)
    return tuple(map(int, found[1].split("."))) if found else ()


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(map(int, version.split("."))) if re.fullmatch(r"\d+(\.\d+)*", version) else ()


def _release() -> Release | None:
    """The newest release with its files and their checksum. None if there is none."""
    try:
        said = json.loads(_get(NEWEST))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise
    except ValueError:
        return None
    version = str(said.get("tag_name", "")).removeprefix("v")
    for file in said.get("assets", []):
        kind, _, digest = str(file.get("digest") or "").partition(":")
        url = str(file.get("browser_download_url"))
        if file.get("name") == NAME and _numbers(version) and kind == "sha256" and (
                url.startswith(FILES)):
            return Release(version, url, int(file.get("size", 0)), digest.lower())
    return None


def _checked(release: Release) -> bytes:
    data = _get(release.url)
    if len(data) != release.size or hashlib.sha256(data).hexdigest() != release.sha256:
        raise UpdateError("The download is not the file that was published, so I did not install "
                          "it. Try again later.")
    return data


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
    release = _release()
    return release.version if release and _numbers(release.version) > _numbers(__version__) else ""


def install(home: Path = HOME, pip: list[str] | None = None,
            start: list[str] | None = None) -> None:
    """Replace the program's files and its packages. On any problem the old files come back."""
    if rules.off("updates"):
        raise UpdateError(rules.SAID)
    if (home / ".git").exists():
        raise UpdateError("This copy is a git checkout. Update it with git pull.")
    try:
        release = _release()
        if not release or _numbers(release.version) <= _numbers(__version__):
            raise UpdateError(f"Version {__version__} is the newest.")
        data = _checked(release)
    except OSError as error:
        raise UpdateError(f"The download failed: {error}") from error
    with tempfile.TemporaryDirectory() as folder:
        new, old = Path(folder) / "new", Path(folder) / "old"
        try:
            zipfile.ZipFile(io.BytesIO(data)).extractall(new)
            (source,) = new.iterdir()
            if _version((source / "benchmate" / "__init__.py").read_text(
                    encoding="utf-8")) != _numbers(release.version):
                raise UpdateError(f"The download is not Benchmate {release.version}.")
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
            python = str(Path(sys.executable).with_name("python.exe"))
            for command, problem in (
                (pip or [python, "-m", "pip", "install", "--quiet",
                         "--disable-pip-version-check", "-e", str(home)], "Installing failed"),
                (start or [python, "-c", "import benchmate.ui, benchmate.brain"],
                 "The new version does not start"),
            ):
                run = subprocess.run(command, capture_output=True, text=True, cwd=home,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if run.returncode:
                    raise UpdateError(f"{problem}: {run.stderr.strip()[-300:]}")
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
