"""The real laptop, as the agent and the instant commands see it."""

import io
import json
import re
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from ..instant import SITES, Instant, window_fits
from ..safety import OFF_LIMITS, SECRET_FIELD, is_search_box
from ..screen import Element, Screen
from ..settings import folder as own_folder
from . import apps, keys, windows

NO_BOX = "I don't see a text box with the cursor in it. Click where the words should go, and say it again."
# Programs where Enter only starts a new line.
WRITING = {"notepad.exe", "winword.exe", "wordpad.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "code.exe", "notepad++.exe"}
COPY_PICTURE = re.compile(r"copy (?:image|picture)(?: to clipboard)?", re.IGNORECASE)


class WindowsHands:
    """For the instant commands. Most of these answer with what went wrong, or with nothing when it worked."""

    def __init__(self):
        self.apps: dict[str, str] = {}
        self._reader = None
        self._before: set[int] = set()  # the windows there were before something was opened
        self._put_away = 0  # the window that was minimised last
        self.checkpoint: Callable[[], None] = lambda: None  # Esc and the mouse stop a longer job here

    @property
    def reader(self):
        if self._reader is None:
            from .uia import Reader  # loaded here so that it starts on the worker's own thread
            self._reader = Reader()
        return self._reader

    def load_apps(self) -> None:
        """Last time's list first, because Windows needs some seconds to make a new one."""
        kept = own_folder() / "apps.json"
        try:
            self.apps = {str(name): str(app_id) for name, app_id in json.loads(kept.read_text("utf-8")).items()}
        except (OSError, ValueError, AttributeError):
            pass
        if found := apps.installed():
            self.apps = found
            kept.write_text(json.dumps(found, ensure_ascii=False), "utf-8")

    def open_id(self, app_id: str) -> None:
        self._before = set(windows.on_taskbar())
        apps.open_id(app_id)

    def open_page(self, address: str, browser: str = "") -> None:
        self._before = set(windows.on_taskbar())
        apps.open_page(address, browser)

    open_path = staticmethod(apps.open_path)
    folder = staticmethod(apps.special_folder)
    press = staticmethod(keys.press)
    battery = staticmethod(apps.battery)
    lock = staticmethod(apps.lock)

    def screenshot(self) -> Path:
        from PIL import ImageGrab
        place = apps.special_folder("pictures") / "Screenshots"
        place.mkdir(parents=True, exist_ok=True)
        path = place / f"Screenshot {datetime.now():%Y-%m-%d %H%M%S}.png"
        ImageGrab.grab().save(path)
        return path

    # --- the window the user is in ---

    def wait_open(self, name: str, seconds: float = 10) -> bool:
        """What was just opened needs a moment before keys can go to it."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.checkpoint()
            front = windows.in_use()
            if front and self._fits(name, front):
                return True
            waiting = [w for w in windows.on_taskbar() if self._fits(name, w)]
            new = [w for w in waiting if w not in self._before]
            if (new or waiting and time.monotonic() > end - seconds + 2) and windows.show((new or waiting)[0], 0.3):
                return True
            time.sleep(0.05)
        return False

    def has_window(self, name: str) -> bool:
        return any(self._fits(name, w) for w in windows.on_taskbar())

    def window(self, way: str, name: str = "") -> str:
        if name:
            fitting = [w for w in windows.on_taskbar() if self._fits(name, w)]
            if way == "restore":
                fitting.sort(key=lambda w: not windows.is_minimized(w))
            if not fitting:
                return f"{name} isn't open."
            here = fitting[0]
        elif way == "restore":
            here = self._put_away if self._put_away and windows.exists(self._put_away) else windows.in_use()
        elif way == "switch":
            others = [w for w in windows.on_taskbar() if w != windows.main_window(windows.in_use())]
            here = next((w for w in others if not windows.is_minimized(w)), others[0] if others else 0)
        else:
            here = windows.in_use()
        if not here:
            return "There's no window open for that."
        if way == "close":
            return self._close(here)
        if way in ("switch", "restore"):
            return "" if windows.show(here) else "Windows didn't let me bring that window to the front."
        here = windows.main_window(here)
        windows.change(here, way)
        if way == "minimize":
            self._put_away = here
        return ""

    @staticmethod
    def _close(here: int) -> str:
        name = windows.title(here)
        if not windows.ask_to_close(here):
            return "Windows didn't let me close that window."
        end = time.monotonic() + 1.5
        while time.monotonic() < end:
            if not windows.exists(here):
                return ""
            time.sleep(0.03)
        return f"“{name}” is still open. It may be asking you something first."

    @staticmethod
    def _fits(name: str, hwnd: int) -> bool:
        return window_fits(name, windows.title(hwnd), windows.program(hwnd))

    def key(self, keys_: str) -> str:
        """Press keys in the window the user is in."""
        here, problem = self._reach()
        if problem:
            return problem
        if keys_ == "ctrl+v" and (box := self.reader.focused()) and _is_secret(box):
            return "That is a box for a password or code. Please fill it yourself."
        keys.press(keys_)
        return ""

    def enter_is_harmless(self) -> bool:
        """Enter can send a message. In a search box or on a page of writing it can't."""
        here, problem = self._reach()
        if problem:
            return False
        box = self.reader.focused()
        if windows.program(here).lower() in WRITING:
            return box is not None and box.can_type
        return box is not None and box.can_type and is_search_box(box)

    def type(self, text: str, patience: float = 0.5) -> str:
        """Write where the cursor is. It never presses Enter by itself."""
        here, problem = self._reach()
        if problem:
            return problem
        end = time.monotonic() + patience
        while not ((box := self.reader.focused()) and (box.can_type or box.is_password)):
            if time.monotonic() > end:
                return NO_BOX
            time.sleep(0.08)
        if _is_secret(box):
            return "That is a box for a password or code. Please type it yourself."
        keys.write(text)
        return ""

    def scroll(self, way: str) -> str:
        here, problem = self._reach(any_program=True)
        if problem:
            return problem
        left, top, right, bottom = windows.rect(here)
        keys.wheel((left + right) // 2, (top + bottom) // 2, 6 if way == "up" else -6)
        return ""

    def _reach(self, any_program: bool = False) -> tuple[int, str]:
        here = windows.in_use()
        if not here:
            return 0, "There's no window open for that."
        program = windows.program(here)
        if program.lower() in OFF_LIMITS and not any_program:
            return 0, f"I don't press keys in {program}, because a mistake there can damage the laptop."
        keys.let_go()
        if not windows.show(here):
            return 0, "Windows didn't let me reach that window."
        return here, ""

    # --- pictures ---

    def copy_picture(self, addresses: list[str], browser: str, paste: bool,
                     tell: Callable[[str], None] = lambda words: None) -> tuple[str, str, str]:
        """Copy the first good picture from a page of pictures and, if wanted, paste it where the user was. When the first
        page gives none, the next one is tried. Answers with the picture's name, its page and what went wrong."""
        home, name, used = windows.in_use(), None, ""
        if paste and home:
            _, problem = self._reach()
            if problem:
                return "", "", problem
        for used in addresses:
            before = set(windows.on_taskbar())
            apps.open_new_window(used, browser)
            page = self._new_window(before)
            if page:
                tell("Choosing a picture")
                if (name := self._copy_first(page)) is not None:
                    break
        if name is None:
            return "", "", ("I opened the pictures, but I couldn't copy one. Right-click the one you want, choose “Copy image”, "
                            "go back to your window and say “paste”.")
        if not paste:
            return name, used, ""
        if not home or not windows.exists(home):
            return name, used, "It's copied. Click where you want it, and say “paste”."
        tell("Pasting it")
        self.checkpoint()
        if not windows.show(home, 2):
            return name, used, "It's copied, but Windows didn't let me go back to your window. Click there and say “paste”."
        time.sleep(0.25)  # the window needs a moment to put its cursor back
        return name, used, self.key("ctrl+v")

    def _new_window(self, before: set[int], seconds: float = 12) -> int:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.checkpoint()
            for window in windows.on_taskbar():
                if window not in before and windows.show(window, 0.5):
                    return window
            time.sleep(0.05)
        return 0

    def _copy_first(self, page: int, seconds: float = 9) -> str | None:
        started, tried = time.monotonic(), []
        while time.monotonic() < started + seconds and len(tried) < 4:
            self.checkpoint()
            good = [p for p in self.reader.pictures(page) if _is_good(p, windows.rect(page)) and p.rect not in tried]
            if not good and time.monotonic() > started + 3:  # the page may not say that they are pictures
                good = [p for p in self._boxes(page) if p.rect not in tried]
            if not good:
                time.sleep(0.15)
                continue
            small, tallest = good[0], max(p.rect[3] - p.rect[1] for p in good)
            tried.append(small.rect)
            # The page shows small copies. A click opens the big one next to them.
            keys.click(*_middle(small))
            big = self._bigger(page, small, {p.rect for p in good}, tallest)
            if (big and self._copy(page, big)) or self._copy(page, self.reader.where(small)):
                return small.name or (big.name if big else "")
        return None

    def _boxes(self, page: int) -> list[Element]:
        """Links and buttons as big as a picture with a line of words under it."""
        found = []
        for e in self.reader.read(page).elements:
            left, top, right, bottom = e.rect
            if e.role in ("link", "button", "list item") and 110 <= right - left <= 700 and 110 <= bottom - top <= 600:
                upper = replace(e, rect=(left, top, right, top + (bottom - top) * 6 // 10))
                if _is_good(upper, windows.rect(page)):
                    found.append(upper)
        return found

    def _bigger(self, page: int, small: Element, had: set, tallest: int) -> Element | None:
        """The big copy: taller than everything in the rows, or bigger and with the same name."""
        end, best = time.monotonic() + 2.5, None

        def is_it(p: Element) -> bool:
            tall = p.rect[3] - p.rect[1] >= 1.25 * tallest
            return p.rect not in had and _is_good(p, windows.rect(page)) and _area(p) > 1.5 * _area(small) and (
                tall or bool(p.name) and p.name == small.name)
        while time.monotonic() < end:
            time.sleep(0.15)
            found = max(filter(is_it, self.reader.pictures(page)), key=_area, default=None)
            if found and best and found.rect == best.rect:
                time.sleep(0.4)  # the sharp version arrives a little after the first one
                return found
            best = found
        return best

    def _copy(self, page: int, picture: Element) -> bool:
        count = windows.clipboard_count()
        keys.click(*_middle(picture), right=True)
        end = time.monotonic() + 2
        while time.monotonic() < end:
            time.sleep(0.05)
            if item := next((e for e in self.reader.menu(page) if COPY_PICTURE.fullmatch(e.name.replace("&", "").strip())), None):
                self.reader.click(item)
                while time.monotonic() < end + 2:
                    if windows.clipboard_count() != count and windows.clipboard_has_picture():
                        return True
                    time.sleep(0.03)
                return False
        keys.press("escape")
        return False


def _is_secret(box: Element) -> bool:
    return box.is_password or bool(SECRET_FIELD.search(f"{box.name} {box.help}"))


def _area(picture: Element) -> int:
    left, top, right, bottom = picture.rect
    return (right - left) * (bottom - top)


def _middle(picture: Element) -> tuple[int, int]:
    left, top, right, bottom = picture.rect
    return (left + right) // 2, (top + bottom) // 2


def _is_good(picture: Element, page: tuple[int, int, int, int]) -> bool:
    """Big enough to be a result and not a logo, and its middle can be clicked."""
    left, top, right, bottom = picture.rect
    x, y = _middle(picture)
    return right - left >= 110 and bottom - top >= 80 and page[0] + 5 < x < page[2] - 5 and page[1] + 120 < y < page[3] - 10


class WindowsLaptop:
    """For the agent. Use it on one thread only."""

    def __init__(self, hands: WindowsHands, instant: Instant):
        self.hands, self.instant, self.reader, self._front = hands, instant, hands.reader, 0

    def screen(self) -> Screen:
        self._front = windows.in_front()
        self._focus()
        for _ in range(3):  # an app that is busy redrawing can answer with nothing at all
            screen = self.reader.read(self._front)
            if screen.elements or screen.texts:
                break
            time.sleep(0.25)
        return screen

    def picture(self) -> bytes:
        from PIL import ImageGrab
        image = ImageGrab.grab(bbox=windows.rect(self._front), all_screens=True)
        image.thumbnail((1280, 1280))
        out = io.BytesIO()
        image.save(out, "PNG")
        return out.getvalue()

    def open_app(self, name: str) -> str:
        target = self.instant.target(name)
        if target is None:
            near = ", ".join(sorted(self.hands.apps, key=lambda a: a.lower())[:40])
            return f"no app called {name}. Some that are here: {near}. For a website use open_site"
        if target.app_id:
            apps.open_id(target.app_id)
        else:
            apps.open_page(target.address)
        return ""

    def open_site(self, address: str) -> str:
        known = next((a for n, a in SITES.items() if n.lower() == address.lower()), None)
        apps.open_page(known or (address if "://" in address else "https://" + address))
        return ""

    def click(self, element: Element) -> str:
        if not self._focus():
            return "the window went away"
        if not self.reader.still_there(element):
            return "the window changed first, so I didn't click"
        return self.reader.click(element)

    def click_point(self, x: int, y: int) -> str:
        if not self._focus():
            return "the window went away"
        keys.click(x, y)
        return ""

    def label_at(self, x: int, y: int) -> str:
        self._focus()
        return self.reader.label_at(x, y)

    def type(self, element: Element, text: str) -> str:
        if not self._focus():
            return "the window went away"
        return self.reader.type(element, text, replace=is_search_box(element))

    def press(self, pressed: str) -> str:
        if not self._focus():
            return "the window went away"
        keys.press(pressed)
        return ""

    def scroll(self, way: str) -> str:
        left, top, right, bottom = windows.rect(self._front)
        keys.wheel((left + right) // 2, (top + bottom) // 2, 5 if way == "up" else -5)
        return ""

    def _focus(self) -> bool:
        """Our question box may have had the focus. Give it back to the window we work in."""
        if not self._front:
            return True
        for _ in range(3):
            if windows.bring_forward(self._front):
                return True
            time.sleep(0.1)
        return False
