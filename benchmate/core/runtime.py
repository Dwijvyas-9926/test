"""Carries a step out within limits: of time, of what only one task may use, and until Stop.

A step runs on a thread of its own. If it does not end when it should, it is left behind: the task
goes on without it, its signal to stop stays set, and what it was using stays taken until it is
really over.
"""

from __future__ import annotations

import contextlib
import itertools
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextvars import ContextVar, copy_context

from .. import stopping

LOOK = 0.02
GRACE = 0.2  # seconds a step gets to end by itself after Stop
_clock: ContextVar[_Clock | None] = ContextVar("clock", default=None)
_owner: ContextVar[object] = ContextVar("owner", default=None)
_step: ContextVar[str] = ContextVar("step", default="")


def in_a_step() -> bool:
    """Whether a tool is running this code, which then has its own check."""
    return _step.get() not in ("", "request")


class TimedOut(Exception):
    """It took longer than its contract allows."""


class _Signal(threading.Event):
    """To stop one step. It also counts as given as soon as the task around it is stopped, so there
    is no moment in which one more step could begin."""

    def __init__(self, around: threading.Event | None):
        super().__init__()
        self.around = around

    def is_set(self) -> bool:
        if not super().is_set() and self.around and self.around.is_set():
            self.set()  # for good, whatever the task does later
        return super().is_set()

    def wait(self, timeout: float | None = None) -> bool:
        end = None if timeout is None else time.monotonic() + timeout
        while not self.is_set():
            left = LOOK if end is None else min(LOOK, end - time.monotonic())
            if left <= 0:
                return False
            super().wait(left)
        return True


class _Clock:
    """Runs only while the step works, not while the user thinks about a question."""

    def __init__(self, seconds: float, outer: _Clock | None):
        self.seconds, self.outer = seconds, outer
        self._since, self._used, self._waits = time.monotonic(), 0.0, 0
        self._lock = threading.Lock()

    def wait(self, on: bool) -> None:
        with self._lock:
            now = time.monotonic()
            if on:
                self._waits += 1
                if self._waits == 1:
                    self._used += now - self._since
            else:
                self._waits -= 1
                if not self._waits:
                    self._since = now
        if self.outer:
            self.outer.wait(on)

    def over(self) -> bool:
        with self._lock:
            running = 0 if self._waits else time.monotonic() - self._since
            return self._used + running > self.seconds


@contextlib.contextmanager
def waiting() -> Iterator[None]:
    """Around a question to the user, or a wait for another task: this time does not count."""
    clock = _clock.get()
    if clock:
        clock.wait(True)
    try:
        yield
    finally:
        if clock:
            clock.wait(False)


class Locks:
    """What only one task at a time may use, such as the screen or one file."""

    def __init__(self):
        self._held: dict[str, tuple[object, int]] = {}
        self._changed = threading.Condition()

    def _free(self, names: list[str], owner: object) -> bool:
        return all(n not in self._held or self._held[n][0] == owner for n in names)

    def take(self, names: list[str], owner: object,
             told: Callable[[str], None] = lambda name: None) -> None:
        """All of them at once, so that two tasks never wait for each other."""
        if not names:
            return
        with self._changed:
            if not self._free(names, owner):
                told(next(n for n in names if n in self._held and self._held[n][0] != owner))
                with waiting():
                    while not self._changed.wait_for(
                            lambda: self._free(names, owner), stopping.LOOK):
                        stopping.check()
            for name in names:
                self._held[name] = (owner, self._held.get(name, (owner, 0))[1] + 1)

    def give(self, names: list[str], owner: object) -> None:
        with self._changed:
            for name in names:
                holder, times = self._held.get(name, (None, 0))
                if holder != owner:
                    continue
                if times > 1:
                    self._held[name] = (owner, times - 1)
                else:
                    del self._held[name]
            self._changed.notify_all()

    def orphan(self, names: list[str], owner: object) -> object:
        """They stay taken by a step that was left behind, and no longer by its task."""
        ghost = object()
        with self._changed:
            for name in names:
                if self._held.get(name, (None, 0))[0] == owner:
                    self._held[name] = (ghost, 1)
        return ghost

    def held(self) -> list[str]:
        with self._changed:
            return list(self._held)


class Runtime:
    def __init__(self):
        self.locks = Locks()
        self.behind: dict[int, str] = {}  # steps that were given up and still run
        self._numbers = itertools.count(1)
        self._lock = threading.Lock()

    @contextlib.contextmanager
    def working_for(self, owner: object) -> Iterator[None]:
        """Whose steps these are. A task may use what it holds already."""
        token = _owner.set(owner)
        try:
            yield
        finally:
            _owner.reset(token)

    def run(self, name: str, job: Callable[[], object], seconds: float,
            needs: Iterable[str] = (), told: Callable[[str], None] = lambda name: None):
        """The result of the job. Stopped on Stop, TimedOut if it takes too long."""
        names, owner = sorted(set(needs)), _owner.get() or threading.get_ident()
        stopping.check()
        self.locks.take(names, owner, told)
        box: dict = {}
        over, done = _Signal(stopping.signal()), threading.Event()
        clock, number = _Clock(seconds, _clock.get()), next(self._numbers)
        holder = [owner]
        context = copy_context()

        def inside():
            _clock.set(clock)
            _step.set(name)
            with stopping.by(over):
                box["result"] = job()

        def work():
            try:
                context.run(inside)
            except BaseException as error:
                box["error"] = error
            with self._lock:
                self.locks.give(names, holder[0])
                self.behind.pop(number, None)
                done.set()
        threading.Thread(target=work, daemon=True, name=f"step {name}").start()
        while not done.wait(LOOK):
            late = clock.over()
            if not late and not stopping.asked():
                continue
            over.set()
            if done.wait(GRACE):
                break
            with self._lock:
                if done.is_set():
                    break
                holder[0] = self.locks.orphan(names, owner)
                self.behind[number] = name
            if late:
                raise TimedOut(f"gave no answer within {seconds:.0f} seconds")
            raise stopping.Stopped
        error = box.get("error")
        if isinstance(error, stopping.Stopped) and not stopping.asked():
            raise TimedOut(f"gave no answer within {seconds:.0f} seconds") from error
        if error:
            raise error
        return box.get("result")
