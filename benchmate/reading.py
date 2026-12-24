"""Reads a window in one go.

Windows describes every button, field and text for screen readers. Asking for them one by one takes
almost a second for a web page. Asking once for everything that can be seen, with all that is
needed to know about it, takes a tenth of that.
"""

from __future__ import annotations

import ctypes
import re
from dataclasses import dataclass, field

BUTTON, CHECK, COMBO, EDIT, LINK, ITEM, MENU, RADIO, SLIDER, TAB, TEXT, TREE, DATA, DOCUMENT, SPLIT = (
    50000, 50002, 50003, 50004, 50005, 50007, 50011, 50013, 50015, 50019, 50020, 50024, 50029, 50030,
    50031)
KINDS = {
    BUTTON: "button", SPLIT: "button", LINK: "link", EDIT: "field", DOCUMENT: "field",
    COMBO: "field", CHECK: "option", RADIO: "option", MENU: "menu", TAB: "tab", ITEM: "item",
    TREE: "item", DATA: "item", SLIDER: "slider",
}
TYPE, NAME, BOX, HIDDEN, ENABLED, ID, PASSWORD, VALUE, READ_ONLY, CHECKED, SELECTED, OPENED = (
    30003, 30005, 30001, 30022, 30010, 30011, 30019, 30045, 30046, 30086, 30079, 30070)
CHILDREN, DESCENDANTS = 2, 4

BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "arc"}
# Of a browser's own buttons, the AI is shown what it needs. The others are still found by name.
OF_A_BROWSER = re.compile(r"address|search bar|^back|^forward|new tab|downloads?\b", re.I)
FRAME = {"minimize", "maximize", "restore", "close", "system", "minimise", "maximise",
         "restore down", "system menu"}
SPACE = re.compile(r"\s+")


@dataclass
class Found:
    """Something in a window. The live control behind it is only made when it is used."""
    kind: str
    label: str
    box: tuple[int, int, int, int]
    element: object = None
    holds: str = ""  # what is written in a field
    state: str = ""  # on, off, selected, open
    minor: bool = False  # part of the frame or the browser, not of what the window shows


@dataclass
class View:
    """What a window shows at one moment."""
    title: str = ""
    items: list[Found] = field(default_factory=list)
    texts: list[tuple[str, tuple[int, int, int, int]]] = field(default_factory=list)
    page: tuple[int, int, int, int] | None = None  # where a browser shows the web page
    address: str = ""  # of that page

    def mark(self) -> int:
        """Changes when anything that can be seen changes."""
        return hash((self.title, tuple((i.kind, i.label, i.holds, i.state) for i in self.items),
                     tuple(t for t, _ in self.texts)))

    def empty(self) -> bool:
        """A browser with a page that has not come yet."""
        return self.page is not None and not self.texts and all(i.minor for i in self.items)


def plain(text: str, most: int = 80) -> str:
    return SPACE.sub(" ", text or "").strip()[:most]


class Reader:
    """Belongs to one thread, as everything it holds does."""

    def __init__(self, ui):
        client = ui.uiautomation._AutomationClient.instance()
        self.windows, self.make = client.IUIAutomation, ui.uiautomation.Control
        self.request = self.windows.CreateCacheRequest()
        for part in (TYPE, NAME, BOX, HIDDEN, ENABLED, ID, PASSWORD, VALUE, READ_ONLY, CHECKED,
                     SELECTED, OPENED):
            self.request.AddProperty(part)
        self.request.TreeScope = 1  # the element itself
        is_ = self.windows.CreatePropertyCondition
        kinds = None
        for kind in (*KINDS, TEXT):
            this = is_(TYPE, kind)
            kinds = this if kinds is None else self.windows.CreateOrCondition(kinds, this)
        self.usable = kinds
        self.seen = self.windows.CreateAndCondition(kinds, is_(HIDDEN, False))

    def control(self, found: Found):
        return self.make.CreateControlFromElement(found.element)

    def _all(self, root, condition) -> list:
        found = root.FindAllBuildCache(DESCENDANTS, condition, self.request)
        return [found.GetElement(i) for i in range(found.Length)]

    def view(self, handle: int, program: str = "", hidden: bool = False) -> View:
        """hidden: also what is scrolled away, which is slower."""
        root = self.windows.ElementFromHandle(handle)
        view, box = View(plain(root.CurrentName, 300)), root.CurrentBoundingRectangle
        frame = (box.left, box.top, box.right, box.bottom)
        browser = program.lower().removesuffix(".exe") in BROWSERS
        for other in popups(handle):  # open menus and dialogs come first
            try:
                self._add(view, self._all(self.windows.ElementFromHandle(other), self.seen), None)
            except Exception:  # it closed while we looked
                continue
        self._add(view, self._all(root, self.usable if hidden else self.seen),
                  None if hidden else frame)
        if browser:
            self._sort_out(view)
        else:
            for item in view.items:
                item.minor = item.kind == "button" and item.label.lower() in FRAME and (
                    item.box[1] < frame[1] + 60)
        view.items.sort(key=lambda item: item.minor)
        return view

    def _add(self, view: View, elements: list, frame: tuple | None) -> None:
        for element in elements:
            try:
                area, kind = element.CachedBoundingRectangle, element.CachedControlType
                name = plain(element.CachedName)
                box = (area.left, area.top, area.right, area.bottom)
                if frame and (box[2] <= box[0] or box[3] <= box[1] or box[2] <= frame[0]
                              or box[0] >= frame[2] or box[1] >= frame[3] or box[3] <= frame[1]):
                    continue
                if kind == TEXT:
                    if name:
                        view.texts.append((plain(element.CachedName, 400), box))
                    continue
                if not element.CachedIsEnabled:
                    continue
                sort, holds, state = KINDS[kind], "", ""
                if sort == "field":
                    name = name or element.CachedAutomationId or "text"
                    if element.CachedIsPassword:
                        sort = "password"
                    else:
                        holds = str(element.GetCachedPropertyValue(VALUE) or "")
                    if kind == DOCUMENT and element.GetCachedPropertyValue(READ_ONLY):
                        # A web page. It is what the other things are on, and not one to write in.
                        size = (box[2] - box[0]) * (box[3] - box[1])
                        old = view.page
                        if not old or size > (old[2] - old[0]) * (old[3] - old[1]):
                            view.page, view.address = box, holds
                        continue
                elif not name:
                    continue
                state = _state(element, sort)
                view.items.append(Found(sort, name, box, element, plain(holds, 200), state))
            except Exception:  # controls disappear while we look at them
                continue

    @staticmethod
    def _sort_out(view: View) -> None:
        page = view.page
        for item in view.items:
            on_page = page and item.box[1] >= page[1] - 2 and item.box[0] >= page[0] - 2 and (
                item.box[2] <= page[2] + 20)
            item.minor = not on_page and not OF_A_BROWSER.search(item.label) and (
                item.kind not in ("menu", "tab"))


def _state(element, kind: str) -> str:
    """Whether something is on, chosen or folded out, as far as it can be."""
    if kind in ("option", "button"):
        on = element.GetCachedPropertyValue(CHECKED)
        if on in (0, 1) and (kind == "option" or on):
            return "on" if on else "off"
    if kind in ("option", "tab", "item") and element.GetCachedPropertyValue(SELECTED):
        return "selected"
    return ""


def popups(handle: int) -> list[int]:
    """Menus and dialogs that belong to a window but are windows of their own, the front one
    first."""
    from ctypes import wintypes

    user32, found = ctypes.windll.user32, []
    process = wintypes.DWORD()
    user32.GetWindowThreadProcessId(handle, ctypes.byref(process))

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(other, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(other, ctypes.byref(owner))
        if other == handle or owner.value != process.value or not user32.IsWindowVisible(other):
            return True
        name = ctypes.create_unicode_buffer(80)
        user32.GetClassNameW(other, name, 80)
        area = wintypes.RECT()
        user32.GetWindowRect(other, ctypes.byref(area))
        if area.right - area.left < 24 or area.bottom - area.top < 16 or re.search(
                r"tooltip|shadow|ime\b|msctf", name.value, re.I):
            return True
        if name.value in ("#32768", "#32770") or _belongs(user32, other, handle):
            found.append(other)
        return True
    user32.EnumWindows(each, 0)
    return found


def _belongs(user32, other: int, handle: int) -> bool:
    for _ in range(4):
        other = user32.GetWindow(other, 4)  # its owner
        if other == handle:
            return True
        if not other:
            return False
    return False
