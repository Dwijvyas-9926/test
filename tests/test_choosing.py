"""Asking which one is meant, instead of guessing."""

import contextlib
import re
import time
from types import SimpleNamespace

import pytest
from test_commands import laptop  # noqa: F401

from benchmate import desktop, system
from benchmate.choosing import Option, which
from benchmate.reading import Found, View

RAVIS = [Option("Ravi Kumar", "Is the drone ready? 10:52"), Option("Ravi Shah", "See you 9:10")]


@pytest.mark.parametrize("words, number", [
    ("Kumar", 0), ("ravi shah", 1), ("the second one", 1), ("Number two, please.", 1), ("1", 0),
    ("first", 0), ("the last one", 1), ("Ravi Kumar please", 0), ("I mean Shah", 1),
    ("Koomar", 0), ("the one with the drone", 0),
    ("ravi", None), ("what time is it", None), ("", None), ("yes", None), ("Priya", None),
    ("third", None), ("both", None), ("Ravi Kumar and Shah", None),
])
def test_answers_in_words(words, number):
    assert which(words, RAVIS) == number


def test_the_same_name_in_two_folders():
    files = [Option("test.stl", "Documents/parts"), Option("test.stl", "Downloads")]
    assert which("the one in downloads", files) == 1
    assert which("test.stl", files) is None


class Control:
    """Something in a window, as Windows describes it to a program that watches."""

    def __init__(self, name, *parts):
        self.Name, self.parts = name, parts
        self.ControlTypeName = "ListItemControl" if parts else "TextControl"

    def GetChildren(self):
        return [Control(p) for p in self.parts]


def rows(*listed):
    """What a window shows with these rows: the name of each and the words in it."""
    view = View("WhatsApp")
    for n, (name, *parts) in enumerate(listed):
        view.items.append(Found("item", name, (0, 50 * n, 300, 50 * n + 50)))
        view.items[-1].element = parts
    return view


def chats(monkeypatch, *names, whole_row=False):
    """A desktop with these chats. .look lists the ones it would open."""
    desk = desktop.Desktop()
    view = rows(*((f"{n} hello there 10:41", *(() if whole_row else (n, "hello there", "10:41")))
                  for n in names))
    desk._see = lambda ui: view
    desk._first_text = lambda ui, row: row.element[0] if row.element else ""
    desk.look = lambda person, exact=None: [
        r.label.split(" hello")[0]
        for r in desk._one_chat(desk._chat_rows(None, person), person, exact)]
    return desk


@pytest.mark.parametrize("whole_row", [False, True])
def test_two_people_with_one_name(monkeypatch, whole_row):
    desk = chats(monkeypatch, "Ravi Kumar", "Ravi Shah", "Ravina", "Mum", whole_row=whole_row)
    with pytest.raises(system.Several) as several:
        desk.look("ravi")
    assert len(several.value.found) == 2
    assert [n.startswith(w) for (n, _), w in zip(
        several.value.found, ("Ravi Kumar", "Ravi Shah"), strict=True)] == [True, True]
    assert desk.look("ravi shah") == ["Ravi Shah"]  # the full name needs no question
    assert desk.look("mum") == ["Mum"]
    assert desk.look(several.value.found[1][0], several.value.found[1]) == ["Ravi Shah"]
    assert desk.look("someone") == []


def test_a_short_name_that_is_also_the_start_of_another(monkeypatch):
    desk = chats(monkeypatch, "Ravi", "Ravi Kumar", "For Mum", "Mum", "Mum")
    with pytest.raises(system.Several):
        desk.look("Ravi")
    assert desk.look("Mum") == ["Mum"]  # not the group called For Mum
    with pytest.raises(system.Several):
        chats(monkeypatch, "Kumar Ravi", "Ravi Shah").look("ravi")


@pytest.fixture
def two(laptop, monkeypatch):  # noqa: F811
    """A laptop with two Ravis. laptop.picks holds what the user answers."""
    laptop.picks, asked = [], []
    found = [("Ravi Kumar", "Is it ready?"), ("Ravi Shah", "See you")]

    def open_chat(window, person, exact=None):
        if not exact and person.lower() == "ravi":
            raise system.Several(person, found)
        if exact and exact[0] not in ("Ravi Kumar", "Ravi Shah"):
            raise system.Gone("gone")
        return exact[0] if exact else person
    monkeypatch.setattr(laptop.desktop, "open_chat", open_chat)
    monkeypatch.setattr(laptop, "_whatsapp", lambda: (1, "WhatsApp", "WhatsApp.exe"))
    before = laptop.emit

    def emit(kind, task_id, value):
        before(kind, task_id, value)
        if kind == "choice":
            asked.append((value.title, [(o.label, o.detail) for o in value.options]))
            laptop.picks.pop(0)(value)
    laptop.emit, laptop.asked = emit, asked
    return laptop


def test_a_page_that_still_loads_gets_the_text_and_not_the_address_bar(monkeypatch):
    from benchmate import desktop
    from benchmate.reading import Found
    from benchmate.steps import Step
    bar, box = (
        Found("field", name, (0, 0, 9, 9)) for name in ("Address and search bar", "Search parts"))
    for page, words, wanted in (([bar, box], "motor", box), ([bar], "motor", bar),
                                ([bar, box], "kicad.org", bar)):
        desk = desktop.Desktop()
        desk._place().items, looks = [bar], []
        desk._window = (1, "Parts shop", "msedge.exe")

        def see(ui, page=page, desk=desk, looks=looks):
            looks.append(1)
            if len(looks) > 2:
                desk._place().items = page
        monkeypatch.setattr(desk, "_call", lambda job, most=45: job(None))
        monkeypatch.setattr(desk, "_see", see)
        what = "address bar" if "." in words else "search bar"
        assert desk.target(Step("type", what, words)) is wanted, words


def test_message_asks_which_ravi(two):
    two.picks.append(lambda c: c.pick(1))
    two.answers.append((True,))
    two.run("message ravi saying hi on whatsapp")
    assert two.asked == [
        ("Which Ravi?", [("Ravi Kumar", "Is it ready?"), ("Ravi Shah", "See you")])]
    assert ("send_chat", "Ravi Shah", "Hi", []) in two.did
    approval = next(v for k, v in two.events if k == "approval")
    assert "Ravi Shah" in approval.request.detail  # and it is still checked before sending


@pytest.mark.parametrize("words, person, text", [
    ("message ravi shah hi on whatsapp", "ravi shah", "Hi"),
    ("message ravi shah where are you, the motors came on whatsapp", "ravi shah",
     "Where are you, the motors came"),
    ("whatsapp Ravi Shah saying I'm on my way", "Ravi Shah", "I'm on my way"),
    ("send a message to ravi shah okay on whatsapp", "ravi shah", "Okay"),
    ("send hi to ravi shah on whatsapp", "ravi shah", "Hi"),
])
def test_where_the_name_ends(two, words, person, text):
    two.answers.append((True,))
    two.run(words)
    assert two.did[-1] == ("send_chat", person, text, [])


def test_nothing_is_sent_without_an_answer(two):
    two.picks.append(lambda c: c.answer(False))
    kind, text = two.run("message ravi saying hi on whatsapp")
    assert (kind, text) == ("reply", "Okay, I left it.")
    assert not [d for d in two.did if d[0] == "send_chat"]


def test_always_mean_this_one_until_they_are_gone(two):
    two.picks.append(lambda c: c.pick(0, always=True))
    for _ in range(2):  # asked once, right the second time
        two.answers.append((True,))
        two.run("message Ravi saying hi on whatsapp")
    assert len(two.asked) == 1
    assert [d[1] for d in two.did if d[0] == "send_chat"] == ["Ravi Kumar"] * 2
    two.memory.mean("person:ravi", "Ravi Old")  # a contact that was renamed since
    two.picks.append(lambda c: c.pick(1))
    two.answers.append((True,))
    two.run("message Ravi saying hi on whatsapp")
    assert [d[1] for d in two.did if d[0] == "send_chat"][-1] == "Ravi Shah"


def test_message_without_words_asks_for_them(two):
    two.picks += [lambda c: c.say("I'll be late"), lambda c: c.pick(0)]
    two.answers.append((True,))
    two.run("message ravi on whatsapp")
    assert two.asked[0] == ("What should I say to Ravi?", [])
    assert ("send_chat", "Ravi Kumar", "I'll be late", []) in two.did


def test_two_files_with_one_name(two, home):
    (home / "old").mkdir()
    (home / "old" / "test.stl").write_text("older")
    two.index.refresh()
    two.picks.append(lambda c: c.say("the one in old"))
    two.run("load test.stl into bambu studio")
    title, options = two.asked[0]
    assert title == "Which test.stl?" and len(options) == 2 and options[0] != options[1]
    assert any(str(home / "old" / "test.stl") in map(str, d) for d in two.did), two.did


def test_moving_asks_which_folder(two, home):
    for place in ("a/twin", "b/twin"):
        (home / place).mkdir(parents=True)
    two.index.refresh()
    two.picks.append(lambda c: c.pick(
        [bool(re.search(r"[\\/]b,", o.detail)) for o in c.options].index(True)))
    two.run("move test.stl from parts to twin")
    assert (home / "b/twin/test.stl").exists() and not (home / "a/twin/test.stl").exists()


def test_closing_one_of_two_windows_asks(two, monkeypatch):
    windows = [(1, "Plan.docx - Word", "WINWORD.EXE"), (2, "Notes.docx - Word", "WINWORD.EXE")]
    monkeypatch.setattr(system, "windows_open", lambda: windows)
    two.picks.append(lambda c: c.pick(1))
    two.run("close word")
    assert two.did[-1] == ("arrange", "word", "close", windows[1])


def test_two_email_addresses(two):
    two.mail = SimpleNamespace(find_addresses=lambda p: {"r@home.in": "Ravi", "r@work.in": "Ravi"})
    two.picks.append(lambda c: c.pick(1))
    assert two.email_address("ravi") == "r@work.in"


def test_the_ai_can_ask(two, ai):
    ai.replies += [[("ask_user", {"question": "Which board?", "options": ["ESP32", "STM32"]})],
                   "Set for the STM32."]
    two.picks.append(lambda c: c.say("the second one"))
    assert two.run("write me a pin list for my board please")[1] == "Set for the STM32."
    assert "STM32" in str(ai.seen[-1])


def test_a_stopped_task_asks_no_longer(two):
    two.picks.append(lambda c: None)
    task = two.submit("message ravi saying hi on whatsapp")
    for _ in range(200):
        if two.asked:
            break
        time.sleep(0.01)
    two.stop(task.id)
    task.thread.join(5)
    assert not task.busy and "withdraw" in [k for k, _ in two.events]


def test_only_looking_never_asks(two):
    with two.only_looking(), contextlib.suppress(Exception):
        two.choose("Which?", ["a", "b"])
    assert not two.asked


def test_clicking_a_name_that_fits_two_things(two, monkeypatch):
    clicked = []
    box, view = two.desktop, rows(
        ("Ravi see you 9:10", "Ravi", "see you", "9:10"),
        ("Ravi Shah hello 9:11", "Ravi Shah", "hello", "9:11"))
    view.items += [Found("button", n, (400, 0, 500, 20)) for n in ("Slice plate", "Slice all")]
    monkeypatch.setattr(box, "use_front", lambda look=True: None)
    monkeypatch.setattr(box, "_call", lambda job: job(None))
    monkeypatch.setattr(box, "_first_text", lambda ui, row: row.element[0])
    monkeypatch.setattr(
        box, "click", lambda number, look: clicked.append(box.label(number)["label"]))
    box._window, box._view, box._items = (1, "Bambu Studio", "bambu-studio.exe"), view, view.items
    two.picks.append(lambda c: c.say("all"))
    two.quick("click slice")  # here, because each task has its own window
    two.quick("click ravi")  # one row is called exactly that
    assert clicked == ["Slice all", "Ravi see you 9:10"] and len(two.asked) == 1
    other = Control("Ravi Shah hello 9:11", "Ravi Shah", "hello", "9:11")
    assert desktop.lasting_name(other, other.Name) == "Ravi Shah"
    assert desktop.lasting_name(Control("Save"), "Save") == "Save"


def test_an_ai_does_not_ask_what_can_be_looked_up(make_brain, home, ai):
    (home / "bracket.stl").write_text("solid")
    brain = make_brain()
    brain.index.refresh()
    ai.replies.append([("ask_user", {"question": "Which bracket are you referring to?"})])
    ai.replies.append("Done.")
    kind, said = brain.run("tell me something nice about how the bracket looks from above")
    assert kind == "reply" and "bracket.stl" in str(ai.seen[-1])
    assert not any(k == "choice" for k, _ in brain.events)


def test_an_ai_does_not_ask_twice(make_brain, home, ai, monkeypatch):
    brain = make_brain()
    asked = []
    monkeypatch.setattr(brain, "ask_for", lambda title: asked.append(title) or "The blue one")
    for question in ("Which colour?", "which colour"):
        ai.replies.append([("ask_user", {"question": question})])
    ai.replies.append("Blue it is.")
    _, said = brain.run("help me to choose a colour for my wall and stay with it")
    assert asked == ["Which colour?"] and "The answer was: The blue one" in str(ai.seen[-1])


def test_an_ai_does_not_go_on_and_on_asking(make_brain, ai, monkeypatch):
    brain = make_brain()
    asked = []
    monkeypatch.setattr(brain, "ask_for", lambda title: asked.append(title) or "You choose")
    for question in ("Do you want to add a specific motor part?", "What is the width?",
                     "What is the motor part number you want to add?", "What is the height?",
                     "And the colour?"):
        ai.replies.append([("ask_user", {"question": question})])
    ai.replies.append("Fine.")
    brain.run("help me to plan something nice for my motor and its surroundings")
    assert asked == ["Do you want to add a specific motor part?", "What is the width?",
                     "What is the height?"]
    assert "You have asked enough" in str(ai.seen[-1])
