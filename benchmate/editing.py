"""Changing documents that exist: Word, PowerPoint, Excel, text and PDF files.

Nothing here opens a program. The old version is always kept, so every change can be undone."""

from __future__ import annotations

import copy
import os
import re
import zipfile
from pathlib import Path

from .documents import Unreadable, pdf_pages
from .tools import ToolError

TEXT = (".txt", ".md", ".csv", ".log")
EDITABLE = (".docx", ".pptx", ".xlsx", *TEXT)
CELL = re.compile(r"(?:cell )?([A-Z]{1,3}[1-9]\d{0,5})", re.I)
DOWN = re.compile(r"SUM\(([A-Z]+)(\d+):\1(\d+)\)", re.I)


def edit(path: Path, action: str, find: str = "", text: str = "") -> str:
    """action: replace, add or remove. Returns what was done, in words."""
    kind = path.suffix.lower()
    if kind not in EDITABLE:
        raise ToolError(f"I can change Word, Excel, PowerPoint and text files, not {kind} files.")
    if action != "add" and not find.strip():
        raise ToolError("Which words? Say them the way they are written in the file.")
    if action == "add" and not text.strip():
        raise ToolError("What should I add?")
    _free(path)
    if kind in TEXT:
        return _edit_text(path, action, find, text)
    return {".docx": _edit_word, ".pptx": _edit_slides, ".xlsx": _edit_sheet}[kind](
        path, action, find, text)


def _free(path: Path) -> None:
    try:
        path.open("r+b").close()
    except PermissionError as error:
        raise ToolError(f"{path.name} is open in another program. Save and close it there, then "
                        "say \"do it again\".") from error


def _missing(find: str, path: Path) -> ToolError:
    return ToolError(f"I can't find \"{find}\" in {path.name}, so I changed nothing.")


def _words(find: str) -> re.Pattern:
    """The words as they were said, whatever the capitals, and never inside a longer word."""
    inner = r"\s+".join(map(re.escape, find.split()))
    return re.compile(rf"(?<!\w){inner}(?!\w)", re.I)


def _places(count: int) -> str:
    return "one place" if count == 1 else f"{count} places"


# Text


def _edit_text(path: Path, action: str, find: str, text: str) -> str:
    raw = path.read_bytes()
    code = "utf-8" if _is_utf8(raw) else "cp1252"
    old = raw.decode(code, "replace")
    if action == "add":
        end = "\r\n" if "\r\n" in old else "\n" if "\n" in old else os.linesep
        new = old.rstrip("\r\n") + (end if old.strip() else "") + text + end
        path.write_bytes(new.encode(code if _fits(text, code) else "utf-8"))
        return f"Added it to {path.name}."
    if action == "replace":
        new, count = _words(find).subn(lambda _: text, old)
        done = f"Changed {_places(count)} in {path.name}."
    else:
        lines = old.splitlines(keepends=True)
        kept = [line for line in lines if not _words(find).search(line)]
        new, count = "".join(kept), len(lines) - len(kept)
        done = f"Removed {count} {'line' if count == 1 else 'lines'} from {path.name}."
    if not count:
        raise _missing(find, path)
    path.write_bytes(new.encode(code if _fits(new, code) else "utf-8"))
    return done


def _is_utf8(raw: bytes) -> bool:
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _fits(text: str, code: str) -> bool:
    try:
        text.encode(code)
    except UnicodeEncodeError:
        return False
    return True


# Word


def _paragraphs(part):
    """All of them, also those in tables."""
    yield from part.paragraphs
    for table in part.tables:
        seen = set()
        for row in table.rows:
            for cell in row.cells:
                if cell._tc not in seen:  # merged cells come more than once
                    seen.add(cell._tc)
                    yield from _paragraphs(cell)


def _swap(paragraph, find: str, text: str) -> int:
    """Replace words and keep how they look. Word often splits one word over several runs."""
    runs = paragraph.runs
    found = list(_words(find).finditer("".join(r.text for r in runs)))
    for match in reversed(found):
        at, new = 0, text
        for run in runs:
            size = len(run.text)
            start, end = max(match.start() - at, 0), min(match.end() - at, size)
            at += size
            if start < end:
                run.text = run.text[:start] + new + run.text[end:]
                new = ""  # the rest of the words sat in the next runs
    return len(found)


def _level(paragraph) -> int:
    """1 for Heading 1. 0 for a title, 99 for ordinary text."""
    name = paragraph.style.name if paragraph.style is not None else ""
    if name == "Title":
        return 0
    return int(name[8:]) if re.fullmatch(r"Heading \d", name) else 99


def _section(document, find: str) -> tuple[list, bool]:
    """The body elements that belong to these words: a heading with all below it, or one
    paragraph. The second value says whether it was a heading."""
    body = [e for e in document.element.body if not e.tag.endswith("sectPr")]
    levels = {p._p: _level(p) for p in document.paragraphs}
    said = re.sub(r"^the | (?:section|part|chapter|heading|paragraph)$", "", find, flags=re.I)
    for exact in (True, False):
        for p in document.paragraphs:
            match = _words(said).search(p.text)
            whole = match and len(match[0]) == len(p.text.strip(" .:"))
            if levels[p._p] < 99 and (whole if exact else match):
                start = body.index(p._p)
                end = next((i for i in range(start + 1, len(body))
                            if levels.get(body[i], 99) <= levels[p._p]), len(body))
                return body[start:end], True
    for p in document.paragraphs:
        if _words(find).search(p.text):
            return [p._p], False
    return [], False


def _edit_word(path: Path, action: str, find: str, text: str) -> str:
    from docx import Document
    from docx.opc.exceptions import PackageNotFoundError

    from . import wordfile

    try:
        document = Document(str(path))
    except (KeyError, ValueError, PackageNotFoundError, zipfile.BadZipFile) as error:
        raise ToolError(f"{path.name} could not be read as a Word document.") from error
    if action == "replace":
        parts = [document]
        for section in document.sections:
            parts += [part for part in (section.header, section.footer)
                      if not part.is_linked_to_previous]
        count = sum(_swap(p, find, text) for part in parts for p in _paragraphs(part))
        if not count:
            raise _missing(find, path)
        done = f"Changed {_places(count)} in {path.name}."
    elif action == "add":
        place, _ = _section(document, find) if find.strip() else ([], False)
        if find.strip() and not place:
            raise _missing(find, path)
        before = set(document.element.body)
        wordfile.fill(document, text)
        if place:
            last = place[-1]
            for element in [e for e in document.element.body if e not in before]:
                last.addnext(element)
                last = element
        done = f"Added it to {path.name}" + (f", under {find}." if place else ".")
    else:
        place, heading = _section(document, find)
        if not place:
            raise _missing(find, path)
        for element in place:
            element.getparent().remove(element)
        done = f"Removed the {'section' if heading else 'paragraph'} with \"{find}\" from " \
               f"{path.name}."
    document.save(str(path))
    return done


# PowerPoint


def _frames(shapes):
    for shape in shapes:
        if shape.has_text_frame:
            yield shape.text_frame
        elif getattr(shape, "has_table", False) and shape.has_table:
            for row in shape.table.rows:
                yield from (cell.text_frame for cell in row.cells)
        elif hasattr(shape, "shapes"):
            yield from _frames(shape.shapes)


def _edit_slides(path: Path, action: str, find: str, text: str) -> str:
    from pptx import Presentation
    from pptx.exc import PackageNotFoundError

    try:
        show = Presentation(str(path))
    except (KeyError, ValueError, PackageNotFoundError, zipfile.BadZipFile) as error:
        raise ToolError(f"{path.name} could not be read as a presentation.") from error
    if action == "replace":
        count = sum(_swap(p, find, text) for slide in show.slides
                    for frame in _frames(slide.shapes) for p in frame.paragraphs)
        done = f"Changed {_places(count)} in {path.name}."
    elif action == "add":
        lines = [re.sub(r"^[-*•#]+ *", "", line).strip() for line in text.splitlines()]
        lines = [line for line in lines if line]
        page = show.slides.add_slide(show.slide_layouts[1])
        page.shapes.title.text = lines[0]
        body = page.placeholders[1]
        for i, line in enumerate(lines[1:]):
            p = body.text_frame.paragraphs[0] if i == 0 else body.text_frame.add_paragraph()
            p.text = line
        for shape in page.placeholders:  # as wide as the slides are
            shape.left, shape.top, shape.width, shape.height = (
                show.slide_width // 15, shape.top, show.slide_width * 13 // 15, shape.height)
        count, done = 1, f"Added a slide to {path.name}: {lines[0]}."
    else:
        ids, count = show.slides._sldIdLst, 0
        for slide, entry in reversed(list(zip(show.slides, list(ids), strict=True))):
            if any(_words(find).search(f.text) for f in _frames(slide.shapes)):
                show.part.drop_rel(entry.rId)
                ids.remove(entry)
                count += 1
                break  # one at a time: taking out several is seldom what was meant
        done = f"Removed the last slide with \"{find}\" from {path.name}."
    if not count:
        raise _missing(find, path)
    show.save(str(path))
    return done


# Excel


def _edit_sheet(path: Path, action: str, find: str, text: str) -> str:
    import openpyxl
    from openpyxl.utils.exceptions import InvalidFileException

    from . import sheets

    try:
        with zipfile.ZipFile(path) as inside:
            if any(re.match(r"xl/(?:charts|media|drawings|pivotTables)/", name)
                   for name in inside.namelist()):
                raise ToolError(f"{path.name} has charts or pictures, and I would lose them. "
                                "Open it and tell me what to type instead.")
        book = openpyxl.load_workbook(path)
    except (KeyError, ValueError, InvalidFileException, zipfile.BadZipFile) as error:
        raise ToolError(f"{path.name} could not be read as an Excel file.") from error
    page = book.active
    if action == "replace" and (cell := CELL.fullmatch(find.strip())):
        page[cell[1].upper()] = _value(text)
        done = f"{cell[1].upper()} is now {text} in {path.name}."
    elif action == "replace":
        count = 0
        for row in page.iter_rows():
            for cell in row:
                if cell.value is None or str(cell.value).startswith("="):
                    continue
                new, times = _words(find).subn(lambda _: text, str(cell.value))
                if times:
                    cell.value, count = _value(new), count + times
        if not count:
            raise _missing(find, path)
        done = f"Changed {_places(count)} in {path.name}."
    elif action == "add":
        rows = sheets.table([line for line in text.splitlines() if line.strip()])
        for row in rows:
            _add_row(page, row)
        done = f"Added {'a row' if len(rows) == 1 else f'{len(rows)} rows'} to {path.name}."
    else:
        hits = [row[0].row for row in page.iter_rows() if any(
            c.value is not None and _words(find).search(str(c.value)) for c in row)]
        if not hits:
            raise _missing(find, path)
        if len(hits) > 1:
            raise ToolError(f"\"{find}\" is in {len(hits)} rows of {path.name}: rows "
                            f"{', '.join(map(str, hits[:8]))}. Say words that are in only one.")
        _remove_row(page, hits[0])
        done = f"Removed the row with \"{find}\" from {path.name}."
    book.save(path)
    return done


def _value(text: str):
    from . import sheets
    return text if text.startswith("=") else sheets.number(text.strip())


def _sums(page) -> dict:
    """The cells of the last row, if it adds up the rows above it."""
    last = page[page.max_row]
    return {c.column: c for c in last if isinstance(c.value, str) and DOWN.search(c.value)}


def _add_row(page, values: list) -> None:
    from openpyxl.formula.translate import Translator

    end = page.max_row
    if end == 1 and all(c.value is None for c in page[1]):
        end = 0
    if not end or not (sums := _sums(page)):
        above = page[end] if end else ()
        for i, value in enumerate(values, 1):
            cell = page.cell(end + 1, i, value)
            if end > 1 and i <= len(above):
                cell._style = copy.copy(above[i - 1]._style)
        return
    for cell in list(page[end]):  # the row with the totals moves down by one
        new = page.cell(end + 1, cell.column)
        value = cell.value
        if cell.column in sums:
            value = DOWN.sub(lambda m: f"SUM({m[1]}{m[2]}:{m[1]}{max(end, int(m[3]))})", value)
        elif isinstance(value, str) and value.startswith("="):
            value = Translator(value, cell.coordinate).translate_formula(new.coordinate)
        new.value, new._style = value, copy.copy(cell._style)
        cell.value = None
    for i, value in enumerate(values, 1):
        cell = page.cell(end, i, value)
        if end > 1:
            cell._style = copy.copy(page.cell(end - 1, i)._style)


def _remove_row(page, number: int) -> None:
    sums = {column: cell.value for column, cell in _sums(page).items()}
    others = [c.coordinate for row in page.iter_rows(min_row=number) for c in row
              if isinstance(c.value, str) and c.value.startswith("=")
              and c.column not in sums]
    if others:
        raise ToolError(f"There are formulas below that row, such as in {others[0]}. Excel should "
                        "remove it, so that they stay right.")
    page.delete_rows(number)
    for column, value in sums.items():
        if number <= page.max_row:
            page.cell(page.max_row, column).value = DOWN.sub(
                lambda m: f"SUM({m[1]}{m[2]}:{m[1]}{int(m[3]) - 1})", value)


# PDF


def pages(said: str, count: int) -> list[int]:
    """"2 to 5", "1, 3 and 7", "the last page", "first 3": page numbers from 0."""
    said = re.sub(r"\b(?:the|pages?|number)\b", " ", said.lower()).strip()
    if said in ("", "all", "every"):
        return list(range(count))
    if m := re.fullmatch(r"(first|last)(?: (\d+))?", said):
        some = min(int(m[2] or 1), count)
        return list(range(some)) if m[1] == "first" else list(range(count - some, count))
    out = []
    for part in re.split(r",\s*(?:and )?|\s+and\s+|\s*&\s*", said):
        if not (m := re.fullmatch(r"(\d+)(?:\s*(?:-|to|until|through)\s*(\d+|last|end))?",
                                  part.strip())):
            raise ToolError(f"Which pages? I don't understand \"{part.strip()}\".")
        first = int(m[1])
        last = count if m[2] in ("last", "end") else int(m[2] or first)
        if not 1 <= first <= last <= count:
            raise ToolError(f"It has {count} {'page' if count == 1 else 'pages'}.")
        out += range(first - 1, last)
    return out


def edit_pdf(action: str, sources: list[Path], target: Path, which: str = "") -> str:
    """merge, keep, remove, rotate, split or word. Always makes a new file."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PyPdfError

    if not sources or any(s.suffix.lower() != ".pdf" for s in sources):
        raise ToolError("That works with PDF files only.")
    if action == "word":
        from . import wordfile
        try:
            text = [page for page in pdf_pages(sources[0]) if page]
        except Unreadable as error:
            raise ToolError(str(error)) from error
        if not text:
            raise ToolError(f"{sources[0].name} is made of pictures, so there is no text to take.")
        wordfile.write(target, sources[0].stem, "\n\n".join(map(_joined, text)))
        return f"Saved {target}\nOnly the text: pictures and the layout stay in the PDF."
    try:
        readers = [PdfReader(s) for s in sources]
        if any(r.is_encrypted and not r.decrypt("") for r in readers):
            raise ToolError("One of them is locked with a password.")
        if action == "merge":
            if len(readers) < 2:
                raise ToolError("Which PDFs should I put together? Name two or more.")
            chosen = [page for r in readers for page in r.pages]
        else:
            count = len(readers[0].pages)
            numbers = pages(which, count)
            if action == "split":
                for i in range(count):
                    writer = PdfWriter()
                    writer.add_page(readers[0].pages[i])
                    writer.write(target.with_name(f"{target.stem} page {i + 1}.pdf"))
                return f"Made {count} files next to {sources[0].name}, one for each page."
            if action == "remove":
                numbers = [i for i in range(count) if i not in numbers]
                if not numbers:
                    raise ToolError("Then nothing would be left.")
            chosen = [readers[0].pages[i] for i in (
                range(count) if action == "rotate" else numbers)]
            if action == "rotate":
                for i in numbers:
                    chosen[i].rotate(90)
        writer = PdfWriter()
        for page in chosen:
            writer.add_page(page)
        writer.write(target)
    except PyPdfError as error:
        raise ToolError(f"That PDF could not be changed ({type(error).__name__}).") from error
    return f"Saved {target}"


def _joined(text: str) -> str:
    """Lines of a PDF end where the page does. Put sentences back together."""
    return re.sub(r"(?<![.:;!?])\n(?=[a-z(])", " ", text)
