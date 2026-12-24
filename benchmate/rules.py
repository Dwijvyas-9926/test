"""What a company sets for everybody who uses Benchmate on its laptops.

An administrator puts a file at C:\\ProgramData\\Benchmate\\rules.json. It fixes settings by their
name in config.json, and "off" switches whole abilities off:

    {"provider": "local", "blocked_folders": ["D:\\\\Payroll"], "off": ["messages", "commands"]}

A file that cannot be read stops Benchmate from starting, because rules that are silently left out
would be worse than none."""

from __future__ import annotations

import json
import os
from pathlib import Path

# What can be switched off, and the tools that do it
ABILITIES = {
    "messages": ("send_whatsapp", "read_chat"),
    "email": ("check_email", "read_email", "send_email", "draft_email"),
    "commands": ("run_command",),
    "web": ("web_search", "read_web_page", "research", "save_web_tables", "download_file",
            "browser_open", "datasheet", "weather"),
    "updates": (),
}
NOT_FIXED = ("ready", "name")
SAID = "Your company has switched that off in Benchmate."


class BadRules(ValueError):
    """The company's file is there and cannot be used."""


def file() -> Path | None:
    folder = os.environ.get("ProgramData")
    return Path(folder) / "Benchmate" / "rules.json" if folder else None


def read() -> dict:
    """The company's rules, or {} if there are none."""
    from .config import Config
    path = file()
    if not path or not path.exists():
        return {}
    try:
        found = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(found, dict):
            raise ValueError("it has to be one object in curly brackets")
        switched = found.get("off", [])
        if not isinstance(switched, list) or any(one not in ABILITIES for one in switched):
            raise ValueError(f"\"off\" has to be a list with any of {', '.join(ABILITIES)}")
        known = Config.__dataclass_fields__
        for name, value in found.items():
            if name == "off":
                continue
            if name not in known or name in NOT_FIXED:
                raise ValueError(f"there is no setting called {name}")
            kind = known[name].type.split("[")[0]
            if (type(value).__name__ != kind and not (kind == "float" and type(value) is int)
                    or kind == "list" and not all(isinstance(v, str) for v in value)):
                raise ValueError(f"{name} has to be a {kind}{' of texts' * (kind == 'list')}")
    except (OSError, ValueError, TypeError) as error:
        raise BadRules(f"The rules of your company in {path} cannot be used: {error}. Ask the "
                       "person who set up this laptop.") from error
    return found


def off(name: str) -> bool:
    """Whether an ability or a tool is switched off."""
    switched = read().get("off", [])
    return name in switched or any(name in ABILITIES[one] for one in switched)


def fixed(config) -> None:
    """Put the company's settings over those of the user. Their private folders are added."""
    rules = read()
    for name, value in rules.items():
        if name == "blocked_folders":
            config.blocked_folders = list(dict.fromkeys([*value, *config.blocked_folders]))
        elif name != "off":
            setattr(config, name, value)
    if "provider" in rules and "url" not in rules:
        config.url = ""  # or "on this laptop" could be pointed at another machine
    if "provider" in rules and "model" not in rules:
        config.model = ""
    if "web" in rules.get("off", []):
        config.web = False
    if "email" in rules.get("off", []):
        config.email_address = ""


def against(given: dict) -> str:
    """The first setting that the user cannot change because the company set it, or ''."""
    for name, value in read().items():
        if name in given and (not set(value) <= set(given[name]) if name == "blocked_folders"
                              else given[name] != value):
            return name.replace("_", " ")
    return ""


def summary() -> str:
    """For the Settings page, or '' without rules."""
    rules = read()
    fixed_ones = [n.replace("_", " ") for n in rules if n != "off"]
    return " ".join(filter(None, (
        fixed_ones and f"Your company has set: {', '.join(fixed_ones)}.",
        rules.get("off") and f"It has switched off: {', '.join(rules['off'])}.")))
