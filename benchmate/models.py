"""Downloads the voice models once: python -m benchmate.models

Each file is checked against the size and fingerprint recorded here before it is used.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from collections.abc import Callable
from pathlib import Path

import psutil

from .config import data_dir

HOST = "https://huggingface.co"
LIST = Path(__file__).with_name("models.json")


def folder() -> Path:
    return data_dir() / "models"


def wanted() -> list[dict]:
    """The files this laptop needs. The larger, more accurate hearing model needs some memory."""
    big = psutil.virtual_memory().total > 7 * 2**30
    files = json.loads(LIST.read_text(encoding="utf-8"))
    return [f for f in files if f.get("size_class", "") in ("", "big" if big else "small")]


def ready() -> bool:
    return all(
        (folder() / f["to"]).is_file() and (folder() / f["to"]).stat().st_size == f["size"]
        for f in wanted()
    )


def download(progress: Callable[[float], None] = lambda part: None) -> None:
    files = wanted()
    total, done = sum(f["size"] for f in files), 0
    for file in files:
        target = folder() / file["to"]
        if target.is_file() and target.stat().st_size == file["size"]:
            done += file["size"]
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(target.suffix + ".part")
        url = f"{HOST}/{file['repo']}/resolve/{file['revision']}/{file['path']}"
        digest, size = hashlib.sha256(), 0
        with urllib.request.urlopen(url, timeout=60) as source, part.open("wb") as out:
            while chunk := source.read(1 << 18):
                out.write(chunk)
                digest.update(chunk)
                size += len(chunk)
                progress((done + size) / total)
        if digest.hexdigest() != file["sha256"]:
            part.unlink()
            raise OSError(f"{file['path']} arrived damaged. Run this again.")
        part.replace(target)
        done += file["size"]


def main() -> None:
    if ready():
        print("The voice is ready.")
        return
    size = sum(f["size"] for f in wanted()) / 1e6
    print(f"Downloading the voice ({size:.0f} MB, one time)...")

    def show(part: float) -> None:
        sys.stdout.write(f"\r  {part:4.0%}")
        sys.stdout.flush()
    download(show)
    print("\nThe voice is ready.")


if __name__ == "__main__":
    main()
