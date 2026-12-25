"""Moving, copying and renaming files from plain words, without AI. Every move can be undone."""

from __future__ import annotations

import contextlib
import os
import re
import time
from difflib import get_close_matches
from pathlib import Path
from typing import TYPE_CHECKING

from . import sheets, system, wordfile
from .core import facts
from .policy import Denied
from .tools import KINDS, Approval, ToolError

if TYPE_CHECKING:
    from .brain import Brain

COMMAND = re.compile(
    r"(?P<verb>move|shift|transfer|copy|cut|put) (?P<what>.+?)(?: (?:from|in) (?P<source>.+?))?"
    r" (?:in ?to|to|inside|in(?= .*folder$)) (?P<target>.+)", re.I)
THESE = re.compile(r"(?:this|these|it|them|that|those|(?:the )?selected|(?:the |my )?selection)"
                   r"(?: (?:files?|folders?|items?|ones?|things?))?", re.I)
THE_FILE = re.compile(r"(?:(?:the|that) )?(?:new |same )?(file|document|doc|pdf|sheet|spreadsheet"
                      r"|presentation|slides|picture|photo|screenshot|image)(?: file)?", re.I)
KINDS_OF = {
    "document": {".docx", ".doc", ".pdf", ".txt", ".odt"}, "doc": {".docx", ".doc"},
    "sheet": {".xlsx", ".xls", ".csv"}, "spreadsheet": {".xlsx", ".xls", ".csv"},
    "presentation": {".pptx", ".ppt"}, "slides": {".pptx", ".ppt"}, "pdf": {".pdf"},
    **dict.fromkeys(("picture", "photo", "screenshot", "image"),
                    {".png", ".jpg", ".jpeg", ".webp"}),
}
NEWEST = re.compile(r"(?:the |my )?(?:last|latest|newest|most recent)(?: (?P<count>\d+))?"
                    r"(?: downloaded)? (?P<kind>[\w .]+?)(?: i downloaded)?", re.I)
ALL = re.compile(r"(?:all|every)(?: of)?(?: the| my)?(?: (?P<kind>[\w .]+?))?|everything", re.I)
WORDS = {
    "photos": "Pictures", "images": "Pictures", "pictures": "Pictures", "videos": "Audio and video",
    "songs": "Audio and video", "music": "Audio and video", "documents": "Documents",
    "docs": "Documents", "designs": "Designs", "cad": "Designs", "models": "Designs",
    "code": "Code", "zips": "Archives", "archives": "Archives", "installers": "Installers",
    "excel": ".xls .xlsx .csv", "word": ".doc .docx", "powerpoint": ".ppt .pptx",
}
SYSTEM = re.compile(r"[a-z]:\\(?:windows|program files(?: \(x86\))?|programdata|\$recycle\.bin"
                    r"|system volume information)(?:\\|$)", re.I)


def _plain(name: str) -> str:
    return re.sub(r"[\W_]+", "", name.lower())


def _place_name(text: str) -> str:
    text = re.sub(r"^(?:the|my|a) ", "", text.strip(" .\"'"), flags=re.I)
    return re.sub(r" (?:folder|directory)$", "", text, flags=re.I).strip(" \"'")


def endings(kind: str) -> set[str] | None:
    """The file endings "pdfs", "stl files" or "photos" stand for. Empty means every file."""
    kind = re.sub(r"\b(?:files?|folders?|items?|things|downloads?)\b", "", kind.lower()).strip(" .")
    if not kind:
        return set()
    for word in (kind, kind + "s"):
        if word in WORDS:
            return set(KINDS.get(WORDS[word], WORDS[word]).split())
    known = {e for group in KINDS.values() for e in group.split()}
    for word in (kind, kind.removesuffix("s")):
        if f".{word}" in known:
            return {f".{word}"}
    return None


class Filing:
    def __init__(self, brain: Brain):
        self.brain = brain

    # Finding what was meant

    def place(self, text: str) -> Path:
        """The folder with this name. A place outside the approved folders needs a yes first."""
        name, roots = _place_name(text), self.brain.policy.roots
        for root in roots:
            if _plain(root.name) == _plain(name):
                return root
        if match := re.fullmatch(r"([a-z])(?: drive|:)[\\/]?", name, re.I):
            return self._allowed(Path(f"{match[1].upper()}:\\"))
        if re.fullmatch(r"(?:usb|pen|thumb|flash|external)(?: ?(?:drive|stick|disk))?", name, re.I):
            drives = system.removable_drives()
            if len(drives) != 1:
                if not drives:
                    raise ToolError("I see no USB drive.")
                drives = [self.brain.choose("Which drive?", drives)]
            return self._allowed(Path(drives[0]))
        if re.search(r"[\\/]", name):
            path = self._allowed(Path(name))
            if path.is_file():
                raise ToolError(f"{path} is a file, not a folder.")
            return path
        parts = re.split(r" (?:in|inside|of|under)(?: (?:the|my))? ", name, maxsplit=1, flags=re.I)
        if len(parts) == 2:
            parent = self.place(parts[1])
            for item in parent.iterdir():
                if item.is_dir() and _plain(item.name) == _plain(_place_name(parts[0])):
                    return item
            raise ToolError(f"There is no {_place_name(parts[0])} folder in {parent}.")
        near = [p for r in roots if r.is_dir() for p in r.iterdir()
                if p.is_dir() and _plain(p.name) == _plain(name)]
        found = near or [p for p in map(Path, self.brain.index.folders(name))
                         if _plain(p.name) == _plain(name)] or self._walk(name)
        return self._one(found, f"I know no folder called {name}.")

    def _walk(self, name: str, seconds: float = 2, files: bool = False) -> list[Path]:
        """Look on the disk itself, for what is new or empty and so not in the index."""
        found, end = [], time.time() + seconds
        for root in self.brain.policy.roots:
            for here, folders, inside in os.walk(root):
                folders[:] = [f for f in folders if not f.startswith((".", "node_modules", "$"))]
                found += [Path(here, f) for f in folders if _plain(f) == _plain(name)]
                found += [Path(here, f) for f in inside if files and _plain(name) in (
                    _plain(f), _plain(Path(f).stem))]
                if time.time() > end:
                    break
        return found

    def things(self, text: str, source: Path | None, kinds: tuple = ()) -> list[Path]:
        """The files and folders that "test.stl", "all pdfs" or "these" stand for.
        kinds: the endings that make sense, if a name fits several files."""
        text = text.strip(" .\"'")
        if THESE.fullmatch(text) and not source:
            chosen = [self.brain.policy.check_change(p) for p in self._pointed_at(text)]
            if not chosen:
                raise ToolError("Which file? Say its name, or select it in File Explorer.")
            return chosen
        if not source and (last := self._last_of(text)):
            return [self.brain.policy.check_change(last)]
        if match := ALL.fullmatch(text):
            wanted = endings(match["kind"] or "")
            if wanted is not None:
                if not source:
                    raise ToolError("From which folder? Say \"move all PDFs from Downloads to...\"")
                return self._inside(source, wanted, bool(match["kind"]))
        if match := NEWEST.fullmatch(text):
            kind = match["kind"].lower().removesuffix(" file").removesuffix(" files")
            wanted, count = endings(kind), int(match["count"] or 1)
            if wanted is None:
                wanted = KINDS_OF.get(kind, KINDS_OF.get(kind.removesuffix("s")))
            if wanted and not source and not re.search("download", text, re.I):
                return self._newest(wanted, bool(re.match("screenshots?$", kind)))[:count]
            if wanted is not None:
                folder = source or self.place("Downloads")
                files = sorted(self._inside(folder, wanted, True),
                               key=lambda p: p.stat().st_mtime, reverse=True)
                return files[:count]
        out = []
        for part in re.split(r", (?:and )?| and ", text):
            out.append(self._thing(part, source, kinds))
        return out

    def points(self, text: str) -> bool:
        """Whether this is "it" or "the document": looked up only when it is needed, as the step
        before may still have to make it."""
        return bool(THESE.fullmatch(text) or self._last_of(text))

    def _last_of(self, text: str) -> Path | None:
        """"the PDF": the file worked on last, if it is one."""
        match = THE_FILE.fullmatch(text)
        wanted = match and (endings(match[1]) or KINDS_OF.get(match[1].lower()))
        last = self.brain.made_lately() if match else []
        return last[0] if last and (not wanted or last[0].suffix.lower() in wanted) else None

    def _pointed_at(self, text: str) -> list:
        """What "it" and "this" are: the selection if File Explorer is in front, else the file
        that was just worked on or the one in the window in front."""
        front = next(iter(system.windows_open()), None)
        several = re.match(r"these|them|those|the |my |sel", text, re.I)
        if several or front and front[2].lower() == "explorer.exe":
            if chosen := system.selected_files():
                return chosen
        last, shown = self.brain.made_lately(), self.brain.file_in(front)
        if re.match("this", text, re.I):  # what is in front, and not something from before
            return shown or system.selected_files() or ([] if front else last)
        return (last or shown)[:1] or ([] if several else system.selected_files())

    def _newest(self, wanted: set[str], screenshots: bool = False) -> list[Path]:
        """The files of a kind, the last one first, wherever they are. Those of the last minutes
        may not be in the index yet, so the usual places are looked at as well."""
        brain, policy = self.brain, self.brain.policy
        made = brain.config.output_dir
        places = [*policy.roots, made, *(p / "Screenshots" for p in (made, *policy.roots))]
        if screenshots:  # Windows itself puts them there, which may be outside my folders
            homes = [Path.home(), *(Path(o) for o in [os.environ.get("OneDrive")] if o)]
            places += [h / "Pictures" / "Screenshots" for h in homes]
        found = [Path(p) for e in wanted for p in brain.index.ending(e)]
        for place in places:
            with contextlib.suppress(OSError):
                found += [p for p in place.iterdir() if p.suffix.lower() in wanted]
        if screenshots:
            found = [p for p in found if re.search("screen ?shot", f"{p.parent.name} {p.name}",
                                                   re.I)]
        times = {}
        for path in found:
            with contextlib.suppress(OSError):
                times[path] = path.stat().st_mtime
        if not times:
            raise ToolError("I can't find a screenshot." if screenshots else
                            f"I can't find a {'/'.join(sorted(wanted))} file.")
        ordered = sorted(times, key=times.get, reverse=True)
        try:
            policy.check_change(ordered[0])
        except Denied:
            self._allowed(ordered[0].parent)
        out = []
        for path in ordered:
            with contextlib.suppress(Denied):
                out.append(policy.check_change(path))
        return out

    def _inside(self, folder: Path, wanted: set[str], files_only: bool) -> list[Path]:
        out = []
        for item in sorted(folder.iterdir()):
            try:
                self.brain.policy.check_change(item)
            except Denied:
                continue
            if (item.is_file() or not files_only) and (
                    not wanted or item.suffix.lower() in wanted):
                out.append(item)
        if not out:
            raise ToolError(f"There is nothing like that in {folder}.")
        return out

    def _thing(self, text: str, source: Path | None, kinds: tuple = ()) -> Path:
        folder_meant = bool(re.search(r" (?:folder|directory)$", text, re.I))
        folder_meant = folder_meant or bool(re.match(r"(?:the |my )?folder ", text, re.I))
        name = re.sub(r"^(?:file|folder) | (?:file|model|document)$", "", _place_name(text),
                      flags=re.I)
        policy = self.brain.policy
        if re.search(r"[\\/]", name):
            path = policy.check_change(name)
            if path.exists():
                return path
            raise ToolError(f"{path} does not exist.")

        def fits(path: Path) -> bool:
            return _plain(name) in (_plain(path.name), _plain(path.stem)) and (
                path.is_dir() if folder_meant else True)
        found = []
        for folder in [source] if source else policy.roots:
            if folder.is_dir():
                found += [p for p in folder.iterdir() if fits(p)]
        if not found and source:
            for here, folders, files in os.walk(source):
                found += [Path(here, n) for n in folders + files if fits(Path(here, n))]
                if len(Path(here).relative_to(source).parts) >= 3:
                    folders.clear()
        if not found and not source:
            index = self.brain.index
            files = [] if folder_meant else [r["path"] for r in index.search(name, 40)]
            found = [p for p in map(Path, [*index.folders(name), *files]) if fits(p) and p.exists()]
        if not found and (kind := re.fullmatch(r"(?:the |my )?(\w+) (?:file|model|document)", text,
                                               re.I)) and (wanted := endings(kind[1])):
            # "the STL file": the only one there is, or the user is asked which one
            for folder in [source] if source else policy.roots:
                with contextlib.suppress(ToolError, OSError):
                    found += [p for p in self._inside(folder, wanted, True) if p not in found]
        if not found and not source and not folder_meant:
            found = self._walk(name, files=True)  # new, or moved since the index was made
        if not found and source:
            names = {p.stem.lower(): p for p in source.iterdir()}
            close = get_close_matches(Path(name).stem.lower(), names, 1, 0.75)
            found = [names[close[0]]] if close else []
        found = [p for p in found if p.suffix.lower() in kinds] or found
        return policy.check_change(self._one(found, f"I can't find {name}."))

    def _one(self, found: list[Path], missing: str) -> Path:
        found = list(dict.fromkeys(found))
        if not found:
            raise ToolError(missing)
        if len(found) > 1:
            return self.brain.pick_path(found)
        return found[0]

    def _allowed(self, path: Path) -> Path:
        policy = self.brain.policy
        try:
            return policy.check(path)
        except Denied as error:
            if "outside the approved folders" not in str(error):
                raise
        if not path.is_absolute() or not path.is_dir():
            raise ToolError(f"{path} is not there.")
        path = path.resolve()
        if SYSTEM.match(f"{path}\\") or str(path).lower() == "c:\\":
            raise ToolError(f"{path} belongs to Windows, so I stay out of it.")
        if not self.brain.approve(Approval(
            "Let me use this folder from now on?", str(path), always_ask=True, careful=True,
            spoken=f"I have not used {path.name or path} before. Please allow it on screen.",
        )):
            raise ToolError("Then I'll leave it alone.")
        self.brain.config.folders.append(str(path))
        self.brain.config.save()
        policy.roots.append(path)
        return policy.check(path)

    # Doing it

    def move(self, match: re.Match) -> str:
        copy = match["verb"].lower() == "copy"
        source = self.place(match["source"]) if match["source"] else None
        things = self.things(match["what"], source)
        if re.fullmatch(r"(?:the |my )?clipboard", match["target"], re.I):
            system.copy_files(things)
            return f"{len(things)} on the clipboard. Paste where you need it."
        target = self.place(match["target"])
        moves, taken = [], set()
        for item in things:
            if item.parent == target and not copy:
                continue
            place = self._free(target / item.name, taken)
            taken.add(place)
            moves.append({"source": str(item), "destination": str(place)})
        if not moves:
            return f"Already in {target}."
        self.brain.tool("move_files", {"moves": moves, "copy": copy})
        what = things[0].name if len(moves) == 1 else f"{len(moves)} items"
        renamed = [Path(m["destination"]).name for m in moves
                   if Path(m["destination"]).name != Path(m["source"]).name]
        return f"{'Copied' if copy else 'Moved'} {what} to {target}." + (
            f" The name was taken, so it is now {', '.join(renamed[:5])}." if renamed else "") + (
            "" if copy else " Say \"undo the move\" to put it back.")

    @staticmethod
    def _free(path: Path, taken: set[Path]) -> Path:
        first, number = path, 2
        while path.exists() or path in taken:
            path = first.with_name(f"{first.stem} ({number}){first.suffix}")
            number += 1
        return path

    def rename(self, old: str, new: str) -> str:
        item = self.things(old, None)[0]
        new = new.strip(" \"'")
        if re.search(r'[\\/:*?"<>|]', new):
            raise ToolError("A name cannot contain \\ / : * ? \" < > or |.")
        if item.is_file() and not re.search(r"\.\w{1,6}$", new):
            new += item.suffix
        self.brain.tool("move_files", {"moves": [
            {"source": str(item), "destination": str(item.with_name(new))}]})
        return f"{item.name} is now {new}."

    def usual(self) -> Path:
        """Where new things go if no place was named."""
        roots = self.brain.policy.roots
        return next((r for r in roots if r.name.lower() == "documents"), roots[0])

    def new_folder(self, name: str, where: str = "") -> str:
        folder = self.place(where) if where else self.usual()
        folder /= re.sub(r'[\\/:*?"<>|]', "", name).strip()
        folder = self.brain.policy.check_change(folder)
        if folder.exists():
            return f"{folder} is already there."
        return self.brain.tool("make_folder", {"path": str(folder)})

    def new_file(self, kind: str, name: str, where: str = "", text: str = "") -> str:
        """An empty (or short) file, opened right away so the user can go on in it."""
        ending = {"word": ".docx", "excel": ".xlsx", "spread": ".xlsx", "csv": ".csv"}.get(
            re.match(r"word|excel|spread|csv|", kind.lower())[0], ".txt")
        name = re.sub(r'[\\/:*?"<>|]', "", name).strip(" .'")
        if not name:
            raise ToolError("What should it be called?")
        if not re.search(r"\.[a-z]\w{0,5}$", name, re.I):
            name += ending
        folder = self.place(where) if where else self.usual()
        path = self.brain.policy.check_change(folder / name)
        if path.exists():
            return f"{path.name} is already in {folder.name}. Say \"open {path.name}\"."
        if path.suffix.lower() == ".docx":
            wordfile.blank(path, text)
        elif path.suffix.lower() == ".xlsx":
            sheets.write(path, [[text]] if text else [])
        else:
            path.write_text(text, encoding="utf-8")
        self.brain.index.add(path)
        self.brain.confirm("write_text_file", {"path": str(path)}, [facts.opens_well(path)]
                           if path.stat().st_size else [facts.there(path)])
        return f"Made {path.name} in {folder.name}." + self.brain.show_made(path)

    def recycle(self, what: str, where: str) -> str:
        things = self.things(what, self.place(where) if where else None)
        self.brain._tool("recycle_files", {"paths": [str(p) for p in things]})
        return f"{things[0].name if len(things) == 1 else f'{len(things)} items'} went to the " \
               "Recycle Bin."

    def undo(self) -> str:
        pairs = self.brain.toolbox.moved
        if not pairs:
            return "I haven't moved anything since I started."
        self.brain.toolbox.moved = []
        back = [{"source": str(new), "destination": str(old)} for old, new in pairs if new.exists()]
        if not back:
            raise ToolError("Those files are no longer where I put them.")
        self.brain.tool("move_files", {"moves": back})
        self.brain.toolbox.moved = []
        return f"Put {len(back)} back where {'it was' if len(back) == 1 else 'they were'}."
