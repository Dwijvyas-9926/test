"""Plain text from the kinds of file an engineer keeps: code, notes, PDFs and Word documents."""

from __future__ import annotations

import io
import logging
import re
import unicodedata
import zipfile
from collections.abc import Callable
from pathlib import Path
from xml.etree import ElementTree

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from . import stopping

logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # damaged files are common, not news

TEXT_TYPES = {
    ".txt", ".md", ".rst", ".csv", ".log", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".xml", ".html", ".css", ".js", ".ts", ".py", ".ipynb", ".c", ".h", ".cpp", ".hpp", ".cc",
    ".ino", ".s", ".asm", ".v", ".sv", ".vhd", ".vhdl", ".xdc", ".m", ".java", ".rs", ".go",
    ".sh", ".bat", ".ps1", ".tex", ".gcode", ".param",
}
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_WORD_XML = 30_000_000


class Unreadable(Exception):
    """The file has no text we can get at. The message says why."""


def pdf_pages(source: Path | bytes, limit: int | None = None,
              between: Callable[[], object] = stopping.check) -> list[str]:
    """between is called before every page, as a long PDF takes a while."""
    def read(page) -> str:
        between()
        return _letters((page.extract_text() or "").strip())
    try:
        reader = PdfReader(io.BytesIO(source) if isinstance(source, bytes) else source)
        if reader.is_encrypted and not reader.decrypt(""):
            raise Unreadable("This PDF is locked with a password.")
        return [read(page) for page in reader.pages[:limit]]
    except Unreadable:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError,
            RecursionError, NotImplementedError) as error:
        raise Unreadable(f"This PDF could not be read ({type(error).__name__}).") from error


def _letters(text: str) -> str:
    """Printed "fl" and "fi" are often one sign, and then "flew" would not be found."""
    return re.sub("[\ufb00-\ufb04]", lambda m: unicodedata.normalize("NFKC", m[0]), text)


def word_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_WORD_XML:
                raise Unreadable("This Word document is too large.")
            tree = ElementTree.fromstring(archive.read(info))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
        raise Unreadable("This Word document could not be read.") from error
    paragraphs = tree.iter(f"{WORD}p")
    return "\n".join("".join(t.text or "" for t in p.iter(f"{WORD}t")) for p in paragraphs)
