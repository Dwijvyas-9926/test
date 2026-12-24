"""Puts the pieces together. Shared by the window and the command line."""

from __future__ import annotations

from collections.abc import Callable

import anthropic

from .actionlog import ActionLog
from .agent import Agent
from .config import Config, data_dir
from .index import Index
from .policy import Policy
from .tools import Approval, Toolbox


def build(
    config: Config, approve: Callable[[Approval], bool], on_step: Callable[[str], None]
) -> tuple[Agent, Index]:
    home = data_dir()
    policy = Policy(config)
    index = Index(home / "index.db", policy)
    toolbox = Toolbox(policy, index, home / "backups")
    log = ActionLog(home / "actions.jsonl")
    return Agent(anthropic.Anthropic(), config, toolbox, log, approve, on_step), index
