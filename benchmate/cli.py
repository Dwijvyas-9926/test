"""The same assistant in a terminal, mainly for testing."""

from __future__ import annotations

import sys

from .brain import HELP, Brain
from .config import Config
from .tools import printable


def show(kind: str, task_id: int, value) -> None:
    if kind == "approval":
        print(f"\n{value.request.title}\n{printable(value.request.detail)}")
        value.answer(input("Type yes to approve: ").strip().lower() == "yes")
    elif kind == "choice":
        print(f"\n{value.title}")
        for number, option in enumerate(value.options, 1):
            print(f"  {number}. {printable(option.label)}  {printable(option.detail)}")
        if not value.say(input("> ").strip()):
            value.answer(False)
    elif kind in ("step", "reply", "error", "notice"):
        print(("  " if kind == "step" else "\n") + printable(value).expandtabs(32), flush=True)


def main() -> None:
    brain = Brain(Config.load(), show)
    print(f"{HELP}\n\nIndexing files...".expandtabs(32))
    print(f"{brain.index.refresh()} files searchable. Empty line to quit.")
    task_id = None
    request = " ".join(sys.argv[1:])
    while text := request or input("\n> ").strip():
        task = brain.submit(text, task_id)
        task.thread.join()
        task_id = task.id
        if request:
            break
    brain.close()


if __name__ == "__main__":
    main()
