"""Reads and works the controls of a window through Windows UI Automation.

This is the same door that screen readers for blind people use, so most apps
already name their buttons and boxes here. It is far quicker and surer than
guessing from a picture.
"""

import comtypes
import comtypes.client

comtypes.client.GetModule("UIAutomationCore.dll")
from comtypes.gen import UIAutomationClient as UIA  # noqa: E402  (made by the line above)

from ..screen import Element, Screen  # noqa: E402
from . import keys, windows  # noqa: E402

ROLES = {
    50000: "button", 50002: "check box", 50003: "list box", 50004: "edit", 50005: "link", 50007: "list item",
    50011: "menu item", 50013: "radio button", 50015: "slider", 50019: "tab", 50024: "tree item", 50029: "row",
    50030: "document", 50031: "button", 50035: "column",
}
TEXT, DOCUMENT, IMAGE = 50020, 50030, 50006
WRITABLE = {50003, 50004, 50025, 50026, 50029, 50033}  # kinds of control that can be a text box when they aren't read-only
NAME, TYPE, RECT, OFFSCREEN, FOCUS, FOCUSABLE = 30005, 30003, 30001, 30022, 30008, 30009
PASSWORD, HELP, VALUE, READONLY, TOGGLE, ENABLED, CAN_TOGGLE = 30019, 30013, 30045, 30046, 30086, 30010, 30041
INVOKE, SELECT, TOGGLES, EXPAND, TEXTS = 10000, 10010, 10015, 10005, 10014
MOST = 400
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe"}


def _each(found):
    """The controls that were found. A page that is still loading can take some of them away again."""
    try:
        many = min(found.Length, MOST)
    except comtypes.COMError:
        return
    for i in range(many):
        try:
            item = found.GetElement(i)
            item.GetCachedPropertyValue(RECT)
        except comtypes.COMError:
            continue
        yield item


class Reader:
    """Make and use one of these on a single thread, as Windows asks."""

    def __init__(self):
        self.api = comtypes.CoCreateInstance(UIA.CUIAutomation8._reg_clsid_, interface=UIA.IUIAutomation2,
                                             clsctx=comtypes.CLSCTX_INPROC_SERVER)
        self.api.ConnectionTimeout = 3000  # so a frozen app can't freeze us for long
        self.api.TransactionTimeout = 6000
        self._cache = self.api.CreateCacheRequest()
        for prop in (NAME, TYPE, RECT, OFFSCREEN, FOCUS, FOCUSABLE, PASSWORD, HELP, VALUE, READONLY, TOGGLE, ENABLED, CAN_TOGGLE):
            self._cache.AddProperty(prop)
        kinds = [self.api.CreatePropertyCondition(TYPE, t) for t in (*ROLES, TEXT)]
        any_kind = kinds[0]
        for kind in kinds[1:]:
            any_kind = self.api.CreateOrCondition(any_kind, kind)
        shown = self.api.CreatePropertyCondition(OFFSCREEN, False)
        enabled = self.api.CreatePropertyCondition(ENABLED, True)
        self._wanted = self.api.CreateAndCondition(any_kind, self.api.CreateAndCondition(shown, enabled))

    def read(self, hwnd: int) -> Screen:
        """The controls and words of a window, with its open menus and pop-ups first."""
        if not hwnd:
            return Screen("Desktop", "explorer.exe")
        screen = Screen(windows.title(hwnd), windows.program(hwnd), rect=windows.rect(hwnd))
        pid = windows.process_id(hwnd)
        popups = [w for w in windows.all_windows() if w != hwnd and windows.process_id(w) == pid and not windows.title(w)]
        for window in (*popups[:3], hwnd):
            self._read_into(screen, window)
        for number, element in enumerate(screen.elements, 1):
            element.number = number
        return screen

    def _read_into(self, screen: Screen, hwnd: int) -> None:
        try:
            found = self.api.ElementFromHandle(hwnd).FindAllBuildCache(UIA.TreeScope_Descendants, self._wanted, self._cache)
        except comtypes.COMError:
            return  # the window closed while we were looking
        for item in _each(found):
            get = item.GetCachedPropertyValue
            kind, name = get(TYPE), (get(NAME) or "").strip()
            left, top, width, height = get(RECT) or (0, 0, 0, 0)
            if width < 2 or height < 2:
                continue
            if kind == TEXT:
                if name and name not in screen.texts and all(e.name != name for e in screen.elements[-3:]):
                    screen.texts.append(name)
                continue
            password, read_only = bool(get(PASSWORD)), get(READONLY) is True
            can_type = kind == 50004 and not read_only
            if kind == DOCUMENT:  # Notepad's page can be typed in, a web page can't
                can_type = not read_only and bool(get(FOCUSABLE)) and screen.process.lower() not in BROWSERS
                if not can_type:
                    continue
            value = "" if password else (get(VALUE) or "")
            if kind == DOCUMENT and not value:
                value = self._document_text(item)
            help_text = (get(HELP) or "").strip()
            toggle, has_toggle = get(TOGGLE), kind in (50000, 50002) and bool(get(CAN_TOGGLE))
            if not name and not help_text and not can_type and kind not in (50000, 50002, 50003):
                continue
            screen.elements.append(Element(
                0, ROLES[kind], name, str(value), (int(left), int(top), int(left + width), int(top + height)),
                password, bool(get(FOCUS)), can_type, ("on" if toggle == 1 else "off") if has_toggle else "",
                help_text, item))

    @staticmethod
    def _document_text(item) -> str:
        try:
            pattern = item.GetCurrentPattern(TEXTS)
            return pattern.QueryInterface(UIA.IUIAutomationTextPattern).DocumentRange.GetText(2000) if pattern else ""
        except comtypes.COMError:
            return ""

    def focused(self) -> Element | None:
        """The control that the next key would go to. None when Windows can't say."""
        try:
            item = self.api.GetFocusedElementBuildCache(self._cache)
        except (comtypes.COMError, ValueError):
            return None
        if not item:
            return None
        get = item.GetCachedPropertyValue
        try:
            get(TYPE)
        except comtypes.COMError:
            return None
        kind, password, value = get(TYPE), bool(get(PASSWORD)), get(VALUE) or ""
        can_type = kind in WRITABLE and get(READONLY) is False or kind == 50004 and get(READONLY) is not True
        if kind == DOCUMENT:  # a page in Word or Notepad, but not a web page, where letters are the site's shortcuts
            can_type = get(READONLY) is not True and windows.program(windows.in_use()).lower() not in BROWSERS
        left, top, width, height = get(RECT) or (0, 0, 0, 0)
        return Element(0, ROLES.get(kind, "other"), (get(NAME) or "").strip(), "" if password else str(value),
                       (int(left), int(top), int(left + width), int(top + height)), password, True, can_type, "",
                       (get(HELP) or "").strip(), item)

    def pictures(self, hwnd: int) -> list[Element]:
        """The pictures on a page, in the page's own order."""
        try:
            wanted = self.api.CreateAndCondition(self.api.CreatePropertyCondition(TYPE, IMAGE),
                                                 self.api.CreatePropertyCondition(OFFSCREEN, False))
            found = self.api.ElementFromHandle(hwnd).FindAllBuildCache(UIA.TreeScope_Descendants, wanted, self._cache)
        except comtypes.COMError:
            return []
        made = []
        for item in _each(found):
            left, top, width, height = item.GetCachedPropertyValue(RECT) or (0, 0, 0, 0)
            made.append(Element(0, "image", (item.GetCachedPropertyValue(NAME) or "").strip(), "",
                                (int(left), int(top), int(left + width), int(top + height)), handle=item))
        return made

    def where(self, element: Element) -> Element:
        """The same control at the place where it is now. A page moves things when something opens."""
        try:
            now = element.handle.CurrentBoundingRectangle
            if now.right > now.left and now.bottom > now.top:
                element.rect = (now.left, now.top, now.right, now.bottom)
        except (comtypes.COMError, AttributeError):
            pass
        return element

    def menu(self, hwnd: int) -> list[Element]:
        """What stands in the menu that is open over this window."""
        screen, pid = Screen("", ""), windows.process_id(hwnd)
        for window in [w for w in windows.all_windows() if w != hwnd and windows.process_id(w) == pid and not windows.title(w)][:3]:
            self._read_into(screen, window)
        return [e for e in screen.elements if e.role == "menu item"]

    def still_there(self, element: Element) -> bool:
        """The control may have changed while the user was reading the question."""
        try:
            return (element.handle.CurrentName or "").strip() == element.name
        except comtypes.COMError:
            return False

    def click(self, element: Element) -> str:
        item = element.handle
        try:
            # A list row is clicked like a person would: many apps open it only on a real click.
            if not element.can_type and element.role not in ("list item", "tree item", "row"):
                for number, interface, method in ((INVOKE, UIA.IUIAutomationInvokePattern, "Invoke"),
                                                  (SELECT, UIA.IUIAutomationSelectionItemPattern, "Select"),
                                                  (TOGGLES, UIA.IUIAutomationTogglePattern, "Toggle"),
                                                  (EXPAND, UIA.IUIAutomationExpandCollapsePattern, "Expand")):
                    pattern = item.GetCurrentPattern(number)
                    if pattern:
                        getattr(pattern.QueryInterface(interface), method)()
                        return ""
            keys.click(*self._middle(element))
            return ""
        except comtypes.COMError:
            return "the control didn't react"

    def type(self, element: Element, text: str, replace: bool) -> str:
        try:
            element.handle.SetFocus()
        except comtypes.COMError:
            keys.click(*self._middle(element))
        try:
            if not element.handle.CurrentHasKeyboardFocus:
                keys.click(*self._middle(element))
        except comtypes.COMError:
            return "the box went away"
        if element.value:
            keys.press("ctrl+a" if replace else "ctrl+end")
        keys.write(text)
        return ""

    def label_at(self, x: int, y: int) -> str:
        try:
            point = UIA.tagPOINT(x, y)
            return (self.api.ElementFromPoint(point).CurrentName or "").strip()
        except comtypes.COMError:
            return ""

    @staticmethod
    def _middle(element: Element) -> tuple[int, int]:
        left, top, right, bottom = element.rect
        return (left + right) // 2, (top + bottom) // 2
