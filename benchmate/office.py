"""Presentations, PDFs and archives."""

from __future__ import annotations

import os
import subprocess
import zipfile
from pathlib import Path

from . import windows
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
    if not windows.IS_WINDOWS:
        raise ToolError("This only works on Windows.")
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "$ErrorActionPreference='Stop';" + SCRIPTS[program]],
        env=os.environ | {"BM_IN": str(source), "BM_OUT": str(target)},
        capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
    if done.returncode or not target.exists():
        raise ToolError(f"That needs Microsoft {program} on this laptop, and it did not answer.")
    return target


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
