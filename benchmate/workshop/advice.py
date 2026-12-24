"""Which material for what: "PLA or PETG for a drone arm". Ranked from the tables, with the reasons.

What is calculated, what is typical and what is a judgement is said, so it can be checked.
"""

from __future__ import annotations

import re

from . import solids, tables
from .quantities import neat
from .spoken import MATERIAL, normal

# Judgements, 1 to 5, that no single number in the tables stands for
TOUGH = {"pla": 1, "petg": 4, "abs": 4, "asa": 4, "tpu": 5, "nylon": 5, "polycarbonate": 5, "pp": 5,
         "peek": 4, "pom": 4, "acrylic": 1, "carbon fibre plate": 2, "fr4": 3, "plywood": 3,
         "balsa": 1, "brass": 4, "copper": 5}
SUN = {"pla": 2, "petg": 4, "abs": 2, "asa": 5, "tpu": 3, "nylon": 2, "polycarbonate": 3, "pp": 1,
       "peek": 4, "pom": 2, "acrylic": 5, "carbon fibre plate": 3, "fr4": 3, "plywood": 2,
       "balsa": 1}
EASY = {"pla": 5, "petg": 4, "tpu": 3, "asa": 2, "abs": 2, "nylon": 1, "polycarbonate": 1, "pp": 1,
        "peek": 0}
CLOSED = {"asa", "abs", "nylon", "polycarbonate", "pp", "peek"}  # want a printer with a door
CLOSED_PRINTERS = {"p1s", "x1c", "x1 carbon", "h2d", "k1", "k1 max"}
USUAL = ("pla", "petg", "asa", "tpu", "nylon")  # what to choose from if none was named
WHAT = {"stiff": "stiffness for its weight", "strong": "strength for its weight",
        "tough": "taking a crash", "hot": "standing heat", "sun": "standing the sun",
        "easy": "easy printing", "soft": "being flexible", "slides": "sliding well",
        "rigid": "stiffness"}
PURPOSES = [(re.compile(pattern), weights, why) for pattern, weights, why in (
    (r"(?:drone|quad|quadcopter|uav|rc plane|plane|wing|glider)\b.*\b(?:arm|frame|body|part|rib"
     r"|spar|mount|leg|gear)s?|(?:drone|quad|quadcopter) ?(?:arms?|frames?)?",
     {"stiff": 2, "tough": 2, "strong": 1, "hot": 1.5, "sun": 0.5},
     "it has to be stiff and light, survive a crash, and not soften next to a hot motor"),
    (r"motor mounts?|near (?:a |the )?(?:motor|hotend|engine|heater)|heat ?sink|hot (?:end|parts?)"
     r"|(?:.+ )?(?:in|inside) (?:a |the |my )?car|car (?:part|mount|holder)s?|dashboard mount",
     {"hot": 4, "stiff": 1, "tough": 1}, "heat is what makes such a part fail"),
    (r"(?:outdoor|outside|garden|weather|solar|balcony|roof|antenna|boat)\b.*",
     {"sun": 3, "tough": 1.5, "hot": 1.5}, "sun, rain and heat work on it for years"),
    (r"(?:enclosure|case|box|housing|cover)s?(?: .*)?", {"hot": 1.5, "tough": 1.5, "easy": 2},
     "it must not soften when the electronics get warm, nor crack when it falls"),
    (r"(?:gear|bushing|bearing|hinge|slider|pulley|worm)s?(?: .*)?",
     {"slides": 3, "tough": 2, "hot": 1}, "it rubs, so it has to slide well and not chip"),
    (r"(?:damper|gasket|seal|feet|foot|bumper|phone case|tyre|tire|grip|vibration)s?(?: .*)?",
     {"soft": 4, "tough": 1}, "it has to give way"),
    (r"(?:bracket|clamp|jig|fixture|tool|mount|holder|stand|shelf|hook|handle)s?(?: .*)?",
     {"rigid": 2, "tough": 1.5, "easy": 1.5, "hot": 0.5}, "it carries load and gets handled"),
    (r"(?:prototype|model|figure|toy|decoration|test (?:print|part)|sample|vase|sign)s?(?: .*)?",
     {"easy": 3, "rigid": 1}, "it has to print well at the first try"),
)]
SOME = r"(?:a |an |the |my |our |some |this |that )?"
KIND = r"(?:3d[- ]?print(?:ing)? )?(?:material|filament|plastic|metal)"
ASKED = [re.compile(p) for p in (
    rf"(?:please )?(?:compare|comparison (?:of|between)) (?P<names>.+?) (?:for|as|to make) {SOME}"
    r"(?P<what>.+)",
    rf"(?:what|which) (?:is|'s)? ?(?:the )?(?:better|best|right|good)(?: {KIND})?(?: to use)?"
    rf"(?:,? (?P<names>.+?))? (?:for|to print|to make|to use for) {SOME}(?P<what>.+)",
    rf"(?:what|which)(?: is)?(?: the)?(?: best| right)? {KIND} (?:should i (?:use|choose|take"
    rf"|print)"
    rf"|do i (?:use|need)|would you use|is (?:best|better|good|right)|to use)? ?(?:for|on) {SOME}"
    r"(?P<what>.+)",
    rf"(?:the )?best {KIND} (?:for|to print|to make) {SOME}(?P<what>.+)",
    rf"(?P<names>.+? (?:or|vs|versus) .+?) (?:for|to print|to make) {SOME}(?P<what>.+)",
    rf"should i (?:use|print|make) {SOME}(?P<what>.+?) (?:in|from|with|out of) (?P<names>.+)",
)]


class Advice(str):
    """What to say. page: the same with a table, for a document."""
    page = ""


def _names(text: str) -> list[tables.Material] | None:
    """The materials, or None if there is anything else in it."""
    found = list(dict.fromkeys(tables.material(m).name for m in MATERIAL.findall(text)))
    rest = set(re.sub(r"[^a-z0-9 ]", " ", MATERIAL.sub(" ", text)).split())
    if not found or rest - {"and", "or", "vs", "versus", "with", "to", "the"}:
        return None
    return [tables.material(n) for n in found]


def answer(text: str, about: str = "") -> Advice | None:
    """about: what is known of the user, for their printer."""
    low = normal(text)
    for pattern in ASKED:
        if not (match := pattern.fullmatch(low)):
            continue
        given = match.groupdict()
        what, said = given["what"].strip(" ,"), given.get("names")
        if not said and (first := MATERIAL.search(what)):  # "for a drone arm, PLA or PETG"
            said = what[first.start():]
            what = re.sub(r"[ ,:]+(?:between )?$", "", what[:first.start()])
        # "phone case" as it is, and "sensor case" as a case
        fitting = next(((w, why) for words in (what, re.sub(r"^[\w-]+ ", "", what))
                        for p, w, why in PURPOSES if p.fullmatch(words)), None)
        if not fitting:
            continue
        usual = [n for n in USUAL if n != "tpu" or "soft" in fitting[0]]
        some = _names(said) if said else [tables.material(n) for n in usual]
        if not some or said and len(some) < 2 and "should i" not in low:
            continue
        if len(some) == 1:
            some += [tables.material(n) for n in usual if n != some[0].name]
        return _advise(some[:7], what, *fitting, about, bool(said))
    return None


def _softens(one: tables.Material) -> float:
    return float(re.search(r"\d+", one.heat)[0]) if re.search(r"\d", one.heat) else 100.0


def _scores(one: tables.Material, plastic: bool) -> dict[str, float]:
    metal = one.modulus > 60 and one.name != "carbon fibre plate"
    sturdy = 4 if metal else 3
    return {
        "stiff": one.modulus / one.density, "strong": one.strength / one.density,
        "rigid": one.modulus, "hot": min(_softens(one), 150.0),
        "tough": TOUGH.get(one.name, sturdy), "sun": SUN.get(one.name, sturdy),
        "easy": EASY.get(one.name, 0) if plastic else 1,
        "soft": 5 if one.modulus < 0.2 else 0.5,
        "slides": {"pom": 5, "nylon": 5, "petg": 3, "brass": 4, "tpu": 1}.get(one.name, 2),
    }


def _advise(some: list[tables.Material], what: str, weights: dict[str, float], why: str,
            about: str, named: bool) -> Advice:
    printed = all(m.name in EASY for m in some)
    printer = solids.printer(about) if printed else None
    open_ = bool(printer) and printer[0] not in CLOSED_PRINTERS
    scores = {m.name: _scores(m, printed) for m in some}
    best = {k: max(s[k] for s in scores.values()) or 1 for k in WHAT}

    def total(one: tables.Material) -> float:
        points = sum(w * scores[one.name][k] / best[k] for k, w in weights.items())
        return points * (0.6 if open_ and one.name in CLOSED else 1)
    order = sorted(some, key=total, reverse=True)
    first, second = order[:2]
    leads = {k: max(some, key=lambda m: scores[m.name][k]) for k in ("stiff", "tough", "hot")}
    than = f", not {second.called}" if len(some) == 2 else f", then {second.called}"
    out = [f"For {_a(what)} I would take {first.called}{than}: {why}."]
    if open_ and any(m.name in CLOSED for m in some):
        shut = [m.called for m in some if m.name in CLOSED]
        out.append(f"{_list(shut)} would warp on your {printer[0].upper()}, which is open. In a "
                   "closed printer the order may change.")
    elif printed and first.name in CLOSED and not printer:
        out.append(f"{first.title} wants a closed printer. With an open one, take "
                   f"{next((m.called for m in order if m.name not in CLOSED), second.called)}.")
    for one in (some if named else order[:3]):
        out.append(f"{one.title}: {neat(one.modulus)} GPa stiff, {neat(one.strength)} MPa strong, "
                   f"{neat(one.density)} g/cm³, {one.heat}. {one.note}".strip())
    seen = {}
    for k in ("stiff", "tough", "hot"):
        if len([m for m in some if scores[m.name][k] == best[k]]) == 1:
            seen.setdefault(leads[k].called, []).append(WHAT[k])
    if seen:
        out.append("Best at " + "; ".join(f"{_list(v)}: {k}" for k, v in seen.items()) + ".")
    note = ("The numbers are typical datasheet values, for the weight they are calculated from "
            "those, toughness and sun are my judgement. "
            + ("A printed part is weaker, above all between its layers. " if printed else "")
            + "Test one before you rely on it.")
    said = Advice("\n".join([*out, "Typical values, not measured on your part: test one first."]))
    rows = ["| Material | Density g/cm³ | Stiffness GPa | Strength MPa | Stiffness for its "
            "weight | "
            "Softens or limit | Crash 1-5 | Sun 1-5 |", "|" + "---|" * 8]
    rows += [f"| {m.title} | {neat(m.density)} | {neat(m.modulus)} | {neat(m.strength)} | "
             f"{neat(scores[m.name]['stiff'], 2)} | {m.heat} | {scores[m.name]['tough']:g} | "
             f"{scores[m.name]['sun']:g} |" for m in order]
    prints = []
    if printed:
        prints = ["", "## Printing", "", "| Material | Nozzle °C | Bed °C | Drying | Note |",
                  "|---|---|---|---|---|"]
        prints += [f"| {m.title} | {' | '.join(tables.FILAMENTS[m.name])} |" for m in order
                   if m.name in tables.FILAMENTS]
    said.page = "\n".join([
        *out[:2 if len(out) > 1 and not out[1].startswith(some[0].title) else 1], "",
        "## Values", "", *rows, *prints, "", "## How sure is this", "", note])
    return said


def _a(what: str) -> str:
    plural = what.endswith("s") and not what.endswith("ss")
    plural = plural or what.startswith(("in ", "near ", "out"))
    return what if plural else f"{'an' if what[0] in 'aeiou' else 'a'} {what}"


def _list(names: list[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
