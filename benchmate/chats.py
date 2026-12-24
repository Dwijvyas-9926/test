"""Makes sense of an open chat from the pieces of text on the screen and where they are."""

from __future__ import annotations

import re
from dataclasses import dataclass

TIME = re.compile(r"(?:edited ?)?(\d{1,2}[:.]\d{2}(?:\s?[ap]\.?m\.?)?)", re.I)
LABEL = re.compile(r"(.{1,60}):")
STATUS = re.compile(r"read|delivered|sent|pending|seen", re.I)  # ticks: only on your own messages
MORE = re.compile(r"read more|show more", re.I)
DAY = re.compile(r"today|yesterday|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d+ unread messages?"
                 r"|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\w+ \d{1,2}, \d{4}|\d{1,2} \w+ \d{4}", re.I)


@dataclass
class Piece:
    kind: str  # text, picture or button
    text: str
    left: int
    right: int
    top: int


@dataclass
class Message:
    mine: bool
    text: str
    time: str
    cut: bool = False  # ends with a "Read more" button


def messages(pieces: list[Piece], left: int, right: int) -> list[Message]:
    """Oldest first. A message ends with its time, and your own sit nearer the right side."""
    found: list[Message] = []
    parts: list[Piece] = []
    labelled: bool | None = None
    cut = False
    for piece in pieces:
        text = piece.text.strip()
        if piece.kind == "button":
            cut = cut or bool(MORE.fullmatch(text))
        elif match := TIME.fullmatch(text):
            box = [*parts, piece]
            mine = right - max(p.right for p in box) < min(p.left for p in box) - left
            words = [p for p in parts if p.kind == "text" or len(p.text) <= 4]  # emoji pictures
            found.append(Message(mine if labelled is None else labelled, _join(words),
                                 match[1], cut))
            parts, labelled, cut = [], None, False
        elif not parts and piece.kind != "text" and STATUS.fullmatch(text):
            if found:
                found[-1].mine = True
        elif match := LABEL.fullmatch(text) if piece.kind == "label" else None:
            parts, labelled = [], match[1].lower() == "you"
        elif text and not DAY.fullmatch(text):
            parts.append(piece)
    return found


def _join(parts: list[Piece]) -> str:
    out, last = "", None
    for part in parts:
        if last is not None:
            out += " " if abs(part.top - last.top) < 6 and not out.endswith(" ") else (
                "" if out.endswith(" ") else "\n")
        out, last = out + part.text, part
    return out.strip()
