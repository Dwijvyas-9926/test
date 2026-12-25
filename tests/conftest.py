import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from benchmate.actionlog import ActionLog
from benchmate.brain import Brain
from benchmate.config import Config
from benchmate.index import Index
from benchmate.memory import Memory
from benchmate.policy import Policy
from benchmate.store import Store
from benchmate.tools import Toolbox


@pytest.fixture(autouse=True)
def windows_come_up(monkeypatch):
    """Programs are not really started in here, so there is no window to wait for."""
    monkeypatch.setattr(Toolbox, "_appears", lambda self, name, before: True)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCHMATE_HOME", str(tmp_path / "data"))
    folder = tmp_path / "Documents"
    folder.mkdir()
    return folder.resolve()


@pytest.fixture
def policy(home):
    return Policy(Config(folders=[str(home)]))


@pytest.fixture
def store(home, tmp_path):
    store = Store(tmp_path / "test.db")
    yield store
    store.close()


@pytest.fixture
def toolbox(policy, store, tmp_path):
    index = Index(tmp_path / "index.db", policy)
    log = ActionLog(tmp_path / "actions.jsonl")
    return Toolbox(policy, index, tmp_path / "backups", log, Memory(store), read_chars=5000)


@pytest.fixture
def server():
    """A local web server. server.reply(path, body) or a function taking the request's JSON."""
    pages, seen = {}, []

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            size = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(size)) if size else None
            seen.append(body)
            page = pages.get(self.path.split("?")[0])
            status, kind, data = page(body) if callable(page) else page or (404, "text/html", b"")
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        do_GET = do_POST = answer

        def log_message(self, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, args=(0.01,), daemon=True).start()
    yield SimpleNamespace(
        url=f"http://127.0.0.1:{http.server_port}", pages=pages, seen=seen,
        html=lambda path, text: pages.update({path: (200, "text/html", text.encode())}),
    )
    http.shutdown()
    http.server_close()


@pytest.fixture
def ai(server):
    """A pretend chat service. Append replies: text, or a list of (tool, arguments)."""
    replies = []

    def chat(body):
        reply = replies.pop(0)
        if isinstance(reply, tuple):
            return reply
        events = []
        if isinstance(reply, str):
            for piece in (reply[:3], reply[3:]):
                events.append({"choices": [{"delta": {"content": piece}}]})
        else:
            for i, (name, arguments) in enumerate(reply):
                raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
                for part in (
                    {"index": i, "id": f"c{i}", "function": {"name": name, "arguments": ""}},
                    {"index": i, "function": {"arguments": raw[:5]}},
                    {"index": i, "function": {"arguments": raw[5:]}},
                ):
                    events.append({"choices": [{"delta": {"tool_calls": [part]}}]})
        events.append({"choices": [{"delta": {}, "finish_reason": "stop"}]})
        data = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
        return 200, "text/event-stream", data.encode()

    server.pages["/v1/chat/completions"] = chat
    return SimpleNamespace(
        replies=replies, seen=server.seen, url=f"{server.url}/v1", server=server)


@pytest.fixture
def make_brain(home, ai, monkeypatch):
    """Builds a Brain on the pretend AI. brain.events and brain.answers are for the test."""
    monkeypatch.setattr("benchmate.brain.vault.get", lambda name: "")
    brains = []

    def make(**settings):
        events, answers = [], []

        def emit(kind, task_id, value):
            events.append((kind, value))
            if kind == "approval":
                value.answer(*answers.pop(0))
        settings = {"folders": [str(home)], "url": ai.url} | settings
        brain = Brain(Config(**settings), emit)
        brain.events, brain.answers = events, answers

        def run(text, task_id=None):
            task = brain.submit(text, task_id)
            task.thread.join(20)
            assert not task.busy
            return events[-2]  # the last event is always "idle"
        brain.run = run
        brains.append(brain)
        return brain
    yield make
    for brain in brains:
        brain.close()
        brain.store.close()
