"""The clipboard: text, files and pictures, and what was copied earlier.

Earlier copies are kept in memory only and are gone when Benchmate closes. Password managers mark
what they copy as private, and that is never kept.
"""

from __future__ import annotations

import contextlib
import ctypes
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from .system import ControlError
from .windows import _require_windows

TEXT, FILES = 13, 15
PRIVATE = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")
MOST = 200_000_000  # bytes to put back after borrowing the clipboard
LONGEST = 200_000  # letters of one copied text to remember


@dataclass
class Clip:
    kind: str  # text, files, picture or empty
    text: str = ""
    files: list[Path] = field(default_factory=list)
    time: float = 0.0

    def __str__(self) -> str:
        if self.kind == "files":
            return "\n".join(map(str, self.files))
        return {"picture": f"A picture, {self.text}.", "empty": "Your clipboard is empty."}.get(
            self.kind, self.text)


def _windows():
    _require_windows()
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    pointer = ctypes.c_void_p
    for call, result, arguments in (
        (user32.OpenClipboard, ctypes.c_int, [pointer]),
        (user32.GetClipboardData, pointer, [ctypes.c_uint]),
        (user32.SetClipboardData, pointer, [ctypes.c_uint, pointer]),
        (kernel32.GlobalAlloc, pointer, [ctypes.c_uint, ctypes.c_size_t]),
        (kernel32.GlobalLock, pointer, [pointer]),
        (kernel32.GlobalUnlock, ctypes.c_int, [pointer]),
        (kernel32.GlobalSize, ctypes.c_size_t, [pointer]),
        (kernel32.GlobalFree, pointer, [pointer]),
    ):
        call.restype, call.argtypes = result, arguments
    return user32, kernel32


@contextlib.contextmanager
def _open():
    user32, kernel32 = _windows()
    for _ in range(20):  # another program may be using it for a moment
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise ControlError("Another program is holding the clipboard. Try again.")
    try:
        yield user32, kernel32
    finally:
        user32.CloseClipboard()


def _get(user32, kernel32, kind: int) -> bytes:
    handle = user32.GetClipboardData(kind)
    place = kernel32.GlobalLock(handle) if handle else None
    if not place:
        return b""
    try:
        return ctypes.string_at(place, kernel32.GlobalSize(handle))
    finally:
        kernel32.GlobalUnlock(handle)


def _set(user32, kernel32, kind: int, data: bytes) -> None:
    handle = kernel32.GlobalAlloc(0x2, max(1, len(data)))
    ctypes.memmove(kernel32.GlobalLock(handle), data, len(data))
    kernel32.GlobalUnlock(handle)
    if not user32.SetClipboardData(kind, handle):
        kernel32.GlobalFree(handle)


def is_private() -> bool:
    user32, _ = _windows()
    return any(user32.IsClipboardFormatAvailable(user32.RegisterClipboardFormatW(name))
               for name in PRIVATE)


def read() -> Clip:
    with _open() as (user32, kernel32):
        has = user32.IsClipboardFormatAvailable
        if has(TEXT):
            text = _get(user32, kernel32, TEXT).decode("utf-16-le", "replace").split("\0")[0]
            if text:
                return Clip("text", text, time=time.time())
        files = has(FILES)
        picture = has(8) or has(17)
    if files or picture:
        from PIL import ImageGrab
        found = ImageGrab.grabclipboard()
        if isinstance(found, list):
            return Clip("files", files=[Path(f) for f in found], time=time.time())
        if found is not None:
            return Clip("picture", f"{found.width} by {found.height}", time=time.time())
    return Clip("empty")


def picture():
    from PIL import ImageGrab

    _require_windows()
    found = ImageGrab.grabclipboard()
    if found is None or isinstance(found, list):
        raise ControlError("There is no picture on the clipboard.")
    return found


def write(text: str, private: bool = False) -> None:
    with _open() as (user32, kernel32):
        user32.EmptyClipboard()
        _set(user32, kernel32, TEXT, (text.replace("\r\n", "\n").replace("\n", "\r\n") + "\0")
             .encode("utf-16-le"))
        if private:
            for name in PRIVATE:
                _set(user32, kernel32, user32.RegisterClipboardFormatW(name), b"\1")


def clear() -> None:
    with _open() as (user32, _):
        user32.EmptyClipboard()


def _everything() -> list[tuple[int, bytes]]:
    out, size, kind = [], 0, 0
    with _open() as (user32, kernel32):
        while kind := user32.EnumClipboardFormats(kind):
            # These hold a handle and not plain data. Windows makes them again from the others.
            if kind in (2, 3, 9, 14) or 0x80 <= kind <= 0x8F or 0x200 <= kind <= 0x3FF:
                continue
            data = _get(user32, kernel32, kind)
            size += len(data)
            if size > MOST:
                break
            out.append((kind, data))
    return out


@contextlib.contextmanager
def borrowed(text: str | None = None):
    """Use the clipboard for pasting, then put back whatever was there: text, files or pictures."""
    before = _everything()
    if text is not None:
        write(text, private=True)
    try:
        yield
    finally:
        with _open() as (user32, kernel32):
            user32.EmptyClipboard()
            for kind, data in before:
                _set(user32, kernel32, kind, data)


class History:
    def __init__(self):
        self.items: deque[Clip] = deque(maxlen=50)
        self._seen = None

    def look(self) -> None:
        """Called every second. Reading the number costs nothing when nothing was copied."""
        number = _windows()[0].GetClipboardSequenceNumber()
        if number == self._seen:
            return
        self._seen = number
        if is_private():
            return
        clip = read()
        if clip.kind != "empty" and len(clip.text) <= LONGEST:
            self.add(clip)

    def add(self, clip: Clip) -> None:
        for old in list(self.items):
            if str(old) == str(clip):
                self.items.remove(old)
        self.items.appendleft(clip)

    def get(self, number: int) -> Clip:
        """1 is the latest copy."""
        if not 1 <= number <= len(self.items):
            raise ControlError(f"I remember {len(self.items)} copied things since I started.")
        return self.items[number - 1]

    def describe(self, about: str = "", limit: int = 10) -> str:
        words = about.lower().split()
        found = [(n, c) for n, c in enumerate(self.items, 1)
                 if all(w in str(c).lower() for w in words)][:limit]
        if not found:
            return "Nothing like that." if about else "Nothing was copied since I started."
        return "\n".join(f"{n}. {' '.join(str(c).split())[:160]}" for n, c in found)
