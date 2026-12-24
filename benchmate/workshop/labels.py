"""How sure an engineering answer is. Numbers that an AI says from memory are named as such: only
what a tool, a document or the user has said counts as checked. Work on things that can kill or
burn is flagged for an expert."""

from __future__ import annotations

import re

from .kicad import dangers

CORE = (r"[mkMG]?Pa|N/mm²|N/mm2|k?N|m?N[·* ]?m|[mkµu]?V(?:AC|DC)?|[mµu]?A(?:C|h)?|mAh|Ah|[mk]?W|Wh"
        r"|[mkMG]?(?:Ω|[oO]hms?)|[pnµu]F|[nµu]?H|[kMG]?Hz|mm²|mm2|mm|µm|um|kg/m³|g/cm³|g/cm3|rpm"
        r"|RPM|KV|bar|psi|AWG|dB|volts?|amps?|amperes?|watts?|megapascals?|gigapascals?"
        r"|newton(?:s|[ -]met(?:er|re)s?)?|millimet(?:er|re)s?")
MORE = r"°C|°F|K|degrees(?: Celsius)?|percent|%|kg|g|grams?|cm|mm/s"
NUMBER = r"(?<![\w.,/-])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
QUANTITY = re.compile(rf"{NUMBER}(?:(?: to |-|–| ?[x×] ?)(\d+(?:\.\d+)?))? ?({CORE}|{MORE})"
                      r"(?![\w/])")
# Says nothing about a quantity
CLOCK = re.compile(r"\b\d{4}-\d\d-\d\d\b|\b\d{1,2}:\d\d(?::\d\d)?\b")
ANY = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
ENGINEERING = re.compile(CORE)
BUILDING = re.compile(
    r"\b(?:design|build|make|wir(?:e|es|ed|ing)|connect|solder|charg(?:e|es|er|ers|ing)|circuit"
    r"|power(?:ed)?|supply|supplies|pack|psu|repair|replace|swap|bms|traces?|schematic|pcb|board"
    r"|hook up|fuse|relay|switch|socket|plug|heater|open up|install|balanc(?:e|ing)|cable)\b", re.I)
SAFE = re.compile(r"\b(?:expert|electrician|qualified|somebody who knows)\b", re.I)


WRITES = {"write_document", "write_spreadsheet", "make_presentation", "write_text_file",
          "edit_file", "put_text"}


class Evidence:
    """Every number that did not come from the AI itself."""

    def __init__(self):
        self.numbers: set[float] = set()

    def add(self, text: str) -> None:
        text = CLOCK.sub(" ", text)
        if len(self.numbers) < 60_000:
            self.numbers.update(_value(n) for n in ANY.findall(text))

    def holds(self, number: str) -> bool:
        """Also rounded, and in thousands or thousandths: 1.5 kg for 1500 g."""
        value = _value(number)
        if value in self.numbers:
            return True
        digits = len(number.partition(".")[2])
        if len(number.replace(".", "").strip("0")) < 2:  # 5 is close to too much
            return any(n != int(n) and round(n, digits) == value for n in self.numbers)
        return any(round(n * size, digits) == value for n in self.numbers
                   for size in (1, 1e3, 1e-3, 10, 0.1, 100, 0.01))


def _value(number: str) -> float:
    return float(number.replace(",", ""))


def unchecked(reply: str, evidence: Evidence) -> list[str]:
    """The quantities in an answer that nothing but the AI stands for."""
    found, engineering = [], False
    for m in QUANTITY.finditer(reply):
        if all(evidence.holds(n) for n in (m[1], m[2]) if n):
            continue
        engineering |= bool(ENGINEERING.fullmatch(m[3]))
        found.append(" ".join(m[0].split()))
    return list(dict.fromkeys(found)) if engineering else []


def from_ai(reply: str, evidence: Evidence, done: list[tuple[str, dict]] = ()) -> str:
    """The line under an answer of an AI, or nothing. done: the tools it used, as what it wrote
    into a document counts as said."""
    where, loose = "", unchecked(reply, evidence)
    if not loose:
        written = "\n".join(str(a) for name, a in done if name in WRITES)
        where, loose = " in the document", unchecked(written, evidence)
    if not loose:
        return ""
    more = f" and {len(loose) - 4} more" if len(loose) > 4 else ""
    return (f"Not checked{where}: {', '.join(loose[:4])}{more}. That is from the AI's memory, not "
            "from a tool or a datasheet.")


def for_an_expert(asked: str, reply: str) -> str:
    """The warning for mains voltage, lithium cells and high current, if something is built."""
    if not BUILDING.search(asked) or SAFE.search(reply):
        return ""
    risks = dangers(f"{asked}\n{reply}")
    if not risks:
        return ""
    return (f"This has {' and '.join(risks)} in it. Let somebody who knows that well check it "
            "before it is switched on.")
