"""Works inside web pages in a real browser window the user can watch.

Uses the installed Edge or Chrome with a separate profile, so it never sees the
user's normal tabs, history or saved passwords. The user can sign in to sites in that window.
"""

from __future__ import annotations

import queue
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import stopping
from .reading import Found
from .steps import Step, fitting, not_there

CHANNELS = {"edge": "msedge", "chrome": "chrome", "chromium": None}
SHOWN = 80  # items the AI is shown. The others can be used by name.
SLOWEST = 25  # seconds for a website to answer
SETTLED = 6  # seconds at most until a page that keeps changing is described as it is

# Numbers everything visible that can be clicked or typed into, so the AI can say "click 7".
SCAN = """() => {
  document.querySelectorAll('[data-benchmate]').forEach(e => e.removeAttribute('data-benchmate'));
  const wanted = 'a[href],button,input,textarea,select,summary,[role=button],[role=link],' +
    '[role=tab],[role=menuitem],[role=checkbox],[role=radio],[role=option],[role=switch],' +
    '[contenteditable=true]';
  const out = [], short = (t, n) => (t || '').trim().replace(/\\s+/g, ' ').slice(0, n);
  for (const e of document.querySelectorAll(wanted)) {
    const box = e.getBoundingClientRect(), style = getComputedStyle(e);
    if (!box.width || !box.height || style.visibility === 'hidden' || e.disabled) continue;
    if (e.type === 'hidden' || out.length >= 400) continue;
    const label = short(e.getAttribute('aria-label') || (e.tagName === 'SELECT' ? '' : e.innerText)
      || e.placeholder || (e.labels && e.labels[0] && e.labels[0].innerText) || e.title ||
      e.name || e.value, 80);
    if (!label) continue;
    e.setAttribute('data-benchmate', out.length + 1);
    const role = e.getAttribute('role') || '', type = e.type || '';
    const input = /^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName) || e.isContentEditable;
    const kind = type === 'password' ? 'password'
      : /^(checkbox|radio)$/.test(type) || /^(checkbox|radio|switch)$/.test(role) ? 'option'
      : input && !/^(button|submit|reset|image)$/.test(type) ? 'field'
      : e.tagName === 'A' || role === 'link' ? 'link' : 'button';
    let holds = '', state = '';
    if (kind === 'option') state = e.checked || e.getAttribute('aria-checked') === 'true'
      ? 'on' : 'off';
    if (kind === 'field') holds = e.tagName === 'SELECT'
      ? (e.selectedOptions[0] ? e.selectedOptions[0].text : '') + ', choices: '
        + [...e.options].slice(0, 12).map(o => short(o.text, 30)).join(' | ')
      : e.isContentEditable ? short(e.innerText, 120) : short(e.value, 120);
    out.push([kind, label, holds, state]);
  }
  return out;
}"""
MARK = """() => [document.readyState, document.title, location.href,
  document.body ? document.body.innerText.length : 0,
  document.querySelectorAll('a,button,input').length].join('|')"""


class BrowserError(Exception):
    """The page did not do what was asked. The message says why."""


class Browser:
    """Playwright must stay on the thread that started it, so every call goes through a queue."""

    def __init__(self, kind: str, profile: Path, headless: bool = False):
        self.kind, self.profile, self.headless = kind, profile, headless
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._items: list[Found] = []

    def _call(self, job: Callable, most: float = 60):
        """Have a job done by the browser thread. Stop does not wait for it."""
        stopping.check()
        with self._lock:
            if not (self._thread and self._thread.is_alive()):
                self._thread = threading.Thread(target=self._loop, daemon=True, name="browser")
                self._thread.start()
        over, done, box = threading.Event(), threading.Event(), {}
        self._jobs.put((job, over, done, box))
        end = time.monotonic() + most
        while not done.wait(stopping.LOOK):
            if stopping.asked() or time.monotonic() > end:
                over.set()
                stopping.check()
                raise BrowserError("The browser did not respond.")
        error = box.get("error")
        if isinstance(error, (BrowserError, stopping.Stopped)):
            raise error
        if error:
            raise BrowserError(str(error).splitlines()[0]) from error
        return box["result"]

    def _loop(self) -> None:
        from playwright.sync_api import sync_playwright

        context = None
        with sync_playwright() as playwright:
            while True:
                job, over, done, box = self._jobs.get()
                if job is None:
                    if context:
                        context.close()
                    done.set()
                    return
                with stopping.by(over):
                    try:
                        stopping.check()
                        if context is None or not context.pages:
                            if context:
                                context.close()
                            context = playwright.chromium.launch_persistent_context(
                                str(self.profile), channel=CHANNELS[self.kind],
                                headless=self.headless, no_viewport=not self.headless)
                        page = context.pages[-1] if context.pages else context.new_page()
                        box["result"] = job(page)
                    except BaseException as error:
                        if "closed" in str(error):  # the user shut the window: start fresh
                            context = None
                        box["error"] = error
                done.set()

    def close(self) -> None:
        if self._thread and self._thread.is_alive():
            done = threading.Event()
            self._jobs.put((None, None, done, {}))
            done.wait(10)

    def open(self, url: str, look: bool = True) -> str:
        def job(page):
            page = self._act(page, lambda: page.goto(url, wait_until="commit", timeout=300), True)
            return self._describe(page) if look else ""
        return self._call(job)

    def read(self) -> str:
        return self._call(self._describe)

    def label(self, number: int) -> dict:
        found = self.numbered(number)
        return {"kind": found.kind, "label": found.label}

    def numbered(self, number: int) -> Found:
        if not 1 <= number <= len(self._items):
            raise BrowserError(f"There is no item {number} on the page. Read the page again.")
        return self._items[number - 1]

    def click(self, number: int) -> str:
        self.do(Step("click", str(number)), self.numbered(number))
        return self.shown()

    def type(self, number: int, text: str, enter: bool) -> str:
        self.do(Step("type", str(number), text, enter), self.numbered(number))
        return self.shown()

    # The same three as in desktop.py, so that steps work alike in programs and pages

    def target(self, step: Step, patience: float = 5) -> Found | None:
        if step.kind in ("press", "scroll", "wait") or not step.what:
            return None
        if step.number and step.number <= len(self._items):
            return self._items[step.number - 1]
        end = time.monotonic() + patience
        while True:
            self._call(self._scan)
            numbers, score = fitting(step.what, self._items, step.kind == "type")
            if score >= 0.75:
                return self._items[numbers[0] - 1]
            if time.monotonic() > end:
                raise BrowserError(not_there(step.what, self._items, step.kind == "type",
                                             "on this page"))
            stopping.sleep(0.15)

    def do(self, step: Step, found: Found | None) -> None:
        def job(page):
            if step.kind == "wait":
                return self._wait(page, step)
            if step.kind == "scroll":
                way = -1 if step.what == "up" else 1
                page.mouse.wheel(0, way * 700 * step.times)
                page.wait_for_timeout(250)
            elif step.kind == "press":
                self._act(page, lambda: page.keyboard.press("+".join(
                    KEY.get(k, k.capitalize() if len(k) > 1 else k)
                    for k in step.what.split("+"))))
            else:
                self._use(page, step, self._now(page, found) if found else 0)
        self._call(job)

    def shown(self) -> str:
        return self.read()

    def _use(self, page, step: Step, number: int) -> None:
        place = f'[data-benchmate="{number}"]' if number else ":focus"
        if step.kind != "type":
            how = {"double": page.dblclick}.get(step.kind, page.click)
            button = {"button": "right"} if step.kind == "right" else {}
            self._act(page, lambda: how(place, timeout=5000, no_wait_after=True, **button))
            return
        kind = page.eval_on_selector(place, "e => e.type || e.tagName")
        if kind == "password":
            raise BrowserError("Passwords are for the user to type.")
        if kind.startswith("select"):
            page.select_option(place, label=step.text, timeout=5000)
        else:
            page.fill(place, step.text, timeout=5000)
        if step.enter:
            self._act(page, lambda: page.press(place, "Enter", no_wait_after=True))

    def _act(self, page, act: Callable, goes: bool = False):
        """Do something and wait until the page has reacted and stands still. Returns the page,
        which is another one if a new tab was opened. goes: it leads to another page for sure."""
        from playwright.sync_api import Error, TimeoutError

        first, tabs, before = page, len(page.context.pages), self._mark(page)
        asked, moved, failed = [], [], []

        def request(this):
            if this.is_navigation_request() and this.frame == page.main_frame:
                asked.append(this)

        def gone(this):
            if this.is_navigation_request() and this.frame == page.main_frame and (
                    "ABORTED" not in (this.failure or "")):
                failed.append(this.failure or "no reason given")

        def frame(this):
            if this == page.main_frame:
                moved.append(this)
        watched = {"request": request, "requestfailed": gone, "framenavigated": frame}
        for name, note in watched.items():
            page.on(name, note)
        begin = time.monotonic()
        try:
            try:
                act()
            except TimeoutError:
                if not goes:
                    raise BrowserError("The page did not let me use that.") from None
            except Error as error:
                if "ERR_ABORTED" not in str(error):  # a download, or the next page came already
                    raise
            while True:
                stopping.check()
                waited = time.monotonic() - begin
                if len(page.context.pages) > tabs:
                    page = page.context.pages[-1]
                    break
                if moved or not asked and not goes and (
                        waited > 1 or self._mark(page) not in (before, "")):
                    break
                if failed:
                    raise BrowserError(f"The page could not be opened: {failed[0]}")
                if waited > SLOWEST:
                    raise BrowserError(f"The website did not answer within {SLOWEST} seconds.")
                page.wait_for_timeout(40)
        finally:
            for name, note in watched.items():
                first.remove_listener(name, note)
        self._calm(page)
        return page

    def _calm(self, page) -> None:
        begin, last = time.monotonic(), ""
        while time.monotonic() - begin < SETTLED:
            stopping.check()
            mark = self._mark(page)
            if mark and mark == last and not mark.startswith("loading") and (
                    "|0|" not in mark or mark.startswith("complete")):
                return
            last = mark
            page.wait_for_timeout(120)

    @staticmethod
    def _mark(page) -> str:
        try:
            return page.evaluate(MARK)
        except Exception:  # between two pages
            return ""

    def _wait(self, page, step: Step) -> None:
        if not step.what:
            stopping.sleep(step.times)
            return
        end = time.monotonic() + 40
        while time.monotonic() < end:
            stopping.check()
            if step.what.lower() in re.sub(r"\s+", " ", self._text(page)).lower():
                return
            page.wait_for_timeout(200)
        raise BrowserError(f'"{step.what}" did not appear.')

    def _now(self, page, found: Found) -> int:
        """The page may have changed while the user was deciding. Never act on something else."""
        before = self._items.index(found) if found in self._items else -1
        items = self._scan(page)
        same = [n for n, i in enumerate(items) if (i.kind, i.label) == (found.kind, found.label)]
        if len(same) == 1 or before in same:
            return (before if before in same else same[0]) + 1
        raise BrowserError("The page changed in the meantime. Read it again.")

    def _scan(self, page) -> list[Found]:
        self._items = [Found(kind, label, (0, 0, 0, 0), None, holds, state)
                       for kind, label, holds, state in page.evaluate(SCAN)]
        return self._items

    @staticmethod
    def _text(page) -> str:
        return page.evaluate("() => document.body ? document.body.innerText : ''")

    def _describe(self, page) -> str:
        page = page.context.pages[-1]
        items = self._scan(page)
        text = "\n".join(line.strip() for line in self._text(page).splitlines() if line.strip())
        numbered = "\n".join(f"{n}. {i.kind}: {i.label}{i.says()}"
                             for n, i in enumerate(items[:SHOWN], 1))
        if len(items) > SHOWN:
            numbered += f"\n... and {len(items) - SHOWN} more, which can be used by name"
        return f"{page.title()}\n{page.url}\n\nCAN USE:\n{numbered}\n\nTEXT:\n{text[:5000]}"


KEY = {"ctrl": "Control", "control": "Control", "esc": "Escape", "return": "Enter",
       "del": "Delete", "up": "ArrowUp", "down": "ArrowDown", "left": "ArrowLeft",
       "right": "ArrowRight", "pageup": "PageUp", "pagedown": "PageDown", "space": "Space"}
