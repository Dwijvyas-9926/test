"""What leaves the laptop is told as it is."""

from benchmate import leaving
from benchmate.config import Config


def test_with_the_ai_on_the_laptop_nothing_goes_to_an_ai():
    told = dict(leaving.rules(Config(provider="local")))
    assert "Stays here" in told["Your voice"]
    assert "Stay here" in told["What you ask, files and windows"]
    assert not leaving.host(Config(provider="local"))


def test_a_local_ai_on_another_machine_is_not_called_local():
    config = Config(provider="local", url="http://192.168.1.9:11434/v1")
    assert leaving.host(config) == "192.168.1.9"


def test_another_ai_is_named():
    told = dict(leaving.rules(Config(provider="groq", email_address="a@example.com")))
    assert "Groq" in told["What you ask"] and "Groq" in told["The window I work in"]
    assert "Email" in told and "Email" not in dict(leaving.rules(Config()))


def test_what_was_sent_is_counted_and_the_text_is_not_kept(tmp_path):
    book = leaving.Leaving(tmp_path / "left.json")
    assert "nothing" in book.today()
    book.note("Groq", "your request", 40)
    book.note("Groq", "read file: motors.txt", 3000)
    book.note("Groq", "your request", 60)
    again = leaving.Leaving(tmp_path / "left.json").today()
    assert "3,100 letters" in again and again.count("your request") == 1
    assert "motors.txt" in again


def test_old_days_are_dropped_and_a_broken_file_is_no_problem(tmp_path):
    (tmp_path / "left.json").write_text("{", encoding="utf-8")
    book = leaving.Leaving(tmp_path / "left.json")
    book.days = {f"2020-01-{n:02}": {} for n in range(1, 29)}
    book.note("Groq", "your request", 1)
    assert len(book.days) == leaving.KEEP_DAYS
