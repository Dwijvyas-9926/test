"""Writes a Word document from plain text with # headings, - lists and | tables |."""

from __future__ import annotations

import base64
import contextlib
import re
from html import escape
from pathlib import Path

INK, LINE = "1F3347", "C9D2DA"


def write(path: Path, title: str, text: str) -> None:
    from docx import Document

    document = Document()
    document.core_properties.title = title
    _design(document, title)
    document.add_heading(title, 0)
    fill(document, text, title)
    document.save(path)


def _design(document, title: str) -> None:
    """The look of a document made here. It sits in the styles, so what is added later fits."""
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.shared import Cm, Pt, RGBColor

    page = document.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin = page.right_margin = Cm(2.4)
    page.top_margin, page.bottom_margin = Cm(2.2), Cm(2)
    ink = RGBColor.from_string(INK)
    for name, size, before, after in (("Normal", 11, 0, 7), ("Title", 26, 0, 14),
                                      ("Heading 1", 16, 18, 6), ("Heading 2", 14, 16, 5),
                                      ("Heading 3", 12, 12, 4), ("Heading 4", 11, 10, 3),
                                      ("List Bullet", 11, 0, 3), ("List Number", 11, 0, 3)):
        style = document.styles[name]
        body = name == "Normal" or name.startswith("List")
        _font(style, "Calibri" if body else "Segoe UI Semibold")
        style.font.size, style.font.bold = Pt(size), None if body else False
        style.font.italic = None if body else False
        if not body:
            style.font.color.rgb = ink
        space = style.paragraph_format
        space.space_before, space.space_after = Pt(before), Pt(after)
        space.line_spacing = 1.15 if body else 1.05
    frame = document.styles["Title"].element.pPr
    for line in frame.findall(_w("pBdr")):
        frame.remove(line)
    document.styles["Footer"].paragraph_format.tab_stops.clear_all()
    foot = page.footer.paragraphs[0]
    foot.paragraph_format.tab_stops.add_tab_stop(Cm(16.2), WD_TAB_ALIGNMENT.RIGHT)
    foot.add_run(f"{title[:90]}\t")
    _field(foot, "PAGE")
    for run in foot.runs:
        run.font.size, run.font.color.rgb = Pt(9), RGBColor(0x6B, 0x76, 0x80)


def _w(name: str) -> str:
    from docx.oxml.ns import qn
    return qn(f"w:{name}")


def _font(style, name: str) -> None:
    """Also for the letters that Word looks up in the theme otherwise."""
    style.font.name = name
    fonts = style.element.rPr.rFonts
    for which in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        fonts.attrib.pop(_w(which), None)


def _field(paragraph, name: str) -> None:
    """Something Word fills in itself, such as the number of the page."""
    from docx.oxml import OxmlElement

    for kind in ("begin", "", "end"):
        part = OxmlElement("w:fldChar" if kind else "w:instrText")
        if kind:
            part.set(_w("fldCharType"), kind)
        else:
            part.text = name
        paragraph.add_run()._r.append(part)


def _table(document, rows: list[list[str]]) -> None:
    from docx.oxml import OxmlElement
    from docx.shared import Pt, RGBColor

    grid = document.add_table(len(rows), max(map(len, rows)))
    with contextlib.suppress(KeyError):  # documents from elsewhere may lack this style
        grid.style = document.styles["Table Grid"]
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        line = OxmlElement(f"w:{side}")
        seen = side in ("top", "bottom", "insideH")
        for key, value in (("val", "single" if seen else "nil"), ("sz", "4"), ("color", LINE)):
            line.set(_w(key), value)
        borders.append(line)
    grid._tbl.tblPr.append(borders)
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            cell = grid.cell(r, c)
            words = cell.paragraphs[0]
            _rich(words, text)
            words.paragraph_format.space_before = words.paragraph_format.space_after = Pt(3)
            if r:
                continue
            shade = OxmlElement("w:shd")
            for key, value in (("val", "clear"), ("fill", INK)):
                shade.set(_w(key), value)
            cell._tc.get_or_add_tcPr().append(shade)
            for run in words.runs:
                run.bold, run.font.color.rgb = True, RGBColor(0xFF, 0xFF, 0xFF)
    if len(rows) > 1:  # the headings come again on the next page
        again = OxmlElement("w:tblHeader")
        grid.rows[0]._tr.get_or_add_trPr().append(again)


def _from_one(document, paragraph) -> int:
    """Word goes on counting from the list before, unless a list gets a counter of its own."""
    from docx.oxml import OxmlElement

    try:
        style = document.styles["List Number"].element.pPr.numPr.numId.val
        numbers = document.part.numbering_part.numbering_definitions._numbering
        pattern = numbers.num_having_numId(style).abstractNumId.val
        new = numbers.add_num(pattern)
    except (KeyError, AttributeError, NotImplementedError):
        return 0
    level = OxmlElement("w:lvlOverride")
    level.set(_w("ilvl"), "0")
    start = OxmlElement("w:startOverride")
    start.set(_w("val"), "1")
    level.append(start)
    new.append(level)
    _counted(paragraph, new.numId)
    return new.numId


def _counted(paragraph, number: int) -> None:
    counter = paragraph._p.get_or_add_pPr().get_or_add_numPr()
    counter.get_or_add_ilvl().val = 0
    counter.get_or_add_numId().val = number


def fill(document, text: str, title: str = "") -> None:
    """Put the text at the end of a document."""
    from docx.shared import Pt

    table: list[list[str]] = []
    counter = 0  # of the numbered list that is being written
    here = document.element.body
    for line in [*text.splitlines(), ""]:
        line = line.rstrip()
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                table.append(cells)
            continue
        if table:
            _table(document, table)
            table = []
        last = here[-2] if len(here) > 1 else None  # what comes after it is the page itself
        number = re.match(r"\s*\d+[.)] +(.+)", line)
        if line.strip() and not number:
            counter = 0
        if found := re.match(r"(#+) +(.+)", line):
            if _plain(found[2]).lower() != title.lower():
                _heading(document, _plain(found[2]), min(len(found[1]), 4))
        elif picture := re.fullmatch(r"!\[.*?\]\((.+)\)", line.strip()):
            from docx.shared import Inches
            if Path(picture[1]).is_file():
                document.add_picture(picture[1], Inches(6))
        elif found := re.match(r"\s*[-*•] +(.+)", line):
            _rich(_listed(document, "List Bullet"), found[1])
        elif number:
            item = _listed(document, "List Number")
            if counter:
                _counted(item, counter)
            else:
                counter = _from_one(document, item)
            _rich(item, number[1])
        elif line.strip():
            _rich(document.add_paragraph(), line.strip())
        if line.strip() and not line.startswith("#") and last is not None and (
                last.tag.endswith("}tbl")):
            document.paragraphs[-1].paragraph_format.space_before = Pt(10)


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
        for piece in re.split(r"(https?://\S+|(?<![\w*])[*_][^\s*_][^*_]*[*_](?![\w*]))", part):
            if piece.startswith("http"):
                _link(paragraph, piece)
            elif re.fullmatch(r"([*_])[^*_]+\1", piece):
                run = paragraph.add_run(piece[1:-1])
                run.italic, run.bold = True, bool(i % 2)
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
h1, h2, h3, h4 { color: #1f3347; font-family: "Segoe UI Semibold", "Segoe UI", sans-serif;
font-weight: 600 } table { border-collapse: collapse; margin: .6em 0; width: 100% } td, th {
border-bottom: 1px solid #c9d2da; padding: 4px 8px; vertical-align: top; text-align: left } th {
background: #1f3347; color: #fff; -webkit-print-color-adjust: exact;
print-color-adjust: exact } tr { break-inside: avoid } img { max-width: 100% }"""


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
            rows = ""
            for row in block.rows:
                tag = "th" if "w:tblHeader" in row._tr.xml else "td"
                cells = (f"<{tag}>{escape(c.text)}</{tag}>" for c in row.cells)
                rows += f"<tr>{''.join(cells)}</tr>"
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
