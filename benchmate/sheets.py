"""An Excel file that is ready to use, without needing Excel: headings that stay in view, columns
wide enough, money as money, and sums that are formulas but already worked out."""

from __future__ import annotations

import ast
import operator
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
MONEY = {"₹": "₹", "$": "$", "€": "€", "£": "£", "rs": "₹", "rs.": "₹", "inr": "₹", "rupees": "₹",
         "rupee": "₹", "usd": "$", "dollars": "$", "eur": "€", "euros": "€", "gbp": "£"}
SIGN = "|".join(map(re.escape, sorted(MONEY, key=len, reverse=True)))
PLAIN = r"-?(?:0|[1-9]\d{0,2}(?:,?\d{2,3})*)(?:\.\d+)?"
AMOUNT = re.compile(
    rf"(?P<a>{SIGN}) ?(?P<x>{PLAIN})(?:/-)?|(?P<y>{PLAIN}) ?(?P<b>{SIGN})\.?", re.I)
WITH_UNIT = re.compile(rf"({PLAIN}) ?([A-Za-zµ°Ω%][A-Za-z0-9/²³·°]{{0,6}})")
HOW_MANY = re.compile(r"\b(?:qty|quantity|quantities|count|pieces|pcs|how many|number|nos)\b",
                      re.I)
EACH = re.compile(r"\b(?:price|rate|each|per|unit cost|cost each)\b", re.I)
IN_ALL = re.compile(r"\b(?:total|amount|sub-?total|sum|cost|value|spent|paid)\b", re.I)
NOT_ADDED = re.compile(
    r"\b(?:price|rate|each|per|year|date|time|day|no|nr|id|code|size|kv|rpm|voltage|volts?|angle"
    r"|diameter|length|width|height|temperature|percent|speed|age|phone|pin)\b|[%°]", re.I)
SUM_ROW = re.compile(r"(?:grand |sub-?)?(?:total|sum)s?:?", re.I)
DOWN = re.compile(r"=SUM\(([A-Z])\d+:\1\d+\)", re.I)


class Money(float):
    """An amount with its sign, so that it is shown as money and still adds up."""
    sign = ""

    def __new__(cls, value, sign):
        new = super().__new__(cls, value)
        new.sign = sign
        return new


def number(text: str) -> float | int | str:
    """"5,000" as 5000 and "₹ 5,000" as money, so that Excel can add it up. Phone numbers and
    codes stay text."""
    if money := AMOUNT.fullmatch(text):
        return Money((money["x"] or money["y"]).replace(",", ""),
                     MONEY[(money["a"] or money["b"]).lower()])
    if not re.fullmatch(PLAIN, text) or len(text) > 12:
        return text
    plain = text.replace(",", "")
    return float(plain) if "." in plain else int(plain)


def headings(rows: list[list]) -> bool:
    """If the first row names the columns."""
    return len(rows) > 1 and len(rows[0]) > 1 and all(
        isinstance(c, str) and c and not c.startswith("=") for c in rows[0]) and (
        any(not isinstance(c, str) or c.startswith("=") for row in rows[1:] for c in row)
        or len(rows) > 2)


def table(rows: list, total: bool = False) -> list[list]:
    """Cells the way Excel needs them. AI models also give rows as one text, "Rent: 5000", sums
    that point at the wrong cells, and totals they worked out in their head. Those are put right
    here."""
    out = []
    for row in rows:
        if isinstance(row, str) and not row.startswith("="):
            row = CELLS.split(row.strip(" |"))
        row = [row] if isinstance(row, str) else row
        out.append([number(str(cell).strip()) for cell in row])
    out = [row for row in out if any(cell != "" for cell in row)]
    end = out[-1] if len(out) > 1 else []
    asked = [i for i, cell in enumerate(end) if isinstance(cell, str) and DOWN.fullmatch(cell)]
    if end and isinstance(end[0], str) and SUM_ROW.fullmatch(end[0]):
        asked = asked or [i for i, cell in enumerate(end) if not isinstance(cell, str)]
    if asked:
        out.pop()
    if not out:
        return out
    named = headings(out)
    if named:
        _units_up(out)
    if not (total or asked):
        return out
    if named:
        _each_times_how_many(out)
    width = min(max(map(len, out)), 26)
    adds = [i for i in range(width) if any(
        not isinstance(row[i], str) or row[i].startswith("=") for row in out if i < len(row))]
    if named and len(adds) > 1:
        whole = [i for i in adds if i < len(out[0]) and IN_ALL.search(out[0][i])]
        adds = whole or [i for i in adds if i >= len(out[0]) or not (
            NOT_ADDED.search(out[0][i]))] or adds
    adds = [i for i in asked if i in adds] or adds
    last = [f"=SUM({chr(65 + i)}1:{chr(65 + i)}{len(out)})" if i in adds else ""
            for i in range(width)]
    if 0 not in adds:
        last[0] = "Total"
    return [*out, last]


def _units_up(rows: list[list]) -> None:
    """"650 g" and "120 g" below "Weight" as numbers below "Weight (g)", which Excel can add."""
    for i, name in enumerate(rows[0]):
        cells = [row[i] for row in rows[1:] if i < len(row) and row[i] != ""]
        found = [WITH_UNIT.fullmatch(c) if isinstance(c, str) else None for c in cells]
        if len(cells) < 2 or not all(found) or len({m[2] for m in found}) != 1:
            continue
        rows[0][i] = name if f"({found[0][2]})" in name else f"{name} ({found[0][2]})"
        for row in rows[1:]:
            if i < len(row) and row[i] != "":
                row[i] = number(WITH_UNIT.fullmatch(row[i])[1])


def _each_times_how_many(rows: list[list]) -> None:
    """Four motors at 1200 each: a column with 4800, before anything is added up."""
    names = rows[0]
    many = [i for i, n in enumerate(names) if HOW_MANY.search(n)]
    each = [i for i, n in enumerate(names) if EACH.search(n) and i not in many]
    if len(many) != 1 or len(each) != 1 or any(
            IN_ALL.search(n) for i, n in enumerate(names) if i not in each) or len(names) > 25:
        return
    for line, row in enumerate(rows[1:], 2):
        row += [""] * (len(names) - len(row))
        fits = all(not isinstance(row[i], str) for i in (*many, *each))
        row.append(f"={chr(65 + many[0])}{line}*{chr(65 + each[0])}{line}" if fits else "")
    names.append("Total")


# Working out formulas, so that a preview, a phone and the AI see numbers too

RANGE = re.compile(r"(SUM|MIN|MAX|COUNT|AVERAGE)\(\$?([A-Z])\$?(\d+):\$?([A-Z])\$?(\d+)\)", re.I)
DOES = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.USub: operator.neg}
OVER = {"SUM": sum, "MIN": min, "MAX": max, "COUNT": len, "AVERAGE": lambda v: sum(v) / len(v)}


def results(rows: list[list]) -> dict[tuple[int, int], float]:
    """What the simple formulas come to, by row and column. Others are left to Excel."""
    known: dict[tuple[int, int], float | None] = {}

    def at(row: int, column: int):
        cell = rows[row][column] if row < len(rows) and column < len(rows[row]) else ""
        if not isinstance(cell, str):
            return cell
        if not cell.startswith("="):
            return None if cell else 0
        if (row, column) not in known:
            known[row, column] = None  # one that needs itself has no result
            known[row, column] = work_out(cell[1:])
        return known[row, column]

    def over(m: re.Match) -> str:
        top, bottom = sorted((int(m[3]), int(m[5])))
        left, right = sorted((ord(m[2].upper()), ord(m[4].upper())))
        values = [at(r - 1, c - 65) for r in range(top, bottom + 1) for c in range(left, right + 1)
                  if r <= len(rows) and c - 65 < len(rows[r - 1]) and rows[r - 1][c - 65] != ""]
        return f"({float(OVER[m[1].upper()]([v for v in values if v is not None]))!r})"

    def one(m: re.Match) -> str:
        value = at(int(m[2]) - 1, ord(m[1].upper()) - 65)
        if value is None:
            raise ValueError("words, or something that has no result itself")
        return f"({float(value)!r})"

    def work_out(formula: str):
        try:
            formula = re.sub(r"\$?\b([A-Z])\$?(\d+)\b", one, RANGE.sub(over, formula), flags=re.I)
            return calculate(ast.parse(formula, mode="eval").body)
        except (SyntaxError, ValueError, TypeError, ArithmeticError, KeyError, IndexError,
                RecursionError):
            return None

    def calculate(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp):
            return DOES[type(node.op)](calculate(node.left), calculate(node.right))
        if isinstance(node, ast.UnaryOp):
            return DOES[type(node.op)](calculate(node.operand))
        raise ValueError
    for r, row in enumerate(rows):
        for c in range(len(row)):
            at(r, c)
    return {place: value for place, value in known.items() if value is not None}


# How it looks

def _formats() -> dict[str, str]:
    """Number formats by name: a sign for money, with "." if there are parts of one. Rupees are
    grouped in lakhs."""
    out = {"": "", "#": "#,##0", "#.": "#,##0.00"}
    for sign in dict.fromkeys(MONEY.values()):
        for part, digits in (("", "0"), (".", "0.00")):
            out[sign + part] = (
                f'[>=10000000]"₹"##\\,##\\,##\\,##{digits};[>=100000]"₹"##\\,##\\,##{digits};'
                f'"₹"##,##{digits}' if sign == "₹" else f'"{sign}"#,##{digits}')
    return out


FORMATS = _formats()
QUOTED = {'"': "&quot;"}


def _styles() -> str:
    """Every look with every number format. The place of a pair is what cells point at."""
    formats = "".join(
        f'<numFmt numFmtId="{164 + i}" formatCode="{escape(code, QUOTED)}"/>'
        for i, code in enumerate(FORMATS.values()) if code)
    # The body, headings, sums, and headings above numbers
    aligned = ("", ' wrapText="1"', "", ' wrapText="1" horizontal="right"')
    pairs = "".join(
        f'<xf numFmtId="{164 + i if code else 0}" fontId="{look % 3 or look // 3}" '
        f'fillId="{2 if look in (1, 3) else 0}" borderId="{look % 3 or look // 3}" xfId="0" '
        'applyNumberFormat="1" applyFont="1" applyFill="1" '
        f'applyBorder="1" applyAlignment="1"><alignment vertical="center"{aligned[look]}/></xf>'
        for look in range(4) for i, code in enumerate(FORMATS.values()))
    name = '<name val="Calibri"/><family val="2"/>'
    side = "<left/><right/>"
    return (
        f'<styleSheet xmlns="{MAIN}"><numFmts count="{len(FORMATS) - 1}">{formats}</numFmts>'
        f'<fonts count="3"><font><sz val="11"/>{name}</font>'
        f'<font><b/><sz val="11"/><color rgb="FFFFFFFF"/>{name}</font>'
        f'<font><b/><sz val="11"/>{name}</font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill '
        'patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor '
        'rgb="FF24425C"/></patternFill></fill></fills>'
        f'<borders count="3"><border>{side}<top/><bottom/></border>'
        f'<border>{side}<top/><bottom/></border><border>{side}<top style="medium">'
        '<color rgb="FF24425C"/></top><bottom/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
        f'</cellStyleXfs><cellXfs count="{4 * len(FORMATS) + 1}"><xf numFmtId="0" fontId="0" '
        f'fillId="0" borderId="0" xfId="0"/>{pairs}</cellXfs><cellStyles count="1">'
        '<cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def write(path: Path, rows: list[list]) -> None:
    done, named = results(rows), headings(rows)
    summed = len(rows) > 2 and any(
        isinstance(c, str) and DOWN.fullmatch(c) for c in rows[-1])
    width = max(map(len, rows), default=0)
    kinds = [_format([row[i] for row in rows[named:] if i < len(row)],
                     [value for (_, c), value in done.items() if c == i], rows)
             for i in range(width)]

    right = [any(i < len(row) and (not isinstance(row[i], str) or row[i].startswith("="))
                 for row in rows[1:]) for i in range(width)]

    def cell(value, r: int, c: int) -> str:
        if named and r == 0:
            look = 3 if right[c] else 1
        else:
            look = 2 if summed and r == len(rows) - 1 else 0
        style = 1 + look * len(FORMATS) + list(FORMATS).index(kinds[c])
        at = f'r="{_letter(c)}{r + 1}" s="{style}"'
        if not isinstance(value, str):
            value = int(value) if float(value).is_integer() else float(value)
            return f"<c {at}><v>{value}</v></c>"
        if re.fullmatch(r"=.+", value):
            result = f"<v>{done[r, c]:.12g}</v>" if (r, c) in done else ""
            return f"<c {at}><f>{escape(value[1:])}</f>{result}</c>"
        return (f'<c {at} t="inlineStr"><is><t xml:space="preserve">{escape(value)}</t></is></c>'
                if value else f"<c {at}/>")
    tall = ' ht="21" customHeight="1"' if named else ""
    data = "".join(
        f'<row r="{r + 1}"{tall if r == 0 else ""}>'
        f'{"".join(cell(value, r, c) for c, value in enumerate(row))}</row>'
        for r, row in enumerate(rows))
    columns = "".join(
        f'<col min="{i + 1}" max="{i + 1}" customWidth="1" width="{_wide(rows, done, i)}"/>'
        for i in range(width))
    frozen = ('<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
              if named else "")
    last = len(rows) - summed
    filters = f'<autoFilter ref="A1:{_letter(width - 1)}{last}"/>' if named and last > 12 else ""
    parts = {
        "[Content_Types].xml": f'<Types xmlns="{PACKAGE}content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
        'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{TYPES}sheet.main+xml"/>'
        f'<Override PartName="/xl/styles.xml" ContentType="{TYPES}styles+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        f'ContentType="{TYPES}worksheet+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{PACKAGE}relationships"><Relationship Id="rId1" '
        f'Type="{LINKS}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{LINKS}"><sheets>'
        '<sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
        '<calcPr fullCalcOnLoad="1"/></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PACKAGE}relationships">'
        f'<Relationship Id="rId1" Type="{LINKS}/worksheet" Target="worksheets/sheet1.xml"/>'
        f'<Relationship Id="rId2" Type="{LINKS}/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": _styles(),
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{MAIN}">'
        f'<sheetViews><sheetView workbookViewId="0">{frozen}</sheetView></sheetViews>'
        f'<sheetFormatPr defaultRowHeight="15"/>{f"<cols>{columns}</cols>" if columns else ""}'
        f'<sheetData>{data}</sheetData>{filters}</worksheet>',
    }
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as file:
        for name, text in parts.items():
            file.writestr(name, HEAD + text)


def _letter(column: int) -> str:
    return ("" if column < 26 else chr(64 + column // 26)) + chr(65 + column % 26)


def _format(cells: list, worked: list, rows: list[list]) -> str:
    """How the numbers of a column are written. One made of money is money itself."""
    signs = {c.sign for c in cells if isinstance(c, Money)}
    if not signs and any(isinstance(c, str) and c.startswith("=") and not DOWN.fullmatch(c)
                         for c in cells):
        signs = {c.sign for row in rows for c in row if isinstance(c, Money)}
    if not signs and not any(isinstance(c, str) and c.startswith("=") for c in cells):
        return ""  # a year or a part number is written as it was said
    numbers = [c for c in (*cells, *worked) if not isinstance(c, str)]
    return (signs.pop() if signs else "#") + (
        "" if all(float(n).is_integer() for n in numbers) else ".")


def _wide(rows: list[list], done: dict, column: int) -> float:
    longest = 0
    for r, row in enumerate(rows):
        if column < len(row):
            value = done.get((r, column), row[column])
            shown = f"{value:,.2f}" if isinstance(value, float) else str(value)
            longest = max(longest, *(len(line) for line in shown.splitlines() or [""]))
    return min(max(longest * 1.1 + 3, 9), 60)
