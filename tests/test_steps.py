"""Several steps at once inside a program or a page."""

import time

import pytest

from benchmate import system
from benchmate.reading import Found
from benchmate.steps import fitting, not_there, parse, parse_all
from benchmate.system import ControlError


@pytest.mark.parametrize("line, meant", [
    ("click Downloads", "click Downloads"), ('2. click on the "Save as" button',
                                              "click the Save as button"),
    ("click 12. button: Slice plate", "click 12"), ("double-click report.docx",
                                                    "double click report.docx"),
    ("press Ctrl + Shift + S", "press ctrl+shift+s"), ("press the Save button",
                                                       "click the Save button"),
    ("press page down", "press pagedown"),
    ('type "what is new in robotics" in Search and press enter',
     'type "what is new in robotics" in Search and press enter'),
    ("type flange in the search box", 'type "flange" in search box'),
    ('type "a in b"', 'type "a in b"'), ("type 25 into 4 then press enter",
                                         'type "25" in 4 and press enter'),
    ("fill in Name with Dev", 'type "Dev" in Name'), ("scroll down 3 times", "scroll down"),
    ("wait for Results to appear", "wait for Results"), ("wait 3 seconds", "wait"),
    ({"action": "click", "target": "Save"}, "click Save"),
    ({"action": "type", "text": "hi", "field": "Message"}, 'type "hi" in Message'),
    ({"type": "x", "in": "Name"}, 'type "x" in Name'),
])
def test_steps_in_plain_words(line, meant):
    assert str(parse(line)) == meant


def test_keys_as_they_are_spoken():
    said = ("press ctrl a", "press control shift s", "hit alt and f4", "press ctrl and c")
    assert [str(parse(t)) for t in said] == [
        "press ctrl+a", "press control+shift+s", "press alt+f4", "press ctrl+c"]


def test_enter_belongs_to_what_was_typed_before_it():
    assert [str(s) for s in parse_all('type "x" in Search\npress enter\nclick 3')] == [
        'type "x" in Search and press enter', "click 3"]
    with pytest.raises(ValueError, match="fly to the moon"):
        parse_all(["click OK", "fly to the moon"])


def items(*listed):
    return [Found(kind, label, (0, 40 * n, 100, 40 * n + 30))
            for n, (kind, label) in enumerate(listed)]


def test_names_find_what_is_meant():
    there = items(("button", "Search"), ("field", "Search the web"), ("field", "Address"),
                  ("link", "Downloads"), ("button", "Save as..."), ("field", "Text editor"))
    assert fitting("the search box", there)[0] == [2]
    assert fitting("search", there, True)[0] == [2]
    assert fitting("address bar", there, True)[0] == [3]
    assert fitting("text editor", there, True)[0] == [6]
    assert fitting("password", there, True)[1] < 0.75
    assert fitting("text", items(("field", "Untitled")), True) == ([1], 1.0)
    page = items(("field", "Address and search bar"), ("field", "Search parts"))
    assert fitting("search bar", page, True)[0] == [2]
    assert fitting("address bar", page, True)[0] == [1]
    assert fitting("search bar", page[:1], True)[0] == [1]
    assert fitting("e-mail", items(("field", "Search")), True)[1] < 0.75  # not just any field


@pytest.fixture
def program(make_brain, monkeypatch):
    """A window with these things in it. brain.did lists what was done there."""
    brain, did = make_brain(), []
    monkeypatch.setattr(system, "windows_open", lambda: [(7, "part.f3d - Slicer", "slicer.exe")])
    desk = brain.desktop
    there = items(("button", "File"), ("field", "Search"), ("button", "Next: send order"),
                  ("item", "wing.stl"), ("field", "Name"), ("password", "Password"))

    def target(step, patience=5):
        found, score = fitting(step.what, there, step.kind == "type")
        if score < 0.75:
            raise ControlError(f"I don't see {step.what}.")
        return there[found[0] - 1]
    monkeypatch.setattr(desk, "use", lambda window, look=True: "WINDOW")
    monkeypatch.setattr(desk, "numbered", lambda n: there[n - 1])
    monkeypatch.setattr(desk, "target", target)
    monkeypatch.setattr(desk, "shown", lambda: "WINDOW")
    monkeypatch.setattr(desk, "do", lambda step, found: did.append(
        f"{step.kind} {found.label if found else step.what}"))
    brain.did = did
    return brain


def ask(brain, ai, said, steps, reply="Done."):
    ai.replies += [[("use_app", {"name": "slicer", "steps": steps})], reply]
    return brain.run(said)


def told(ai):
    """What came back for the last tool, also if the AI was asked to look at it once more."""
    return next(m["content"] for m in ai.seen[-1]["messages"][::-1] if m["role"] == "tool")


def test_steps_are_done_in_one_go(program, ai):
    ask(program, ai, "in the slicer open the file menu and look for wing",
        ["click File", 'type "wing" in Search and press enter', "scroll down"])
    assert program.did == ["click File", "type Search", "scroll down"]
    assert not [e for e in program.events if e[0] == "approval"]  # all as the user said
    seen = ai.seen[-1]["messages"][-1]["content"]
    assert seen.startswith("Done: click File; type") and "WINDOW" in seen


def test_what_sends_or_buys_is_asked_first(program, ai):
    program.answers.append((False,))
    ask(program, ai, "go on in the slicer", ["click File", "click 3"])
    assert program.did == []  # nothing at all was done before the answer
    shown = next(v for k, v in program.events if k == "approval").request
    assert shown.always_ask and "2. click Next: send order" in shown.detail
    # A button can turn out to be called something else than what was asked for
    program.answers.append((False,))
    ask(program, ai, "go on in the slicer please", ["click File", "click Next"])
    assert program.did == ["click File"]
    assert "NOT DONE" in told(ai)


def test_the_ai_is_told_where_it_stopped(program, ai):
    ask(program, ai, "in the slicer open the file menu and export",
        ["click File", "click Export"])
    seen = told(ai)
    assert "Done: click File." in seen and "NOT done: click Export" in seen and "WINDOW" in seen


def test_passwords_stay_with_the_user(program, ai):
    ask(program, ai, "log in to the slicer with hunter2", ['type "hunter2" in Password'])
    ask(program, ai, "log in to the slicer with hunter2 now", ['type "hunter2" in 6'])
    assert program.did == []


def test_a_job_in_a_program_is_learnt(program, ai):
    said = "in the slicer open the file menu"
    ask(program, ai, said, ["click 1"])
    program.store.run("UPDATE ways SET time=?", time.time() - 3600)
    program.did.clear()
    ai.seen.clear()
    program.run(said)
    assert program.did == ["click File"] and ai.seen == []  # by name, and without the AI


def test_what_depended_on_the_screen_is_not_learnt(program, ai):
    program.answers += [(True,), (True,)]
    for said, step in (("in the slicer load the newest part", "click wing.stl"),
                       ("in the slicer fill in a good name", 'type "Eagle" in Name')):
        ask(program, ai, said, [step])
        program.store.run("UPDATE ways SET time=?", time.time() - 3600)
        assert not program.memory.known_way(said)


def test_a_window_given_as_the_field():
    page = items(("field", "Address and search bar"), ("field", "Search parts"))
    title = "Parts shop - Profile 1 - Microsoft Edge"
    assert fitting("Parts shop - Profile 1", page, True, title)[0] == [2]
    two = items(("field", "Search or start a chat"), ("field", "Type a message"))
    assert fitting("WhatsApp", two, True, "WhatsApp")[1] < 0.75  # which of them is not certain
    assert "Type a message" in not_there("WhatsApp", two, True, "in this window")
