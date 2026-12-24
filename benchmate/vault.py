"""Passwords and API keys, kept in Windows Credential Manager and never in config.json."""

from __future__ import annotations

import os

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

SERVICE = "Benchmate"


def get(name: str) -> str:
    """An environment variable such as BENCHMATE_GROQ_KEY wins over the saved value."""
    from_environment = os.environ.get(f"BENCHMATE_{name.upper()}_KEY")
    if from_environment:
        return from_environment
    try:
        return keyring.get_password(SERVICE, name) or ""
    except KeyringError:
        return ""


def save(name: str, value: str) -> None:
    if value:
        keyring.set_password(SERVICE, name, value)
        return
    try:
        keyring.delete_password(SERVICE, name)
    except PasswordDeleteError:
        pass
