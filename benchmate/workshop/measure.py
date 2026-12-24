"""Measurements from a file: what is in it, the usual statistics, the formula that fits best, a
graph and a report."""

from __future__ import annotations

import csv
import datetime
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import graphs
from .quantities import neat

KINDS = (".csv", ".tsv", ".txt", ".log", ".xlsx", ".dat")
MOST_BYTES, MOST_LINES = 200_000_000, 2_000_000
TIME = re.compile(r"\b(?:time|t|timestamp|date|zeit|seconds?|secs?|millis|ms|s|us)\b", re.I)
WHEN = ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M:%S",
        "%d/%m/%Y %H:%M", "%d-%m-%Y %H:%M", "%H:%M:%S.%f", "%H:%M:%S", "%Y-%m-%d", "%d/%m/%Y",
        "%d-%m-%Y")


class NoData(ValueError):
    """The file cannot be used. The message says why."""


@dataclass
class Data:
    name: str
    columns: dict[str, np.ndarray]  # numbers only, with nan where a cell was empty
    notes: list[str] = field(default_factory=list)
    clock: str = ""  # the column that is time, if there is one

    def column(self, said: str) -> str:
        """The column that a word such as "voltage" means."""
        def plain(text):
            return re.sub(r"[^a-z0-9]+", " ", re.sub(r"[(\[].*", "", text.lower())).strip()
        want = plain(said)
        for fits in (lambda c: c == want, lambda c: want and set(want.split()) <= set(c.split()),
                     lambda c: want and (c.startswith(want) or want.startswith(c) and c)):
            found = [c for c in self.columns if fits(plain(c))]
            if len(found) == 1:
                return found[0]
        raise NoData(f"There is no single column {said} in {self.name}. It has: "
                     + ", ".join(self.columns) + ".")


def load(path: Path) -> Data:
    path = Path(path)
    if path.suffix.lower() not in KINDS:
        raise NoData(f"I can read measurements from {', '.join(KINDS[:-1])} files, not from "
                     f"{path.name}.")
    if path.stat().st_size > MOST_BYTES:
        raise NoData(f"{path.name} is too large.")
    rows = _workbook(path) if path.suffix.lower() == ".xlsx" else _lines(path)
    return _columns(path.name, rows)


def _workbook(path: Path) -> list[list[str]]:
    from openpyxl import load_workbook
    try:
        book = load_workbook(path, read_only=True, data_only=True)
    except Exception as error:  # it raises whatever its XML reader or zip does
        raise NoData(f"{path.name} cannot be opened.") from error
    try:
        best: list[list[str]] = []
        for sheet in book.worksheets:
            rows = [["" if v is None else str(v) for v in row]
                    for _, row in zip(range(MOST_LINES), sheet.iter_rows(values_only=True),
                                      strict=False)]
            best = max(best, rows, key=len)
        return best
    finally:
        book.close()


def _lines(path: Path) -> list[list[str]]:
    raw = path.read_bytes()
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig",
                      errors="replace")
    lines = [line for line in text.splitlines()[:MOST_LINES]
             if line.strip() and not line.startswith("#")]
    middle = lines[len(lines) // 3:][:50]

    def score(mark: str) -> tuple[int, int]:
        counts = [line.count(mark) for line in middle]
        usual = max(set(counts), key=counts.count) if counts else 0
        return (counts.count(usual) if usual else 0, usual)
    mark = next((m for m in "\t;" if score(m)[0] > 0.9 * len(middle)), None) or max(
        "\t;,", key=score)  # with semicolons, a comma is the decimal one
    if score(mark)[0] < len(middle) * 0.6:
        return [line.split() for line in lines]  # columns made with spaces
    if mark == ";" or mark == "\t":  # then a comma can only be the decimal one
        commas = sum(bool(re.search(r"\d,\d", line)) for line in middle)
        if commas > len(middle) / 2 and not any(re.search(r"\d\.\d", line) for line in middle):
            lines = [re.sub(r"(?<=\d),(?=\d)", ".", line) for line in lines]
    return list(csv.reader(io.StringIO("\n".join(lines)), delimiter=mark))


def _number(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        match = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?(?:e-?\d+)?)\s*[a-zµ°Ω%/²³]{1,6}\s*", text, re.I)
        return float(match[1]) if match else np.nan


def _times(cells: list[str]) -> np.ndarray | None:
    """Seconds since the first one, for a column with the time of day or the date."""
    first = next((c.strip() for c in cells if c.strip()), "")
    for style in WHEN:
        try:
            datetime.datetime.strptime(first, style)
        except ValueError:
            continue
        out = []
        for cell in cells:
            try:
                out.append(datetime.datetime.strptime(cell.strip(), style))
            except ValueError:
                out.append(None)
        start = next(t for t in out if t)
        seconds = np.array([np.nan if t is None else (t - start).total_seconds() for t in out])
        if "%d" not in style:  # past midnight
            seconds = np.where(seconds < -43200, seconds + 86400, seconds)
        return seconds if np.isfinite(seconds).mean() > 0.8 else None
    return None


def _columns(name: str, rows: list[list[str]]) -> Data:
    width = max((len(r) for r in rows), default=0)
    if not rows or not width:
        raise NoData(f"{name} is empty.")
    rows = [[*r, *[""] * (width - len(r))] for r in rows]

    def numbers(row: list[str]) -> int:
        return sum(not np.isnan(_number(c)) for c in row if c.strip())
    usual = max(1, sorted(numbers(r) for r in rows[-min(len(rows), 60):])[-1])
    start = next((i for i, r in enumerate(rows) if numbers(r) >= max(1, usual * 0.6)), None)
    if start is None:
        raise NoData(f"There are no numbers in {name}.")
    head = [c.strip() for c in rows[start - 1]] if start else [""] * width
    if start > 1 and sum(bool(c) for c in rows[start - 2]) >= sum(bool(c) for c in head) and all(
            len(c) <= 6 for c in head):  # names, and the units in a line of their own
        head = [f"{a.strip()} ({b.strip('()[]')})" if b else a.strip()
                for a, b in zip(rows[start - 2], head, strict=True)]
    body, data = rows[start:], Data(name, {})
    dropped = 0
    for i in range(width):
        cells = [r[i] for r in body]
        title = head[i] or f"Column {i + 1}"
        while title in data.columns:
            title += " (2)"
        values = np.array([_number(c) for c in cells])
        if np.isfinite(values).mean() < 0.5:
            seconds = _times(cells)
            if seconds is None:
                continue
            title = title if "(" in title else f"{title} (s)"
            data.columns[title], data.clock = seconds, data.clock or title
            continue
        dropped += int(np.isnan(values).sum())
        data.columns[title] = values
    if not data.columns:
        raise NoData(f"I found no column of numbers in {name}.")
    if dropped:
        data.notes.append(f"{dropped} cells were empty or not a number, so I left them out.")
    if not data.clock:
        first = next(iter(data.columns))
        steps = np.diff(data.columns[first][np.isfinite(data.columns[first])])
        if TIME.search(first.replace("_", " ")) and len(steps) and (steps >= 0).mean() > 0.98:
            data.clock = first
    return data


@dataclass
class Fit:
    kind: str
    text: str
    numbers: tuple
    good: float  # R²

    def at(self, x: np.ndarray) -> np.ndarray:
        a, *more = self.numbers
        if self.kind == "exponential":
            return a * np.exp(more[0] * x)
        if self.kind == "power":
            return a * x ** more[0]
        return np.polyval(self.numbers, x)


def fit(x: np.ndarray, y: np.ndarray) -> Fit | None:
    """The simplest formula that describes the points well."""
    fine = np.isfinite(x) & np.isfinite(y)
    x, y = x[fine], y[fine]
    if len(x) < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return None

    def good(values) -> float:
        return float(1 - ((y - values) ** 2).sum() / ((y - y.mean()) ** 2).sum())

    def signed(value: float) -> str:
        return f"{'-' if value < 0 else '+'} {neat(abs(value), 4)}"
    a, b = np.polyfit(x, y, 1)
    best = Fit("linear", f"y = {neat(a, 4)}·x {signed(b)}", (a, b), good(a * x + b))
    others = []
    if len(x) >= 6:
        a, b, c = np.polyfit(x, y, 2)
        others.append(Fit("quadratic", f"y = {neat(a, 4)}·x² {signed(b)}·x {signed(c)}",
                          (a, b, c), good(np.polyval((a, b, c), x))))
        if (y > 0).all():
            b, a = np.polyfit(x, np.log(y), 1)
            others.append(Fit("exponential", f"y = {neat(np.exp(a), 4)}·e^({neat(b, 4)}·x)",
                              (np.exp(a), b), good(np.exp(a + b * x))))
            if (x > 0).all():
                b, a = np.polyfit(np.log(x), np.log(y), 1)
                others.append(Fit("power", f"y = {neat(np.exp(a), 4)}·x^{neat(b, 4)}",
                                  (np.exp(a), b), good(np.exp(a) * x ** b)))
    for other in sorted(others, key=lambda f: (len(f.numbers), -f.good)):
        # It has to explain clearly more of what is left over than the simpler one
        if other.good > 0.5 and 1 - other.good < 0.5 * (1 - best.good) and (
                other.good - best.good > 0.002):
            best = other
    return best


def statistics(data: Data) -> list[list[str]]:
    rows = [["", "Lowest", "Highest", "Average", "Standard deviation"]]
    for name, values in data.columns.items():
        fine = values[np.isfinite(values)]
        if name == data.clock or not len(fine):
            continue
        rows.append([name, *(neat(float(v), 4) for v in (
            fine.min(), fine.max(), fine.mean(), fine.std(ddof=1) if len(fine) > 1 else 0))])
    return rows


def findings(data: Data, x: str = "", y: list[str] | None = None) -> list[str]:
    """What a person would notice in it, in sentences."""
    count = max(len(v) for v in data.columns.values())
    out = [f"{data.name}: {count:,} rows and {len(data.columns)} columns."]
    if data.clock:
        times = data.columns[data.clock]
        times = times[np.isfinite(times)]
        scale = 1e-3 if re.search(r"\b(?:ms|millis)\b", data.clock.replace("_", " "), re.I) else 1
        steps, length = np.diff(times) * scale, np.ptp(times) * scale if len(times) else 0
        usual = float(np.median(steps)) if len(steps) else 0
        if usual > 0:
            rate = f"{neat(1 / usual, 3)} per second" if usual < 1 else f"every {neat(usual, 3)} s"
            out.append(f"It covers {_long(float(length))}, with one reading {rate}." if usual >= 1
                       else f"It covers {_long(float(length))}, with {rate}.")
            gaps = int((steps > 5 * usual).sum())
            if gaps:
                out.append(f"There {'is 1 gap' if gaps == 1 else f'are {gaps} gaps'} in it, the "
                           f"longest of {_long(float(steps.max()))}.")
    x = x or data.clock
    for name in y or [c for c in data.columns if c != x][:6]:
        values = data.columns[name]
        fine = values[np.isfinite(values)]
        if not len(fine):
            continue
        text = (f"{name}: {neat(float(fine.min()), 4)} to {neat(float(fine.max()), 4)}, "
                f"{neat(float(fine.mean()), 4)} on average")
        spread = np.median(np.abs(np.diff(fine))) if len(fine) > 20 else 0
        jumps = int((np.abs(np.diff(fine)) > 12 * spread).sum()) if spread else 0
        if 0 < jumps < len(fine) / 50:
            text += f", with {jumps} sudden jump{'s' if jumps > 1 else ''}"
        out.append(text + ".")
    return out + data.notes


def _long(seconds: float) -> str:
    if seconds < 1:
        return f"{neat(seconds * 1000, 3)} ms"
    if seconds < 120:
        return f"{neat(seconds, 3)} s"
    if seconds < 7200:
        return f"{neat(seconds / 60, 3)} minutes"
    return f"{neat(seconds / 3600, 3)} hours"


def graph(data: Data, out: Path, x: str = "", y: list[str] | None = None,
          title: str = "") -> tuple[list[str], str]:
    """Draws it. Returns which columns are shown, and the formula that fits, if one was looked
    for."""
    x = x or data.clock or (next(iter(data.columns)) if len(data.columns) > 1 else "")
    shown = y or [c for c in data.columns if c != x]
    if not shown:
        raise NoData(f"There is only one column in {data.name}.")
    left_out = len(shown) - 6
    shown = shown[:6]
    across = data.columns[x] if x else np.arange(1, len(data.columns[shown[0]]) + 1.0)
    timed = x == data.clock or not x
    panels: list[graphs.Panel] = []
    found = ""
    for name in shown:
        values = data.columns[name]
        fine = np.isfinite(across) & np.isfinite(values)
        if fine.sum() < 2:
            continue
        a, b = across[fine], values[fine]
        line = graphs.Line(name, a, b, dots=not timed and len(a) <= 400)
        if not timed:
            order = np.argsort(a, kind="stable")
            line.x, line.y = a[order], b[order]
        panel = next((p for p in panels if len(p.lines) < 4 and _alike(p.lines[0].y, b, p, name)),
                     None)
        if panel:
            line.colour = len(panel.lines)
            panel.lines.append(line)
            panel.title = _shared(panel)
        else:
            panels.append(graphs.Panel(name, [line]))
    if not panels:
        raise NoData(f"There is not enough in {data.name} to draw.")
    if not timed and len(shown) == 1 and (best := fit(across, data.columns[shown[0]])) and (
            best.good > 0.8):
        steps = np.linspace(np.nanmin(across), np.nanmax(across), 200)
        panels[0].lines.append(graphs.Line("Fit", steps, best.at(steps), dashed=True, colour=1))
        found = f"{best.text}, a {best.kind} fit with R² = {best.good:.4f}"
    if left_out > 0:
        data.notes.append(f"The graph shows the first 6 of {len(shown) + left_out} columns.")
    graphs.draw(out, title or Path(data.name).stem.replace("_", " "), x or "Reading", panels)
    return shown, found


def _unit(name: str) -> str:
    found = re.search(r"[(\[](.+?)[)\]]\s*$", name)
    return found[1] if found else ""


def _alike(first: np.ndarray, other: np.ndarray, panel, name: str) -> bool:
    """Whether both can share one scale: the same unit, or without units a similar size."""
    one, two = _unit(panel.lines[0].name), _unit(name)
    if one or two:
        return one == two
    size, more = np.ptp(first) or 1e-12, np.ptp(other) or 1e-12
    return 0.2 < size / more < 5 and abs(first.mean() - other.mean()) < 3 * max(size, more)


def _shared(panel) -> str:
    unit = _unit(panel.lines[0].name)
    return f"In {unit}" if unit else ", ".join(line.name for line in panel.lines)


def report(data: Data, picture: Path, shown: list[str], found: str) -> str:
    """The text of a report, with the graph and the table, as it goes into Word."""
    table = statistics(data)
    said = findings(data)
    lines = ["## Data", " ".join(said[:1] + [s for s in said[1:] if not any(
        s.startswith(f"{c}:") for c in data.columns)])]
    lines += ["## Graph", f"![Graph]({picture})", "## Statistics",
              *("| " + " | ".join(row) + " |" for row in table)]
    if found:
        lines += ["## Relation", f"The points follow {found}. Here x is "
                  f"{next(c for c in data.columns if c not in shown)} and y is {shown[0]}."]
    lines += ["## Discussion", "What this means for the project still has to be written here."]
    return "\n\n".join(p for p in lines if not p.startswith("|")).replace(
        "## Statistics", "## Statistics\n\n" + "\n".join(p for p in lines if p.startswith("|")))
