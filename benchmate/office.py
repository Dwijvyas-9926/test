"""Presentations, PDFs and archives."""

from __future__ import annotations

import contextlib
import os
import subprocess
import tempfile
import zipfile
from html import escape
from pathlib import Path

from . import stopping, windows, wordfile
from .tools import ToolError

PICTURES = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
EXPORT = {  # what each Office program is told, with the paths in the environment
    "Word": (".docx", ".doc", ".rtf", ".txt", ".odt"),
    "Excel": (".xlsx", ".xls", ".csv"),
    "PowerPoint": (".pptx", ".ppt"),
}
SCRIPTS = {
    "Word": "$a=New-Object -ComObject Word.Application;try{$d=$a.Documents.Open($env:BM_IN,$false,"
            "$true);$d.ExportAsFixedFormat($env:BM_OUT,17);$d.Close($false)}finally{$a.Quit()}",
    "Excel": "$a=New-Object -ComObject Excel.Application;$a.DisplayAlerts=$false;try{$d=$a."
             "Workbooks.Open($env:BM_IN,0,$true);$d.ExportAsFixedFormat(0,$env:BM_OUT);"
             "$d.Close($false)}finally{$a.Quit()}",
    "PowerPoint": "$a=New-Object -ComObject PowerPoint.Application;$d=$a.Presentations.Open("
                  "$env:BM_IN,-1,0,0);$d.SaveAs($env:BM_OUT,32);$d.Close();"
                  "if($a.Presentations.Count -eq 0){$a.Quit()}",
}


def free(path: Path) -> Path:
    first, number = path, 2
    while path.exists():
        path, number = first.with_name(f"{first.stem} {number}{first.suffix}"), number + 1
    return path


def presentation(path: Path, title: str, slides: list[dict]) -> None:
    """slides: [{"title": ..., "points": [...]}]"""
    from pptx import Presentation

    show = Presentation()
    show.slide_width, show.slide_height = 12192000, 6858000
    first = show.slides.add_slide(show.slide_layouts[0])
    first.shapes.title.text = title
    for slide in slides:
        page = show.slides.add_slide(show.slide_layouts[1])
        page.shapes.title.text = str(slide.get("title", ""))
        box = page.placeholders[1].text_frame
        for i, point in enumerate(slide.get("points", [])):
            line = box.paragraphs[0] if i == 0 else box.add_paragraph()
            line.text = str(point)
    for page in show.slides:  # the template is made for the narrower 4:3
        for shape in page.placeholders:
            shape.left, shape.top, shape.width, shape.height = (
                838200, shape.top, 10515600, shape.height)
    show.save(str(path))


def pdf(source: Path) -> Path:
    target, kind = free(source.with_suffix(".pdf")), source.suffix.lower()
    if kind == ".pdf":
        raise ToolError(f"{source.name} is a PDF already.")
    if kind in PICTURES:
        from PIL import Image

        with Image.open(source) as image:
            image.convert("RGB").save(target)
        return target
    program = next((p for p, kinds in EXPORT.items() if kind in kinds), "")
    if not program:
        raise ToolError(f"I can't turn {kind or 'that'} files into a PDF.")
    if not windows.has_office(program):
        return _printed(source, target, program)
    with contextlib.suppress(subprocess.TimeoutExpired):
        done = stopping.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "$ErrorActionPreference='Stop';" + SCRIPTS[program]], 60,
            env=os.environ | {"BM_IN": str(source), "BM_OUT": str(target)},
            creationflags=windows.NO_WINDOW)
        if not done.returncode and target.exists():
            return target
    return _printed(source, target, program)


def _printed(source: Path, target: Path, program: str) -> Path:
    """Without Office: Word documents and text are printed by the browser that is there anyway."""
    from docx.opc.exceptions import PackageNotFoundError

    kind = source.suffix.lower()
    if kind not in (".docx", ".txt"):
        raise ToolError(f"To turn {kind} files into a PDF I need Microsoft {program} on this "
                        "laptop, and it did not answer.")
    if kind == ".docx":
        try:
            page = wordfile.as_page(source)
        except (KeyError, ValueError, PackageNotFoundError, zipfile.BadZipFile) as error:
            raise ToolError(f"{source.name} could not be read as a Word document.") from error
    else:
        text = escape(source.read_text(encoding="utf-8", errors="replace"))
        page = (f'<!DOCTYPE html><meta charset="utf-8"><title>{escape(source.stem)}</title>'
                f'<style>{wordfile.STYLE}</style><p>{text}</p>')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        file = Path(folder) / "page.html"
        file.write_text(page, encoding="utf-8")
        for browser in windows.printers():
            try:
                stopping.run(
                    [browser, "--headless", "--disable-gpu", "--no-first-run",
                     "--disable-extensions", f"--user-data-dir={Path(folder) / 'profile'}",
                     "--no-pdf-header-footer", f"--print-to-pdf={target}", file.as_uri()],
                    60, creationflags=windows.NO_WINDOW)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if target.exists() and target.stat().st_size:
                return target
    raise ToolError("The PDF could not be made. It needs Microsoft Edge, Chrome or Word.")


def archive(paths: list[Path], target: Path) -> Path:
    target = free(target)
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as file:
        for path in paths:
            if path.is_file():
                file.write(path, path.name)
            for inner in sorted(path.rglob("*")) if path.is_dir() else ():
                if inner.is_file():
                    file.write(inner, Path(path.name) / inner.relative_to(path))
    return target
