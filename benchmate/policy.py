"""Which paths the assistant may touch. Every tool that takes a path goes through here."""

from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path

from .config import Config, data_dir

# Never read, listed in search, moved or written, even inside an approved folder.
SECRET_NAMES = (
    ".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "*.kdbx", "*.ppk",
    "id_rsa*", "id_ed25519*", "id_ecdsa*", ".netrc", ".pgpass", ".git-credentials",
    "credentials.json", "secrets.*",
)
_SECRET = re.compile("|".join(map(fnmatch.translate, SECRET_NAMES)))
SECRET_FOLDERS = {".ssh", ".aws", ".gnupg", ".azure", ".kube"}

# Opening one of these only displays it. Any other type may run code, so it needs approval.
VIEW_ONLY = {
    ".pdf", ".txt", ".md", ".csv", ".log", ".json",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp",
    ".mp3", ".wav", ".mp4", ".mkv", ".mov",
}


class Denied(Exception):
    """The path is off-limits. The message is shown to the model."""


class Policy:
    def __init__(self, config: Config):
        self.roots = [Path(f).expanduser().resolve() for f in config.folders]
        self.blocked = [Path(f).expanduser().resolve() for f in config.blocked_folders]
        self.blocked.append(data_dir().resolve())

    def check(self, raw: str | os.PathLike) -> Path:
        """Return the real path, or raise Denied. Follows links before deciding."""
        text = os.fspath(raw).strip()
        # Refused before resolve(): on Windows, just looking at \\server\share contacts that server
        # and can hand it the user's login hash.
        if text.replace("/", "\\").startswith("\\\\"):
            raise Denied("Network paths are not allowed.")
        if "\0" in text or ":" in os.path.splitdrive(text)[1]:
            raise Denied("That is not a plain file path.")
        path = Path(text).expanduser()
        if not path.anchor:
            path = self._complete(path)
        if not path.is_absolute():
            raise Denied("Use a full path, starting from the drive.")
        path = path.resolve()

        inside = [path.relative_to(r) for r in self.roots if path.is_relative_to(r)]
        if not inside:
            allowed = ", ".join(map(str, self.roots)) or "none"
            raise Denied(f"{path} is outside the approved folders ({allowed}).")
        # Programs keep logins in AppData. Approving a parent folder does not include it, but the
        # user can approve a folder within it, such as Arduino's board packages.
        if all("appdata" in str(rest).lower().split(os.sep) for rest in inside):
            raise Denied(f"{path} is in AppData, which needs its own approval in the settings.")
        if any(path.is_relative_to(b) for b in self.blocked):
            raise Denied(f"{path} is in a blocked folder.")
        if self.is_secret(path):
            raise Denied(f"{path.name} looks like a password or key file, so it is off-limits.")
        return path

    def _complete(self, path: Path) -> Path:
        """Small models often write Documents/notes.txt instead of the full path."""
        for root in self.roots:
            if path.parts and path.parts[0].lower() == root.name.lower():
                return root.joinpath(*path.parts[1:])
        found = [root / path for root in self.roots if (root / path).exists()]
        return found[0] if len(found) == 1 else path

    def check_change(self, raw: str | os.PathLike) -> Path:
        """Like check, but also refuses the approved folders themselves."""
        path = self.check(raw)
        if path in self.roots:
            raise Denied(f"{path} is an approved folder itself. Only its contents can be changed.")
        return path

    @staticmethod
    def is_secret(path: Path) -> bool:
        if any(part.lower() in SECRET_FOLDERS for part in path.parts):
            return True
        return Policy.is_secret_name(path.name)

    @staticmethod
    def is_secret_name(name: str) -> bool:
        return bool(_SECRET.match(name.lower()))
