"""One small SQLite database for memory, routines, the schedule and project history."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS facts(id INTEGER PRIMARY KEY, text TEXT UNIQUE, time REAL);
CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, request TEXT, reply TEXT, time REAL);
CREATE TABLE IF NOT EXISTS habits(steps TEXT PRIMARY KEY, count INTEGER, request TEXT);
CREATE TABLE IF NOT EXISTS allowed(key TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS routines(name TEXT PRIMARY KEY, steps TEXT, time REAL);
CREATE TABLE IF NOT EXISTS jobs(
    id INTEGER PRIMARY KEY, at TEXT, days TEXT, request TEXT, last_run TEXT);
CREATE TABLE IF NOT EXISTS snapshots(
    id INTEGER PRIMARY KEY, project TEXT, time REAL, kind TEXT, note TEXT,
    files TEXT, versions TEXT, serial TEXT);
CREATE TABLE IF NOT EXISTS todos(
    id INTEGER PRIMARY KEY, text TEXT, due REAL, done REAL, time REAL);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, text TEXT, time REAL);
CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, at REAL, text TEXT);
CREATE TABLE IF NOT EXISTS activity(
    id INTEGER PRIMARY KEY, program TEXT, title TEXT, since REAL, until REAL);
CREATE TABLE IF NOT EXISTS words(wrong TEXT PRIMARY KEY, right TEXT);
CREATE TABLE IF NOT EXISTS people(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS ways(
    request TEXT PRIMARY KEY, steps TEXT, same INTEGER, whole INTEGER, time REAL);
CREATE TABLE IF NOT EXISTS links(
    a TEXT, b TEXT, weight REAL, time REAL, PRIMARY KEY(a, b));
CREATE INDEX IF NOT EXISTS by_other_end ON links(b);
CREATE INDEX IF NOT EXISTS by_project ON snapshots(project, id);
"""


class Store:
    def __init__(self, path: Path):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.executescript("PRAGMA journal_mode=WAL;" + SCHEMA)

    def run(self, sql: str, *values) -> int:
        """Execute one change. Returns the new row's id, or the number of rows changed."""
        with self._lock, self._db:
            cursor = self._db.execute(sql, values)
            return cursor.lastrowid if sql.startswith("INSERT") else cursor.rowcount

    def rows(self, sql: str, *values) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()

    def close(self) -> None:
        with self._lock:
            self._db.close()
