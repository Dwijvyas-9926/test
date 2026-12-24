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

    # Ways that worked

    def worked(self, request: str, steps: list, whole: bool) -> None:
        """Keep how a request was done. whole: these steps alone do it, also on another day."""
        key, way = _plain(request), json.dumps(steps, sort_keys=True)
        if not steps or not key:
            return
        known = self.store.rows("SELECT steps, same FROM ways WHERE request=?", key)
        same = known[0][1] + 1 if known and known[0][0] == way else 1
        self.store.run("INSERT OR REPLACE INTO ways VALUES (?,?,?,?,?)",
                       key, way, same, int(whole and not DEPENDS.search(key)), time.time())

    def known_way(self, request: str) -> list[tuple[str, dict]]:
        """The steps, once the same request was done the same way twice."""
        rows = self.store.rows("SELECT steps FROM ways WHERE request=? AND whole=1 AND same>=2",
                               _plain(request))
        return [tuple(step) for step in json.loads(rows[0][0])] if rows else []

    def forget_way(self, request: str) -> bool:
        return bool(self.store.run("DELETE FROM ways WHERE request=?", _plain(request)))

    def similar_way(self, request: str) -> str:
        """Which tools did a similar request before, as a hint for the AI."""
        words, best = _words(request), (0.5, "", [])
        for key, steps in self.store.rows(
                "SELECT request, steps FROM ways ORDER BY time DESC LIMIT 300"):
            other = _words(key)
            score = len(words & other) / max(1, len(words | other))
            if score > best[0]:
                best = (score, key, [name for name, _ in json.loads(steps)])
        if not best[1]:
            return ""
        return f"\"{best[1][:80]}\" worked before with: {', '.join(dict.fromkeys(best[2]))}"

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


# These mean something else every time, so the steps of last time would be wrong
DEPENDS = re.compile(r"\b(?:it|this|that|these|those|them|he|she|him|her|there|here|again|same|last"
                     r"|latest|newest|recent|current|now|today|tomorrow|yesterday|tonight|next"
                     r"|previous|other|another|new|random)\b")


def _plain(request: str) -> str:
    """The same request said a little differently: without capitals, stops and courtesies."""
    text = re.sub(r"[^\w\s.%-]|\.(?=\s|$)", "", request.lower())
    text = re.sub(r"\b(?:please|the|my|a|an|can you|could you|will you|hey|jarvis)\b", " ", text)
    return " ".join(text.split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2}
