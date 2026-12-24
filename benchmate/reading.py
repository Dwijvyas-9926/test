"""Reads a window in one go.

Windows describes every button, field and text for screen readers. Asking for them one by one takes
almost a second for a web page. Asking once for everything that can be seen, with all that is
needed to know about it, takes a tenth of that.
"""

from __future__ import annotations

import ctypes
import re
from dataclasses import dataclass, field

BUTTON, CHECK, COMBO, EDIT, LINK, IMAGE, ITEM, MENU = (
    50000, 50002, 50003, 50004, 50005, 50006, 50007, 50011)
RADIO, SLIDER, TAB, TEXT, TREE, DATA, DOCUMENT, SPLIT = (
    50013, 50015, 50019, 50020, 50024, 50029, 50030, 50031)
KINDS = {
    BUTTON: "button", SPLIT: "button", LINK: "link", EDIT: "field", DOCUMENT: "field",
    COMBO: "field", CHECK: "option", RADIO: "option", MENU: "menu", TAB: "tab", ITEM: "item",
    TREE: "item", DATA: "item", SLIDER: "slider",
}
TYPE, NAME, BOX, HIDDEN, ENABLED, ID, PASSWORD, VALUE, READ_ONLY, CHECKED, SELECTED = (
    30003, 30005, 30001, 30022, 30010, 30011, 30019, 30045, 30046, 30086, 30079)
DESCENDANTS, SUBTREE = 4, 7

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
    goes: str = ""  # the address a link leads to

    def says(self) -> str:
        """What a field already contains, so the AI can check its own typing, or if it is on."""
        if self.state:
            return f" ({self.state})"
        same = not self.holds or self.holds == self.label
        return "" if same else f' (holds "{self.holds[:200]}")'


@dataclass
class View:
    """What a window shows at one moment."""
    title: str = ""
    items: list[Found] = field(default_factory=list)
    texts: list[tuple[str, tuple[int, int, int, int]]] = field(default_factory=list)
    page: tuple[int, int, int, int] | None = None  # where a browser shows the web page
    address: str = ""  # of that page
    frame: tuple[int, int, int, int] = (0, 0, 0, 0)  # of the whole window

    def mark(self) -> int:
        """Changes when anything that can be seen changes."""
        return hash((self.title, tuple((i.kind, i.label, i.holds, i.state) for i in self.items),
                     tuple(t for t, _ in self.texts)))

    browser: bool = False

    def empty(self) -> bool:
        """A browser whose page has not come yet."""
        if not self.browser:
            return False
        # Without a page, whatever is below the browser's own bars has to do
        left, top, right, bottom = self.page or (
            self.frame[0], self.frame[1] + 140, self.frame[2], self.frame[3])
        return not any(
            left <= box[0] and top <= box[1] and box[3] <= bottom + 2000
            for box in (*(i.box for i in self.items), *(b for _, b in self.texts)))


@dataclass
class Part:
    """Anything in a window, with what is inside it."""
    element: object
    kind: int
    name: str
    box: tuple[int, int, int, int]
    hidden: bool

    def children(self) -> list[Part]:
        inside = self.element.GetCachedChildren()
        return [_part(inside.GetElement(i)) for i in range(inside.Length)] if inside else []


def _part(element) -> Part:
    area = element.CachedBoundingRectangle
    return Part(element, element.CachedControlType, element.CachedName or "",
                (area.left, area.top, area.right, area.bottom), bool(element.CachedIsOffscreen))


def plain(text: str, most: int = 80) -> str:
    return SPACE.sub(" ", text or "").strip()[:most]


class Reader:
    """Belongs to one thread, as everything it holds does."""

    def __init__(self, ui):
        client = ui.uiautomation._AutomationClient.instance()
        self.windows, self.make = _impatient(client), ui.uiautomation.Control
        self.request = self._request(1, TYPE, NAME, BOX, HIDDEN, ENABLED, ID, PASSWORD, VALUE,
                                     READ_ONLY, CHECKED, SELECTED)
        self.whole = self._request(SUBTREE, TYPE, NAME, BOX, HIDDEN)
        # Also the pieces a row or a button is made of, which are left out otherwise
        self.whole.TreeFilter = self.windows.RawViewCondition
        self.walker = self.windows.RawViewWalker
        is_ = self.windows.CreatePropertyCondition
        kinds = None
        for kind in (*KINDS, TEXT):
            this = is_(TYPE, kind)
            kinds = this if kinds is None else self.windows.CreateOrCondition(kinds, this)
        self.usable = kinds
        self.seen = self.windows.CreateAndCondition(kinds, is_(HIDDEN, False))

    def _request(self, scope: int, *parts: int):
        request = self.windows.CreateCacheRequest()
        for part in parts:
            request.AddProperty(part)
        request.TreeScope = scope
        return request

    def find(self, handle: int, name: str, kind: int):
        """The control with this automation id, or None. A box in a combo box is found too."""
        is_, both = self.windows.CreatePropertyCondition, self.windows.CreateAndCondition
        root = self.windows.ElementFromHandle(handle)
        found = root.FindFirst(DESCENDANTS, both(is_(ID, name), is_(TYPE, kind)))
        if not found and (around := root.FindFirst(
                DESCENDANTS, both(is_(ID, name), is_(TYPE, COMBO)))):
            found = around.FindFirst(DESCENDANTS, is_(TYPE, kind))
        return self.make.CreateControlFromElement(found) if found else None

    def tree(self, handle: int) -> Part:
        """Everything in a window, with what is inside what."""
        return _part(self.windows.ElementFromHandleBuildCache(handle, self.whole))

    def first_text(self, found: Found) -> str:
        """The first words inside a row of a list, which is the name in every chat program."""
        waiting, looked = [_part(found.element.BuildUpdatedCache(self.whole))], 0
        while waiting and looked < 40:
            looked, part = looked + 1, waiting.pop()
            if part.kind == TEXT and re.search(r"[^\W\d_]{2}", name := plain(part.name)):
                return name
            waiting.extend(reversed(part.children()))
        return ""

    def same(self, found: Found) -> bool:
        """Whether it is still there and still says the same."""
        try:
            name = plain(found.element.CurrentName)
            if found.kind in ("field", "password"):
                name = name or found.element.CurrentAutomationId or "text"
            return name == found.label and bool(self.walker.GetParentElement(found.element))
        except Exception:
            return False

    def control(self, found: Found):
        return self.make.CreateControlFromElement(found.element)

    def _all(self, root, condition) -> list:
        found = root.FindAllBuildCache(DESCENDANTS, condition, self.request)
        return [found.GetElement(i) for i in range(found.Length)]

    def view(self, handle: int, program: str = "", hidden: bool = False) -> View:
        """hidden: also what is scrolled away, which is slower."""
        root = self.windows.ElementFromHandle(handle)
        view, box = View(plain(root.CurrentName, 300)), root.CurrentBoundingRectangle
        frame = view.frame = (box.left, box.top, box.right, box.bottom)
        view.browser = program.lower().removesuffix(".exe") in BROWSERS
        for other in popups(handle):  # open menus and dialogs come first
            try:
                self._add(view, self._all(self.windows.ElementFromHandle(other), self.seen), None)
            except Exception:  # it closed while we looked
                continue
        self._add(view, self._all(root, self.usable if hidden else self.seen),
                  None if hidden else frame)
        if view.browser:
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
                sort, holds = KINDS[kind], ""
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
                goes = str(element.GetCachedPropertyValue(VALUE) or "") if kind == LINK else ""
                view.items.append(Found(sort, name, box, element, plain(holds, 200),
                                        _state(element, sort), False, goes))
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


def _impatient(client):
    """A program that hangs is given up after 6 seconds instead of 20."""
    try:
        from comtypes.client import CreateObject

        windows = CreateObject("{e22ad333-b25f-460c-83d0-0581107395c9}",
                               interface=client.UIAutomationCore.IUIAutomation2)
        windows.ConnectionTimeout, windows.TransactionTimeout = 2000, 6000
        client.IUIAutomation, client.ViewWalker = windows, windows.RawViewWalker
    except Exception:  # before Windows 8
        pass
    return client.IUIAutomation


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
