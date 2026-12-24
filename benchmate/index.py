"""Local search over file names and the text inside them. Nothing leaves the laptop."""

from __future__ import annotations

import os
import re
import sqlite3
import time
from collections.abc import Callable
from difflib import SequenceMatcher
from pathlib import Path
from types import SimpleNamespace

from . import documents
from .policy import Denied, Policy

SKIP_FOLDERS = {
    ".git", ".svn", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vs", ".pio",
}
MAX_TEXT_BYTES = 1_000_000
MAX_DOCUMENT_BYTES = 40_000_000
SLOW = {".pdf", ".docx", ".xlsx", ".pptx"}  # to read
MAX_PDF_PAGES = 60  # enough to find a datasheet by its contents without a slow first scan
# Windows attributes OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS: the file is only in OneDrive,
# and reading it would download it.
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000


class Index:
    def __init__(self, db_path: Path, policy: Policy):
        self.db_path = db_path
        self.policy = policy
        self.closing = False
        self.busy: Callable[[], bool] = lambda: False  # the user is waiting for something else
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS files"
                "(id INTEGER PRIMARY KEY, path TEXT UNIQUE, mtime REAL, size INTEGER)"
            )
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(name, folder, body)")

    def _connect(self, patience: float = 30) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=patience)

    def refresh(self) -> int:
        """Bring the index up to date and return the number of files in it. Never from a task: it
        stands still while one is running, and would wait for itself."""
        db = self._connect()
        try:
            known = {p: (i, m, s) for i, p, m, s in db.execute("SELECT * FROM files")}
            seen: set[str] = set()
            changed = 0
            for count, (path, stat) in enumerate(self._walk(), 1):
                key = str(path)
                if count % 200 == 0:
                    db.commit()
                    self._make_way()
                if self.closing:
                    return 0
                if key in seen:  # one approved folder inside another
                    continue
                seen.add(key)
                old = known.get(key)
                if old and old[1:] == (stat.st_mtime, stat.st_size):
                    continue
                if changed % 20 == 0 or path.suffix.lower() in SLOW:
                    db.commit()  # nobody else can write before that
                begun, body = time.monotonic(), self._body(path, stat)
                changed += 1
                self._put(db, path, stat, body, old and old[0])
                if (took := time.monotonic() - begun) > 0.05:
                    db.commit()
                    time.sleep(min(1, took))  # half of the time belongs to everything else
            # A folder on an unplugged drive keeps its entries until the drive is back.
            offline = [r for r in self.policy.roots if not r.is_dir()]
            for key, (row, _, _) in known.items():
                if key not in seen and not any(Path(key).is_relative_to(r) for r in offline):
                    self._forget(db, row)
            db.commit()
            return db.execute("SELECT count(*) FROM files").fetchone()[0]
        finally:
            db.close()

    @staticmethod
    def _put(db: sqlite3.Connection, path: Path, stat, body: str, old: int | None) -> None:
        if old:
            Index._forget(db, old)
        row = db.execute(
            "INSERT INTO files(path, mtime, size) VALUES (?,?,?)",
            (str(path), stat.st_mtime, stat.st_size)).lastrowid
        db.execute("INSERT INTO search(rowid, name, folder, body) VALUES (?,?,?,?)",
                   (row, path.name, str(path.parent), body))

    def add(self, path: Path) -> None:
        """A file that was just made can be found at once. The rest is left to refresh."""
        if not path.is_file() or not self._allowed(path):
            return
        db = self._connect(3)
        try:
            old = db.execute("SELECT id FROM files WHERE path=?", (str(path),)).fetchone()
            stat = path.stat()
            # With no change time, so that refresh reads what is in it later
            self._put(db, path, SimpleNamespace(st_mtime=0, st_size=stat.st_size), "",
                      old and old[0])
            db.commit()
        except (sqlite3.Error, OSError):
            pass  # refresh finds it in a few minutes
        finally:
            db.close()

    @staticmethod
    def _forget(db: sqlite3.Connection, row: int) -> None:
        db.execute("DELETE FROM files WHERE id=?", (row,))
        db.execute("DELETE FROM search WHERE rowid=?", (row,))

    def _make_way(self) -> None:
        """Nothing here is urgent, so it stands still while a task is running."""
        while self.busy() and not self.closing:
            time.sleep(0.25)

    def _walk(self):
        """A folder is checked with all its links followed. A file in it then only by its name,
        unless it is a link itself: following every path takes minutes on a full disk."""
        waiting = self.policy.roots[::-1]
        while waiting:
            folder = waiting.pop()
            if not self._allowed(folder):
                continue
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for entry in entries:
                path = Path(entry.path)
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name.lower() not in SKIP_FOLDERS and not (
                                hasattr(entry, "is_junction") and entry.is_junction()):
                            waiting.append(path)
                    elif entry.is_symlink():
                        if self._allowed(path) and path.is_file():
                            yield path, path.stat()
                    elif not self.policy.is_secret_name(entry.name):
                        yield path, entry.stat()
                except OSError:
                    continue  # deleted or locked while scanning

    def _allowed(self, path) -> bool:
        try:
            self.policy.check(path)
            return True
        except (Denied, OSError):
            return False

    def _body(self, path: Path, stat: os.stat_result) -> str:
        if getattr(stat, "st_file_attributes", 0) & CLOUD_ONLY:
            return ""
        kind = path.suffix.lower()
        try:
            if kind in documents.TEXT_TYPES and stat.st_size <= MAX_TEXT_BYTES:
                return path.read_text(encoding="utf-8", errors="replace")
            if stat.st_size <= MAX_DOCUMENT_BYTES:
                if kind == ".pdf":
                    return "\n".join(documents.pdf_pages(
                        path, MAX_PDF_PAGES, self._make_way))
                if kind in SLOW:
                    return documents.office_text(path) or ""
        except (OSError, documents.Unreadable):
            pass  # still found by name
        return ""

    def search(self, query: str, limit: int = 20) -> list[dict]:
        words = re.findall(r"\w+", query.replace("_", " "))
        if not words:
            return []
        terms = [f'"{w}"*' for w in words]
        db = self._connect()
        try:
            rows = self._match(db, " AND ".join(terms), limit)
            if not rows and len(terms) > 1:
                rows = self._match(db, " OR ".join(terms), limit)
        finally:
            db.close()
        # Checked again here: folders may have been blocked since the last scan.
        return [
            {"path": p, "size": s, "modified": m, "match": " ".join(snip.split())}
            for p, m, s, snip in rows
            if self._allowed(p)
        ]

    def ending(self, ending: str) -> list[str]:
        """Indexed files with this ending, the newest first."""
        db = self._connect()
        try:
            rows = db.execute("SELECT path FROM files WHERE path LIKE ? ORDER BY mtime DESC",
                              (f"%{ending}",)).fetchall()
        finally:
            db.close()
        return [p for (p,) in rows if self._allowed(p)]

    def named(self, name: str) -> list[str]:
        """Indexed files with exactly this name."""
        db = self._connect()
        try:
            rows = db.execute("SELECT path FROM files").fetchall()
        finally:
            db.close()
        return [p for (p,) in rows if Path(p).name.lower() == name.lower() and self._allowed(p)]

    def closest(self, name: str) -> list[str]:
        """The files a spoken name most likely means, newest first: "test stl" finds test.stl.
        More than one if they fit equally well."""
        wanted = re.sub(r"[\W_]+", " ", name.lower()).strip()
        if not wanted:
            return []
        db = self._connect()
        try:
            rows = db.execute("SELECT path, mtime FROM files ORDER BY mtime DESC").fetchall()
        finally:
            db.close()
        best, score = [], 0.0
        matcher = SequenceMatcher(None, "", wanted, autojunk=False)
        for path, _ in rows:
            whole = re.sub(r"[\W_]+", " ", Path(path).name.lower()).strip()
            stem = re.sub(r"[\W_]+", " ", Path(path).stem.lower()).strip()
            if wanted == whole:
                points = 3.0
            elif wanted == stem:
                points = 2.5
            elif f" {wanted} " in f" {whole} ":
                points = 1.5 + len(wanted) / len(whole) / 2
            else:
                matcher.set_seq1(whole)
                if matcher.real_quick_ratio() < 0.8 or matcher.quick_ratio() < 0.8:
                    continue
                points = matcher.ratio()
            if points >= max(score, 0.8) and self._allowed(path):
                best, score = [*best, path] if points == score else [path], points
        return best

    def folders(self, name: str) -> list[str]:
        """Indexed folders with exactly this name."""
        found = set()
        db = self._connect()
        try:
            for (folder,) in db.execute("SELECT DISTINCT folder FROM search"):
                path = Path(folder)
                found.update(p for p in (path, *path.parents) if p.name.lower() == name.lower())
        finally:
            db.close()
        return sorted(str(p) for p in found if self._allowed(p))

    @staticmethod
    def _match(db: sqlite3.Connection, expression: str, limit: int):
        return db.execute(
            "SELECT f.path, f.mtime, f.size, snippet(search, 2, '', '', ' ... ', 16) "
            "FROM search JOIN files f ON f.id = search.rowid WHERE search MATCH ? "
            "ORDER BY bm25(search, 10.0, 3.0, 1.0), f.mtime DESC LIMIT ?",
            (expression, limit),
        ).fetchall()
