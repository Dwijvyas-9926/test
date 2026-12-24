"""Last Good: remembers a project as it was when it worked, and says what changed since.

Works without any AI. A snapshot holds every file (stored once per distinct content), the versions
of installed libraries and boards, and the latest serial output.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import time
import zlib
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from .index import SKIP_FOLDERS
from .policy import Policy
from .store import Store

SKIP = SKIP_FOLDERS | {"build", "dist", "debug", "release", ".cache"}
MAX_STORED = 2_000_000  # bigger files are compared, but their contents are not kept
MAX_FILES = 5000
KEEP_AUTO = 300
MAX_DIFF_LINES = 60


def when(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%a %d %b, %H:%M")


class Project:
    def __init__(
        self, folder: Path, store: Store, blobs: Path,
        serial: Callable[[], list[str]] = list, library_roots: list[Path] | None = None,
    ):
        self.folder = folder.resolve()
        self.key = str(self.folder)
        self.store = store
        self.blobs = blobs
        self.serial = serial
        self.library_roots = library_roots if library_roots is not None else _arduino_roots()
        self._hashes: dict[str, tuple[int, int, str]] = {}  # avoids re-reading unchanged files

    # Taking snapshots

    def snapshot(self, kind: str = "auto", note: str = "") -> bool:
        """Record the project now. Automatic snapshots are skipped when nothing changed."""
        files, versions = self._files(), self._versions()
        last = self.store.rows(
            "SELECT files, versions FROM snapshots WHERE project=? ORDER BY id DESC LIMIT 1",
            self.key,
        )
        encoded = json.dumps(files, sort_keys=True), json.dumps(versions, sort_keys=True)
        if kind == "auto" and last and last[0] == encoded:
            return False
        self.store.run(
            "INSERT INTO snapshots(project, time, kind, note, files, versions, serial)"
            " VALUES (?,?,?,?,?,?,?)",
            self.key, time.time(), kind, note, *encoded, "\n".join(self.serial()),
        )
        self._prune()
        return True

    def mark_working(self, note: str = "") -> str:
        self.snapshot("works", note)
        lines = len(self.serial())
        extra = f" and {lines} lines of serial output" if lines else ""
        return f"Saved {self.folder.name} as working: {len(self._files())} files{extra}."

    def _files(self) -> dict[str, str]:
        found: dict[str, str] = {}
        for folder, subfolders, names in os.walk(self.folder):
            subfolders[:] = sorted(d for d in subfolders if d.lower() not in SKIP)
            for name in sorted(names):
                path = Path(folder, name)
                if Policy.is_secret(path) or path.is_symlink():
                    continue
                if len(found) >= MAX_FILES:
                    return found
                try:
                    found[path.relative_to(self.folder).as_posix()] = self._hash(path)
                except OSError:
                    continue  # locked or deleted while looking
        return found

    def _hash(self, path: Path) -> str:
        stat = path.stat()
        known = self._hashes.get(str(path))
        if known and known[:2] == (stat.st_mtime_ns, stat.st_size):
            return known[2]
        if stat.st_size > MAX_STORED:
            digest = f"big-{stat.st_size}-{stat.st_mtime_ns}"
        else:
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            blob = self._blob(digest)
            if not blob.exists():
                blob.parent.mkdir(parents=True, exist_ok=True)
                part = blob.with_suffix(".part")
                part.write_bytes(zlib.compress(data))
                part.replace(blob)
        self._hashes[str(path)] = (stat.st_mtime_ns, stat.st_size, digest)
        return digest

    def _blob(self, digest: str) -> Path:
        return self.blobs / digest[:2] / digest

    def _content(self, digest: str | None) -> bytes | None:
        if not digest or digest.startswith("big-"):
            return None
        try:
            return zlib.decompress(self._blob(digest).read_bytes())
        except (OSError, zlib.error):
            return None

    def _versions(self) -> dict[str, str]:
        """Installed library and board versions: the changes that are easiest to miss."""
        found = {}
        for root in self.library_roots:
            for info in root.glob("libraries/*/library.properties"):
                found |= _property(info, "Library")
            for board in root.glob("packages/*/hardware/*/*"):
                if board.is_dir():
                    found[f"Board {board.parent.name}"] = board.name
        for info in self.folder.glob(".pio/libdeps/*/*/library.json"):
            try:
                data = json.loads(info.read_text(encoding="utf-8"))
                found[f"Library {data['name']}"] = str(data.get("version", "?"))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        for pattern in ("*/Lib/site-packages/*.dist-info", "*/lib/*/site-packages/*.dist-info"):
            for info in self.folder.glob(pattern):
                name, _, version = info.name.removesuffix(".dist-info").rpartition("-")
                found[f"Python {name}"] = version
        return found

    def _prune(self) -> None:
        dropped = self.store.run(
            "DELETE FROM snapshots WHERE project=? AND kind='auto' AND id NOT IN"
            " (SELECT id FROM snapshots WHERE project=? AND kind='auto' ORDER BY id DESC LIMIT ?)",
            self.key, self.key, KEEP_AUTO,
        )
        if not dropped:
            return
        used = {
            digest for (files,) in self.store.rows("SELECT files FROM snapshots")
            for digest in json.loads(files).values()
        }
        for blob in self.blobs.glob("*/*"):
            if blob.name not in used:
                blob.unlink(missing_ok=True)

    # Comparing

    def _last_good(self):
        rows = self.store.rows(
            "SELECT id, time, note, files, versions, serial FROM snapshots"
            " WHERE project=? AND kind='works' ORDER BY id DESC LIMIT 1", self.key,
        )
        return rows[0] if rows else None

    def what_changed(self) -> str:
        good = self._last_good()
        if not good:
            return (
                f"I don't know yet when {self.folder.name} last worked. When it works, press "
                "\"It works\" and I'll have something to compare with."
            )
        good_id, good_time, note, files, versions, good_serial = good
        self.snapshot()
        old, new = json.loads(files), self._files()
        label = f" ({note})" if note else ""
        out = [f"{self.folder.name} last worked {when(good_time)}{label}."]

        changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
        if changed:
            out.append(f"\nFILES CHANGED ({len(changed)})")
            for name in changed[:40]:
                out.append(self._describe(name, old.get(name), new.get(name)))
            if len(changed) > 40:
                out.append(f"  and {len(changed) - 40} more")

        before, now = json.loads(versions), self._versions()
        moved = sorted(k for k in before.keys() | now.keys() if before.get(k) != now.get(k))
        if moved:
            out.append("\nLIBRARIES AND BOARDS")
            for name in moved:
                was, is_now = before.get(name, "not installed"), now.get(name, "not installed")
                out.append(f"  {name}: {was} -> {is_now}")

        serial = _compare_serial(good_serial.splitlines(), self.serial())
        if serial:
            out.append("\nSERIAL OUTPUT\n" + serial)

        if not (changed or moved):
            out.append(
                "\nNo file or library changed since then"
                + (", but the serial output did." if serial else ".")
                + " Suspect the hardware: power, a loose wire, a connector or the part itself."
            )
        else:
            timeline = self._timeline(good_id, old)
            if len(timeline) > 1:
                out.append("\nIN ORDER\n" + "\n".join(timeline))
        return "\n".join(out)

    def status(self) -> str:
        """One line for the briefing."""
        good = self._last_good()
        if not good:
            return "Not marked as working yet."
        old, new = json.loads(good[3]), self._files()
        changed = sum(old.get(k) != new.get(k) for k in old.keys() | new.keys())
        return f"Last worked {when(good[1])}. {changed or 'No'} file(s) changed since."

    def _describe(self, name: str, old: str | None, new: str | None) -> str:
        if old is None:
            return f"  added    {name}"
        if new is None:
            return f"  deleted  {name}"
        before, after = self._content(old), self._content(new)
        if before is None or after is None or b"\0" in before[:8192] or b"\0" in after[:8192]:
            return f"  changed  {name}"
        lines = list(difflib.unified_diff(
            before.decode("utf-8", "replace").splitlines(),
            after.decode("utf-8", "replace").splitlines(), lineterm="", n=1,
        ))[2:]
        shown = [f"      {line}" for line in lines[:MAX_DIFF_LINES] if not line.startswith("@@")]
        if len(lines) > MAX_DIFF_LINES:
            shown.append(f"      ... {len(lines) - MAX_DIFF_LINES} more lines")
        return "\n".join([f"  changed  {name}", *shown])

    def _timeline(self, good_id: int, previous: dict) -> list[str]:
        out = []
        for taken, files in self.store.rows(
            "SELECT time, files FROM snapshots WHERE project=? AND id>? ORDER BY id",
            self.key, good_id,
        ):
            current = json.loads(files)
            names = sorted(
                k for k in current.keys() | previous.keys() if current.get(k) != previous.get(k)
            )
            if names:
                more = f" and {len(names) - 4} more" if len(names) > 4 else ""
                out.append(f"  {when(taken)}  {', '.join(names[:4])}{more}")
            previous = current
        return out[:30]

    def restore_copy(self) -> str:
        """Write the last good version next to the project. The project itself is not touched."""
        good = self._last_good()
        if not good:
            return "There is no working version saved yet."
        stamp = datetime.fromtimestamp(good[1]).strftime("%Y-%m-%d %H.%M")
        target = self.folder.with_name(f"{self.folder.name} (worked {stamp})")
        if target.exists():
            return f"The working version is already at {target}."
        missing = []
        for name, digest in json.loads(good[3]).items():
            data = self._content(digest)
            if data is None:
                missing.append(name)
                continue
            file = target / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        note = f" Too large to keep, so not included: {', '.join(missing)}." if missing else ""
        return f"The working version is now at {target}. Your project was not changed.{note}"


def _property(path: Path, kind: str) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    name = values.get("name", path.parent.name).strip()
    return {f"{kind} {name}": values.get("version", "?").strip()}


def _arduino_roots() -> list[Path]:
    homes = [Path.home() / "Documents"]
    if os.environ.get("OneDrive"):
        homes.append(Path(os.environ["OneDrive"]) / "Documents")
    roots = [h / "Arduino" for h in homes]
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "Arduino15")
    return roots


def _compare_serial(good: list[str], now: list[str]) -> str:
    """Compare the kinds of line printed, ignoring the numbers in them."""
    if not good or not now:
        return ""

    def shape(line: str) -> str:
        return re.sub(r"0x[0-9a-fA-F]+|\d+(\.\d+)?", "#", line).strip()

    def only(first: list[str], second: list[str]) -> list[str]:
        known, seen, out = {shape(x) for x in second}, set(), []
        for line in first:
            if shape(line) and shape(line) not in known and shape(line) not in seen:
                seen.add(shape(line))
                out.append(line.strip())
        return out[:15]

    parts = []
    for title, lines in (
        ("  no longer printed:", only(good, now)), ("  new:", only(now, good)),
    ):
        if lines:
            parts.append("\n".join([title, *(f"      {line}" for line in lines)]))
    return "\n".join(parts)
