"""Writes a Word document from plain text with # headings, - lists and | tables |."""

from __future__ import annotations

import re
from pathlib import Path


def write(path: Path, title: str, text: str) -> None:
    from docx import Document

    document = Document()
    document.core_properties.title = title
    document.add_heading(title, 0)
    table: list[list[str]] = []
    for line in [*text.splitlines(), ""]:
        line = line.rstrip()
        if line.startswith("|"):
            cells = [_plain(c) for c in line.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                table.append(cells)
            continue
        if table:
            grid = document.add_table(len(table), max(map(len, table)), style="Table Grid")
            for r, row in enumerate(table):
                for c, cell in enumerate(row):
                    grid.cell(r, c).text = cell
            table = []
        if found := re.match(r"(#+) +(.+)", line):
            if _plain(found[2]).lower() != title.lower():
                document.add_heading(_plain(found[2]), min(len(found[1]), 4))
        elif picture := re.fullmatch(r"!\[.*?\]\((.+)\)", line.strip()):
            from docx.shared import Inches
            if Path(picture[1]).is_file():
                document.add_picture(picture[1], Inches(6))
        elif found := re.match(r"\s*[-*•] +(.+)", line):
            _rich(document.add_paragraph(style="List Bullet"), found[1])
        elif found := re.match(r"\s*\d+[.)] +(.+)", line):
            _rich(document.add_paragraph(style="List Number"), found[1])
        elif line.strip():
            _rich(document.add_paragraph(), line.strip())
    document.save(path)


def _plain(text: str) -> str:
    return re.sub(r"\*\*|__|`", "", text).strip()


def _rich(paragraph, text: str) -> None:
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if part:
            paragraph.add_run(part.replace("`", "")).bold = bool(i % 2)


def blank(path: Path, text: str = "") -> None:
    from docx import Document

    document = Document()
    if text:
        document.add_paragraph(text)
    document.save(str(path))
