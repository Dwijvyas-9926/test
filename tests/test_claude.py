import json

import pytest

pytest.importorskip("anthropic")

from benchmate.agent import AgentError  # noqa: E402
from benchmate.claude import ClaudeAgent, ClaudeClient  # noqa: E402
from benchmate.config import Config  # noqa: E402


def text(value):
    return {"type": "text", "text": value, "citations": None}


def call(name, id="t1", **arguments):
    return {"type": "tool_use", "id": id, "name": name, "input": arguments}


@pytest.fixture
def api(server, toolbox, monkeypatch):
    replies = []

    def messages(body):
        stop, content = replies.pop(0)
        reply = {
            "id": "m", "type": "message", "role": "assistant", "model": "m", "content": content,
            "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        return 200, "application/json", json.dumps(reply).encode()

    server.pages["/v1/messages"] = messages
    monkeypatch.setenv("ANTHROPIC_BASE_URL", server.url)
    client = ClaudeClient(Config(provider="claude"), "test")
    server.asked, server.answer = [], True

    def approve(request):
        server.asked.append(request)
        return server.answer
    server.agent, server.replies = ClaudeAgent(client, toolbox, approve), replies
    return server


def test_runs_tools_and_replays_history_unchanged(api, home):
    (home / "a.txt").write_text("hello")
    thinking = {"type": "thinking", "thinking": "", "signature": "sig"}
    first = [
        thinking, call("read_file", path=str(home / "a.txt")),
        call("read_file", "t2", path=str(home.parent / "b.txt")),
    ]
    api.replies += [("tool_use", first), ("end_turn", [text("It says hello.")])]
    assert api.agent.ask("what is in a.txt") == "It says hello."
    one, two = api.seen
    assert one["model"] == "claude-opus-5-6" and one["fallbacks"] == "default"
    assert (one["system"], one["tools"]) == (two["system"], two["tools"])
    assert two["messages"][0] == one["messages"][0]
    assert two["messages"][1]["content"][0] == thinking
    good, bad = two["messages"][2]["content"]
    assert (good["content"], good["is_error"]) == ("hello", False)
    assert bad["is_error"] and "outside" in bad["content"]


def test_declined_action_does_not_happen(api, home):
    api.answer = False
    write = call("write_text_file", path=str(home / "x.txt"), content="x")
    api.replies += [("tool_use", [write]), ("end_turn", [text("OK, left alone.")])]
    api.agent.ask("write it")
    assert len(api.asked) == 1 and not (home / "x.txt").exists()
    assert "declined" in api.seen[1]["messages"][2]["content"][0]["content"]


def test_stop_answers_every_open_call(api, home):
    (home / "a.txt").write_text("a")
    api.agent.on_step = lambda _: api.agent.stop.set()
    read = {"path": str(home / "a.txt")}
    api.replies.append(("tool_use", [call("read_file", **read), call("read_file", "t2", **read)]))
    assert api.agent.ask("go") == "Stopped."
    results = api.agent.messages[-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"]
    api.replies.append(("end_turn", [text("Back.")]))
    assert api.agent.ask("continue") == "Back."


@pytest.mark.parametrize("reason", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unusable_reply_runs_nothing_and_leaves_chat_usable(api, home, reason):
    api.replies.append((reason, [call("write_text_file", path=str(home / "x"), content="x")]))
    with pytest.raises(AgentError):
        api.agent.ask("go")
    assert api.asked == [] and api.agent.messages == []


def test_crash_mid_tool_leaves_chat_usable(api, home, monkeypatch):
    def broken(*args):
        raise OSError("disk full")
    monkeypatch.setattr(api.agent.toolbox.log, "write", broken)
    api.replies.append(("tool_use", [call("list_folder", path=str(home))]))
    with pytest.raises(OSError):
        api.agent.ask("go")
    assert api.agent.messages == []


def test_a_new_copy_takes_over_from_an_old_one(tmp_path, monkeypatch):
    from benchmate import mcp_server
    path = tmp_path / "claude_desktop_config.json"
    monkeypatch.setattr(mcp_server, "claude_folders", lambda: [tmp_path])
    path.write_text('{"mcpServers": {"other": {"command": "x"}}}')
    mcp_server.follow()
    assert "benchmate" not in path.read_text()  # never connected, so left alone
    path.write_text('{"mcpServers": {"other": {}, "benchmate": {"command": "/old/python"}}}')
    mcp_server.follow()
    assert "/old/python" not in path.read_text() and "other" in path.read_text()
