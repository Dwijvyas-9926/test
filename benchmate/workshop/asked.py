"""What somebody at a workbench asks for, understood without an AI: design a box, change it, slice
it, check a board, count parts. Every word has to be accounted for, or it is left to the AI."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .boards import CALLED, Board, Opening, connector, opening
from .spoken import MATERIAL, normal
from .stock import value

NUMBER = r"\d+(?:\.\d+)?"
MM = rf"(?:{NUMBER}) ?(?:mm|millimet(?:er|re)s?)"
SIDE = r"(?:left|right|front|back|rear)"
BOX = r"(?:enclosure|case|casing|box|housing)"
IT = rf"(?:it|this|that|the (?:whole )?(?:{BOX}|design)|{BOX})"
CONNECTOR = r"(?<!\w)(?:" + "|".join(f"(?:{p})" for p in CALLED.values()) + r")(?!\w)"
HOLE = r"(?: (?:connector|port|socket|jack|hole|opening|cutout|slot))?"
COUNT = {"a": 1, "an": 1, "the": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
         "ten": 10, "twenty": 20, "fifty": 50, "a hundred": 100}
FILL = set("""a an the my me please and with for of on in at to its is are has have that which
    side also""".split())
COMPONENT = re.compile(
    r"\b(?:resistors?|capacitors?|caps?|inductors?|diodes?|leds?|transistors?|mosfets?|sensors?"
    r"|modules?|screws?|bolts?|nuts?|washers?|standoffs?|inserts?|bearings?|motors?|servos?|escs?"
    r"|props?|propellers?|batter(?:y|ies)|lipos?|cells?|connectors?|headers?|jumpers?|wires?|relays?"
    r"|regulators?|crystals?|fuses?|switch(?:es)?|buttons?|breadboards?|arduinos?|esp ?\d+\w*"
    r"|raspberry pis?|picos?|spools?|filaments?|drivers?|displays?|oleds?|ics?|chips?)\b", re.I)


@dataclass
class Spot:
    """A connector on a side, as it was said."""
    name: str
    side: str
    away: float | None = None
    end: str = ""  # what that is measured from
    round: float = 0  # the size of a plain hole

    def on(self, board: Board) -> Opening:
        """Its opening. Without a place it goes to the middle, or to the largest free piece."""
        if self.round:
            o = Opening("hole", self.side, 0, self.round, self.round, 1.0, True)
        else:
            o = opening(self.name, self.side, 0)
        long = board.length if self.side in ("front", "back") else board.width
        if self.away is None:
            o.along = _free(o, board, long)
        else:
            o.along = long - self.away if self.end in ("right", "back") else self.away
        return o


@dataclass
class Change:
    what: str
    to: str = ""  # which size, side or part
    by: float | None = None
    spot: Spot | None = None
    vague: bool = False  # no number was said


@dataclass
class Wish:
    """What is asked for, in the words of the workbench."""
    do: str
    name: str = ""  # of a file, a board or a part
    board: Board | None = None
    case: dict = field(default_factory=dict)  # choices for the box
    spots: list[Spot] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)
    slice: bool = False
    material: str = ""
    infill: float = 0
    boards: int = 1
    count: int = 0
    place: str = ""
    anyway: bool = False


def _free(o: Opening, board: Board, long: float) -> float:
    others = sorted((p.along - p.width / 2 - 1, p.along + p.width / 2 + 1)
                    for p in board.openings if p.side == o.side)
    middle = long / 2
    if all(b <= middle - o.width / 2 or a >= middle + o.width / 2 for a, b in others):
        return middle
    edges = [(0.0, 0.0), *others, (long, long)]
    a, b = max(((edges[n][1], edges[n + 1][0]) for n in range(len(edges) - 1)),
               key=lambda gap: gap[1] - gap[0])
    return (a + b) / 2


def clean(text: str) -> str:
    text = " ".join(normal(text).lower().split())
    text = re.sub(r"(?<=\d) ?(?:×|\*|x|by) ?(?=\d)", " by ", re.sub(
        r"(?<=\d) ?(?:centimet(?:er|re)s?|cms)\b", " cm", text))
    text = re.sub(rf"{NUMBER}(?: cm)?(?: by {NUMBER}(?: cm)?)* ?cm\b", lambda m: re.sub(
        NUMBER, lambda n: f"{float(n[0]) * 10:g}", m[0]).replace("cm", "mm"), text)
    text = re.sub(r"(?<=\d) ?(?:mm|millimet(?:er|re)s?) ?(?:×|\*|x|by) ?(?=\d)", " by ", text)
    text = re.sub(r"\b(?:half a|a half|half) (?:mm|millimet(?:er|re))\b", "0.5 mm", text)
    text = re.sub(r"\b(an?|one|two|three|four|five|six|ten|twenty) (?=mm\b|millimet)",
                  lambda m: f"{COUNT[m[1]]} ", text)
    text = " ".join(re.sub(r"[,;]+", " , ", text).split())
    return re.sub(r"^(?:(?:can|could|would) you |please |now |ok(?:ay)? |and |then |also |actually "
                  r"|no |wait |oh |, )+|(?: ,)?(?: please| for me| now| instead| thanks)*[ .!?,]*$",
                  "", text)


def _take(text: str, pattern: str) -> tuple[re.Match | None, str]:
    if match := re.search(pattern, text):
        return match, f"{text[:match.start()]} {text[match.end():]}"
    return None, text


def _number(match: re.Match | None) -> float | None:
    found = re.search(NUMBER, match[0]) if match else None
    return float(found[0]) if found else None


def _count(word: str | None) -> int:
    word = (word or "").strip()
    return int(word) if word.isdigit() else COUNT.get(word, 1)


# A new box

SLICE = re.compile(r",? ?(?:and|then|and then) (?:also )?(?:slice|prepare) (?:it|that|this|them)"
                   r"(?: (?:for|to) print(?:ing)?)?(?P<how>(?: (?:in|with|for|at|using) .+)?)$")
DESIGN = re.compile(
    r"(?:design|make|create|build|generate|draw|model|i (?:need|want|would like)(?: you to (?:make"
    r"|design))?|i'd like)(?: me)? (?:an? |the |another )?(?:new )?"
    rf"(?:3d )?(?:print(?:ed|able) )?(?:(?P<first>[\w .-]+?) )?{BOX}"
    r"(?: (?P<how>for|around|to fit|to hold|that fits|with) (?P<what>.+))?")


def printing(how: str) -> tuple[str, float] | None:
    """Material and infill. None if there is more in it than that."""
    infill, how = _take(how, rf"{NUMBER} ?(?:%|percent)(?: infill)?|infill (?:of )?{NUMBER}")
    material, how = _take(how, MATERIAL.pattern)
    if set(how.replace(",", " ").split()) - FILL - {"using", "filament", "infill", "from"}:
        return None
    return material[0] if material else "", _number(infill) or 0


def _design(text: str) -> Wish | None:
    after = SLICE.search(text)
    how = printing(after["how"]) if after else None
    if how:
        text = text[:after.start()]
    match = DESIGN.fullmatch(text)
    if not match or bool(match["first"]) == bool(match["what"] and match["how"] != "with"):
        return None
    if match["what"] and match["how"] == "with":
        rest = f"{match['first']} with {match['what']}"
    else:
        rest = match["what"] or match["first"]
    wish = features(rest)
    if wish and how:
        wish.slice, (wish.material, wish.infill) = True, how
    return wish


def features(text: str) -> Wish | None:
    """The board and the choices in "a 60 by 40 mm board, 12 mm tall, with USB-C on the left and
    M3 holes in the corners". The rest of the words is the name of the board."""
    wish = Wish("design")
    text, wish.spots = _spots(text)
    size, text = _take(text, rf"{NUMBER} by {NUMBER}(?: by {NUMBER})?(?: ?mm)?(?: in size| big)?")
    holes, text = _take(
        text, rf"(?:an? |the |four |4 )?m ?{NUMBER} (?:screw |mounting )?holes?(?: (?:in|at) "
        rf"(?:the |each |all )?(?:four |4 )?corners?)?(?: ?,? {MM} (?:in )?from (?:the |each )?"
        r"(?:edges?|corners?|sides?))?")
    some = None
    if not holes:  # "with 4 screw holes"
        some, text = _take(text, r"(?:four |4 )?(?:screw|mounting) holes(?: (?:in|at) (?:the |each "
                                 r"|all )?(?:four |4 )?corners?)?")
    wall, text = _take(text, rf"walls? (?:of |thickness (?:of )?)?{MM}(?: thick)?|{MM} "
                             r"(?:thick )?walls?")
    tall, text = _take(text, rf"(?:(?:parts|components) )?(?:up to |about |of )?{MM} (?:tall"
                             rf"|high|in "
                             rf"height)(?: (?:parts|components))?|(?:parts|components) (?:up to "
                             rf"|of "
                             rf"|are )?{MM}")
    vents, text = _take(text, r"(?:air |cooling )?(?:ventilation(?: slots| holes)?|vents?)\b")
    infill, text = _take(text, rf"{NUMBER} ?(?:%|percent) infill")
    if infill:  # that only matters for printing
        wish.slice, wish.infill = True, _number(infill)
    radius, text = _take(text, rf"{MM} (?:round|rounded) corners")
    if wall:
        wish.case["wall"] = _number(wall)
    if radius:
        wish.case["radius"] = _number(radius)
    if vents:
        wish.case["vents"] = True
    name = " ".join(text.replace(",", " ").split())
    name = re.sub(r"^(?:(?:my|the|an?|this|that|our|with|and|for|of) )+"
                  r"|(?: (?:with|and|has|have|of|that|which|is))+$", "", name)
    if name in FILL or name == "it":
        name = ""
    plain = [w for w in name.split() if w not in ("board", "pcb", "circuit")]
    if len(plain) > 5 or set(plain) & FILL or re.search(rf"\b{MM}", name):
        return None
    wish.name = name
    if not size:
        wish.case |= {"above": _number(tall)} if tall else {}
        return wish if name and not holes and not some else None
    length, width, *high = (float(n) for n in re.findall(NUMBER, size[0]))
    wish.board = board = Board(" ".join(plain).capitalize() or "Board", length, width,
                               source="what you told me")
    if tall or high:
        board.above = _number(tall) if tall else high[0]
    else:
        board.assumed.append(f"the highest part on it is {board.above:g} mm")
    if holes or some:
        numbers = [float(n) for n in re.findall(NUMBER, re.sub(
            r"^(?:four|4) ", "", holes[0]))] if holes else [3.0]
        if some:
            board.assumed.append("the holes are for M3")
        away = numbers[1] if len(numbers) > 1 else 3.5
        if len(numbers) < 2:
            board.assumed.append("the holes are 3.5 mm from the edges")
        board.holes = [(x, y, numbers[0] + 0.2) for x in (away, length - away)
                       for y in (away, width - away)]
    for spot in wish.spots:
        if spot.away is None:
            board.assumed.append(f"the {spot.name} is in the middle of the {spot.side} side")
        board.openings.append(spot.on(board))
    wish.spots = []
    return wish


def _spots(text: str) -> tuple[str, list[Spot]]:
    """"USB-C on the left", "two USB-A on the back, 10 mm from the left"."""
    found, pattern = [], re.compile(
        rf"(?:(?P<count>an?|the|one|two|three|four|\d) )?(?P<what>{CONNECTOR}){HOLE} (?:on|at|in) "
        rf"(?:the |its )?(?P<side>{SIDE})(?: side| wall)?"
        rf"(?:(?: ,)? (?P<away>{NUMBER}) ?(?:mm )?from (?:the )?(?P<end>{SIDE}|edge|corner))?")
    while match := pattern.search(text):
        for _ in range(_count(match["count"])):
            found.append(Spot(connector(match["what"]), match["side"].replace("rear", "back"),
                              float(match["away"]) if match["away"] else None,
                              (match["end"] or "").replace("rear", "back")))
        text = f"{text[:match.start()]} {text[match.end():]}"
    return text, found


# Changes to the last one

SIZES = {"tall": "height", "high": "height", "taller": "height", "higher": "height",
         "deeper": "height", "shorter": "height", "lower": "height", "long": "length",
         "longer": "length", "wide": "width", "wider": "width", "narrower": "width",
         "bigger": "all", "larger": "all", "smaller": "all", "height": "height", "depth": "height",
         "length": "length", "width": "width"}
LESS = {"shorter", "lower", "narrower", "smaller", "thinner", "tighter", "reduce", "decrease",
        "lower the", "down", "sharper"}
BIT = r"(?:(?:just )?(?:a (?:little|bit|little bit|tiny bit)|slightly|much) )?"
WALLS = r"(?P<part>walls?|lid|floor|bottom)"
CHANGES: list[tuple[str, re.Pattern]] = [(name, re.compile(pattern)) for name, pattern in (
    ("size", rf"(?:make )?{IT} (?:to be )?(?:(?P<by>{MM})(?: more)? |{BIT})(?P<way>taller|higher"
             r"|deeper|shorter|lower|longer|wider|narrower|bigger|larger|smaller)"),
    ("size", r"(?P<way>increase|raise|reduce|decrease|lower) (?:the |its )?(?P<what>height|length"
             rf"|width|depth)(?: of {IT})?(?: by (?P<by>{MM}))?"),
    ("size", rf"add (?P<by>{MM}) (?:more )?(?:to|of) (?:the |its )?(?P<what>height|length|width"
             rf"|depth)(?: of {IT})?"),
    ("exact", rf"(?:make |i want |it should be )?(?:{IT} )?(?:to be )?(?P<by>{MM}) (?P<way>tall"
              rf"|high"
              r"|long|wide)(?: (?:in total|overall|outside))?"),
    ("exact", rf"(?:set|change|make) (?:the |its )?(?P<what>height|length|width|depth)(?: of {IT})?"
              rf" (?:to |be )?(?P<by>{MM})"),
    ("thick", rf"(?:make |set |change )?(?:the )?{WALLS}(?: thickness)?(?: of {IT})? (?:to |be )?"
              rf"(?:to )?(?P<to>{MM})(?: thick)?"),
    ("thick", rf"(?:make |set |change )?(?:the )?(?:thickness of the )?{WALLS}(?: thickness)? "
              rf"(?:to )?(?P<to>{MM})(?: thick)?"),
    ("thicker", rf"make (?:the )?{WALLS} (?:(?P<by>{MM}) |{BIT})(?P<way>thicker|thinner)"),
    ("corners", rf"(?:make )?(?:the )?corners? (?:radius )?(?:to )?(?:(?P<by>{MM}) |{BIT})?"
                r"(?P<way>rounder|sharper|round(?:ed)?|square|sharp)?"),
    ("corners", rf"(?:make |set )?(?:the )?corners? (?:to |be |have )?(?:a radius of )?(?P<by>{MM})"
                r"(?: radius| round)?"),
    ("corners", r"(?:round (?:the )?corners more)(?P<way>)"),
    ("corners", r"(?:use |with |give it |make )?(?P<way>rounder|sharper|round(?:ed)?|square"
                r"|sharp) corners"),
    ("corners", rf"(?:set |change |make )?(?:the )?(?:corner )?radius(?: of the corners)? (?:to "
                rf"|of )?"
                rf"(?P<by>{MM})"),
    ("move", rf"move (?:the )?(?P<what>{CONNECTOR}){HOLE}(?: on the (?P<side>{SIDE}))? (?:by )?"
             rf"(?:(?P<by>{MM}) |{BIT})(?:to(?:wards)? the )?(?P<way>up|down|higher|lower|left"
             rf"|right|front|back)(?: by (?P<by2>{MM}))?"),
    ("move", rf"(?:move|put|shift) (?:the )?(?P<what>{CONNECTOR}){HOLE}(?: on the "
             rf"(?P<side>{SIDE}))? "
             rf"(?:(?P<by>{MM}) |{BIT})further (?:to(?:wards)? the )?(?P<way>up|down|left|right"
             r"|front|back)"),
    ("wider", rf"make (?:the )?(?P<what>{CONNECTOR}){HOLE}(?: on the (?P<side>{SIDE}))? "
              rf"(?:(?P<by>{MM}) |{BIT})(?P<way>wider|bigger|larger|higher|taller|smaller"
              r"|narrower)"),
    ("vents", r"(?P<no>remove|without|no|delete)?(?:add|with|give it|put(?: in)?|make)? ?(?:some "
              r"|the "
              r"|any )?(?:air |cooling )?(?:vents?|ventilation(?: slots| holes)?)(?: (?:in|on|to) "
              rf"(?:the )?(?:lid|{BOX}|it))?"),
    ("remove", rf"(?:remove|delete|close|fill|take out) (?:the )?(?P<what>{CONNECTOR}|hole){HOLE}"
               rf"(?: (?:on|in|from) the (?P<side>{SIDE})(?: side)?)?"),
    ("room", rf"(?:add |leave |give (?:it |me )?|i need |make )?(?P<by>{MM}) (?:of )?(?:more "
             rf"|extra )?"
             r"(?:room|space|clearance|air) (?P<where>above|over|under|below|underneath|around)"
             r"(?: (?:the board|it|the parts))?"),
    ("room", r"(?:leave|make|add) (?:some )?(?:more )?(?:room|space) (?:for (?P<thing>an? .+) )?"
             r"(?P<where>above|under|below|around)(?: (?:the board|it))?"),
    ("lid", rf"(?:make )?the lid (?:fit )?{BIT}(?P<way>looser|tighter)(?: by (?P<by>{MM}))?"),
    ("stand", rf"(?:raise|lift) the board (?:by )?(?P<by>{MM})"),
)]
ADD = re.compile(
    r"(?:add|make|cut|put|i need|drill) (?:(?:an? |the |another )?(?:extra )?(?:hole|opening|cutout"
    r"|slot) for )?(?P<rest>.+)")
PLAIN = re.compile(rf"(?:an? )?(?P<by>{MM}) (?:round |wide )?hole (?:on|in|at) (?:the )?"
                   rf"(?P<side>{SIDE})(?: side)?(?:(?: ,)? (?P<away>{NUMBER}) ?(?:mm )?from "
                   rf"(?:the )?"
                   rf"(?P<end>{SIDE}))?")
PARTED = re.compile(r"(?: ,)? and (?=make |add |move |remove |increase |reduce |set |change |raise "
                    r"|the |with |cut |put |walls? |rounder )| , (?:and )?")


def changes(text: str) -> list[Change] | None:
    """"make it 5 mm taller and the walls 3 mm". None if a part of it is something else."""
    found, verb = [], ""
    for part in PARTED.split(text):
        if not part:
            continue
        one = _change(part) or (_change(f"{verb} {part}") if verb else None)
        if not one:
            return None
        found += one
        if first := re.match(r"(?:make|add|move|remove|set|change)\b", part):
            verb = first[0]
    return found or None


def _change(text: str) -> list[Change] | None:
    if match := ADD.fullmatch(text):
        if hole := PLAIN.fullmatch(match["rest"]):
            return [Change("add", spot=Spot(
                "hole", hole["side"].replace("rear", "back"),
                float(hole["away"]) if hole["away"] else None, hole["end"] or "",
                _number(re.match(MM, hole["by"]))))]
        left, spots = _spots(match["rest"])
        if spots and not set(left.replace(",", " ").split()) - FILL:
            return [Change("add", spot=s) for s in spots]
        if bare := re.fullmatch(rf"(?:an? |the |another )?({CONNECTOR}){HOLE}", match["rest"]):
            return [Change("add", spot=Spot(connector(bare[1]), ""))]
    for name, pattern in CHANGES:
        if not (match := pattern.fullmatch(text)):
            continue
        given = {k: v for k, v in match.groupdict().items() if v}
        by = _number(re.match(MM, given.get("by") or given.get("by2") or given.get("to") or ""))
        way = given.get("way", "")
        if name == "corners" and by is None and not way:
            return None
        sign = -1 if way in LESS else 1
        vague = by is None and name not in ("vents", "remove")
        if name in ("size", "exact"):
            return [Change(name, SIZES[given.get("what") or way], sign * _much(by, text, 5), None,
                           vague)]
        if name in ("thick", "thicker"):
            part = {"walls": "wall", "bottom": "floor"}.get(given["part"], given["part"])
            return [Change(name, part, sign * _much(by, text, 0.8), None, vague)]
        if name == "corners":
            if way in ("square", "sharp"):
                by = 0.0
            return [Change(name, "less" if way == "sharper" else "more" if way == "rounder" or
                           not by and by != 0 else "", by, None, by is None)]
        if name in ("move", "wider"):
            return [Change(name, way, _much(by, text, 2), Spot(
                connector(given["what"]), given.get("side", "").replace("rear", "back")), vague)]
        if name == "remove":
            what = given["what"]
            return [Change(name, spot=Spot("hole" if what == "hole" else connector(what),
                                           given.get("side", "").replace("rear", "back")))]
        if name == "vents":
            return [Change(name, "no" if given.get("no") else "")]
        if name == "room":
            where = {"over": "above", "below": "under", "underneath": "under"}.get(
                given["where"], given["where"])
            return [Change(name, where, _much(by, text, 5), None, vague)]
        return [Change(name, way, _much(by, text, 0.1 if name == "lid" else 2), None, vague)]
    return None


def _much(by: float | None, text: str, usual: float) -> float:
    if by is not None:
        return by
    return usual * 0.4 if re.search(r"\b(?:bit|little|slightly)\b", text) else usual


# Everything else at the bench

BOARDS = r"(?:(?P<boards>\d+|an?|one|two|three|four|five|six|ten|twenty) (?:of )?)?"
LIST = r"(?:bom|b\.o\.m\.?|bill of materials?|parts? list|component list|list of parts)"
OF = rf"(?: (?:for|of|from|on) {BOARDS}(?:(?:the|my) )?(?P<name>.+?))?"
STOCK = r"(?:parts|stock|inventory|components|drawers?|parts list|parts box)"
CODE = (r"(?:(?:arduino |platformio )?(?:sketch|firmware|code|program)|arduino file"
        r"|platformio project)")
BOARD = r"(?:board|arduino|esp ?\d+\w*|microcontroller|controller|nano|uno|mega|pico|nodemcu)"
SERIAL = (r"(?:serial(?: (?:port|monitor|output|console|log|data|line))?|uart"
          r"(?: output| log)?)")
ONTO = (r"(?: (?:to|on|onto|in|into) (?:the |my |an? )?"
        rf"(?P<place>com ?\d+|(?:[\w.-]+ ){{0,3}}{BOARD}))")
ASKED: list[tuple[str, re.Pattern]] = [(name, re.compile(pattern)) for name, pattern in (
    ("flash", rf"(?:(?:compile|build) (?:it )?and )?(?:upload|flash|burn|put|load|send) (?:the "
              rf"|my |this )?(?P<name>it|(?:[\w.-]+ ){{0,3}}{CODE}){ONTO}"),
    ("flash", rf"(?:(?:compile|build) (?:it )?and )?(?:upload|flash|burn) (?:the |my |this )?"
              rf"(?P<name>(?:[\w.-]+ ){{0,3}}{CODE})"),
    ("flash", rf"(?:compile and )?(?:upload|flash|burn) (?P<name>.+?){ONTO}"),
    ("flash", rf"(?:flash|program) (?:the |my )(?P<place>(?:[\w.-]+ ){{0,3}}{BOARD})(?: with "
              r"(?:the |my )?(?P<name>.+))?"),
    ("compile", rf"(?:compile|build|verify)(?: (?:the |my |this )?(?P<name>.+?))?"
                rf"(?: (?:for|on) (?:the |my |an? )?(?P<place>(?:[\w.-]+ ){{0,3}}{BOARD}))?"),
    ("compile", rf"check (?:the |my |this )?(?P<name>(?:[\w.-]+ ){{0,3}}{CODE})(?: for (?:errors"
                r"|mistakes))?"),
    ("compile", rf"(?:does|will) (?:the |my |this )?(?P<name>(?:[\w.-]+ ){{0,3}}{CODE}) (?:compile"
                r"|build)"),
    ("listen", rf"(?:record|log|open|start|watch|monitor|listen to)(?: recording| logging)? (?:the "
               rf"|my |a )?{SERIAL}(?: (?:on|of|from|at) (?:the |my )?(?P<place>com ?\d+|{BOARD}))?"
               r"(?: (?:at|with) (?P<count>\d{4,7})(?: baud)?)?"),
    ("listen", rf"(?:listen to|monitor|record) (?:the |my )?(?P<place>{BOARD}|com ?\d+)(?: (?:at"
               r"|with) (?P<count>\d{4,7})(?: baud)?)?"),
    ("hears", rf"(?:what (?:does|did|is) (?:the |my )?{BOARD} (?:say|saying|said|print|printing"
              rf"|send|sending)|(?:read|show|check)(?: me)? (?:the |my )?{SERIAL}|what(?:'s| is) "
              rf"(?:on|in) (?:the |my )?{SERIAL})(?: (?:now|right now))?"),
    ("quiet", rf"(?:stop|end|close)(?: recording| logging| watching| listening to)? (?:the |my )?"
              rf"(?:{SERIAL}|{BOARD})"),
    ("crashed", rf"(?:why|where|in which line) (?:did|does|has|is) (?:it|(?:the |my )?{BOARD}) "
                r"(?:just )?(?:crash(?:ed|ing)?|panic|reboot|hang)(?: just now| again)?"
                r"|(?:explain|decode|what was|what does) (?:the |this |that |my )?(?:last )?"
                r"(?:crash|backtrace|guru meditation(?: error)?|stack ?trace|exception)"
                r"(?: mean)?(?: of (?:the |my )?board)?"),
    ("crashed", rf"why (?:does|is|did) (?:the |my )?(?P<name>{BOARD}) (?:keep |always "
                r"|constantly )?(?:restart|reset|reboot|crash)(?:ing|s|ed)?"),
    ("send", rf"(?:send|write|type) (?P<name>.+) (?:to|over|on) (?:the |my )?(?:{BOARD}|{SERIAL})"),
    ("plugged", r"(?:which|what) (?:(?:com|serial|usb) ?ports?|boards?) (?:is|are)(?: there"
                r"| connected| plugged in| available| my .+ (?:on|at|connected to))"),
    ("plugged", rf"(?:is|are) (?:the |my |an? |any )?{BOARD}s? (?:connected|plugged in)"),
    ("plugged", rf"(?:which|what) (?:(?:com|serial|usb) ?)?port (?:is|does) (?:the |my )?{BOARD}"
                r" (?:on|at|use|connected to|plugged into)"),
    ("plugged", r"(?:list|show)(?: me)? (?:the |my |all )?(?:(?:com|serial) ?ports?|connected "
                r"boards)"),
    ("cart", rf"(?:prepare|make|build|fill|create|get)(?: me)? (?:a |the |my )?(?:shopping "
             rf")?(?:cart"
             rf"|basket|order list){OF}"),
    ("cart", rf"(?:prepare|make|create) (?:a |the )?shopping list (?:for|of) {BOARDS}(?:(?:the"
             rf"|my) )?"
             r"(?P<name>.+)"),
    ("cart", r"(?:find|get|check|look up)(?: me)? (?:the )?(?:prices?|shops|sellers)(?: and "
             r"stock)? "
             rf"(?:for|of) (?:the |my )?(?:missing parts|{LIST}|parts i need)(?: (?:for|of) "
             rf"{BOARDS}(?:(?:the|my) )?(?P<name>.+?))?"),
    ("cart", rf"(?:price|cost) (?:the |my )?{LIST}{OF}"),
    ("parts", r"(?:what|which) (?:parts |components )?do i (?:still )?(?:need|have) to (?:buy"
              rf"|order|get){OF}"),
    ("parts", r"(?:what|which) (?:parts|components) (?:am i missing|are missing|do i (?:still )?"
              rf"need){OF}"),
    ("parts", rf"(?:check|make|show|show me|export|create|get|open|compare|prepare) (?:the |my "
              rf"|a )?"
              rf"{LIST}{OF}(?: (?:against|with) (?:my |the )?{STOCK})?"),
    ("parts", rf"(?:do|can) i (?:have (?:enough|all the) parts|build){OF}"),
    ("fabricate", r"(?:export|make|create|generate|prepare|get) (?:the |my )?(?:gerbers?(?: "
                  r"files?)?"
                  r"|(?:fabrication|production|manufacturing|board|pcb) files|files for (?:the )?"
                  r"(?:board house|fab|factory|jlcpcb|jlc|pcbway|manufacturer|manufacturing"
                  r"|production))(?: (?:for|of|from) (?:(?:the|my) )?(?P<name>.+?))?"
                  r"(?P<anyway> anyway)?"),
    ("fabricate", r"(?P<anyway>export (?:it|them) anyway|make them anyway)"),
    ("check", r"(?:run |do )(?:a |the )?(?:drc|erc|design rules?(?: check)?|electrical rules?"
              r"(?: check)?|rule checks?)(?: and (?:the )?(?:drc|erc))?(?: (?:on|for|of) "
              r"(?:(?:the|my) )?(?P<name>.+?))?"),
    ("check", r"is (?:the |my )(?P<name>(?:[\w.-]+ ){0,3}(?:board|pcb)) (?:ready|ok|okay|good|done"
              r"|finished)(?: (?:for|to) (?:production|order(?:ing)?|(?:be )?made|manufactur(?:e"
              r"|ing)"
              r"|be ordered|the factory))?"),
    ("check", r"(?:check|verify|test|review) (?:the |my )(?P<name>(?:[\w.-]+ ){0,3}(?:board|pcb"
              r"|schematic|circuit|kicad project))(?: (?:for (?:errors|mistakes|problems)|in kicad"
              r"|with kicad))?"),
    ("outdated", r"what(?:'s| is| are)? (?:now |still )?out of date(?: now| (?:in|on) .+)?"
                 r"|is (?:everything|the project|my project) up to date"
                 r"|(?:what|which files?) (?:needs?|has|have) to be updated"
                 r"|what does (?:this|that|it) (?:change )?(?:affect|break)"),
    ("update", r"update (?:the |my )?(?:whole )?(?:project|enclosure|case|box|print file|board "
               r"files"
               r"|outputs|everything that .+|what(?:'s| is) out of date|shopping list|affected "
               r"files)"
               r"|bring (?:everything|it all|the project) up to date|update (?:them all|it all)"),
    ("undo", rf"(?:undo|take back|revert) (?:the |that |my )?(?:last )?change(?: (?:to|of|in) "
             rf"{IT})?"
             rf"|(?:go )?back to the (?:last|previous|old) (?:design|version|size|{BOX})"),
    ("print", rf"(?:3d )?print (?:it|this|that|(?:the |my )(?:{BOX}|lid|box and (?:the )?lid"
              r"|print file))(?: now| out)?(?: (?:on|with) (?:my |the )?(?:3d )?printer)?"
              r"|start (?:the )?(?:3d )?print(?:ing)?(?: it| (?:of )?the .+)?"),
    ("open", rf"(?:open|show|load|import)(?: me)? (?:the |my )?(?:last )?(?P<name>{BOX}|design"
             rf"|print file"
             r"|step file|lid) (?:in|into|with) (?P<place>.+)"),
    ("needs", r"(?:how much|how many grams of) (?:filament|material|plastic) (?:does|will|would) "
              rf"(?P<name>{IT}) (?:need|take|use)"),
    ("show", rf"(?:show|open)(?: me)? (?:the |my )?(?:last )?(?P<name>{BOX}|design)(?: again)?"),
    ("stock", r"(?:show|open|list|what's in|what is in)(?: me)? my (?:parts|inventory|stock"
              r"|components|parts drawers?)(?: list)?|what parts do i have"),
    ("add", rf"(?:add|put) (?P<count>\d+) (?P<name>.+?) (?:to|in|into) (?:my |the )?{STOCK}"
            r"(?: (?:in|at) (?P<place>.+))?"),
    ("use", r"(?:i(?: have|'ve)? |we )?(?:just )?used (?:up )?(?P<count>\d+|an?|one|two|three|four"
            r"|five|six|ten) (?P<name>.+)"),
    ("use", r"(?:take|remove) (?P<count>\d+|an?|one|two|three|four|five|six|ten) (?P<name>.+?) "
            rf"(?:from|out of) (?:my |the )?{STOCK}"),
    ("have", r"i(?: now)? (?:have|got|bought)(?: got)? (?P<count>\d+) (?:more )?(?P<name>.+?)"
             r"(?: (?:in|at) (?P<place>(?:the |my )?(?:drawer|box|bin|shelf|cupboard|bag|case)"
             r"(?: .+)?))?"),
    ("many", r"how many (?P<name>.+?) (?:do i (?:still )?have|are left|have i got)"
             r"(?: left| in stock)?"),
    ("many", r"do i (?:still )?have (?:any |an? |some )?(?P<name>.+?)(?: left| in stock)?"),
    ("many", r"where (?:is|are) (?:my |the )(?P<name>.+)"),
)]
SLICING = re.compile(
    r"(?:slice|prepare) (?P<name>.+?)(?: (?:for|to) (?:3d )?print(?:ing)?)?"
    r"(?P<how>(?: (?:in|with|at|using) .+)?)")
HOW_LONG = re.compile(
    r"how long (?:will|does|would|is)(?: it take)? (?:to print )?(?P<name>.+?)(?: take)?"
    r"(?: to print)?(?P<how>(?: (?:in|with|at) .+)?)")
MEANWHILE = re.compile(r"[.,;!]? *(?:and )?(?:meanwhile|in the meantime|in parallel|at the same "
                       r"time"
                       r"|while (?:that|it) runs)[,:]? +(?=\w)", re.I)


def recognise(text: str) -> Wish | None:
    """What is asked, or None if this is not about the bench or not sure enough."""
    said, text = text, clean(text)
    if not text or len(text) > 300:
        return None
    if wish := _design(text):
        wish.name = as_said(wish.name, said)
        return wish
    if some := changes(text):
        return Wish("change", changes=some)
    after = SLICE.search(text)  # "make it 5 mm taller and slice it"
    if after and (some := changes(text[:after.start()])) and (how := printing(after["how"])):
        return Wish("change", changes=some, slice=True, material=how[0], infill=how[1])
    return _asked(text, said) or _print(text, said)


def _print(text: str, said: str) -> Wish | None:
    match = SLICING.fullmatch(text) or "print" in text and HOW_LONG.fullmatch(text)
    if match and (how := printing(match["how"])):
        return Wish("slice", as_said(re.sub(r"^(?:my|the) ", "", match["name"]), said),
                    material=how[0], infill=how[1])
    return None


def as_said(name: str, text: str) -> str:
    """With its capital letters: BME280, not bme280."""
    found = re.search(r"\s+".join(map(re.escape, name.split())), text, re.I) if name else None
    return found[0] if found else name


def _asked(text: str, said: str) -> Wish | None:
    for do, pattern in ASKED:
        if match := pattern.fullmatch(text):
            given = {k: v for k, v in match.groupdict().items() if v}
            if do == "check" and re.search(r"schematic|erc|electrical", text) is None and (
                    re.search(r"arduino|esp|raspberry|sound|key|dash|motor", text)):
                return None
            if do in ("have", "many", "use") and not COMPONENT.search(given["name"]) and (
                    value(given["name"]) is None):
                do += "?"  # only if it is in the drawer
            return Wish(do, as_said(given.get("name", ""), said),
                        boards=_count(given.get("boards")), count=_count(given.get("count")),
                        place=as_said(given.get("place", ""), said), anyway="anyway" in given)
    return None
