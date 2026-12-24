import subprocess
from pathlib import Path

import pytest

from benchmate import local_ai


@pytest.mark.parametrize("shown, changed", [
    ("num_ctx    16384", True), ("num_ctx    16384\nnum_batch    128", False),
])
def test_an_older_model_is_changed_without_a_download(monkeypatch, shown, changed):
    ran, recipes = [], []

    def run(command, **options):
        ran.append(command[1])
        if command[1] == "create":
            recipes.append(Path(command[-1]).read_text())
        out = {"list": "benchmate:latest  abc  3.4 GB", "show": shown}.get(command[1], "")
        return subprocess.CompletedProcess(command, 0, stdout=out)
    monkeypatch.setattr(local_ai, "find_ollama", lambda: "ollama")
    monkeypatch.setattr(local_ai, "start", lambda ollama: None)
    monkeypatch.setattr(local_ai.subprocess, "run", run)
    local_ai.main()
    assert "pull" not in ran and ("create" in ran) == changed
    if changed:
        assert "FROM benchmate\n" in recipes[0] and "num_batch 128" in recipes[0]
