"""Works inside web pages in a real browser window the user can watch.

Uses the installed Edge or Chrome with a separate profile, so it never sees the
user's normal tabs, history or saved passwords. The user can sign in to sites in that window.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from pathlib import Path

CHANNELS = {"edge": "msedge", "chrome": "chrome", "chromium": None}

# Numbers everything visible that can be clicked or typed into, so the AI can say "click 7".
SCAN = """() => {
  document.querySelectorAll('[data-benchmate]').forEach(e => e.removeAttribute('data-benchmate'));
  const wanted = 'a[href],button,input,textarea,select,[role=button],[role=link],[role=tab],' +
    '[role=menuitem],[role=checkbox],[contenteditable=true]';
  const out = [];
  for (const e of document.querySelectorAll(wanted)) {
    const box = e.getBoundingClientRect(), style = getComputedStyle(e);
    if (!box.width || !box.height || style.visibility === 'hidden' || e.disabled) continue;
    if (e.type === 'hidden' || out.length >= 80) continue;
    const label = (e.getAttribute('aria-label') || e.innerText || e.placeholder || e.name ||
      (e.labels && e.labels[0] && e.labels[0].innerText) || e.title || e.value || '')
      .trim().replace(/\\s+/g, ' ').slice(0, 80);
    if (!label) continue;
    e.setAttribute('data-benchmate', out.length + 1);
    const kind = e.type === 'password' ? 'password' : e.tagName === 'A' ? 'link'
      : /^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName) && !/^(button|submit)$/.test(e.type)
      ? 'field' : 'button';
    out.push({kind, label});
  }
  return out;
}"""


class BrowserError(Exception):
    """The page did not do what was asked. The message says why."""


class Browser:
    """Playwright must stay on the thread that started it, so every call goes through a queue."""

    def __init__(self, kind: str, profile: Path, headless: bool = False):
        self.kind, self.profile, self.headless = kind, profile, headless
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._items: list[dict] = []

    def _call(self, job: Callable):
        with self._lock:
            if not (self._thread and self._thread.is_alive()):
                self._thread = threading.Thread(target=self._loop, daemon=True, name="browser")
                self._thread.start()
        done, box = threading.Event(), {}
        self._jobs.put((job, done, box))
        if not done.wait(90):
            raise BrowserError("The browser did not respond.")
        if "error" in box:
            raise BrowserError(str(box["error"]).splitlines()[0]) from box["error"]
        return box["result"]

    def _loop(self) -> None:
        from playwright.sync_api import sync_playwright

        context = None
        with sync_playwright() as playwright:
            while True:
                job, done, box = self._jobs.get()
                if job is None:
                    if context:
                        context.close()
                    done.set()
                    return
                try:
                    if context is None or not context.pages:
                        if context:
                            context.close()
                        context = playwright.chromium.launch_persistent_context(
                            str(self.profile), channel=CHANNELS[self.kind], headless=self.headless,
                            no_viewport=not self.headless,
                        )
                    page = context.pages[-1] if context.pages else context.new_page()
                    box["result"] = job(page)
                except Exception as error:
                    if "closed" in str(error):  # the user shut the window: start fresh next time
                        context = None
                    box["error"] = error
                done.set()

    def close(self) -> None:
        if self._thread and self._thread.is_alive():
            done = threading.Event()
            self._jobs.put((None, done, {}))
            done.wait(10)

    def open(self, url: str) -> str:
        def job(page):
            page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            return self._describe(page)
        return self._call(job)

    def read(self) -> str:
        return self._call(self._describe)

    def label(self, number: int) -> dict:
        if not 1 <= number <= len(self._items):
            raise BrowserError(f"There is no item {number} on the page. Read the page again.")
        return self._items[number - 1]

    def click(self, number: int) -> str:
        expected = self.label(number)

        def job(page):
            self._same(page, number, expected)
            page.click(f'[data-benchmate="{number}"]', timeout=10_000)
            page.wait_for_timeout(1200)
            return self._describe(page.context.pages[-1])  # a click may open a new tab
        return self._call(job)

    def type(self, number: int, text: str, enter: bool) -> str:
        expected = self.label(number)

        def job(page):
            self._same(page, number, expected)
            selector = f'[data-benchmate="{number}"]'
            if page.eval_on_selector(selector, "e => e.tagName") == "SELECT":
                page.select_option(selector, label=text, timeout=10_000)
            else:
                page.fill(selector, text, timeout=10_000)
            if enter:
                page.press(selector, "Enter")
                page.wait_for_timeout(1200)
            return self._describe(page)
        return self._call(job)

    def _same(self, page, number: int, expected: dict) -> None:
        """The page may have changed while the user was deciding. Never act on something else."""
        if self._scan(page)[number - 1:number] != [expected]:
            raise BrowserError("The page changed in the meantime. Read it again.")

    def _scan(self, page) -> list[dict]:
        self._items = page.evaluate(SCAN)
        return self._items

    def _describe(self, page) -> str:
        items = self._scan(page)
        text = page.evaluate("() => document.body ? document.body.innerText : ''")
        text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
        numbered = "\n".join(f"{n}. {i['kind']}: {i['label']}" for n, i in enumerate(items, 1))
        return f"{page.title()}\n{page.url}\n\nCAN USE:\n{numbered}\n\nTEXT:\n{text[:5000]}"
