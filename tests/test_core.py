"""The core: what is written down, what is checked, what is locked, and what may be claimed."""

import os
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time

import pytest

from benchmate import stopping
from benchmate.core import answer, facts, runtime
from benchmate.core.answer import Step
from benchmate.core.contracts import CONTRACTS, UNCHECKED, NoContract, Risk, Status, contract
from benchmate.core.runtime import Runtime, TimedOut
from benchmate.core.tasks import ENDS, NEXT, Ledger, State, WrongState
from benchmate.store import Store
from benchmate.tools import Plan, Tool


@pytest.fixture
def ledger(store):
    return Ledger(store)


@pytest.fixture
def desk(make_brain):
    return make_brain()


# Contracts

def test_every_tool_has_a_contract(desk):
    assert set(desk.toolbox.tools) <= set(CONTRACTS)
    with pytest.raises(NoContract):
        contract("something_new")


def test_what_nobody_checks_is_listed_and_gets_no_longer():
    """Add a check instead of raising this number."""
    assert len(UNCHECKED) <= 20, sorted(UNCHECKED)
    assert not {"move_files", "recycle_files", "make_folder", "write_text_file", "edit_file",
                "download_file", "write_document"} & UNCHECKED


def test_only_what_looks_is_tried_again():
    for name, about in CONTRACTS.items():
        assert 0 < about.seconds <= 6 * 3600, name
        assert about.risk is Risk.LOOKS or about.attempts == 1, name


# Facts

def test_facts_are_looked_up_on_the_disk(tmp_path):
    file = tmp_path / "a.txt"
    right, wrong = facts.look([facts.there(file), facts.gone(file)])
    assert len(right) == len(wrong) == 1
    file.write_text("hello")
    assert not facts.look([facts.there(file), facts.holds(file, b"hello")])[1]
    assert facts.look([facts.gone(file)])[1]
    before = facts.other_than_now(file)
    assert facts.look([before])[1]
    file.write_text("something else")
    assert not facts.look([before])[1]
    broken = tmp_path / "a.pdf"
    broken.write_text("no pdf")
    assert facts.look([facts.opens_well(broken)])[1]


# The ledger

def test_a_task_moves_only_along_its_states(ledger):
    task = ledger.new("tidy up")
    assert ledger.state(task) is State.CREATED
    with pytest.raises(WrongState):
        ledger.move(task, State.VERIFYING)
    ledger.move(task, State.RUNNING)
    ledger.move(task, State.PAUSED)
    ledger.move(task, State.RUNNING)
    ledger.end(task, State.COMPLETED, "Done.")
    assert not ledger.move(task, State.RUNNING)  # over is over
    assert ledger.state(task) is State.COMPLETED
    assert set(NEXT) | ENDS == set(State)


def test_a_step_is_written_down_before_it_happens(toolbox, ledger, tmp_path):
    toolbox.ledger, seen = ledger, []
    toolbox.tools["write_text_file"] = Tool("write_text_file", "", {}, [], lambda: Plan(
        lambda: seen.extend(ledger.steps(task)) or "Saved it."))
    task = ledger.new("write")
    ledger.move(task, State.RUNNING)
    with ledger.working_on(task):
        toolbox.execute("write_text_file", {}, lambda request: True)
    assert [s["status"] for s in seen] == ["running"]
    assert ledger.steps(task)[0]["status"] != "running"


CRASH = """
    import os, sys
    from pathlib import Path
    from benchmate.core import facts
    from benchmate.core.contracts import Status, contract
    from benchmate.core.tasks import Ledger, State
    from benchmate.store import Store
    home, at = Path(sys.argv[1]), int(sys.argv[2])
    ledger, count = Ledger(Store(home / "x.db")), 0

    def point():
        global count
        count += 1
        if count > at:
            os._exit(9)  # like a power cut: nothing is cleaned up
    task = ledger.new("make three files")
    point()
    ledger.move(task, State.RUNNING)
    with ledger.working_on(task):
        for name in "abc":
            path = home / f"{name}.txt"
            step = ledger.begin("write_text_file", contract("write_text_file"),
                                {"path": str(path)}, [facts.there(path)])
            point()
            path.write_text(name)
            point()
            ledger.finish(step, Status.VERIFIED, "Saved.", [f"{path.name} is there"])
            point()
"""


@pytest.mark.parametrize("points", [(0, 1, 2, 3, 4), (5, 6, 7, 8, 9)])
def test_after_a_crash_at_any_point_it_is_known_what_was_done(tmp_path, points):
    script = tmp_path / "crash.py"
    script.write_text(textwrap.dedent(CRASH))
    for at in points:
        home = tmp_path / str(at)
        home.mkdir()
        done = subprocess.run([sys.executable, script, home, str(at)], timeout=30,
                              env=os.environ | {"PYTHONPATH": os.getcwd()})
        assert done.returncode == 9
        store = Store(home / "x.db")
        ledger = Ledger(store)
        (task,) = ledger.recover()
        there = {p.stem for p in home.glob("?.txt")}
        verified = {s["input"]["path"][-5] for s in task["steps"] if s["status"] == "verified"}
        assert verified == there, at  # no more and no less than what is on the disk
        assert ledger.state(task["id"]) is (State.PARTLY if there else State.FAILED)
        assert not ledger.recover()  # told once
        store.close()


def test_the_tasks_of_a_program_that_still_runs_are_left_alone(ledger):
    task = ledger.new("something")
    assert not ledger.recover() and ledger.state(task) is State.CREATED


def test_an_older_database_gets_the_new_tables(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as old:
        old.execute("CREATE TABLE history(id INTEGER PRIMARY KEY, request TEXT, reply TEXT, "
                    "time REAL)")
        old.execute("INSERT INTO history(request, reply, time) VALUES ('a', 'b', 1)")
    old.close()
    store = Store(path)
    assert store.rows("SELECT request FROM history") == [("a",)]
    assert Ledger(store).new("works") == 1
    store.close()


def test_a_forgotten_task_leaves_nothing(ledger, store, tmp_path):
    task = ledger.new("secret")
    (tmp_path / "a").write_text("a")
    with ledger.working_on(task):
        ledger.begin("open_path", contract("open_path"), {"path": "a"}, [])
        ledger.made(tmp_path / "a")
    ledger.forget(task=task)
    for table in ("task", "step", "event", "artifact"):
        assert not store.rows(f"SELECT * FROM {table}")


# The runtime

def test_a_hanging_step_is_left_behind():
    run, go, stop = Runtime(), threading.Event(), threading.Event()
    began = time.monotonic()
    with pytest.raises(TimedOut):
        run.run("hangs", lambda: go.wait(20), 0.1, ["screen"])
    assert time.monotonic() - began < 1 and run.behind
    assert run.locks.held() == ["screen"]  # it may still move the mouse
    threading.Timer(0.1, stop.set).start()
    began = time.monotonic()
    with stopping.by(stop), pytest.raises(stopping.Stopped):
        run.run("hangs too", lambda: go.wait(20), 60)
    assert time.monotonic() - began < 0.9
    go.set()
    until = time.monotonic() + 2
    while (run.behind or run.locks.held()) and time.monotonic() < until:
        time.sleep(0.01)
    assert not run.behind and not run.locks.held()


def test_the_time_of_a_question_does_not_count():
    def asks():
        with runtime.waiting():
            time.sleep(0.4)
        return "yes"
    assert Runtime().run("asks", asks, 0.2) == "yes"


def test_only_one_task_has_the_screen():
    run, order, told = Runtime(), [], []

    def task(name):
        with run.working_for(name):
            run.run(name, lambda: (order.append(f"{name} in"), time.sleep(0.1),
                                   order.append(f"{name} out")), 5, ["screen"], told.append)
    both = [threading.Thread(target=task, args=(n,)) for n in "ab"]
    for thread in both:
        thread.start()
    for thread in both:
        thread.join(5)
    assert [o.split()[1] for o in order] == ["in", "out", "in", "out"] and told == ["screen"]


# Claims

def acted(tool, status=Status.VERIFIED, **given):
    return Step(tool, given, status)


@pytest.mark.parametrize("said, asked, steps", [
    ("I deleted the old results.", "delete my old results", []),
    ("I've sent it to Ravi.", "send it to Ravi", [acted("search_files")]),
    ("Done.", "make a folder", []),
    ("The files were moved.", "move the files", [acted("move_files", Status.FAILED)]),
    ("I have ordered the motors.", "order the motors", [acted("web_search")]),
    ("I deleted it.", "delete it", [acted("recycle_files", Status.DECLINED)]),
])
def test_claims_that_nothing_stands_for(said, asked, steps):
    assert answer.false_claim(said, asked, steps)
    assert answer.honest(asked, said, steps) != said


@pytest.mark.parametrize("said, asked, steps", [
    ("I moved the files.", "move the files", [acted("move_files")]),
    ("All three are fine.", "which idea is best", []),
    ("I did not delete anything.", "delete it", [acted("recycle_files", Status.DECLINED)]),
    ("Do you want it deleted?", "delete it", []),
    ("Once it is sent, Ravi can reply.", "how does mail work", []),
    ("The transistor was invented in 1947.", "when was it made", []),
])
def test_what_is_true_is_left_alone(said, asked, steps):
    assert not answer.false_claim(said, asked, steps)


def test_a_failed_check_is_a_failure(toolbox, ledger, home):
    """The tool says it worked, but the disk says no."""
    toolbox.ledger = ledger
    toolbox.tools["make_folder"] = Tool(
        "make_folder", "", {}, [], lambda: Plan(lambda: "Made it.",
                                                expect=[facts.folder(home / "never")]))
    task = ledger.new("make a folder")
    with ledger.working_on(task):
        result = toolbox.execute("make_folder", {}, lambda request: True)
    assert not result.ok and "never" in result.text
    assert ledger.steps(task)[0]["status"] == "failed"


# After a restart

def test_continue_after_a_crash_does_not_repeat_what_is_done(desk, ai):
    seen, emit = [], desk.emit
    desk.emit = lambda kind, task, data: (seen.append((kind, data)), emit(kind, task, data))
    desk.ledger.recover = lambda: [{
        "id": 1, "request": "make a folder x and write the plan", "created": time.time(),
        "steps": [{"risk": "changes", "evidence": ["the folder x is there"]}]}]
    desk.pick_up()
    assert "the folder x is there" in seen[-1][1] and "continue" in seen[-1][1]
    ai.replies.append("Nothing more to do.")
    desk.run("which of my three ideas is the best one")  # not about it
    assert "begun already" not in str(ai.seen[-1]["messages"][-1])
    ai.replies.append("The plan is what is left.")
    desk.run("continue")
    assert "the folder x is there" in str(ai.seen[-1]["messages"][-1]["content"])


def test_a_program_that_was_closed_properly_says_nothing(desk):
    seen = []
    desk.emit = lambda kind, task, data: seen.append(kind)
    desk.pick_up()
    assert seen == []


def test_files_that_were_made_can_be_shown(desk, home):
    assert "no files" in desk.files_made()
    desk.run("make a Word document called plan")
    assert "plan.docx" in desk.files_made()

