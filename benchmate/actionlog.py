"""Append-only record of what the assistant did, one JSON object per line."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path


class ActionLog:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def write(self, action: str, outcome: str, details: dict) -> None:
        entry = {
            "time": datetime.now().astimezone().isoformat(timespec="seconds"),
            "action": action,
            "outcome": outcome,
            "details": {k: _short(v) for k, v in details.items()},
        }
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _short(value):
    if isinstance(value, str) and len(value) > 500:
        return f"{value[:500]}... ({len(value)} characters)"
    return value
