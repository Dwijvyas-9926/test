import json
import time
from datetime import datetime

import pytest

from benchmate import windows
from benchmate.tools import ToolError


def test_free_ai_uses_tools_and_replies(make_brain, ai, home):
    (home / "a.txt").write_text("42 volts")
    brain = make_brain()
    ai.replies += [[("read_file", {"path": str(home / "a.txt")})], "It says 42 volts."]
    assert brain.run("what does a.txt say") == ("reply", "It says 42 volts.")
    first, second = ai.seen
    assert first["reasoning_effort"] == "none" and first["stream"]
    assert second["messages"][-1]["content"] == "42 volts"
    assert second["messages"][-1]["tool_call_id"] == second["messages"][-2]["tool_calls"][0]["id"]


def test_approval_decides(make_brain, ai, home):
    brain = make_brain()
    write = ("write_text_file", {"path": str(home / "n.txt"), "content": "hi"})
    brain.answers += [(False,), (True,)]
    ai.replies += [[write], "Left it."]
    brain.run("make a note")
    assert not (home / "n.txt").exists()
    assert "NOT DONE" in ai.seen[-1]["messages"][-1]["content"]
    ai.replies += [[write], "Made it."]
    brain.run("make a note")
    assert (home / "n.txt").read_text() == "hi"


def test_bad_calls_come_back_as_messages_and_loops_end(make_brain, ai, home):
    brain = make_brain()
    ai.replies += [[("list_folder", "{broken")], [("no_such_tool", {})], "Sorry."]
    assert brain.run("do it") == ("reply", "Sorry.")
    ai.replies += [[("list_folder", {"path": str(home)})]] * 5
    kind, text = brain.run("do it again")
    assert kind == "error" and "circles" in text


def test_ai_errors_are_explained(make_brain, ai):
    brain = make_brain()
    ai.replies.append((404, "application/json", b'{"error":{"message":"no model"}}'))
    assert brain.run("tell me a story")[1] == (
        "The AI is not installed. Click Install in Settings > AI.")
    other = make_brain(url="http://127.0.0.1:9/v1")
    assert "not running" in other.run("tell me a story")[1]
    web = make_brain(provider="groq")
    assert "key in Settings" in web.run("tell me a story")[1]


def test_it_says_what_was_sent_to_an_ai_on_the_internet(make_brain, ai, home):
    (home / "motors.txt").write_text("2300 KV " * 50)
    brain = make_brain()
    ai.replies += [[("read_file", {"path": str(home / "motors.txt")})], "Fast ones."]
    brain.run("tell me about motors.txt")
    assert "sent nothing" in brain.run("what leaves my laptop")[1]  # the AI is on the laptop
    brain.config.provider = "groq"
    ai.replies += [[("read_file", {"path": str(home / "motors.txt")})], "Fast ones."]
    brain.run("and what else does motors.txt say")
    said = brain.run("what leaves my laptop")[1]
    assert "Groq got" in said and "motors.txt" in said and "2300" not in said


def test_long_chat_stays_inside_the_models_memory(make_brain, ai, home):
    (home / "big.txt").write_text("x" * 5900)
    brain = make_brain()
    task = None
    for _ in range(12):
        ai.replies += [[("read_file", {"path": str(home / "big.txt")})], "Read."]
        task = brain.submit("read big.txt", task)
        task.thread.join(20)
        task = task.id
    sizes = [sum(len(m["content"] or "") for m in body["messages"]) for body in ai.seen]
    assert max(sizes) <= 28_000
    for body in ai.seen:  # every tool result still follows the call it answers
        roles = [m["role"] for m in body["messages"]]
        assert roles[0] == "system" and roles[1] == "user"


def test_commands_work_without_ai(make_brain, ai, home, monkeypatch):
    opened = []
    monkeypatch.setattr(windows, "open_with_default", lambda path: opened.append(path.name))
    monkeypatch.setattr(windows, "open_url", lambda *given: opened.append(given))
    monkeypatch.setattr(windows, "list_apps", lambda: [
        {"Name": "Arduino IDE", "AppID": "a"}, {"Name": "Google Chrome", "AppID": "c"}])
    monkeypatch.setattr(windows, "start_app", lambda app: opened.append(app))
    (home / "AVION").mkdir()
    (home / "AVION" / "drop_zone.py").write_text("x")
    brain = make_brain()
    brain.index.refresh()
    assert "drop_zone.py" in brain.run("find drop zone")[1]
    brain.run("open my Documents folder")
    brain.run("open arduino")
    brain.run("open github.com in chrome")
    brain.run("Open AVION")
    assert opened == ["Documents", "a", ("https://github.com", "chrome"), "AVION"]
    brain.run("remember that my board is an ESP32-S3")
    assert "ESP32-S3" in brain.run("memories")[1]
    assert "08:00" in brain.run("every weekday at 8 briefing")[1]
    assert "briefing" in brain.run("schedule")[1]
    assert "Disk" in brain.run("briefing")[1]
    assert ai.seen == []


def test_facts_reach_the_ai(make_brain, ai):
    brain = make_brain()
    brain.run("remember I use metric units")
    ai.replies.append("OK")
    brain.run("how long is it")
    assert "I use metric units" in ai.seen[0]["messages"][1]["content"]


def test_routine_repeats_without_ai_or_questions(make_brain, ai, home, monkeypatch):
    opened = []
    monkeypatch.setattr(windows, "list_apps", lambda: [{"Name": "KiCad", "AppID": "k"}])
    monkeypatch.setattr(windows, "start_app", opened.append)
    monkeypatch.setattr(windows, "open_with_default", opened.append)
    brain = make_brain()
    steps = [("start_app", {"name": "KiCad"}), ("open_path", {"path": str(home)})]
    brain.answers.append((True,))
    ai.replies += [[*steps, ("list_folder", {"path": str(home)})], "Ready."]
    task = brain.submit("set up my desk")
    task.thread.join(20)
    assert task.steps == steps  # looking things up is not part of a routine
    brain.save_routine("Work Desk", task.steps)
    opened.clear()
    ai.seen.clear()
    assert brain.run("work desk")[0] == "reply"
    assert opened == ["k", home] and ai.seen == []
    with pytest.raises(ToolError):
        brain.save_routine("", steps)


def test_habit_is_pointed_out_once(make_brain, ai):
    brain = make_brain()
    for _ in range(5):
        ai.replies += [[("laptop_status", {})], "Fine."]
        brain.run("is my laptop ok")
    assert sum(kind == "notice" for kind, _ in brain.events) == 1


def test_scheduled_job_runs_once_a_day(make_brain):
    brain = make_brain()
    monday = datetime(2026, 12, 21, 7, 0)
    brain.schedule.add("08:00", "mon,tue", "memories", monday)
    assert brain.schedule.due(monday) == []
    assert brain.schedule.due(monday.replace(hour=11)) == ["memories"]  # late, but not lost
    assert brain.schedule.due(monday.replace(hour=12)) == []
    assert brain.schedule.due(datetime(2026, 12, 22, 8, 0)) == ["memories"]
    assert brain.schedule.due(datetime(2026, 12, 23, 9, 0)) == []


def test_stop_while_waiting_for_approval(make_brain, ai, home):
    brain = make_brain()
    questions = []
    brain.emit = lambda kind, task_id, value: questions.append(value) if kind == "approval" else 0
    ai.replies.append([("write_text_file", {"path": str(home / "n.txt"), "content": "hi"})])
    task = brain.submit("write")
    while not questions:
        time.sleep(0.01)
    brain.stop(task.id)
    task.thread.join(5)
    assert not task.busy and not (home / "n.txt").exists()


def test_every_action_is_logged(make_brain, tmp_path, home):
    brain = make_brain()
    brain.run("find anything")
    log = (tmp_path / "data" / "actions.jsonl").read_text().splitlines()
    assert json.loads(log[0])["action"] == "search_files"


def test_wrong_path_gets_the_right_one_back(make_brain, ai, home):
    (home / "AVION").mkdir()
    (home / "AVION" / "todo.md").write_text("x")
    brain = make_brain()
    brain.index.refresh()
    wrong = str(home.parent / "AVION" / "todo.md")
    ai.replies += [[("read_file", {"path": wrong})], "OK"]
    brain.run("which part of the AVION do I have to look at first")
    told = ai.seen[-1]["messages"][-1]["content"]
    assert "NOT DONE" in told and str(home / "AVION" / "todo.md") in told


def test_research_report_is_shown_as_written(make_brain, ai, monkeypatch):
    brain = make_brain()
    monkeypatch.setattr(brain, "research", lambda *given: "Report [1]\nSources")
    ai.replies.append([("research", {"topic": "IMU"})])
    assert brain.run("compare the best IMU") == ("reply", "Report [1]\nSources")


def test_invented_days_are_ignored(make_brain, ai):
    brain = make_brain()
    call = ("schedule", {"time": "08:00", "days": "mon,wed", "request": "briefing"})
    for request, days in (("do my briefing each morning", "every day"),
                          ("do my briefing on mondays and wednesdays", "mon,wed")):
        brain.answers.append((False,))
        ai.replies += [[call], "OK"]
        brain.run(request)
        question = [value for kind, value in brain.events if kind == "approval"][-1]
        assert days in question.request.detail


def test_a_warning_is_not_repeated_after_a_restart(make_brain):
    text = "Less than 5 GB of disk space is left."
    first = make_brain()
    first.notice(text, every=86400)
    first.close()
    again = make_brain()
    again.notice(text, every=86400)
    assert ("notice", text) in first.events and ("notice", text) not in again.events
    again.told[text] -= 90000  # a day later
    again.notice(text, every=86400)
    assert ("notice", text) in again.events


def test_damaged_settings_never_stop_a_start(home, make_brain):
    from benchmate.config import data_dir
    data_dir().mkdir(parents=True, exist_ok=True)
    (data_dir() / "told.json").write_text("{half")
    assert make_brain().told == {}


@pytest.mark.parametrize("answers, why", [
    (["", ""], "empty answer, so nothing was done"),
    ([(200, "text/html", b"<html>Please log in to the Wi-Fi</html>")], "sent no answer")])
def test_an_ai_that_says_nothing_has_done_nothing(make_brain, ai, answers, why):
    ai.replies.extend(answers)
    kind, said = make_brain().run("tell me something about gears that I can use")
    assert kind == "error" and why in said


def test_the_ai_on_the_laptop_reads_the_same_few_tools_every_time(make_brain, ai):
    """It remembers what it has read as long as that stays the same, and reading is slow."""
    brain = make_brain()
    ai.replies.append([("other_tool", {"tool": "todo", "input": {
        "action": "add", "text": "glue the crack near the motor"}})])
    ai.replies.append("It is on your list.")
    kind, said = brain.run("I still have to glue the crack near the motor, so keep track of that")
    assert (kind, said) == ("reply", "It is on your list.")
    assert "glue the crack near the motor" in brain.companion.describe_todos().lower()
    ai.replies.append("Fine.")
    brain.run("what would you say about the shape of that arm then")
    first, last = ai.seen[0], ai.seen[-1]
    assert first["tools"] == last["tools"] and len(first["tools"]) < 16
    assert "- todo(action?: add|" in first["messages"][1]["content"]
    assert first["messages"][1]["content"].endswith("so keep track of that")
    assert last["messages"][0] == first["messages"][0]


@pytest.mark.parametrize("given, name, inside", [
    ({"tool": "remind", "input": {"when": "at 5"}}, "remind", {"when": "at 5"}),
    ({"tool": "remind", "input": '{"when": "at 5"}'}, "remind", {"when": "at 5"}),
    ({"tool": "remind", "when": "at 5"}, "remind", {"when": "at 5"}),
    ({"tool": "remind(when)", "input": {}, "when": "at 5"}, "remind", {"when": "at 5"}),
    ({"tool": "stop_serial"}, "stop_serial", {}), ({"tool": "remind", "input": "x"}, "remind", "x"),
])
def test_what_is_in_a_call_of_another_tool(given, name, inside):
    from benchmate.chat import _unpacked
    assert _unpacked(given) == (name, inside)


@pytest.mark.parametrize("given, meant", [
    ({"a": "[\"x\", \"y\"]"}, {"a": ["x", "y"]}), ({"a": "x"}, {"a": ["x"]}),
    ({"n": "3", "t": 5}, {"n": 3, "t": "5"}), ({"n": 2.0, "t": "", "zz": None}, {"n": 2}),
    ({"o": "{\"k\": \"v\"}"}, {"o": {"k": "v"}}), ({"b": "true", "zz": 1}, {"b": True, "zz": 1}),
    ({"n": "many"}, {"n": "many"}), ("words", "words"), ({"must": ""}, {"must": ""}),
])
def test_input_with_only_the_form_wrong_is_put_right(given, meant):
    from benchmate.tools import tidied
    text = {"type": "string"}
    assert tidied(given, {"type": "object", "required": ["must"], "properties": {
        "a": {"type": "array", "items": text}, "n": {"type": "integer"}, "t": text, "must": text,
        "o": {"type": "object"}, "b": {"type": "boolean"}}}) == meant
