"""What a company sets for everybody."""

import json

import pytest

from benchmate import rules, update
from benchmate.app import App
from benchmate.brain import Brain
from benchmate.config import Config


@pytest.fixture
def company(monkeypatch, tmp_path):
    monkeypatch.setenv("ProgramData", str(tmp_path / "all"))
    monkeypatch.setenv("BENCHMATE_HOME", str(tmp_path / "me"))

    def write(what):
        path = tmp_path / "all" / "Benchmate" / "rules.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(what if isinstance(what, str) else json.dumps(what))
    return write


def test_without_a_file_nothing_changes(company):
    assert rules.read() == {} and rules.summary() == "" and not rules.off("run_command")


def test_settings_of_the_company_win_and_stay(company, tmp_path):
    (tmp_path / "me").mkdir()
    (tmp_path / "me" / "config.json").write_text(json.dumps(
        {"provider": "groq", "url": "https://elsewhere.example/v1", "blocked_folders": ["/mine"],
         "voice": False}))
    company({"provider": "local", "blocked_folders": ["/payroll"]})
    config = Config.load()
    assert (config.provider, config.url) == ("local", "")
    assert config.blocked_folders == ["/payroll", "/mine"]
    app = App(config, lambda *event: None)
    try:
        assert "company has set the provider" in app.save_settings({"provider": "groq"})
        assert "blocked folders" in app.save_settings({"blocked_folders": ["/mine"]})
        assert app.save_settings({"provider": "local", "name": "Sam",
                                  "blocked_folders": ["/payroll", "/new"]}) == ""
        # An address that goes round the rule does not get in
        assert app.save_settings({"url": "https://elsewhere.example/v1"}) == ""
        assert app.config.url == "" and app.config.name == "Sam"
        assert app.settings()["company"] == "Your company has set: provider, blocked folders."
    finally:
        app.close()


def test_what_is_switched_off_does_not_run(company, tmp_path):
    company({"off": ["messages", "commands", "web", "updates"]})
    brain = Brain(Config(folders=[str(tmp_path)], voice=False), lambda *event: None)
    rules.fixed(brain.config)
    try:
        ask = brain.toolbox.execute("run_command", {"command": "dir"}, lambda request: True)
        assert not ask.ok and ask.text.startswith(rules.SAID)
        assert "switched that off" in brain.toolbox.execute(
            "send_whatsapp", {"person": "Ravi", "text": "hi"}, lambda request: True).text
        with pytest.raises(Exception, match="switched that off"):
            brain.read_chat("Ravi")
    finally:
        brain.close()
    assert not brain.config.web and update.newer() == ""
    with pytest.raises(update.UpdateError, match="switched that off"):
        update.install()


@pytest.mark.parametrize("what", [
    "{", "[]", {"provder": "local"}, {"provider": 5}, {"off": ["mesages"]}, {"off": "web"},
    {"blocked_folders": [1]}, {"ready": True}])
def test_rules_with_a_mistake_stop_the_start(company, what):
    company(what)
    with pytest.raises(rules.BadRules, match="rules of your company"):
        Config.load()
