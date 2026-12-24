"""Plain text from the kinds of file an engineer keeps: code, notes, PDFs and Office files."""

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
DRAWN = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
MAX_WORD_XML = 30_000_000
MAX_ROWS = 5000  # of one sheet
OLD = {".doc": "Word", ".xls": "Excel", ".ppt": "PowerPoint"}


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


def slides_text(path: Path) -> list[str]:
    """The words on each slide of a presentation."""
    slides = []
    try:
        with zipfile.ZipFile(path) as archive:
            names = [n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
            for name in sorted(names, key=lambda n: int(re.sub(r"\D", "", n))):
                stopping.check()
                if archive.getinfo(name).file_size > MAX_WORD_XML:
                    raise Unreadable("This presentation is too large.")
                tree = ElementTree.fromstring(archive.read(name))
                lines = ("".join(t.text or "" for t in p.iter(f"{DRAWN}t"))
                         for p in tree.iter(f"{DRAWN}p"))
                slides.append("\n".join(line for line in lines if line.strip()))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
        raise Unreadable("This presentation could not be read.") from error
    return slides


def sheet_text(path: Path) -> str:
    """Every sheet of an Excel file, a line for each row. A sum that Excel has not worked out yet
    is shown as its formula."""
    from openpyxl import load_workbook
    out = []
    try:
        values = load_workbook(path, read_only=True, data_only=True)
        formulas = load_workbook(path, read_only=True)
        try:
            for sheet, written in zip(values.worksheets, formulas.worksheets, strict=True):
                out.append(f"[sheet {sheet.title}]")
                for row, formula in zip(sheet.iter_rows(max_row=MAX_ROWS, values_only=True),
                                        written.iter_rows(max_row=MAX_ROWS, values_only=True),
                                        strict=False):
                    stopping.check()
                    cells = [_cell(f if v is None else v)
                             for v, f in zip(row, formula, strict=False)]
                    if any(cells):
                        out.append(" | ".join(cells).rstrip(" |"))
        finally:
            values.close()
            formulas.close()
    except stopping.Stopped:
        raise
    except Exception as error:  # a damaged file can fail in any way
        raise Unreadable("This Excel file could not be read.") from error
    return "\n".join(out)


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.10g}"
    return " ".join(str(value).removesuffix(" 00:00:00").split())


def office_text(path: Path) -> str | None:
    """The words in a Word, Excel or PowerPoint file. None for any other kind of file."""
    kind = path.suffix.lower()
    if kind in OLD:
        raise Unreadable(f"{path.name} is in an old {OLD[kind]} format. Save it as "
                         f"{kind}x first, and then I can read it.")
    if kind in (".docx", ".docm"):
        return word_text(path)
    if kind in (".xlsx", ".xlsm"):
        return sheet_text(path)
    if kind in (".pptx", ".pptm"):
        return "\n".join(f"[slide {n}]\n{text}\n" for n, text in enumerate(slides_text(path), 1))
    return None
