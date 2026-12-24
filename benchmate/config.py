"""Settings, stored as JSON the user can edit by hand or in the Settings window."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import rules

# "local" runs on the laptop. The others are web services; groq and openrouter have free plans.
PROVIDERS = {
    "local": {"url": "http://localhost:11434/v1", "model": "benchmate"},
    "groq": {"url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"},
    "openrouter": {"url": "https://openrouter.ai/api/v1", "model": "openrouter/free"},
    "claude": {"url": "", "model": "claude-opus-5-6"},
}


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
    provider: str = "local"
    model: str = ""  # empty: the provider's default
    url: str = ""  # empty: the provider's default
    effort: str = "medium"  # claude only
    web: bool = True
    browser: str = "edge"  # used when Benchmate itself works inside web pages
    projects: list[str] = field(default_factory=list)
    websites: list[str] = field(default_factory=list)
    email_address: str = ""
    email_server: str = "imap.gmail.com"
    output_folder: str = ""  # empty: Documents\Benchmate
    name: str = ""  # what to call the user
    place: str = ""  # the town, for the weather
    voice: bool = True
    wake_words: list[str] = field(default_factory=lambda: ["hey jarvis"])
    voice_name: str = "Adam"
    voice_speed: float = 1.1
    microphone: str = ""  # empty: the one chosen in Windows
    follow_up: bool = True  # keep listening for a moment after an answer
    clipboard_history: bool = True  # what was copied lately, only in memory
    timeline: bool = False  # remember which windows were in front, only on this laptop
    ready: bool = False  # the first-run questions were answered

    @property
    def model_name(self) -> str:
        return self.model or PROVIDERS[self.provider]["model"]

    @property
    def base_url(self) -> str:
        return (self.url or PROVIDERS[self.provider]["url"]).rstrip("/")

    @property
    def is_local(self) -> bool:
        return self.provider == "local"

    @property
    def output_dir(self) -> Path:
        if self.output_folder:
            return Path(self.output_folder).expanduser()
        documents = [f for f in self.folders if Path(f).name.lower() == "documents"]
        return Path((documents or self.folders or [str(data_dir())])[0]) / "Benchmate"

    @classmethod
    def load(cls) -> Config:
        path = data_dir() / "config.json"
        if not path.exists():
            config = cls()
            rules.fixed(config)
            config.save()
            return config
        # utf-8-sig: Notepad may save the file with a byte-order mark.
        saved = json.loads(path.read_text(encoding="utf-8-sig"))
        config = cls(**{k: v for k, v in saved.items() if k in cls.__dataclass_fields__})
        if config.provider not in PROVIDERS:
            raise ValueError(f"provider in config.json must be one of {', '.join(PROVIDERS)}.")
        rules.fixed(config)
        return config

    def save(self) -> None:
        path = data_dir() / "config.json"
        # In two steps, so a full disk or a crash cannot leave half a file.
        new = path.with_suffix(".new")
        new.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        new.replace(path)
