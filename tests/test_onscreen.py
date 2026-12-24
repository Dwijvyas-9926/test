"""Requests about what the screen shows, without the AI."""

import pytest

from benchmate import system
from benchmate.onscreen import results
from benchmate.reading import Found


def link(label, goes, kind="link"):
    return Found(kind, label, (0, 0, 9, 9), goes=goes)


SEARCH = [
    link("Images", "https://www.google.com/search?tbm=isch"),
    link("Sponsored", "https://www.google.com/aclk?x=1"),
    link("Drone frames explained", "https://a.com/frames"),
    link("a.com", "https://a.com/frames"),
    link("Frame shapes", "https://b.com/shapes"),
    link("Next", "https://www.google.com/search?start=10"),
]
VIDEOS = [
    link("Home", "https://www.youtube.com/"),
    link("Build a drone 12 minutes", "https://www.youtube.com/watch?v=1&t=3"),
    link("Build a drone", "https://www.youtube.com/watch?v=1"),
    link("First flight", "https://www.youtube.com/watch?v=2"),
]


def test_what_a_person_counts_as_a_result():
    found = results(SEARCH, "www.google.com/search?q=frames")
    assert [f.label for f in found] == ["Drone frames explained", "Frame shapes"]
    found = results(VIDEOS, "https://www.youtube.com/results", "video")
    assert [f.label for f in found] == ["Build a drone 12 minutes", "First flight"]


@pytest.fixture
def page(make_brain, monkeypatch):
    """A brain with a browser in front. .did is what was done there, .items what it shows."""
    brain = make_brain()
    brain.did, brain.shows, brain.address = [], list(SEARCH), "https://www.google.com/search?q=x"
    desk = brain.desktop
    monkeypatch.setattr(system, "windows_open", lambda: [(3, "x - Google Chrome", "chrome.exe")])
    monkeypatch.setattr(desk, "use_front", lambda look=True: "x")
    monkeypatch.setattr(desk, "use", lambda window, look=True: "x")
    monkeypatch.setattr(desk, "read", lambda: "")
    monkeypatch.setattr(desk, "shown", lambda: "WINDOW")
    monkeypatch.setattr(desk, "items", lambda: brain.shows)
    brain.below = []
    monkeypatch.setattr(desk, "everything", lambda: brain.shows + brain.below)
    monkeypatch.setattr(desk, "address", lambda: brain.address)
    monkeypatch.setattr(desk, "press", lambda keys, look=True: brain.did.append(f"press {keys}"))
    monkeypatch.setattr(desk, "write_here", lambda text: brain.did.append(f"write {text}"))

    def target(step, patience=5):
        if step.kind in ("press", "scroll"):
            return None
        for item in brain.shows:
            if step.what.lower() in item.label.lower():
                return item
        raise system.ControlError(f"I don't see {step.what}.")
    monkeypatch.setattr(desk, "target", target)

    def do(step, found):
        brain.did.append(f"{step.kind} {found.label if found else step.what}"
                         + (f": {step.text}{' +enter' * step.enter}" if step.text else ""))
    monkeypatch.setattr(desk, "do", do)
    return brain


@pytest.mark.parametrize("said, done", [
    ("open the first result", ["click Drone frames explained"]),
    ("click on the second link", ["click Frame shapes"]),
    ("open the last result", ["click Frame shapes"]),
    ("next page", ["click Next"]),
    ("previous page", ["press pageup"]),
    ("go to the third tab", ["press ctrl+3"]),
    ("switch to the last tab", ["press ctrl+9"]),
    ("find motor mount on this page", ["press ctrl+f", "write motor mount", "press enter"]),
    ("in chrome click images and then scroll down", ["click Images", "scroll down"]),
    ("open chrome and click on frame shapes", ["click Frame shapes"]),
])
def test_requests_about_the_page(page, ai, said, done):
    page.run(said)
    assert page.did == done and ai.seen == []


def test_a_button_that_is_really_called_second_page(page, ai):
    page.below = [link("Page 2", "https://www.google.com/search?start=10")]
    page.run("open the second page")
    page.below.append(link("Second page", "", "button"))
    page.run("click second page")
    assert page.did == ["click Page 2", "click Second page"]


def test_the_first_video(page, ai):
    page.shows, page.address = list(VIDEOS), "https://www.youtube.com/results?search_query=x"
    page.run("play the first video")
    assert page.did == ["click Build a drone 12 minutes"] and ai.seen == []


def test_the_ai_goes_on_where_a_command_got_stuck(page, ai):
    ai.replies.append("There is no such button. The page has Images and Sponsored.")
    kind, answer = page.run("in chrome click images and click wishlist")
    assert page.did == ["click Images"] and answer.startswith("There is no such button")
    asked = ai.seen[0]["messages"][-1]["content"]
    assert "in chrome click images and click wishlist" in asked and "NOT done" in asked


def test_buying_from_a_command_still_asks(page, ai):
    page.shows.append(link("Buy now", "https://a.com/buy", "button"))
    page.answers.append((False,))
    page.run("in chrome click images and click buy")
    assert not page.did or page.did == ["click Images"]
