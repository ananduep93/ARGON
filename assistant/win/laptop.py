"""The real laptop, as the agent and the instant commands see it."""

import io
import time
from datetime import datetime
from pathlib import Path

from ..instant import SITES, Instant
from ..safety import is_search_box
from ..screen import Element, Screen
from . import apps, keys, windows


class WindowsHands:
    """For the instant commands."""

    def __init__(self):
        self.apps: dict[str, str] = {}

    def load_apps(self) -> None:
        self.apps = apps.installed()

    open_id = staticmethod(apps.open_id)
    open_page = staticmethod(apps.open_page)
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


class WindowsLaptop:
    """For the agent. Use it on one thread only."""

    def __init__(self, hands: WindowsHands, instant: Instant):
        from .uia import Reader  # loaded here so that it starts on the agent's own thread
        self.hands, self.instant, self.reader, self._front = hands, instant, Reader(), 0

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
