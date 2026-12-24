"""What belongs together: programs, files, people, projects and websites.

Every time two things are used together, the link between them grows. What is not used fades. So
"open Fusion" also brings the design that goes with it, and the person it usually goes to. All of
it is one table on this laptop."""

from __future__ import annotations

import itertools
import re
import time
from pathlib import Path

from .store import Store

HALF_LIFE = 21 * 86400  # a link nobody uses is half as strong after three weeks
FAINT = 0.05
COMMON = {"studio", "microsoft", "google", "visual", "code", "desktop", "player", "editor"}
KINDS = {"file": "Files", "person": "People", "app": "Programs", "project": "Projects",
         "site": "Websites", "work": "Open in it lately"}


class Links:
    def __init__(self, store: Store, project_of=lambda path: ""):
        self.store = store
        self.project_of = project_of  # the name of the project a file belongs to, or ""

    @staticmethod
    def thing(kind: str, name) -> str:
        """app:fusion, file:C:\\Lab\\wing.stl, person:Ravi Kumar"""
        if kind == "app":
            return f"app:{plain(str(name))}"
        name = " ".join(str(name).split()) if kind != "file" else str(name)
        return f"{kind}:{name.lower() if kind == 'site' else name}"

    def together(self, *things: str, by: float = 1.0) -> None:
        now = time.time()
        for a, b in itertools.combinations(sorted({t for t in things if t.split(":", 1)[1]}), 2):
            old = self.store.rows("SELECT weight, time FROM links WHERE a=? AND b=?", a, b)
            weight = by + (_faded(*old[0], now) if old else 0)
            self.store.run("INSERT OR REPLACE INTO links VALUES (?,?,?,?)", a, b, weight, now)

    def _direct(self, thing: str) -> dict[str, float]:
        now = time.time()
        found = {}
        for a, b, weight, at in self.store.rows(
                "SELECT a, b, weight, time FROM links WHERE a=? OR b=?", thing, thing):
            strength = _faded(weight, at, now)
            if strength >= FAINT:
                found[b if a == thing else a] = strength
        if thing.startswith("file:") and (project := self.project_of(Path(thing[5:]))):
            found[self.thing("project", project)] = 3.0
        return found

    def near(self, thing: str, kind: str = "", limit: int = 5) -> list[tuple[str, float]]:
        """What goes with something, the strongest first. Also over one step in between: Fusion
        was used for a design, and the design went to Ravi."""
        direct = self._direct(thing)
        score = dict(direct)
        for between, strength in sorted(direct.items(), key=lambda i: -i[1])[:12]:
            if between.startswith("says:"):
                continue
            further = self._direct(between)
            whole = sum(further.values()) or 1
            for other, weight in further.items():
                if other != thing:
                    score[other] = score.get(other, 0) + 0.5 * strength * weight / whole
        found = [(t, s) for t, s in score.items()
                 if (not kind or t.startswith(f"{kind}:")) and s >= FAINT and _is_there(t)]
        return sorted(found, key=lambda item: -item[1])[:limit]

    def known(self, words: str, kinds=("app", "person", "project", "site", "file", "work")) -> str:
        """The thing that is meant by these words, if there is one with links."""
        wanted = plain(words)
        if not wanted:
            return ""
        names = {t for row in self.store.rows("SELECT a, b FROM links") for t in row}
        best = ("", 0.0)
        for name in names:
            kind, _, rest = name.partition(":")
            if kind not in kinds:
                continue
            called = plain(Path(rest).stem if kind == "file" else rest)
            points = 3 if called == wanted else 2 if f" {wanted} " in f" {called} " else 0
            if kind == "app":  # "Bambu Studio" calls itself BambuStudio in its window
                a, b = wanted.replace(" ", ""), called.replace(" ", "")
                points = 3 if a == b else 2 if min(len(a), len(b)) > 3 and (
                    a in b or b in a) else points
            points += (len(kinds) - kinds.index(kind)) / 10 if points else 0
            if points > best[1]:
                best = (name, points)
        return best[0]

    def mentioned(self, text: str) -> list[str]:
        """Things with links whose name is in a request."""
        said = f" {plain(text)} "
        names = {t for row in self.store.rows("SELECT a, b FROM links") for t in row}
        found = []
        for name in sorted(names):
            kind, _, rest = name.partition(":")
            called = plain(Path(rest).stem if kind == "file" else rest)
            short = {called}
            if kind == "person":
                short.add(called.split(" ")[0])
            elif kind == "app":  # "fusion" is Autodesk Fusion
                short |= {w for w in called.split(" ") if len(w) > 3} - COMMON
            if any(len(s) > 2 and f" {s} " in said for s in short):
                found.append(name)
        return found[:4]

    def facts(self, text: str, titles: bool = True) -> list[str]:
        """For the AI: what goes with the things in a request. Without titles, what was only
        seen as the title of a window is left out."""
        out = []
        for thing in self.mentioned(text):
            if near := [linked_name(t, True) for t, s in self.near(thing, limit=4)
                        if s >= 0.5 and (titles or not t.startswith("work:"))]:
                out.append(f"{linked_name(thing)} is often used with: {', '.join(near)}")
        return out

    def describe(self, words: str) -> str:
        thing = self.known(words)
        near = self.near(thing, limit=12) if thing else []
        if not near:
            return f"I haven't seen {words} used with anything yet. That grows as you work."
        out = [f"{linked_name(thing)} goes with:"]
        for kind, heading in KINDS.items():
            if some := [linked_name(t) for t, _ in near if t.startswith(f"{kind}:")]:
                out.append(f"- {heading}: {', '.join(some[:4])}")
        return "\n".join(out)

    def moved(self, old: Path, new: Path) -> None:
        for column in "ab":
            self.store.run(f"UPDATE OR REPLACE links SET {column}=? WHERE {column}=?",
                           self.thing("file", new), self.thing("file", old))

    def strongest(self, limit: int = 8) -> list[tuple[str, str]]:
        now = time.time()
        pairs = sorted(((_faded(w, at, now), a, b) for a, b, w, at in self.store.rows(
            "SELECT a, b, weight, time FROM links") if not (a + b).count("says:")), reverse=True)
        return [(a, b) for w, a, b in pairs if w >= 0.3 and _is_there(a) and _is_there(b)][:limit]

    def overview(self) -> str:
        pairs = [f"- {linked_name(a)} and {linked_name(b)}" for a, b in self.strongest()]
        return "\n".join(["These go together:", *pairs]) if pairs else (
            "Nothing yet. I link what you use together, and that grows as you work.")

    def cut(self, pair: list[str]) -> None:
        self.store.run("DELETE FROM links WHERE a=? AND b=?", *pair)

    def forget(self, words: str = "") -> bool:
        if not words:
            return bool(self.store.run("DELETE FROM links"))
        thing = self.known(words)
        return bool(thing and self.store.run("DELETE FROM links WHERE a=? OR b=?", thing, thing))

    def tidy(self) -> None:
        """Links that faded away are dropped."""
        self.store.run("DELETE FROM links WHERE time < ?", time.time() - 6 * HALF_LIFE)


def linked_name(thing: str, whole: bool = False) -> str:
    """How to say it. whole: with the path of a file, for the AI."""
    kind, _, rest = thing.partition(":")
    if kind == "file":
        return rest if whole else Path(rest).name
    return rest if rest != rest.lower() or kind == "site" else rest.title()


def in_title(title: str, program: str = "") -> str:
    """The document in the title of a window: "*wing.stl - Bambu Studio" shows wing.stl."""
    parts = re.split(r"\s+[-–—|]\s+", title.strip())
    if len(parts) < 2:
        return ""
    first = re.sub(r"^[*●•]\s?|\s?[*●•]$|\s*(?:\[[^\]]+\]|\((?:read-only|modified|saved)\))$", "",
                   parts[0], flags=re.I).strip()
    if re.fullmatch(r"(?:untitled|new|home|start|document|book|presentation|project)?\s*\d*",
                    first, re.I) or plain(first) == plain(program):
        return ""
    return first


def _faded(weight: float, at: float, now: float) -> float:
    return weight * 0.5 ** (max(now - at, 0) / HALF_LIFE)


def _is_there(thing: str) -> bool:
    try:
        return not thing.startswith("file:") or Path(thing[5:]).exists()
    except OSError:
        return False


def plain(text: str) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", text.lower()).split())


EXES = {"winword": "word", "excel": "excel", "powerpnt": "powerpoint", "code": "visual studio code",
        "fusion360": "autodesk fusion"}


def app_name(program: str, title: str) -> str:
    """The name a user would say. The end of the title mostly has it: "wing.stl - Bambu Studio"."""
    exe = plain(re.sub(r"\.exe$", "", program, flags=re.I))
    if exe in EXES:
        return EXES[exe]
    last = plain(re.split(r"\s+[-\u2013\u2014|]\s+", title)[-1])
    same = exe.replace(" ", "")
    joined = last.replace(" ", "")
    return last if last and (same in joined or joined in same) else exe
