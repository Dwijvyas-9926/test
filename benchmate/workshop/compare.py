"""Datasheets of several parts: found, saved, compared, and written up as a report.

The steps are code, because the free AI on a laptop went round in circles with them. Every value in
the comparison is copied from a datasheet and has its page. What was not found stays empty.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from .. import stopping
from ..core import facts
from ..documents import Unreadable, pdf_pages
from ..tools import ToolError
from ..web import WebError
from . import datasheets

if TYPE_CHECKING:
    from ..brain import Brain

NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
MOST = 6
PAGES = 3  # manufacturers put what matters on the first ones
PART = re.compile(r"\b(?=[a-z\d-]*[a-z])(?=[a-z\d-]*\d{2})[a-z]{1,}[a-z\d]*\d[a-z\d-]*\b", re.I)
# What to look at if no part is named: (family, what for, parts). Common ones, the usual one first.
KNOWN = (
    ("stm32", r"flight|drone|quad|fpv|motor|esc|robot", (
        "STM32F405RG", "STM32F722RE", "STM32H743VI", "STM32G473CE", "STM32F745VG")),
    ("stm32", r"low.?power|battery|sensor|wearable", (
        "STM32L476RG", "STM32U575ZI", "STM32L432KC", "STM32L072CZ")),
    ("stm32", r"", ("STM32F405RG", "STM32G431CB", "STM32H743VI", "STM32L476RG", "STM32F103C8")),
)
WHOLE = {"STM32F405": "RG", "STM32F722": "RE", "STM32H743": "VI", "STM32G473": "CE",
         "STM32F745": "VG", "STM32F103": "C8", "STM32F411": "CE", "STM32G431": "CB",
         "STM32L476": "RG", "STM32F407": "VG", "STM32F401": "CC", "STM32G474": "RE",
         "STM32U575": "ZI", "STM32L432": "KC"}
SIZE = r"([\d+]+ ?(?:[KM]bytes?|[KM]B))"
# What a line is called, and how datasheets write it. The first that fits is taken word for word.
VALUES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Core", (r"(Cortex ?® ?-?M\d+\+?|Cortex-?M\d+\+?)",)),
    ("Highest clock", (r"frequency (?:up )?to (\d+ ?MHz)", r"(\d+ ?MHz) (?:max|CPU|MCUs?)")),
    ("Flash", (rf"{SIZE} of (?:embedded )?flash", rf"flash(?: memory)?: (?:up to )?{SIZE}",
               rf"up to {SIZE} flash")),
    ("RAM", (rf"{SIZE} of (?:embedded )?S?RAM", rf"SRAM: (?:up to )?{SIZE}")),
    ("Supply", (r"(\d\.\d+ ?V? to \d\.\d+ ?V)\b", r"(\d\.\d+ ?V? ?(?:-|–|\.\.\.?) ?\d\.\d+ ?V)\b")),
    ("ADC", (r"(\d+ ?[×x] ?\d+-bit,? ?[\d.]+ ?MSPS)",
             r"(\d+ ?[×x] ?(?:\d+-bit )?ADCs?(?: with \d+-bit)?)", r"(\d+-bit ADC)")),
    ("Timers", (r"(\d+ (?:x )?timers(?: and watchdogs)?)",)),
    ("UART", (r"(\d+ ?[×x]? ?USARTs?/(?:\d+ ?[×x]? ?)?UARTs?)", r"(\d+ ?[×x]? ?USARTs?)")),
    ("SPI", (r"(\d+) ?[×x]? ?SPIs?\b",)),
    ("CAN", (r"(\d+) ?[×x]? ?(?:FD)?-?CANs?\b",)),
    ("Inputs and outputs", (r"up to (\d+) (?:fast )?(?:I/Os?|GPIOs?)",)),
    ("Interface", (r"((?:I²C|I2C) ?(?:,|/|and|or) ?SPI|SPI ?(?:,|/|and|or) ?(?:I²C|I2C))",)),
    ("Range", (r"(±\d+ ?(?:g|dps|°/s)(?:/± ?\d+ ?(?:g|dps|°/s))*)",
               r"(\d+ ?(?:\.\.\.?|to|-) ?\d+ ?hPa)")),
    ("Size", (r"(\d+\.\d+ ?[×x] ?\d+\.\d+(?: ?[×x] ?\d+\.\d+)? ?mm)",)),
)
CASES = re.compile(r"\b((?:LQFP|UFQFPN|VFQFPN|UFBGA|TFBGA|LFBGA|WLCSP|TSSOP|QFN)\d+)\b")
WHERE = r"desktop|documents|downloads|d drive|[\w -]+ folder"
FOLDER = re.compile(
    r"(?:create|make|set up|open)(?: me)? (?:an? |the )?(?:new )?(?:(?P<name>[\w -]+?) folder"
    r"|folder (?:called|named) (?P<called>[\w -]+?))"
    rf"(?: (?:on|in|inside|under) (?:my |the )?(?P<where>{WHERE}))?"
    r"(?=[,.;]| and\b| then\b|$)", re.I)
FOR = re.compile(r"\b(?:suitable |good |best |useful |meant )?for (?:an? |the |my )?(?:new |next )?"
                 r"(?P<use>[\w -]+?)(?=[,.;]| and\b| then\b| from\b|$)", re.I)


@dataclass
class Sheet:
    part: str
    path: Path
    source: str
    values: dict[str, tuple[str, int]] = field(default_factory=dict)  # and the page


@dataclass
class Wish:
    parts: list[str]
    count: int
    named: bool  # the user named the parts, so no other will do
    use: str = ""
    folder: str = ""
    where: str = ""
    kind: str = "pdf"
    official: bool = False


def wish(text: str) -> Wish | None:
    """What a request asks for. None if it is not about the datasheets of several parts."""
    if not re.search(r"\bdata ?sheets\b", text, re.I) or not re.search(
            r"\bcompar|\breport\b|\bdifferences?\b", text, re.I):
        return None
    made, use = FOLDER.search(text), FOR.search(text)
    rest = text.replace(made[0], " ") if made else text
    named = [p.upper() for p in PART.findall(rest)]
    named = [p + WHOLE.get(p, "") for p in dict.fromkeys(named) if not re.fullmatch(
        r"STM32|ESP32|PDF\d*", p)]
    asked = re.search(r"\b(\d|two|three|four|five|six)\b(?: \w+){0,4} data ?sheets", rest, re.I)
    count = NUMBERS.get(asked[1].lower()) or int(asked[1]) if asked else len(named) or 3
    parts = named
    if len(named) < 2:
        about = f"{rest} {made['name'] or '' if made else ''}".lower()
        parts = next((list(p) for family, what, p in KNOWN
                      if family in about and re.search(what, about)), [])
        if named and parts:
            parts = named + [p for p in parts if p not in named]
    if len(parts) < 2 or not 2 <= count <= MOST:
        return None
    return Wish(parts[:MOST] if len(named) < 2 else named[:MOST], count, len(named) >= 2,
                use["use"].strip() if use else "",
                (made["name"] or made["called"] or "").strip() if made else "",
                (made["where"] or "").strip() if made else "",
                "word" if re.search(r"\bword\b", text, re.I) else "pdf",
                bool(re.search(r"\bofficial\b|manufacturer", text, re.I)))


def read(path: Path) -> dict[str, tuple[str, int]]:
    """The values on the first pages, each word for word and with its page."""
    pages = [" ".join(p.replace("­", "").split()) for p in pdf_pages(path, PAGES)]
    out = {}
    for name, ways in VALUES:
        for number, page in enumerate(pages, 1):
            if found := next((m for w in ways if (m := re.search(w, page, re.I))), None):
                out[name] = (re.sub(r" ?® ?", "", found[1]), number)
                break
    for number, page in enumerate(pages, 1):
        if cases := list(dict.fromkeys(CASES.findall(page))):
            out["Packages"] = (", ".join(cases[:8]), number)
            break
    return out


def amount(text: str) -> float:
    """For telling which is more. 1 Mbyte is 1024 Kbytes, and 192+4 is 196."""
    found = re.search(r"[\d.+]+", text)
    try:
        value = sum(float(x) for x in found[0].strip("+").split("+")) if found else 0.0
    except ValueError:
        return 0.0
    return value * (1024 if re.search(r"\d ?M(?:B|byte)", text) else 1)


def conclusions(sheets: list[Sheet]) -> list[str]:
    """Only what follows from the table."""
    out = []
    for name, says in (("Highest clock", "has the highest clock"), ("Flash", "has the most flash"),
                       ("RAM", "has the most RAM")):
        there = [(amount(s.values[name][0]), s) for s in sheets if name in s.values]
        if len(there) < 2:
            continue
        best = max(there, key=lambda t: t[0])
        same = [s.part for v, s in there if v == best[0]]
        if len(same) == 1:
            out.append(f"{best[1].part} {says}: {best[1].values[name][0]}.")
        elif len(same) == len(there):
            out.append(f"All have the same: {name.lower()} {best[1].values[name][0]}.")
    small = {s.part: min(map(int, re.findall(r"\d+", s.values["Packages"][0])))
             for s in sheets if "Packages" in s.values}
    if len(small) > 1:
        least = min(small, key=small.get)
        if list(small.values()).count(small[least]) == 1:
            out.append(f"The family of the {least} has the package with the fewest pins: "
                       f"{small[least]}.")
    return out


def report(sheets: list[Sheet], wanted: Wish, missing: list[str]) -> tuple[str, str]:
    """The title and the text."""
    parts = [s.part for s in sheets]
    title = f"{', '.join(parts[:-1])} and {parts[-1]} compared"
    names = [n for n, _ in VALUES] + ["Packages"]
    rows = [n for n in names if any(n in s.values for s in sheets)]

    def cell(sheet: Sheet, name: str) -> str:
        value = sheet.values.get(name)
        return f"{value[0]} (p. {value[1]})" if value else ""
    table = "\n".join(
        [f"| | {' | '.join(parts)} |", "|---" * (len(parts) + 1) + "|"]
        + [f"| {name} | {' | '.join(cell(s, name) for s in sheets)} |" for name in rows])
    out = ["## In short", *(f"- {line}" for line in conclusions(sheets) or [
        "The first pages of these datasheets do not allow a ranking."])]
    if wanted.use:
        out += ["", f"This is for: {wanted.use}. Decide by the timers for the motors, the serial "
                "ports you need, the size of the package, and what your firmware supports."
                if re.search(r"flight|drone|quad", wanted.use, re.I) else
                f"This is for: {wanted.use}."]
    out += ["", "## Side by side", table, "",
            "Every value is copied from the datasheet, with its page in brackets. The numbers "
            "are the highest of the whole family, and so are the packages, so look up the version "
            "you buy. "
            f"An empty field means that the first {PAGES} pages do not say it."]
    if not wanted.named:
        out += ["", "## How the parts were chosen", "You named no parts, so these are common ones "
                "for the purpose. That choice is general knowledge and not from the datasheets."]
    if missing:
        out += ["", "## What is missing", *(f"- {line}" for line in missing)]
    out += ["", "## Sources", *(f"[{n}] {s.part}, {s.path.name}: {s.source}"
                                for n, s in enumerate(sheets, 1))]
    return title, "\n".join(out)


def compare(brain: Brain, wanted: Wish) -> str:
    plan = ["Make the folder"] if wanted.folder else []
    plan += [f"Get {wanted.count} datasheets", "Read their first pages", "Write the report",
             "Check every file"]
    if task := brain.record():
        brain.ledger.plan(task, plan)
    out = []
    if wanted.folder:
        out.append(brain.filing.new_folder(wanted.folder, wanted.where))
        folder = (brain.filing.place(wanted.where) if wanted.where else brain.filing.usual()
                  ) / wanted.folder
    else:
        folder = brain.config.output_dir / "Datasheets"
    sheets, missing = [], []
    for part in wanted.parts:
        if len(sheets) == wanted.count:
            break
        stopping.check()
        path = brain.policy.check_change(folder / f"{part} datasheet.pdf")
        try:
            source = "it was here already"
            if not path.exists():
                source = datasheets.save(part, brain.web, path, brain.step, wanted.official)
            brain.confirm("download_file", {"path": str(path)}, [facts.opens_well(path)])
            brain.step(f"reading the datasheet of {part}")
            sheets.append(Sheet(part, path, source, read(path)))
        except (WebError, ToolError, Unreadable, OSError) as error:
            missing.append(f"{part}: {error}")
    short = wanted.count - len(sheets)
    if short > 0:  # written down as not done, so that nobody calls this finished
        with suppress(ToolError):
            brain.confirm("download_file", {"path": str(folder)}, [
                facts.there(folder / f"{p} datasheet.pdf") for p in wanted.parts
                if p not in {s.part for s in sheets}][:short])
    else:
        missing = []  # another one took its place
    if len(sheets) < 2:
        raise ToolError("\n".join([
            *out, f"I got {len(sheets)} of {wanted.count} datasheets, so there is nothing to "
            "compare.", *missing[:4]]))
    brain.step("writing the report")
    title, text = report(sheets, wanted, missing)
    from .. import research
    path = research.save(title, text, folder, wanted.kind)
    brain.confirm("write_document", {"path": str(path)}, [facts.opens_well(path)])
    opened = brain.show_made(path)
    got = "\n".join(f"- {s.path.name}, " + (
        f"from {urlsplit(s.source).hostname}" if s.source.startswith("http") else s.source)
        for s in sheets)
    lost = "" if short <= 0 else (
        f"\nNot finished: {short} of {wanted.count} datasheets could not be found.\n"
        + "\n".join(f"- {m}" for m in missing[:4]))
    return (f"{' '.join(conclusions(sheets)[:3])}\n\nThe report is {path.name}. Everything is in "
            f"{folder}:\n{got}{lost}{opened}").strip()


def find(brain: Brain, text: str) -> Callable[[], str] | None:
    return (lambda: compare(brain, wanted)) if (wanted := wish(text)) else None
