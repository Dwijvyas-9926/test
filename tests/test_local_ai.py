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


@pytest.fixture
def ollama(monkeypatch):
    """A stand-in for Ollama. .says holds the lines of the download, .models what is there."""
    import http.server
    import json
    import threading

    class Server(http.server.BaseHTTPRequestHandler):
        says, models = [], []

        def reply(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.reply(json.dumps({"models": [{"name": n} for n in self.models]}).encode())

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.reply("\n".join(map(json.dumps, self.says)).encode())

        def log_message(self, *args):
            pass
    Server.says, Server.models = [], []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(local_ai, "URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(local_ai, "find_ollama", lambda: "ollama")
    yield Server
    server.shutdown()


def test_one_click_installs_it_and_shows_how_far_it_is(monkeypatch, ollama):
    made, told = [], []
    monkeypatch.setattr(local_ai, "make_model", lambda o, base, download: made.append(
        (base, download)))
    ollama.says = [{"status": "pulling manifest"}] + [
        {"status": "pulling", "digest": "a", "total": 1000, "completed": n}
        for n in range(0, 1001, 100)] + [{"status": "success"}]
    local_ai.install(lambda what, part: told.append((what, part)))
    parts = [p for w, p in told if w.startswith("Downloading")]
    assert parts == sorted(parts) and parts[-1] == 1 and len(parts) > 8
    assert made == [(local_ai.what_fits()[0], False)]


@pytest.mark.parametrize("says", [
    [{"error": "no space left on device"}],
    [{"status": "pulling", "digest": "a", "total": 9, "completed": 3}]])  # it ends in the middle
def test_a_failed_download_says_so_and_makes_nothing(monkeypatch, ollama, says):
    monkeypatch.setattr(local_ai, "make_model", lambda *a, **k: pytest.fail("made a model"))
    ollama.says = says
    with pytest.raises(local_ai.NotInstalled, match="no space left|too early"):
        local_ai.install(lambda what, part: None)


def test_ready_means_that_the_model_is_there(ollama):
    assert not local_ai.is_ready()  # Ollama runs, and has nothing for Benchmate
    ollama.models = ["qwen3.5:4b", "benchmate:latest"]
    assert local_ai.is_ready()


def test_no_winget_and_no_ollama(monkeypatch):
    def run(*args, **options):
        raise FileNotFoundError
    monkeypatch.setattr(local_ai, "find_ollama", lambda: None)
    monkeypatch.setattr(local_ai.subprocess, "run", run)
    with pytest.raises(local_ai.NotInstalled, match=r"ollama\.com"):
        local_ai.install(lambda what, part: None)
