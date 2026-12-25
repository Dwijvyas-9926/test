"""Every request as a task on the disk: its state, its steps, what came of them and what was
checked. What is not written down is lost with the next crash, so it is written down first."""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from collections.abc import Callable
from contextvars import ContextVar
from enum import Enum
from pathlib import Path

import psutil

from ..store import Store
from .contracts import Contract, Risk, Status
from .facts import Fact, look

BORN = psutil.Process().create_time()
KEPT = 90 * 86400  # seconds
LONG = 400  # characters of one input or result


class State(str, Enum):
    CREATED = "created"
    PLANNING = "planning"
    READY = "ready"
    RUNNING = "running"
    WAITING = "waiting_for_approval"
    PAUSED = "paused"
    BLOCKED = "blocked"  # by a crash, or by something only the user can give
    VERIFYING = "verifying"
    COMPLETED = "completed"
    PARTLY = "partially_completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def over(self) -> bool:
        return self in ENDS


ENDS = {State.COMPLETED, State.PARTLY, State.FAILED, State.CANCELLED}
_WORK = {State.RUNNING, State.WAITING, State.PAUSED, State.BLOCKED, State.VERIFYING}
NEXT = {
    State.CREATED: {State.PLANNING, State.READY, State.RUNNING},
    State.PLANNING: {State.READY, State.RUNNING, State.WAITING, State.PAUSED, State.BLOCKED},
    State.READY: {State.RUNNING, State.PAUSED, State.BLOCKED},
    State.RUNNING: _WORK - {State.RUNNING},
    State.WAITING: _WORK - {State.WAITING},
    State.PAUSED: {State.READY, State.RUNNING, State.WAITING, State.BLOCKED},
    State.BLOCKED: {State.READY, State.RUNNING},
    State.VERIFYING: {State.RUNNING, State.WAITING, State.BLOCKED},
}  # and from each of them to any end


class WrongState(RuntimeError):
    pass


_now: ContextVar[int] = ContextVar("task", default=0)


def current() -> int:
    """The task on the disk that this code works for, or 0."""
    return _now.get()


class Ledger:
    def __init__(self, store: Store, changed: Callable[[int], None] = lambda task: None):
        self.store, self.changed = store, changed
        self._lock = threading.RLock()

    # Tasks

    def new(self, request: str, kind: str = "request") -> int:
        task = self.store.run(
            "INSERT INTO task(request, kind, state, created, process, born) VALUES (?,?,?,?,?,?)",
            request[:2000], kind, State.CREATED.value, time.time(), os.getpid(), BORN)
        self.note(task, "created", request[:LONG])
        return task

    @contextlib.contextmanager
    def working_on(self, task: int):
        token = _now.set(task)
        try:
            yield
        finally:
            _now.reset(token)

    def state(self, task: int) -> State | None:
        row = self.store.rows("SELECT state FROM task WHERE id=?", task)
        return State(row[0][0]) if row else None

    def move(self, task: int, state: State, why: str = "") -> bool:
        """To the next state. False if the task is over already, an error if it makes no sense."""
        with self._lock:
            now = self.state(task)
            if now is None or now.over or now is state:
                return now is state
            if not state.over and state not in NEXT[now]:
                raise WrongState(f"a task that is {now.value} cannot become {state.value}")
            at = time.time()
            self.store.run(
                "UPDATE task SET state=?, started=COALESCE(started, ?), ended=? WHERE id=?",
                state.value, at if state is not State.CANCELLED else None,
                at if state.over else None, task)
            self.note(task, state.value, why)
        return True

    def end(self, task: int, state: State, answer: str) -> None:
        self.store.run("UPDATE task SET answer=? WHERE id=?", answer[:4000], task)
        self.move(task, state)

    def plan(self, task: int, steps: list[str]) -> None:
        self.store.run("UPDATE task SET plan=? WHERE id=?", json.dumps(steps), task)
        self.note(task, "planned", "; ".join(steps)[:LONG])

    def prefer(self, task: int, priority: int) -> None:
        self.store.run("UPDATE task SET priority=? WHERE id=?", priority, task)
        self.note(task, "priority", str(priority))

    def note(self, task: int, kind: str, detail: str = "", step: int | None = None) -> None:
        """Only ever added to: what happened, in order."""
        if task:
            self.store.run("INSERT INTO event(task, step, at, kind, detail) VALUES (?,?,?,?,?)",
                           task, step, time.time(), kind, detail[:LONG])
            with contextlib.suppress(Exception):  # the window is not worth a broken task
                self.changed(task)

    # Steps

    def begin(self, tool: str, about: Contract, given, expects: list[Fact]) -> int:
        """Written down before anything happens. Returns 0 outside of a task."""
        task = current()
        if not task:
            return 0
        step = self.store.run(
            "INSERT INTO step(task, tool, capability, risk, input, expects, status, started) "
            "VALUES (?,?,?,?,?,?,?,?)", task, tool, about.name, about.risk.value,
            json.dumps(_short(given), ensure_ascii=False, default=str),
            json.dumps([f.model_dump() for f in expects]), "running", time.time())
        self.note(task, "step", about.name, step)
        return step

    def again(self, step: int, problem: str) -> None:
        if step:
            self.store.run("UPDATE step SET attempts=attempts+1 WHERE id=?", step)
            self.note(current(), "again", problem, step)

    def finish(self, step: int, status: Status, result: str, evidence: list[str],
               error: str = "") -> None:
        if not step:
            return
        self.store.run(
            "UPDATE step SET status=?, result=?, evidence=?, error=?, ended=? WHERE id=?",
            status.value, result[:LONG], json.dumps(evidence[:20], ensure_ascii=False),
            error[:LONG], time.time(), step)
        self.note(current(), status.value, error or "; ".join(evidence), step)

    def made(self, path: Path, step: int = 0) -> None:
        """A file that came out of this task."""
        if task := current():
            with contextlib.suppress(OSError):
                self.store.run(
                    "INSERT INTO artifact(task, step, path, size, at) VALUES (?,?,?,?,?)",
                    task, step or None, str(path), path.stat().st_size, time.time())

    def steps(self, task: int) -> list[dict]:
        names = ("id", "tool", "capability", "risk", "input", "expects", "status", "attempts",
                 "started", "ended", "result", "evidence", "error")
        rows = [dict(zip(names, row, strict=True)) for row in self.store.rows(
            f"SELECT {', '.join(names)} FROM step WHERE task=? ORDER BY id", task)]
        for row in rows:
            for key in ("input", "expects", "evidence"):
                row[key] = json.loads(row[key] or "[]")
        return rows

    def artifacts(self, task: int) -> list[str]:
        return list(dict.fromkeys(p for (p,) in self.store.rows(
            "SELECT path FROM artifact WHERE task=? ORDER BY id", task)))

    def tasks(self, count: int = 30, only: str = "") -> list[dict]:
        names = ("id", "request", "kind", "state", "created", "started", "ended", "answer", "plan",
                 "priority")
        where = f"WHERE {only} " if only else ""
        rows = [dict(zip(names, row, strict=True)) for row in self.store.rows(
            f"SELECT {', '.join(names)} FROM task {where}ORDER BY id DESC LIMIT ?", count)]
        for row in rows:
            row["plan"] = json.loads(row["plan"] or "[]")
        return rows

    # Cleaning up

    def recover(self) -> list[dict]:
        """After a start: tasks that a crash or a shutdown ended. A step that was running is looked
        up on the disk. Nothing runs again by itself."""
        found = []
        ends = ",".join(f"'{s.value}'" for s in ENDS)
        for task in self.tasks(50, f"state NOT IN ({ends})"):
            process, born = self.store.rows("SELECT process, born FROM task WHERE id=?",
                                            task["id"])[0]
            if process == os.getpid() or _alive(process, born):
                continue  # the tool server for other AI programs has tasks of its own
            with self.working_on(task["id"]):
                for step in self.steps(task["id"]):
                    if step["status"] != "running":
                        continue
                    facts = [Fact(**f) for f in step["expects"]]
                    right, wrong = look(facts)
                    if facts and not wrong:
                        self.finish(step["id"], Status.VERIFIED, "Found after a restart.", right)
                    elif facts and not right:
                        self.finish(step["id"], Status.FAILED, "", [],
                                    "Benchmate was closed before it was done.")
                    else:
                        self.finish(step["id"], Status.UNVERIFIED if not facts else Status.PARTLY,
                                    "", right, "Benchmate was closed in the middle of it.")
                steps = self.steps(task["id"])
                real = [s for s in steps if s["risk"] != Risk.LOOKS.value]
                done = [s for s in real if Status(s["status"]) is Status.VERIFIED]
                self.end(task["id"], State.PARTLY if done else State.FAILED,
                         "Benchmate was closed before this was finished.")
            found.append(task | {"steps": steps, "done": len(done)})
        return found

    def forget(self, before: float | None = None, task: int = 0) -> None:
        """Old ones, or one that the user wants gone."""
        rows = [(task,)] if task else self.store.rows(
            "SELECT id FROM task WHERE created < ?", before or time.time() - KEPT)
        for (number,) in rows:
            for table in ("step", "event", "artifact"):
                self.store.run(f"DELETE FROM {table} WHERE task=?", number)
            self.store.run("DELETE FROM task WHERE id=?", number)


def _alive(process: int, born: float) -> bool:
    """Whether the program that started a task still runs. Windows gives numbers out again."""
    try:
        return abs(psutil.Process(process).create_time() - (born or 0)) < 1
    except psutil.Error:
        return False


def _short(value):
    if isinstance(value, dict):
        return {k: _short(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_short(v) for v in value[:20]]
    if isinstance(value, str) and len(value) > LONG:
        return f"{value[:LONG]}... ({len(value)} characters)"
    return value
