"""Circuit boards as a box has to know them: outline, screw holes, and what sticks out where.

Lengths are mm. x goes along the board, y up, from its lower left corner, seen from the parts side.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

SIDES = ("left", "right", "front", "back")  # x = 0, x = length, y = 0, y = width


@dataclass
class Opening:
    """Something that has to be reached through the wall."""
    name: str
    side: str
    along: float  # its middle, along that side
    width: float
    height: float
    bottom: float = 0.0  # above the parts side of the board
    round: bool = False
    plug: tuple[float, float] = (0, 0)  # the body of its plug, if that has to come close
    added: bool = False  # by the user, so it stays when the board changes
    moved: tuple[float, float] = (0, 0)  # by the user, along the side and up


@dataclass
class Board:
    name: str
    length: float
    width: float
    thickness: float = 1.6
    above: float = 12.0  # the highest part on it
    below: float = 2.0  # pins and solder under it
    holes: list[tuple[float, float, float]] = field(default_factory=list)  # x, y, diameter
    openings: list[Opening] = field(default_factory=list)
    source: str = ""  # where this comes from
    assumed: list[str] = field(default_factory=list)  # what nobody has measured
    model: str = ""  # the STEP file of the board with its real parts, if there is one

    def as_data(self) -> dict:
        return asdict(self)


def from_data(data: dict) -> Board:
    data = dict(data)
    data["openings"] = [Opening(**{**o, "plug": tuple(o.get("plug", (0, 0))),
                                   "moved": tuple(o.get("moved", (0, 0)))})
                        for o in data.get("openings", [])]
    data["holes"] = [tuple(h) for h in data.get("holes", [])]
    return Board(**data)


# What is behind a wall: width and height of the opening, above the board, round, plug body
CONNECTORS = {
    "usb-c": (9.2, 3.4, 0.0, False, (12.5, 7.0)), "micro usb": (8.0, 3.0, 0.0, False, (11.5, 7.5)),
    "mini usb": (8.0, 4.2, 0.0, False, (11.5, 8.5)), "usb-b": (12.2, 11.0, 0.0, False, (0, 0)),
    "usb-a": (14.5, 7.2, 0.0, False, (0, 0)), "power jack": (9.2, 11.0, 0.0, False, (0, 0)),
    "hdmi": (15.2, 6.2, 0.0, False, (21.5, 12.0)),
    "micro hdmi": (7.0, 3.4, 0.0, False, (12.0, 7.5)),
    "ethernet": (16.2, 13.8, 0.0, False, (0, 0)), "audio jack": (7.0, 7.0, 0.0, True, (9.5, 9.5)),
    "sd card": (15.0, 2.6, 0.0, False, (0, 0)), "jst": (8.0, 6.5, 0.0, False, (0, 0)),
    "xt30": (11.0, 6.0, 0.0, False, (0, 0)), "xt60": (17.0, 9.0, 0.0, False, (0, 0)),
    "antenna": (6.6, 6.6, 0.0, True, (0, 0)), "screw terminal": (11.0, 9.0, 0.0, False, (0, 0)),
    "button": (4.0, 4.0, 1.0, True, (0, 0)), "led": (5.2, 5.2, 2.0, True, (0, 0)),
    "cable": (5.0, 5.0, 1.0, True, (0, 0)), "pin header": (11.0, 9.0, 0.0, False, (0, 0)),
}
CALLED = {
    "usb-c": r"usb[- ]?(?:type[- ]?)?c|type[- ]?c(?: usb)?", "micro usb": r"micro[- ]?usb(?:[- "
                                                                          r"]b)?",
    "mini usb": r"mini[- ]?usb", "usb-b": r"usb[- ]?b", "usb-a": r"usb[- ]?a|usb",
    "power jack": r"power jack|barrel jack|dc jack|power socket|dc socket|power plug",
    "micro hdmi": r"(?:micro|mini)[- ]?hdmi", "hdmi": r"hdmi", "ethernet": r"ethernet|rj45|lan",
    "audio jack": r"audio jack|headphone jack|aux", "sd card": r"(?:micro ?)?sd(?: card)?(?: "
                                                               r"slot)?",
    "jst": r"jst|battery (?:connector|plug)", "xt30": r"xt ?30", "xt60": r"xt ?60",
    "antenna": r"antenna|sma", "screw terminal": r"(?:screw )?terminals?(?: block)?",
    "button": r"(?:push )?button|switch", "led": r"led", "cable": r"cables?|wires?|cable hole",
    "pin header": r"(?:pin )?headers?|pins",
}


def connector(name: str) -> str:
    """The name used here for what somebody calls it, or nothing."""
    name = re.sub(r"^(?:an?|the|my|one) | (?:connector|port|socket|hole|opening|cutout)$", "",
                  name.strip().lower())
    return next((ours for ours, words in CALLED.items() if re.fullmatch(words, name)), "")


def opening(name: str, side: str, along: float, bottom: float = 0) -> Opening:
    width, height, up, round_, plug = CONNECTORS[name]
    return Opening(name, side, along, width, height, bottom + up, round_, plug)


def _known(name, length, width, holes, openings, above, below=2.0, thickness=1.6) -> Board:
    return Board(name, length, width, thickness, above, below, holes,
                 [opening(*o) for o in openings], "a table of common boards",
                 ["the sizes of the board come from a table, so measure yours before printing"])


def known(name: str) -> Board | None:
    """Boards many people have. The sizes are those of the maker's drawings, as far as known."""
    name = re.sub(r"[-_ ]+", " ", name.lower()).strip()
    if re.fullmatch(r"(?:arduino )?uno(?: r3)?", name):
        return _known("Arduino Uno", 68.6, 53.4,
                      [(14.0, 2.5, 3.2), (15.3, 50.7, 3.2), (66.1, 7.6, 3.2), (66.1, 35.5, 3.2)],
                      [("usb-b", "left", 38.1), ("power jack", "left", 7.6)], 12.0, 3.0)
    if re.fullmatch(r"(?:arduino )?nano(?: v3)?", name):
        return _known("Arduino Nano", 45.0, 18.0, [], [("mini usb", "left", 9.0)], 8.0, 9.0)
    if re.fullmatch(r"(?:arduino )?mega(?: 2560)?", name):
        return _known("Arduino Mega", 101.6, 53.4,
                      [(14.0, 2.5, 3.2), (15.3, 50.7, 3.2), (66.1, 7.6, 3.2), (66.1, 35.5, 3.2),
                       (90.2, 50.7, 3.2), (96.5, 2.5, 3.2)],
                      [("usb-b", "left", 38.1), ("power jack", "left", 7.6)], 12.0, 3.0)
    if re.fullmatch(r"(?:raspberry )?(?:pi )?pico(?: w| 2| 2 w)?", name):
        return _known("Raspberry Pi Pico", 51.0, 21.0,
                      [(2.0, 4.8, 2.1), (2.0, 16.2, 2.1), (49.0, 4.8, 2.1), (49.0, 16.2, 2.1)],
                      [("micro usb", "left", 10.5)], 4.0, 3.0, 1.0)
    if re.fullmatch(r"(?:raspberry )?pi 4(?: model b)?|raspberry pi", name):
        return _known("Raspberry Pi 4", 85.0, 56.0,
                      [(3.5, 3.5, 2.7), (3.5, 52.5, 2.7), (61.5, 3.5, 2.7), (61.5, 52.5, 2.7)],
                      [("usb-c", "front", 11.2), ("micro hdmi", "front", 26.0),
                       ("micro hdmi", "front", 39.5), ("audio jack", "front", 54.0),
                       ("ethernet", "right", 45.75), ("usb-a", "right", 27.0),
                       ("usb-a", "right", 9.0)], 17.0, 3.0)
    if re.fullmatch(r"esp ?32(?: (?:devkit|dev kit|dev board|board))?(?: v1)?", name):
        return _known("ESP32 DevKit", 51.5, 28.5,
                      [(2.5, 2.5, 3.0), (2.5, 26.0, 3.0), (49.0, 2.5, 3.0), (49.0, 26.0, 3.0)],
                      [("micro usb", "right", 14.25)], 5.0, 9.0)
    return None
