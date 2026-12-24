"""The same assistant in a terminal, mainly for testing."""

from __future__ import annotations

from .agent import AgentError
from .app import build
from .config import Config
from .tools import Approval, printable


def approve(request: Approval) -> bool:
    print(f"\n{request.title}\n{printable(request.detail)}")
    return input("Type yes to approve: ").strip().lower() == "yes"


def main() -> None:
    agent, index = build(Config.load(), approve, lambda step: print(f"  {printable(step)}"))
    print("Indexing files...")
    print(f"{index.refresh()} files indexed. Empty line to quit, 'new' for a new chat.")
    while text := input("\n> ").strip():
        if text == "new":
            agent.reset()
            continue
        try:
            print(f"\n{agent.ask(text)}")
        except AgentError as error:
            print(f"\n{error}")


if __name__ == "__main__":
    main()
