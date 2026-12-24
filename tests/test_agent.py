import json

import pytest

from benchmate.agent import AgentError


def text(value):
    return {"type": "text", "text": value, "citations": None}


def call(name, id="t1", **arguments):
    return {"type": "tool_use", "id": id, "name": name, "input": arguments}


def test_runs_tools_and_replays_history_unchanged(api, home):
    (home / "a.txt").write_text("hello")
    thinking = {"type": "thinking", "thinking": "", "signature": "sig"}
    first = [
        thinking,
        call("read_text_file", path=str(home / "a.txt")),
        call("read_text_file", "t2", path=str(home.parent / "b.txt")),
    ]
    api.replies += [("tool_use", first), ("end_turn", [text("It says hello.")])]
    assert api.agent.ask("what is in a.txt") == "It says hello."

    one, two = api.requests
    assert one["model"] == "claude-opus-5-6" and one["fallbacks"] == "default"
    assert (one["system"], one["tools"]) == (two["system"], two["tools"])
    assert two["messages"][0] == one["messages"][0]
    assert two["messages"][1]["content"][0] == thinking
    good, bad = two["messages"][2]["content"]
    assert (good["content"], good["is_error"]) == ("hello", False)
    assert bad["is_error"] and "outside" in bad["content"]
    assert [json.loads(x)["outcome"] for x in api.log.read_text().splitlines()] == [
        "done", "refused or failed",
    ]


def test_declined_action_does_not_happen(api, home):
    api.answer = False
    api.replies += [
        ("tool_use", [call("write_text_file", path=str(home / "x.txt"), content="x")]),
        ("end_turn", [text("OK, left alone.")]),
    ]
    api.agent.ask("write it")
    assert len(api.approvals) == 1 and not (home / "x.txt").exists()
    assert "declined" in api.requests[1]["messages"][2]["content"][0]["content"]


def test_stop_answers_every_open_call(api, home, monkeypatch):
    (home / "a.txt").write_text("a")
    api.agent.on_step = lambda _: api.agent.stop.set()
    read = {"path": str(home / "a.txt")}
    api.replies.append(
        ("tool_use", [call("read_text_file", **read), call("read_text_file", "t2", **read)])
    )
    assert api.agent.ask("go") == "Stopped."
    results = api.agent.messages[-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"]
    assert "stopped" in results[1]["content"]
    api.replies.append(("end_turn", [text("Back.")]))
    assert api.agent.ask("continue") == "Back."


@pytest.mark.parametrize("reason", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unusable_reply_runs_nothing_and_leaves_chat_usable(api, home, reason):
    api.replies.append((reason, [call("write_text_file", path=str(home / "x"), content="x")]))
    with pytest.raises(AgentError):
        api.agent.ask("go")
    assert api.approvals == [] and api.agent.messages == []


def test_crash_mid_tool_leaves_chat_usable(api, home, monkeypatch):
    def broken(*args):
        raise OSError("disk full")
    monkeypatch.setattr(api.agent.log, "write", broken)
    api.replies.append(("tool_use", [call("list_folder", path=str(home))]))
    with pytest.raises(OSError):
        api.agent.ask("go")
    assert api.agent.messages == []


def test_paused_web_search_resumes(api):
    search = {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "q"}}
    api.replies += [("pause_turn", [search]), ("end_turn", [text("Found it.")])]
    assert api.agent.ask("look it up") == "Found it."
    assert api.requests[1]["messages"][-1]["role"] == "assistant"
    assert '"web_search"' in api.log.read_text()


def test_missing_key_is_explained(api, monkeypatch):
    import anthropic
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    api.agent.client = anthropic.Anthropic(base_url="http://127.0.0.1:9", max_retries=0)
    monkeypatch.setattr(api.agent.client, "api_key", None)
    with pytest.raises(AgentError):
        api.agent.ask("hi")
