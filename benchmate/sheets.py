"""A plain Excel file, without needing Excel or another library."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

TYPES = "application/vnd.openxmlformats-officedocument.spreadsheetml."
LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'


# "Rent: 5000" and "Rent | 5000", but not 10:30 or 5,000
CELLS = re.compile(r"\s*(?:\t|\||;|:(?=\s)|(?<!\d):(?=\d)|,(?=\s))\s*")


def number(text: str) -> float | int | str:
    """"5,000" as 5000, so that Excel can add it up. Phone numbers and codes stay text."""
    if not re.fullmatch(r"-?(?:0|[1-9]\d{0,2}(?:,?\d{2,3})*)(?:\.\d+)?", text) or len(text) > 12:
        return text
    plain = text.replace(",", "")
    return float(plain) if "." in plain else int(plain)


def table(rows: list, total: bool = False) -> list[list]:
    """Cells the way Excel needs them. AI models also give rows as one text, "Rent: 5000", and
    sums that point at the wrong cells, so those are put right here."""
    out = []
    for row in rows:
        if isinstance(row, str) and not row.startswith("="):
            row = CELLS.split(row.strip(" |"))
        row = [row] if isinstance(row, str) else row
        out.append([number(str(cell).strip()) for cell in row])
    out = [row for row in out if any(cell != "" for cell in row)]
    down = re.compile(r"=SUM\(([A-Z])\d+:\1\d+\)", re.I)
    end = out[-1] if len(out) > 1 else []
    asked = [i for i, cell in enumerate(end) if isinstance(cell, str) and down.fullmatch(cell)]
    if asked:
        out.pop()
    if not (total or asked) or not out:
        return out
    width = max(map(len, out))
    adds = [i for i in range(width) if any(
        isinstance(row[i], (int, float)) for row in out if i < len(row))]
    adds = [i for i in asked if i in adds] or adds
    last = [f"=SUM({chr(65 + i)}1:{chr(65 + i)}{len(out)})" if i in adds else ""
            for i in range(min(width, 26))]
    if 0 not in adds:
        last[0] = "Total"
    return [*out, last]


def write(path: Path, rows: list[list]) -> None:
    def cell(value) -> str:
        if isinstance(value, (int, float)):
            return f"<c><v>{value}</v></c>"
        if isinstance(value, str) and re.fullmatch(r"=.+", value):
            return f"<c><f>{escape(value[1:])}</f></c>"
        return f'<c t="inlineStr"><is><t xml:space="preserve">{escape(str(value))}</t></is></c>'
    data = "".join(f"<row>{''.join(map(cell, row))}</row>" for row in rows)
    parts = {
        "[Content_Types].xml": f'<Types xmlns="{PACKAGE}content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
        'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{TYPES}sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        f'ContentType="{TYPES}worksheet+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{PACKAGE}relationships"><Relationship Id="rId1" '
        f'Type="{LINKS}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{LINKS}"><sheets>'
        '<sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PACKAGE}relationships">'
        f'<Relationship Id="rId1" Type="{LINKS}/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{MAIN}"><sheetData>{data}</sheetData>'
        '</worksheet>',
    }
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as file:
        for name, text in parts.items():
            file.writestr(name, HEAD + text)
