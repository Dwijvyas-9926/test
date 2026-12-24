"""Writes a Word document from plain text with # headings, - lists and | tables |."""

from __future__ import annotations

import base64
import contextlib
import re
from html import escape
from pathlib import Path


def write(path: Path, title: str, text: str) -> None:
    from docx import Document

    document = Document()
    document.core_properties.title = title
    document.add_heading(title, 0)
    fill(document, text, title)
    document.save(path)


def fill(document, text: str, title: str = "") -> None:
    """Put the text at the end of a document."""
    table: list[list[str]] = []
    for line in [*text.splitlines(), ""]:
        line = line.rstrip()
        if line.startswith("|"):
            cells = [_plain(c) for c in line.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                table.append(cells)
            continue
        if table:
            grid = document.add_table(len(table), max(map(len, table)))
            with contextlib.suppress(KeyError):  # documents from elsewhere may lack this style
                grid.style = document.styles["Table Grid"]
            for r, row in enumerate(table):
                for c, cell in enumerate(row):
                    grid.cell(r, c).text = cell
            table = []
        if found := re.match(r"(#+) +(.+)", line):
            if _plain(found[2]).lower() != title.lower():
                _heading(document, _plain(found[2]), min(len(found[1]), 4))
        elif picture := re.fullmatch(r"!\[.*?\]\((.+)\)", line.strip()):
            from docx.shared import Inches
            if Path(picture[1]).is_file():
                document.add_picture(picture[1], Inches(6))
        elif found := re.match(r"\s*[-*•] +(.+)", line):
            _rich(_listed(document, "List Bullet"), found[1])
        elif found := re.match(r"\s*\d+[.)] +(.+)", line):
            _rich(_listed(document, "List Number"), found[1])
        elif line.strip():
            _rich(document.add_paragraph(), line.strip())


def _listed(document, style: str):
    if style in [s.name for s in document.styles]:
        return document.add_paragraph(style=style)
    return document.add_paragraph("\u2022 " if style == "List Bullet" else "")


def _heading(document, text: str, level: int) -> None:
    try:
        document.add_heading(text, level)
    except KeyError:
        document.add_paragraph().add_run(text).bold = True


def _plain(text: str) -> str:
    return re.sub(r"\*\*|__|`", "", text).strip()


def _rich(paragraph, text: str) -> None:
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        for piece in re.split(r"(https?://\S+)", part):
            if piece.startswith("http"):
                _link(paragraph, piece)
            elif piece:
                paragraph.add_run(piece.replace("`", "")).bold = bool(i % 2)


def _link(paragraph, url: str) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import RGBColor

    run = paragraph.add_run(url)
    run.underline, run.font.color.rgb = True, RGBColor(0x05, 0x63, 0xC1)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, True))
    run._r.addprevious(link)
    link.append(run._r)


def blank(path: Path, text: str = "") -> None:
    from docx import Document

    document = Document()
    if text:
        document.add_paragraph(text)
    document.save(str(path))


STYLE = """@page { margin: 2.2cm } body { font: 11pt/1.45 Calibri, "Segoe UI", sans-serif }
h1, h2, h3, h4 { line-height: 1.2; margin: 1.1em 0 .4em; break-after: avoid } h1.title {
font-size: 22pt; margin-top: 0 } h1 { font-size: 17pt } h2 { font-size: 14pt } h3, h4 {
font-size: 12pt } p { margin: 0 0 .6em; white-space: pre-wrap } li { margin: 0 0 .2em }
table { border-collapse: collapse; margin: .6em 0 } td { border: 1px solid #888; padding: 3px 8px;
vertical-align: top } tr { break-inside: avoid } img { max-width: 100% }"""


def as_page(path: Path) -> str:
    """A Word document as a web page, to print where there is no Word."""
    from docx import Document
    from docx.table import Table

    document = Document(str(path))
    out, listed = [], ""
    for block in document.iter_inner_content():
        name = "" if isinstance(block, Table) or block.style is None else block.style.name
        kind = "ul" if name.startswith("List Bullet") else (
            "ol" if name.startswith("List Number") else "")
        if kind != listed:
            out.append((f"</{listed}>" if listed else "") + (f"<{kind}>" if kind else ""))
            listed = kind
        if isinstance(block, Table):
            rows = "".join("<tr>" + "".join(f"<td>{escape(c.text)}</td>" for c in row.cells)
                           + "</tr>" for row in block.rows)
            out.append(f"<table>{rows}</table>")
            continue
        inside = "".join(_run(run, document) for part in block.iter_inner_content()
                         for run in getattr(part, "runs", [part]))
        if kind:
            out.append(f"<li>{inside}</li>")
        elif name == "Title":
            out.append(f'<h1 class="title">{inside}</h1>')
        elif re.fullmatch(r"Heading \d", name):
            level = min(int(name[8:]), 4)
            out.append(f"<h{level}>{inside}</h{level}>")
        else:
            side = {1: "center", 2: "right", 3: "justify"}.get(block.alignment, "left")
            out.append(f'<p style="text-align: {side}">{inside or "&nbsp;"}</p>')
    if listed:
        out.append(f"</{listed}>")
    title = escape(document.core_properties.title or path.stem)
    return (f'<!DOCTYPE html><meta charset="utf-8"><title>{title}</title><style>{STYLE}</style>'
            + "\n".join(out))


def _run(run, document) -> str:
    text = escape(run.text)
    for wanted, tag in ((run.bold, "b"), (run.italic, "i"), (run.underline, "u")):
        text = f"<{tag}>{text}</{tag}>" if wanted and text else text
    for number in re.findall(r'r:embed="(\w+)"', run._r.xml):
        part = document.part.related_parts.get(number)
        if part is not None and part.content_type.startswith("image/"):
            data = base64.b64encode(part.blob).decode()
            text += f'<img src="data:{part.content_type};base64,{data}">'
    return text
