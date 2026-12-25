"""One small SQLite database for memory, tasks, routines, the schedule and project history."""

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
# What came after it, in order. The database keeps the number of the last one it has. Steps are
# added at the end and never changed, because they have run on other laptops already.
LATER = ("""
CREATE TABLE task(
    id INTEGER PRIMARY KEY AUTOINCREMENT, request TEXT, kind TEXT, state TEXT, created REAL,
    started REAL, ended REAL, plan TEXT, answer TEXT, priority INTEGER DEFAULT 0,
    process INTEGER, born REAL);
CREATE TABLE step(
    id INTEGER PRIMARY KEY AUTOINCREMENT, task INTEGER, tool TEXT, capability TEXT, risk TEXT,
    input TEXT, expects TEXT, status TEXT, attempts INTEGER DEFAULT 1, started REAL, ended REAL,
    result TEXT, evidence TEXT, error TEXT);
CREATE TABLE event(
    id INTEGER PRIMARY KEY AUTOINCREMENT, task INTEGER, step INTEGER, at REAL, kind TEXT,
    detail TEXT);
CREATE TABLE artifact(
    id INTEGER PRIMARY KEY AUTOINCREMENT, task INTEGER, step INTEGER, path TEXT, size INTEGER,
    at REAL);
CREATE INDEX steps_of ON step(task);
CREATE INDEX events_of ON event(task);
CREATE INDEX artifacts_of ON artifact(task);
""",)


class Store:
    def __init__(self, path: Path):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        # With WAL this survives a crash of the program. Waiting for the disk each time would only
        # help if the power fails, and costs up to 50 ms for every change.
        self._db.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;" + SCHEMA)
        self._bring_up_to_date()

    def _bring_up_to_date(self) -> None:
        have = self._db.execute("PRAGMA user_version").fetchone()[0]
        for number, change in enumerate(LATER[have:], have + 1):
            # All of it or nothing, also if the laptop is switched off in between
            self._db.executescript(f"BEGIN; {change} PRAGMA user_version={number}; COMMIT;")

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
