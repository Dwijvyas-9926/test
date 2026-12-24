"""What Benchmate remembers: facts the user told it, past tasks, and things done repeatedly."""

from __future__ import annotations

import json
import re
import time

from .store import Store

MAX_FACTS_IN_PROMPT = 30
HABIT_AFTER = 3


class Memory:
    def __init__(self, store: Store):
        self.store = store

    def remember(self, fact: str) -> str:
        fact = " ".join(fact.split())[:500]
        self.store.run("INSERT OR IGNORE INTO facts(text, time) VALUES (?,?)", fact, time.time())
        return f"I'll remember: {fact}"

    def forget(self, number: int) -> str:
        found = self.store.run("DELETE FROM facts WHERE id=?", number)
        return "Forgotten." if found else f"There is no memory number {number}."

    def facts(self) -> list[tuple[int, str]]:
        return self.store.rows("SELECT id, text FROM facts ORDER BY id")

    def facts_for(self, request: str) -> list[str]:
        """All facts if there are few, otherwise those sharing the most words with the request."""
        facts = [text for _, text in self.facts()]
        if len(facts) <= MAX_FACTS_IN_PROMPT:
            return facts
        words = _words(request)
        return sorted(facts, key=lambda f: -len(words & _words(f)))[:MAX_FACTS_IN_PROMPT]

    def add_history(self, request: str, reply: str) -> None:
        self.store.run(
            "INSERT INTO history(request, reply, time) VALUES (?,?,?)",
            request, reply[:4000], time.time(),
        )

    def recall(self, query: str, limit: int = 5) -> list[tuple[str, str, float]]:
        """Past tasks that share the most words with the query, newest first on a tie."""
        words = _words(query)
        rows = self.store.rows(
            "SELECT request, reply, time FROM history ORDER BY id DESC LIMIT 2000"
        )
        scored = [(len(words & _words(f"{r[0]} {r[1]}")), r) for r in rows]
        scored.sort(key=lambda item: -item[0])
        return [row for score, row in scored[:limit] if score]

    def note_habit(self, request: str, steps: list) -> bool:
        """Count a finished set of steps. True the moment it becomes a habit."""
        if not steps:
            return False
        key = json.dumps(steps, sort_keys=True)
        self.store.run(
            "INSERT INTO habits VALUES (?,1,?) ON CONFLICT(steps) DO UPDATE SET count=count+1",
            key, request,
        )
        return self.store.rows("SELECT count FROM habits WHERE steps=?", key)[0][0] == HABIT_AFTER

    def is_allowed(self, key: str) -> bool:
        return bool(key and self.store.rows("SELECT 1 FROM allowed WHERE key=?", key))

    def disallow(self, key: str) -> None:
        self.store.run("DELETE FROM allowed WHERE key=?", key)

    def meaning(self, key: str) -> str:
        """What the user always means by a name, if they said so."""
        start = f"means:{key}="
        rows = self.store.rows("SELECT key FROM allowed WHERE substr(key, 1, ?)=?",
                               len(start), start)
        return rows[0][0][len(start):] if rows else ""

    def mean(self, key: str, value: str) -> None:
        if old := self.meaning(key):
            self.disallow(f"means:{key}={old}")
        self.allow(f"means:{key}={value}")

    def allow(self, key: str) -> None:
        self.store.run("INSERT OR IGNORE INTO allowed VALUES (?)", key)


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2}
