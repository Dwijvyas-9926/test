"""Settings, stored as JSON the user can edit by hand."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get("BENCHMATE_HOME")
    if override:
        base = Path(override)
    elif os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"]) / "Benchmate"
    else:
        base = Path.home() / ".benchmate"
    base.mkdir(parents=True, exist_ok=True)
    return base


def default_folders() -> list[str]:
    """Desktop, Documents and Downloads, including the copies OneDrive redirects to."""
    homes = [Path.home()]
    if os.environ.get("OneDrive"):
        homes.append(Path(os.environ["OneDrive"]))
    found = (h / name for h in homes for name in ("Desktop", "Documents", "Downloads"))
    return [str(p) for p in found if p.is_dir()]


@dataclass
class Config:
    folders: list[str] = field(default_factory=default_folders)
    blocked_folders: list[str] = field(default_factory=list)
    hotkey: str = "ctrl+alt+space"
    model: str = "claude-opus-5-6"
    effort: str = "medium"
    web: bool = True

    @classmethod
    def load(cls) -> Config:
        path = data_dir() / "config.json"
        if not path.exists():
            config = cls()
            path.write_text(json.dumps(asdict(config), indent=2), encoding="utf-8")
            return config
        # utf-8-sig: Notepad may save the file with a byte-order mark.
        saved = json.loads(path.read_text(encoding="utf-8-sig"))
        return cls(**{k: v for k, v in saved.items() if k in cls.__dataclass_fields__})
