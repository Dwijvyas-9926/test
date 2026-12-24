"""Changing files that exist. Every check opens the file again afterwards."""

import glob
from pathlib import Path

import openpyxl
import pytest
from docx import Document
from pptx import Presentation
from pypdf import PdfReader, PdfWriter

from benchmate import editing, office, sheets, windows, wordfile
from benchmate.documents import pdf_pages
from benchmate.tools import ToolError

TEXT = """The motor makes 620 grams.
## Results
It flew for 9 minutes.
| Prop | Thrust |
| 5 inch | 620 grams |
## Next steps
- Try a new battery"""


@pytest.fixture
def report(tmp_path):
    path = tmp_path / "report.docx"
    wordfile.write(path, "Drone report", TEXT)
    return path


def lines(path):
    return [p.text for p in Document(str(path)).paragraphs]


def test_words_are_replaced_everywhere_and_keep_their_look(report):
    document = Document(str(report))
    p = document.add_paragraph()
    for part, bold in (("About 62", True), ("0 gr", False), ("ams in all", False)):
        p.add_run(part).bold = bold
    document.save(str(report))
    assert editing.edit(report, "replace", "620 grams", "700 grams") == \
        "Changed 3 places in report.docx."
    assert "The motor makes 700 grams." in lines(report)
    last = Document(str(report)).paragraphs[-1]
    assert last.text == "About 700 grams in all" and last.runs[0].bold
    assert Document(str(report)).tables[0].cell(1, 1).text == "700 grams"


def test_a_word_inside_another_is_left_alone(report):
    with pytest.raises(ToolError, match="can't find \"mot\""):
        editing.edit(report, "replace", "mot", "x")
    before = report.read_bytes()
    with pytest.raises(ToolError, match="changed nothing"):
        editing.edit(report, "remove", "propeller")
    assert report.read_bytes() == before


def test_text_goes_under_the_heading_that_was_named(report):
    editing.edit(report, "add", "results", "It landed **safely**.\n- No damage")
    assert lines(report)[3:8] == ["It flew for 9 minutes.", "It landed safely.", "No damage",
                                  "Next steps", "Try a new battery"]
    editing.edit(report, "add", "", "The end.")
    assert lines(report)[-1] == "The end."


def test_a_section_goes_with_all_that_is_in_it(report):
    assert "section" in editing.edit(report, "remove", "the results section")
    assert lines(report) == ["Drone report", "The motor makes 620 grams.", "Next steps",
                             "Try a new battery"]
    assert not Document(str(report)).tables
    assert "paragraph" in editing.edit(report, "remove", "new battery")
    assert lines(report)[-1] == "Next steps"


def test_text_files(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_bytes("Café on Monday\r\nBuy glue\r\n".encode("cp1252"))
    editing.edit(path, "add", "", "Call Ravi")
    editing.edit(path, "replace", "monday", "Friday")
    editing.edit(path, "remove", "buy glue")
    assert path.read_bytes().decode("cp1252").split() == ["Café", "on", "Friday", "Call", "Ravi"]


def test_a_spreadsheet_still_adds_up(tmp_path):
    path = tmp_path / "budget.xlsx"
    sheets.write(path, sheets.table([["Rent", "5000"], ["Food", "3000"]], True))
    editing.edit(path, "add", "", "Phone | 400")
    editing.edit(path, "replace", "B1", "6,000")
    editing.edit(path, "replace", "food", "Groceries")
    page = openpyxl.load_workbook(path).active
    rows = [[c.value for c in row] for row in page.iter_rows()]
    assert rows == [["Rent", 6000], ["Groceries", 3000], ["Phone", 400], ["Total", "=SUM(B1:B3)"]]
    editing.edit(path, "remove", "rent")
    page = openpyxl.load_workbook(path).active
    assert [c.value for c in page[3]] == ["Total", "=SUM(B1:B2)"] and page.max_row == 3


def test_a_spreadsheet_with_a_chart_is_not_ruined(tmp_path):
    from openpyxl.chart import BarChart, Reference
    path, book = tmp_path / "chart.xlsx", openpyxl.Workbook()
    book.active.append([1])
    chart = BarChart()
    chart.add_data(Reference(book.active, min_col=1, min_row=1))
    book.active.add_chart(chart, "C1")
    book.save(path)
    before = path.read_bytes()
    with pytest.raises(ToolError, match="charts or pictures"):
        editing.edit(path, "add", "", "2")
    assert path.read_bytes() == before


def test_slides(tmp_path):
    path = tmp_path / "talk.pptx"
    office.presentation(path, "Drones", [{"title": "Motors", "points": ["KV", "Thrust"]}])
    editing.edit(path, "add", "", "Batteries\n- 4S\n- 1500 mAh")
    editing.edit(path, "replace", "kv", "Speed")
    slides = Presentation(str(path)).slides
    assert [s.shapes.title.text for s in slides] == ["Drones", "Motors", "Batteries"]
    assert slides[1].placeholders[1].text_frame.text == "Speed\nThrust"
    assert slides[2].placeholders[1].text_frame.text == "4S\n1500 mAh"
    editing.edit(path, "remove", "Motors")
    assert len(Presentation(str(path)).slides) == 2


def numbered(path, count):
    writer = PdfWriter()
    for i in range(count):
        writer.add_blank_page(100 + i, 100)
    writer.write(path)
    return path


def widths(path):
    return [int(p.mediabox.width) - 100 for p in PdfReader(path).pages]


def test_pdf_pages(tmp_path):
    five, out = numbered(tmp_path / "five.pdf", 5), tmp_path / "out.pdf"
    for action, which, left in (("keep", "2 to 4", [1, 2, 3]), ("keep", "1, 3 and 5", [0, 2, 4]),
                                ("remove", "the last page", [0, 1, 2, 3]),
                                ("keep", "the first 2 pages", [0, 1]),
                                ("rotate", "page 2", [0, 1, 2, 3, 4])):
        editing.edit_pdf(action, [five], out, which)
        assert widths(out) == left
    assert [p.rotation for p in PdfReader(out).pages] == [0, 90, 0, 0, 0]
    editing.edit_pdf("merge", [five, numbered(tmp_path / "two.pdf", 2)], out)
    assert widths(out) == [0, 1, 2, 3, 4, 0, 1]
    assert "Made 5 files" in editing.edit_pdf("split", [five], tmp_path / "five.pdf")
    assert widths(tmp_path / "five page 3.pdf") == [2]
    for wrong in ("page 9", "4 to 2", "the blue one"):
        with pytest.raises(ToolError):
            editing.edit_pdf("keep", [five], out, wrong)
    assert widths(five) == [0, 1, 2, 3, 4]


def test_said_out_loud(make_brain, home, monkeypatch):
    monkeypatch.setattr(windows, "can_open", lambda path: False)
    brain, notes = make_brain(), home / "notes.txt"
    notes.write_text("Meeting on Monday\n")
    wordfile.write(home / "plan.docx", "Plan", "Fly on Monday.")
    sheets.write(home / "budget.xlsx", [["Rent", 5000], ["Total", "=SUM(B1:B1)"]])
    numbered(home / "manual.pdf", 6)
    numbered(home / "extra.pdf", 1)
    brain.run("replace monday with friday in notes")
    assert notes.read_text() == "Meeting on friday\n"
    assert brain.run("undo that")[1] == "notes.txt is as it was before."
    assert notes.read_text() == "Meeting on Monday\n"
    brain.run("add buy two motors to the notes file")
    assert notes.read_text().splitlines()[-1] == "Buy two motors"
    brain.run("change Monday to Sunday in the plan document")
    assert lines(home / "plan.docx")[-1] == "Fly on Sunday."
    brain.run("add food of 3000 to the budget sheet")
    page = openpyxl.load_workbook(home / "budget.xlsx").active
    assert [c.value for c in page[2]] == ["Food", 3000] and page["B3"].value == "=SUM(B1:B2)"
    brain.run("take pages 2 to 3 from the manual")
    assert widths(home / "manual pages 2 to 3.pdf") == [1, 2]
    brain.run("merge manual and extra into one pdf called everything")
    assert len(widths(home / "everything.pdf")) == 7
    assert len(widths(home / "manual.pdf")) == 6  # the original stays


def test_a_file_that_is_open_elsewhere_is_left_alone(report, monkeypatch):
    def locked(self, mode="r", *given):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(Path, "open", locked)
    with pytest.raises(ToolError, match="open in another program"):
        editing.edit(report, "remove", "results")


def test_pdf_without_office(report, tmp_path, monkeypatch):
    found = windows.printers()
    if not found and (here := glob.glob("/opt/pw-browsers/chromium-*/chrome-linux*/chrome")):
        found = [str(tmp_path / "browser")]
        Path(found[0]).write_text(f'#!/bin/sh\nexec "{here[0]}" --no-sandbox "$@"\n')
        Path(found[0]).chmod(0o755)
    if not found:
        pytest.skip("no browser to print with")
    monkeypatch.setattr(windows, "printers", lambda: found)
    monkeypatch.setattr(windows, "has_office", lambda program: False)
    made = office.pdf(report)
    text = " ".join(pdf_pages(made)[0].split())
    assert "Drone report" in text and "Results" in text and "620 grams" in text
    notes = tmp_path / "notes.txt"
    notes.write_text("Fünf < sechs\n", encoding="utf-8")
    assert "Fünf < sechs" in pdf_pages(office.pdf(notes))[0]
    with pytest.raises(ToolError, match="Microsoft Excel"):
        sheets.write(tmp_path / "a.xlsx", [["x"]])
        office.pdf(tmp_path / "a.xlsx")
    back = tmp_path / "back.docx"
    editing.edit_pdf("word", [made], back)
    assert "It flew for 9 minutes." in " ".join(lines(back)), lines(back)
