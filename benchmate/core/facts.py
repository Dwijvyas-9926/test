"""What must be true once a step is done, written down before the step runs.

A fact is plain data. So it can be kept with the step, and after a crash the disk can still be asked
whether the step had its effect.
"""

from __future__ import annotations

import hashlib
import os
import zipfile
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

MOST = 64 * 2**20  # a file above this is compared by its size only


class Fact(BaseModel, frozen=True):
    """One thing that can be looked up on the disk."""

    kind: Literal["there", "folder", "gone", "holds", "size", "opens", "changed"]
    path: str
    value: str = ""

    def wrong(self) -> str:
        """Empty if it is true, or else what is the case instead."""
        path = Path(self.path)
        try:
            if self.kind == "gone":
                return f"{path.name} is still there" if os.path.lexists(path) else ""
            if not path.exists():
                return f"{path} is not there"
            if self.kind == "folder":
                return "" if path.is_dir() else f"{path.name} is not a folder"
            if self.kind == "size":
                return "" if str(size(path)) == self.value else f"{path.name} is not complete"
            if self.kind == "holds":
                return "" if digest(path) == self.value else f"{path.name} says something else"
            if self.kind == "changed":
                return f"{path.name} did not change" if stamp(path) == self.value else ""
            if self.kind == "opens":
                return opens(path)
        except OSError as error:
            return f"{path.name} could not be looked at ({type(error).__name__})"
        return ""

    def says(self) -> str:
        """The evidence, in words, once it has turned out to be true."""
        name = Path(self.path).name or self.path
        return {"there": f"{name} is there", "folder": f"the folder {name} is there",
                "gone": f"{name} is gone from {Path(self.path).parent.name}",
                "holds": f"{name} has the right contents", "size": f"{name} is complete",
                "changed": f"{name} has changed", "opens": f"{name} can be opened"}[self.kind]


def there(path) -> Fact:
    return Fact(kind="there", path=str(path))


def folder(path) -> Fact:
    return Fact(kind="folder", path=str(path))


def gone(path) -> Fact:
    return Fact(kind="gone", path=str(path))


def opens_well(path) -> Fact:
    return Fact(kind="opens", path=str(path))


def holds(path, content: bytes) -> Fact:
    return Fact(kind="holds", path=str(path), value=hashlib.sha256(content).hexdigest())


def as_large_as(path, source) -> Fact:
    """For a copy or a move: as large as what it was made from, which is measured now."""
    return Fact(kind="size", path=str(path), value=str(size(Path(source))))


def other_than_now(path) -> Fact:
    return Fact(kind="changed", path=str(path), value=stamp(Path(path)))


def size(path: Path) -> int:
    if not path.is_dir():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def digest(path: Path) -> str:
    with path.open("rb") as file:
        found = hashlib.sha256()
        while piece := file.read(2**20):
            found.update(piece)
    return found.hexdigest()


def stamp(path: Path) -> str:
    """Changes with the contents. The time alone may be the same within a moment."""
    if not path.is_file():
        return ""
    return digest(path) if path.stat().st_size < MOST else str(path.stat().st_mtime_ns)


def opens(path: Path) -> str:
    """Whether a document can really be read, by reading it."""
    kind = path.suffix.lower()
    if not path.stat().st_size:
        return f"{path.name} is empty"
    try:
        if kind == ".pdf":
            from pypdf import PdfReader
            if not len(PdfReader(path).pages):
                return f"{path.name} has no pages"
        elif kind == ".docx":
            from docx import Document
            Document(str(path))
        elif kind == ".xlsx":
            from openpyxl import load_workbook
            load_workbook(path, read_only=True).close()
        elif kind == ".pptx":
            from pptx import Presentation
            Presentation(str(path))
        elif kind == ".zip":
            with zipfile.ZipFile(path) as packed:
                if broken := packed.testzip():
                    return f"{broken} in {path.name} is damaged"
    except Exception as error:  # every reader has its own way to say that a file is broken
        return f"{path.name} cannot be opened ({type(error).__name__})"
    return ""


def look(facts: list[Fact]) -> tuple[list[str], list[str]]:
    """What is as it should be, and what is not."""
    right, wrong = [], []
    for fact in facts:
        if problem := fact.wrong():
            wrong.append(problem)
        else:
            right.append(fact.says())
    return right, wrong
