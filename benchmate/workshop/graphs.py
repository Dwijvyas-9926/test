"""Draws graphs for reports with Pillow: thin lines, few grid lines, names right at the lines."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

COLOURS = ("#257de0", "#f47230", "#00b894", "#f2a600")
INK, SOFT, GRID, PAPER = "#191919", "#666666", "#e4e4e4", "#ffffff"
WIDE, LEFT, RIGHT = 1600, 150, 230
MOST = 4000  # points that are drawn in one line


@dataclass
class Line:
    name: str
    x: np.ndarray
    y: np.ndarray
    dots: bool = False  # single measurements instead of a line
    dashed: bool = False  # a fit
    colour: int = 0


@dataclass
class Panel:
    title: str
    lines: list[Line] = field(default_factory=list)


def font(size: int, bold: bool = False):
    for name in (("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else
                 ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def ticks(low: float, high: float, most: int = 6) -> list[float]:
    """Round numbers that cover the range."""
    if high <= low:
        high = low + (abs(low) or 1)
    rough = (high - low) / most
    size = 10.0 ** math.floor(math.log10(rough))
    step = next(size * m for m in (1, 2, 2.5, 5, 10) if size * m >= rough * 0.999)
    first = math.ceil(low / step - 1e-9)
    return [round(n * step, 12) for n in range(first, math.floor(high / step + 1e-9) + 1)]


def label(value: float, step: float) -> str:
    if abs(value) >= 1e6 or 0 < abs(value) < 1e-4:
        return f"{value:g}"
    digits = next((d for d in range(9) if abs(round(step, d) - step) < step * 1e-6), 9)
    return f"{value:,.{digits}f}"


def draw(path: Path, title: str, x_name: str, panels: list[Panel]) -> None:
    tall = 620 if len(panels) == 1 else 400
    image = Image.new("RGB", (WIDE, 130 + (tall + 80) * len(panels) + 60), PAPER)
    canvas = ImageDraw.Draw(image)
    canvas.text((LEFT, 34), title, INK, font(38, True))
    everything = np.concatenate([line.x for p in panels for line in p.lines])
    low, high = float(everything.min()), float(everything.max())
    if low == high:
        low, high = low - 1, high + 1
    elif any(line.dots for p in panels for line in p.lines):
        low, high = low - (high - low) * 0.03, high + (high - low) * 0.03
    top = 110
    for panel in panels:
        _panel(canvas, panel, top + 50, tall, low, high, panel is panels[-1])
        top += tall + 80
    small = font(26)
    canvas.text((LEFT + (WIDE - LEFT - RIGHT) / 2, image.height - 44), x_name, SOFT, small, "mm")
    image.save(path, dpi=(200, 200))


def _panel(canvas, panel: Panel, top: int, tall: int, low: float, high: float,
           last: bool) -> None:
    small, wide = font(24), WIDE - LEFT - RIGHT
    values = np.concatenate([line.y for line in panel.lines])
    least, most = float(values.min()), float(values.max())
    if least == most:
        least, most = least - (abs(least) * 0.1 or 1), most + (abs(most) * 0.1 or 1)
    if least > 0 and least < 0.35 * most:
        least = 0.0  # close enough to zero to show how large it really is
    room = (most - least) * 0.06
    marks = ticks(least, most, 5)
    step = marks[1] - marks[0] if len(marks) > 1 else 1
    bottom_value = min(least, marks[0]) if least == 0 else least - room
    top_value = most + room

    def across(x):
        return LEFT + (x - low) / (high - low) * wide

    def up(y):
        return top + tall - (y - bottom_value) / (top_value - bottom_value) * tall
    canvas.text((LEFT, top - 14), panel.title, INK, font(26, True), "ls")
    for mark in marks:
        if bottom_value <= mark <= top_value:
            canvas.line([(LEFT, up(mark)), (LEFT + wide, up(mark))], GRID, 2)
            canvas.text((LEFT - 14, up(mark)), label(mark, step), SOFT, small, "rm")
    canvas.line([(LEFT, top + tall), (LEFT + wide, top + tall)], SOFT, 2)
    marks = ticks(low, high, 8)
    step = marks[1] - marks[0] if len(marks) > 1 else 1
    for mark in marks:
        canvas.line([(across(mark), top + tall), (across(mark), top + tall + 8)], SOFT, 2)
        if last:
            canvas.text((across(mark), top + tall + 16), label(mark, step), SOFT, small, "mt")
    ends = []
    for line in panel.lines:
        colour = COLOURS[line.colour % len(COLOURS)]
        points = list(zip(across(line.x).tolist(), up(line.y).tolist(), strict=True))
        if line.dots:
            for x, y in points:
                canvas.ellipse([x - 7, y - 7, x + 7, y + 7], colour, PAPER, 2)
        else:
            points = _fewer(points)
            if line.dashed:
                _dashed(canvas, points, colour)
            else:
                canvas.line(points, colour, 4, "curve")
        ends.append([points[-1][1], line.name, colour, line])
    if len(panel.lines) > 1:
        _names(canvas, ends, LEFT + wide + 18, top, tall)


def _fewer(points: list) -> list:
    """Long recordings: the lowest and highest point of each small stretch, so no spike is lost."""
    if len(points) <= MOST:
        return points
    size, out = math.ceil(len(points) / (MOST / 2)), []
    for at in range(0, len(points), size):
        some = points[at:at + size]
        out += sorted({min(some, key=lambda p: p[1]), max(some, key=lambda p: p[1])})
    return out


def _dashed(canvas, points: list, colour: str) -> None:
    on, left = True, 18.0
    for (x, y), (x2, y2) in zip(points, points[1:], strict=False):
        length = math.hypot(x2 - x, y2 - y)
        at = 0.0
        while at < length:
            end = min(length, at + left)
            if on:
                canvas.line([(x + (x2 - x) * at / length, y + (y2 - y) * at / length),
                             (x + (x2 - x) * end / length, y + (y2 - y) * end / length)],
                            colour, 4)
            left -= end - at
            at = end
            if left <= 1e-6:
                on, left = not on, 12.0 if on else 18.0


def _names(canvas, ends: list, x: float, top: int, tall: int) -> None:
    """The name of each line where it ends, moved apart where they would touch."""
    small = font(24)
    ends.sort(key=lambda e: e[0])
    for before, this in zip(ends, ends[1:], strict=False):
        this[0] = max(this[0], before[0] + 34)
    over = ends[-1][0] - (top + tall)
    for y, name, colour, line in ends:
        y -= max(0, over)
        if line.dots:
            canvas.ellipse([x + 5, y - 7, x + 19, y + 7], colour)
        elif line.dashed:
            canvas.line([(x, y), (x + 9, y)], colour, 5)
            canvas.line([(x + 15, y), (x + 24, y)], colour, 5)
        else:
            canvas.line([(x, y), (x + 24, y)], colour, 5)
        while canvas.textlength(name, small) > RIGHT - 60:
            name = name[:-2].rstrip("… ") + "…"
        canvas.text((x + 34, y), name, INK, small, "lm")
