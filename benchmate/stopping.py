"""Stop means now, not after this step.

The task that is running carries a signal. Everything that waits, waits for that signal too, and
everything that acts looks at it first. So a click on Stop ends a task in the middle of a step.
"""

from __future__ import annotations

import contextlib
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextvars import ContextVar, copy_context
from pathlib import Path

import psutil

_signal: ContextVar[threading.Event | None] = ContextVar("stop", default=None)
LOOK = 0.04  # seconds between two looks at the signal
PIECE = 8 * 2**20


class Stopped(BaseException):
    """Not an Exception, like KeyboardInterrupt: code that copes with everyday problems, such as a
    button that disappeared, must not swallow this and carry on."""

    def __init__(self, text: str = "Stopped."):
        super().__init__(text)


@contextlib.contextmanager
def by(signal: threading.Event | None) -> Iterator[None]:
    """What runs in here, on this thread, ends when the signal is set."""
    token = _signal.set(signal)
    try:
        yield
    finally:
        _signal.reset(token)


def signal() -> threading.Event | None:
    return _signal.get()


def asked() -> bool:
    return bool((now := _signal.get()) and now.is_set())


def check() -> None:
    if asked():
        raise Stopped


def sleep(seconds: float) -> None:
    now = _signal.get()
    if now is None:
        time.sleep(seconds)
    elif now.wait(seconds):
        raise Stopped


def unless(job: Callable, *given, most: float = 0):
    """The result of something that only looks or waits, like a website that is slow to answer.
    On Stop it is left behind, and after `most` seconds too, with a TimeoutError. Not for anything
    that changes something."""
    if _signal.get() is None and not most:
        return job(*given)
    check()
    end = time.monotonic() + (most or 86400)
    box, done, context = {}, threading.Event(), copy_context()

    def work():
        try:
            box["out"] = context.run(job, *given)
        except BaseException as error:
            box["error"] = error
        done.set()
    threading.Thread(target=work, daemon=True, name="unless-stopped").start()
    while not done.wait(LOOK):
        check()
        if time.monotonic() > end:
            raise TimeoutError(f"no answer in {most:.0f} seconds")
    if "error" in box:
        raise box["error"]
    return box["out"]


def run(command: list[str], timeout: float, **options) -> subprocess.CompletedProcess:
    """subprocess.run with its output, but Stop ends the program and all it has started."""
    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)
    end = time.monotonic() + timeout
    while True:
        try:
            out, problems = process.communicate(timeout=LOOK)
            return subprocess.CompletedProcess(command, process.returncode, out, problems)
        except subprocess.TimeoutExpired:
            if asked() or time.monotonic() > end:
                finish(process)
                check()
                raise subprocess.TimeoutExpired(command, timeout) from None


def finish(process: subprocess.Popen) -> None:
    with contextlib.suppress(psutil.Error):
        for child in psutil.Process(process.pid).children(recursive=True):
            with contextlib.suppress(psutil.Error):
                child.kill()
    with contextlib.suppress(OSError):
        process.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.communicate(timeout=5)


def copy(source, target, *, follow_symlinks: bool = True) -> str:
    """shutil.copy2 in pieces. Half a file is never left behind."""
    source, target = Path(source), Path(target)
    if target.is_dir():
        target = target / source.name
    check()
    try:
        with source.open("rb") as old, target.open("wb") as new:
            while piece := old.read(PIECE):
                new.write(piece)
                check()
    except Stopped:
        target.unlink(missing_ok=True)
        raise
    shutil.copystat(source, target)
    return str(target)
