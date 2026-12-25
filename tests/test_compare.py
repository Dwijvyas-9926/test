"""Datasheets of several parts: which, from where, what is in them, and what is missing."""

import re

import pytest
from pypdf import PdfWriter

from benchmate.core.tasks import State
from benchmate.web import WebError
from benchmate.workshop import compare, datasheets
from benchmate.workshop.compare import wish

VISION = ("create a Flight Controller Research folder on my Desktop. Find three official STM32 "
          "datasheets suitable for a new flight controller, save the documents in that folder, "
          "compare their important specifications and create a professional PDF report.")
# Written like the first pages of the real ones, with their line breaks
F4 = """STM32F405xx STM32F407xx
• Core: Arm® 32-bit Cortex®-M4 CPU with FPU, frequency
up to 168 MHz, 210 DMIPS
– Up to 1 Mbyte of Flash memory
– Up to 192+4 Kbytes of SRAM including 64-Kbyte of CCM
– 1.8 V to 3.6 V application supply and I/Os
• 3×12-bit, 2.4 MSPS A/D converters
• Up to 17 timers: up to twelve 16-bit
• Up to 140 I/O ports with interrupt capability
– Up to 4 USARTs/2 UARTs (10.5 Mbit/s)
– Up to 3 SPIs (42 Mbits/s) – 2 × CAN interfaces LQFP64 (10 × 10 mm) LQFP100"""
F7 = """STM32F722xx
• Core: Arm® 32-bit Cortex®-M7 CPU with FPU, frequency up to 216 MHz, MPU
– Up to 512 Kbytes of Flash memory with
protection – SRAM: 256 Kbytes (including 64 Kbytes of data TCM RAM)
– 1.7 V to 3.6 V application supply • Up to 18 timers LQFP64 (10 x 10 mm)"""
H7 = """STM32H743xI/G
• 32-bit Arm® Cortex®-M7 core; frequency
up to 480 MHz • Up to 2 Mbytes of flash memory • Up to 1 Mbyte of RAM: 192 Kbytes of TCM RAM
• 1.62 to 3.6 V application supply LQFP100"""
TEXTS = {"stm32f405rg": F4, "stm32f722re": F7, "stm32h743vi": H7}


@pytest.fixture
def desk(make_brain, home, monkeypatch):
    brain = make_brain()
    (home / "Desktop").mkdir()
    brain.asked, brain.down = [], set()

    def fetch(url, *limits, **how):
        brain.asked.append(url)
        name = re.search(r"([^/]+)\.pdf$", url)[1]
        if name in brain.down or name not in TEXTS:
            raise WebError("www.st.com answered with error 404.")
        file = home / f"{name}.tmp"
        pdf = PdfWriter()
        pdf.add_blank_page(99, 99)
        pdf.add_metadata({"/Title": name})
        pdf.write(file)
        return file.read_bytes(), "application/pdf", url

    def pages(source, limit=None, **how):
        data = source if isinstance(source, bytes) else source.read_bytes()
        return [next(t for n, t in TEXTS.items() if n.encode() in data), "", ""]

    def printed(source):
        out = source.with_suffix(".pdf")
        pdf = PdfWriter()
        pdf.add_blank_page(99, 99)
        pdf.write(out)
        brain.report = "\n".join(p.text for p in __import__("docx").Document(source).paragraphs)
        return out
    monkeypatch.setattr(datasheets, "fetch", fetch)
    monkeypatch.setattr(datasheets, "pdf_pages", pages)
    monkeypatch.setattr(compare, "pdf_pages", pages)
    monkeypatch.setattr("benchmate.office.pdf", printed)
    monkeypatch.setattr("benchmate.windows.can_open", lambda path: True)
    monkeypatch.setattr("benchmate.windows.open_with_default", lambda path: None)
    monkeypatch.setattr(brain.web, "search", lambda query, limit=6: [])
    return brain


def test_what_is_asked_for():
    asked = wish(VISION)
    assert asked.count == 3 and asked.official and asked.kind == "pdf" and not asked.named
    assert (asked.folder, asked.where) == ("Flight Controller Research", "Desktop")
    assert asked.parts[:3] == ["STM32F405RG", "STM32F722RE", "STM32H743VI"]
    named = wish("compare the datasheets of the BME280 and BMP388 and make a word report")
    assert named.parts == ["BME280", "BMP388"] and named.named and named.kind == "word"
    assert wish("compare the STM32F405 and STM32F722 datasheets").parts == [
        "STM32F405RG", "STM32F722RE"]
    for text in ("get the datasheet of the BME280", "find the motor datasheets",
                 "write a report about datasheets", "compare two datasheets of pumps"):
        assert not wish(text), text


def test_values_are_word_for_word_with_their_page(desk, tmp_path, monkeypatch):
    def values(text):
        monkeypatch.setattr(compare, "pdf_pages", lambda path, limit: ["nothing here", text])
        return compare.read(tmp_path)
    f4 = values(F4)
    assert f4["Core"] == ("Cortex-M4", 2) and f4["Highest clock"][0] == "168 MHz"
    assert f4["Flash"][0] == "1 Mbyte" and f4["RAM"][0] == "192+4 Kbytes"
    assert f4["Supply"][0] == "1.8 V to 3.6 V" and f4["UART"][0] == "4 USARTs/2 UARTs"
    assert f4["Packages"][0] == "LQFP64, LQFP100" and f4["SPI"][0] == "3" and f4["CAN"][0] == "2"
    f7 = values(F7)
    assert f7["RAM"][0] == "256 Kbytes" and f7["Flash"][0] == "512 Kbytes"
    assert "UART" not in f7  # it does not say it, so nothing is made up
    assert values(H7)["RAM"][0] == "1 Mbyte" and values(H7)["Supply"][0] == "1.62 to 3.6 V"
    assert compare.amount("1 Mbyte") > compare.amount("512 Kbytes") > compare.amount("192+4 Kbytes")


def test_the_whole_job(desk, home):
    kind, said = desk.run(VISION)
    folder = home / "Desktop" / "Flight Controller Research"
    names = sorted(p.name for p in folder.iterdir())
    assert kind == "reply" and len(names) == 4 and sum("datasheet" in n for n in names) == 3
    assert all(url.startswith("https://www.st.com/") for url in desk.asked)
    assert "STM32H743VI has the highest clock: 480 MHz." in said and str(folder) in said
    assert "Not finished" not in said and "www.st.com" in said
    assert "common ones" in desk.report and "https://www.st.com/" in desk.report
    task = desk.ledger.tasks(1)[0]
    assert task["state"] == State.COMPLETED.value and len(task["plan"]) == 5
    assert {s["status"] for s in desk.ledger.steps(task["id"])
            if s["tool"] != "open_path"} == {"verified"}  # nobody looks at the window yet
    assert len(desk.ledger.artifacts(task["id"])) == 4


def test_what_is_missing_is_said_and_the_task_is_not_called_done(desk, home):
    desk.down = {"stm32h743vi"}  # and the other two on the list are not there either
    said = desk.run(VISION)[1]
    assert "Not finished: 1 of 3" in said and "STM32H743VI" in said
    assert "What is missing" in desk.report
    assert desk.ledger.tasks(1)[0]["state"] == State.PARTLY.value


def test_without_internet_nothing_is_claimed(desk, home):
    desk.down = set(TEXTS)
    kind, said = desk.run(VISION)
    assert "0 of 3" in said and "compared" not in said
    assert not list((home / "Desktop" / "Flight Controller Research").glob("*.pdf"))
    assert desk.ledger.tasks(1)[0]["state"] in (State.PARTLY.value, State.FAILED.value)


def test_official_means_from_the_maker():
    assert datasheets._official("https://www.st.com/x.pdf")
    for url in ("https://www.mouser.com/x.pdf", "https://s3.amazonaws.com/snapeda/x.pdf",
                "https://best.com/x.pdf", "https://st.com.example.org/x.pdf"):
        assert not datasheets._official(url), url


def test_results_about_something_else_are_not_an_answer(monkeypatch):
    from benchmate import web
    junk = [{"title": "Bank offers", "url": "https://bank.com/a", "text": "Net banking"}]
    real = [{"title": "STM32F405 page", "url": "https://st.com/a", "text": ""}]
    answers = {"duckduckgo": junk, "brave": [], "feed": [], "google": real}
    monkeypatch.setattr(web, "_engine", lambda name, query, limit: answers.get(name, []))
    assert web.Web().search("STM32F405RG datasheet pdf") == real
    answers["google"] = []
    with pytest.raises(WebError):
        web.Web().search("STM32F405RG datasheet pdf")
    # A word that was typed wrong is in no result, but two of them agree on what it means
    right = [{"title": "Arduino", "url": "https://arduino.cc", "text": ""}]
    answers.update(duckduckgo=right, google=right)
    assert web.Web().search("arduno") == right
