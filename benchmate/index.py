"""Local search over file names and the text inside code and notes. Nothing leaves the laptop."""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

from .policy import Denied, Policy

SKIP_FOLDERS = {
    ".git", ".svn", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vs", ".pio",
}
TEXT_TYPES = {
    ".txt", ".md", ".rst", ".csv", ".log", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".xml", ".html", ".css", ".js", ".ts", ".py", ".ipynb", ".c", ".h", ".cpp", ".hpp", ".cc",
    ".ino", ".s", ".asm", ".v", ".sv", ".vhd", ".vhdl", ".xdc", ".m", ".java", ".rs", ".go",
    ".sh", ".bat", ".ps1", ".tex", ".gcode", ".param",
}
MAX_TEXT_BYTES = 1_000_000
# Windows attributes OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS: the file is only in OneDrive,
# and reading it would download it.
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000


class Index:
    def __init__(self, db_path: Path, policy: Policy):
        self.db_path = db_path
        self.policy = policy
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS files"
                "(id INTEGER PRIMARY KEY, path TEXT UNIQUE, mtime REAL, size INTEGER)"
            )
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(name, folder, body)")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=30)

    def refresh(self) -> int:
        """Bring the index up to date and return the number of files in it."""
        db = self._connect()
        try:
            known = {p: (i, m, s) for i, p, m, s in db.execute("SELECT * FROM files")}
            seen: set[str] = set()
            for count, (path, stat) in enumerate(self._walk(), 1):
                key = str(path)
                if key in seen:  # one approved folder inside another
                    continue
                seen.add(key)
                old = known.get(key)
                if old and old[1:] == (stat.st_mtime, stat.st_size):
                    continue
                if old:
                    self._forget(db, old[0])
                row = db.execute(
                    "INSERT INTO files(path, mtime, size) VALUES (?,?,?)",
                    (key, stat.st_mtime, stat.st_size),
                ).lastrowid
                db.execute(
                    "INSERT INTO search(rowid, name, folder, body) VALUES (?,?,?,?)",
                    (row, path.name, str(path.parent), self._body(path, stat)),
                )
                if count % 200 == 0:
                    db.commit()  # let searches see progress during the first scan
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
    def _forget(db: sqlite3.Connection, row: int) -> None:
        db.execute("DELETE FROM files WHERE id=?", (row,))
        db.execute("DELETE FROM search WHERE rowid=?", (row,))

    def _walk(self):
        for root in self.policy.roots:
            for folder, subfolders, names in os.walk(root):
                subfolders[:] = [
                    d for d in subfolders
                    if d.lower() not in SKIP_FOLDERS and self._allowed(os.path.join(folder, d))
                ]
                for name in names:
                    path = Path(folder, name)
                    try:
                        if self._allowed(path):
                            yield path, path.stat()
                    except OSError:
                        continue  # deleted or locked while scanning

    def _allowed(self, path) -> bool:
        try:
            self.policy.check(path)
            return True
        except (Denied, OSError):
            return False

    @staticmethod
    def _body(path: Path, stat: os.stat_result) -> str:
        if path.suffix.lower() not in TEXT_TYPES or stat.st_size > MAX_TEXT_BYTES:
            return ""
        if getattr(stat, "st_file_attributes", 0) & CLOUD_ONLY:
            return ""
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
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

    @staticmethod
    def _match(db: sqlite3.Connection, expression: str, limit: int):
        return db.execute(
            "SELECT f.path, f.mtime, f.size, snippet(search, 2, '', '', ' ... ', 16) "
            "FROM search JOIN files f ON f.id = search.rowid WHERE search MATCH ? "
            "ORDER BY bm25(search, 10.0, 3.0, 1.0), f.mtime DESC LIMIT ?",
            (expression, limit),
        ).fetchall()
