import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import anthropic
import pytest

from benchmate.actionlog import ActionLog
from benchmate.agent import Agent
from benchmate.config import Config
from benchmate.index import Index
from benchmate.policy import Policy
from benchmate.tools import Toolbox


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
def toolbox(policy, tmp_path):
    return Toolbox(policy, Index(tmp_path / "index.db", policy), tmp_path / "backups")


@pytest.fixture
def api(toolbox, tmp_path):
    """The real SDK talking to a local stand-in for the API that replays scripted replies."""
    replies, requests = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append(json.loads(body))
            stop, content = replies.pop(0)
            reply = json.dumps({
                "id": "msg_1", "type": "message", "role": "assistant", "model": "m",
                "content": content, "stop_reason": stop, "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = anthropic.Anthropic(
        api_key="test", base_url=f"http://127.0.0.1:{server.server_port}", max_retries=0
    )

    class Api:
        approvals = []
        answer = True
        log = tmp_path / "actions.jsonl"

    def approve(request):
        Api.approvals.append(request)
        return Api.answer

    Api.approvals = []
    Api.replies, Api.requests = replies, requests
    Api.agent = Agent(client, Config(), toolbox, ActionLog(Api.log), approve)
    yield Api
    server.shutdown()
    server.server_close()
