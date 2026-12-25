"""The real page in a real browser, talking to the real app through a stand-in for pywebview."""

import json
import os
import queue
import threading

import pytest

from benchmate import stopping, ui
from benchmate.app import App
from benchmate.config import Config
from benchmate.tools import Approval, Plan

BROWSER = os.environ.get("BENCHMATE_TEST_BROWSER")
pytestmark = pytest.mark.skipif(not BROWSER, reason="BENCHMATE_TEST_BROWSER is not set")


@pytest.fixture
def screen(home, ai, monkeypatch):
    from playwright.sync_api import sync_playwright

    monkeypatch.setattr("benchmate.brain.vault.get", lambda name: "")
    monkeypatch.setattr("benchmate.app.vault.get", lambda name: "")
    monkeypatch.setattr("benchmate.app.models.ready", lambda: False)
    monkeypatch.setattr("benchmate.app.windows.start_with_windows", lambda on: None)
    events = queue.Queue()
    options = {} if BROWSER == "chromium" else {"channel": "msedge"}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**options)

        def show(view="main", **settings):
            app = App(Config(folders=[str(home)], url=ai.url, **settings), events.put)
            page = browser.new_page()
            problems = []
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.expose_function("fromPage", lambda name, given: app.call(name, given))
            page.set_content(ui.page(view))
            page.evaluate("window.pywebview = {api: {ask: (n, g) => fromPage(n, g)}}")
            page.evaluate("window.dispatchEvent(new Event('pywebviewready'))")

            def pump(seconds=0.4):
                for _ in range(int(seconds / 0.05)):
                    batch = []
                    while not events.empty():
                        batch.append(events.get())
                    page.evaluate(f"window.receive({json.dumps(batch)})")
                    page.wait_for_timeout(50)
                assert problems == []
            pump()
            app.page, app.pump = page, pump
            return app
        yield show
        browser.close()


def test_stop_is_always_there_while_it_works_and_shows_at_once(screen, ai):
    app = screen(ready=True)
    page = app.page

    def slow():
        while True:
            stopping.sleep(0.05)
    app.brain.toolbox.tools["web_search"].plan = lambda **given: Plan(slow)
    ai.replies.append([("web_search", {"query": "drone frames"})])
    assert page.locator("#stop").is_hidden()
    page.fill("#text", "look into how drone frames are made for me")
    page.press("#text", "Enter")
    app.pump(0.6)
    page.fill("#text", "something else")  # typing the next request does not hide it
    assert page.locator("#stop").is_visible() and page.inner_text("#send") == "Send"
    page.press("#text", "Escape")
    assert page.locator("#stop").is_hidden()
    app.pump(0.4)
    assert not app.brain.working()
    assert "Stopped." in page.inner_text("#view")


def test_the_small_bar_can_stop_it_too(screen, ai):
    app = screen("bar", ready=True)
    page = app.page
    app.brain.toolbox.tools["web_search"].plan = lambda **given: Plan(
        lambda: [stopping.sleep(0.05) for _ in range(400)] and "")
    ai.replies.append([("web_search", {"query": "drone frames"})])
    app.ask("look into how drone frames are made for me")
    app.pump(0.5)
    assert "drone frames" in page.inner_text(".words")
    page.click(".stop")
    app.pump(0.3)
    assert not app.brain.working() and page.locator(".stop").is_hidden()


def test_typing_a_request_and_approving(screen, ai):
    app = screen(ready=True)
    done = []
    app.brain.toolbox.tools["send_whatsapp"].plan = lambda **given: Plan(
        lambda: done.append(1) or "Sent.",
        Approval("Send this?", "To: Ravi <b>x</b>", careful=True))
    ai.replies.append([("send_whatsapp", {"person": "Ravi", "text": "hi"})])
    app.page.fill("#text", "tell ravi hi in a nice way")
    app.page.keyboard.press("Enter")
    app.pump(1)
    assert "Ravi <b>x</b>" in app.page.inner_text("#approvals dd")  # shown as text, not markup
    app.page.keyboard.press("Enter")
    app.page.keyboard.press("Space")
    app.pump()
    assert not done, "a key press approved something"
    app.page.click("#approvals button:text-is('Approve')")
    app.pump(1)
    assert done == [1]
    assert "Sent." in app.page.inner_text("#view")
    app.close()


def test_first_run_then_every_page(screen):
    app = screen(voice=False)
    page = app.page
    assert "Let's get you set up" in page.inner_text(".setup")
    page.fill(".setup input[type=text]", "Sam")
    page.check(".setup input[name=ai] >> nth=1")
    page.click(".setup button:text-is('Start')")
    app.pump(1)
    assert page.locator(".setup").count() == 0 and "Sam" in page.inner_text("h1")
    page.click("[data-page=today]")
    page.fill("input[placeholder^='Add something']", "order propellers")
    page.keyboard.press("Enter")
    app.pump()
    assert "Order propellers" in page.inner_text("#view")
    page.click("button.check")
    app.pump()
    assert "Nothing on your list" in page.inner_text("#view")
    for name in ("memory", "routines", "settings"):
        page.click(f"[data-page={name}]")
        app.pump()
        assert page.inner_text("#view h1").lower() == name
    page.click("#view button:text-is('Save')")
    app.pump(1)
    assert "Saved." in page.inner_text(".savebar")
    app.close()


def test_the_wake_phrase_shows_a_small_listening_pill(screen, ai):
    app = screen("bar", ready=True)
    page = app.page
    page.set_viewport_size({"width": 340, "height": 64})
    app.send({"kind": "wake"})
    app.pump(0.4)
    assert page.inner_text(".words") == "Listening"
    ring = "getComputedStyle(document.querySelector('#mic'), '::before').animationName"
    assert page.evaluate(ring) == "ring"
    app.send({"kind": "partial", "text": "copy the last message from Ravi on WhatsApp"})
    app.pump(0.4)
    hidden = "(b => b.scrollWidth - b.clientWidth - b.scrollLeft)(document.querySelector('.words'))"
    assert abs(page.evaluate(hidden)) < 2  # the newest words are the ones on view
    app.send({"kind": "voice", "state": "asleep"})
    app.pump(0.4)
    assert page.evaluate(ring) == "none"
    app.close()


def test_the_small_bar_shows_what_is_said_and_asked(screen, ai):
    app = screen("bar", ready=True)
    ai.replies.append("It is a sensor.")
    app.ask("what is a BMI270 exactly")
    app.pump(1)
    assert app.page.inner_text(".words") == "It is a sensor."
    app.close()


def test_the_buttons_of_a_question_are_always_in_view(screen):
    app = screen("bar", ready=True)
    page = app.page
    page.set_viewport_size({"width": 470, "height": 176})
    app.send({"kind": "bar", "small": False})
    app.send({"kind": "approval", "id": 7, "title": "Send this on WhatsApp?", "always": True,
              "careful": False, "detail": "To: Ravi\nFile: a.step\n\n" + "A long message. " * 60})
    app.pump(0.4)
    for name in ("Approve", "Decline"):
        box = page.locator(f"#approvals button:text-is('{name}')").bounding_box()
        assert box["y"] + box["height"] <= 176 and box["x"] + box["width"] <= 470
    assert page.locator("#approvals .detail").bounding_box()["height"] > 60
    app.send({"kind": "answered", "id": 7})
    app.pump(0.4)
    assert page.locator(".words").is_visible()
    app.close()


def test_an_earlier_request_comes_back_with_the_up_key(screen, ai):
    app = screen(ready=True)
    page = app.page
    page.fill("#text", "timer 5 minutes")
    page.keyboard.press("Enter")
    app.pump()
    assert "instant" in page.inner_text(".at") or " s" in page.inner_text(".at")
    page.keyboard.press("ArrowUp")
    assert page.input_value("#text") == "timer 5 minutes"
    page.keyboard.press("ArrowDown")
    assert page.input_value("#text") == ""
    app.close()


@pytest.mark.parametrize("view", ["main", "bar"])
def test_which_ravi_is_a_click(screen, view):
    app = screen(view, ready=True)
    page, picked = app.page, []
    page.set_viewport_size({"width": 470, "height": 176} if view == "bar" else
                           {"width": 1000, "height": 700})
    names = [(n, "Is the drone ready? The motors came today and I have no time") for n in (
        "Ravi Kumar", "Ravi Shah", "Ravi <b>Office</b>")]
    app.brain.quick = lambda text: picked.append(
        app.brain.choose("Which Ravi?", names, "person:ravi")) or "Done."
    if view == "bar":
        app.send({"kind": "bar", "small": False})
    app.call("ask", ["message ravi"])
    app.pump(0.6)
    assert "Which Ravi?" in page.inner_text("#approvals")
    size = page.viewport_size
    for button in page.locator("#approvals button").all():
        box = button.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= size["width"]
    last = page.locator("#approvals .row button").bounding_box()
    assert last["y"] + last["height"] <= size["height"]
    page.keyboard.press("Enter")
    app.pump(0.2)
    assert not picked, "a key press picked something"
    page.click("#approvals button:has-text('Ravi <b>Office</b>')")
    app.pump(0.6)
    assert picked == ["Ravi <b>Office</b>"] and page.locator("#approvals button").count() == 0
    app.close()


def test_links_can_be_seen_and_cut(screen):
    app = screen(ready=True, timeline=True)
    links = app.brain.links
    for _ in range(3):
        links.together("app:bambu studio", "work:Wing v3")
        links.together("work:Wing v3", "person:Ravi Kumar")
    links.together("app:word", "work:Drone report")
    app.page.click("nav >> text=Memory")
    app.pump(1)
    if folder := os.environ.get("BENCHMATE_PICTURES"):
        app.page.screenshot(path=f"{folder}/memory.png")
    assert "Bambu Studio and Wing v3" in app.page.inner_text("#view")
    app.page.click("#view li:has-text('Bambu Studio and Wing v3') button")
    app.pump(1)
    assert "Bambu Studio and Wing v3" not in app.page.inner_text("#view")
    app.close()


def test_the_ai_is_installed_with_one_click(screen, monkeypatch):
    from benchmate import local_ai
    asked, there = [], threading.Event()
    monkeypatch.setattr(local_ai, "is_running", lambda: False)
    monkeypatch.setattr(local_ai, "is_ready", lambda: False)
    monkeypatch.setattr(local_ai, "what_fits", lambda: ("qwen3.5:4b", "3.4 GB"))

    def install(tell):
        asked.append(True)
        if len(asked) == 1:
            tell("Installing Ollama, the program that runs it", None)
            raise local_ai.NotInstalled("The download stopped: no space left.")
        tell("Downloading the AI, 3.4 GB", .42)
        there.wait(30)
    monkeypatch.setattr(local_ai, "install", install)
    app = screen(voice=False)
    page = app.page
    assert page.locator("#install").count() == 0  # Groq is chosen, so there is nothing to install
    page.check(".setup input[name=ai] >> nth=1")
    page.wait_for_selector("#install button")
    assert "3.4 GB" in page.inner_text("#install") and not asked  # nothing without the click
    page.click("#install button")
    app.pump(1)
    assert "no space left" in page.inner_text("#install")
    page.click("#install button:text-is('Try again')")
    app.pump(1)
    assert "42%" in page.inner_text("#install")
    if picture := os.environ.get("BENCHMATE_PICTURE"):
        page.screenshot(path=picture)
    there.set()
    app.pump(1)
    assert "on this laptop" in page.inner_text("#install")
    app.close()


def test_the_list_of_tasks_shows_steps_and_can_pause_and_stop(screen, monkeypatch):
    from benchmate.core.tasks import State
    app = screen(ready=True, voice=False)
    page, go = app.page, threading.Event()

    def think(task, text):
        while not go.wait(0.02) and not task.stop.is_set():
            app.brain.step("reading a page")
        return "Read it.", State.COMPLETED
    page.fill("#text", "make a folder called Prints in Documents")
    page.keyboard.press("Enter")
    app.pump()
    page.click("[data-page=tasks]")
    app.pump()
    page.click("#tasks summary")
    assert "Done" in page.inner_text("#tasks .state") and "Checked" in page.inner_text("#tasks ol")
    monkeypatch.setattr(app.brain, "_think", think)
    monkeypatch.setattr(app.brain, "quick", lambda text: None)
    for text in ("explain how a buck converter works", "why do motors have poles"):
        app.ask(text)
    app.pump()
    assert page.locator("#tasks button:text-is('Stop')").count() == 2
    assert page.inner_text("#running") == "2"
    page.click("[aria-label='Pause: why do motors have poles']")
    app.pump()
    assert page.locator("#tasks .state b:text-is('Paused')").count() == 1
    page.click("[aria-label='Stop: explain how a buck converter works']")
    page.click("[aria-label='Go on: why do motors have poles']")
    app.pump()
    go.set()
    app.pump()
    assert page.inner_text("#running") == ""
    assert "Stopped" in page.inner_text("#tasks") and "Read it" not in page.inner_text("#tasks")
    count = page.locator(".tasks > li").count()
    page.locator("#tasks button:text-is('Forget')").first.click()
    app.pump()
    assert page.locator(".tasks > li").count() == count - 1
    app.close()
