"""Esc twice stops a task. Moving the mouse pauses it.

Only while a task is running does this look at the Esc key and the pointer. It
never looks at any other key, and between tasks it looks at nothing.
"""

import threading
import time
from collections.abc import Callable

from .agent import Stopped

ESC_GAP = 0.8  # seconds between the two presses
MOVED = 25  # pixels


class Stopper:
    def __init__(self, esc_is_down: Callable[[], bool], mouse_at: Callable[[], tuple[int, int]],
                 last_own_move: Callable[[], float], on_pause: Callable[[], None] = lambda: None):
        self._esc, self._mouse, self._own_move, self._on_pause = esc_is_down, mouse_at, last_own_move, on_pause
        self._stop, self._go, self._watching = threading.Event(), threading.Event(), False
        self._go.set()
        self._quiet = 0  # above zero while the user is answering a question
        self._home = (0, 0)

    def begin(self) -> None:
        self._stop.clear()
        self._go.set()
        self._quiet, self._home, self._watching = 0, self._mouse(), True
        threading.Thread(target=self._watch, daemon=True).start()

    def end(self) -> None:
        self._watching = False

    def stop(self) -> None:
        self._stop.set()
        self._go.set()

    def go_on(self) -> None:
        self._home = self._mouse()
        self._go.set()

    def question(self, asking: bool) -> None:
        """While a question is on the screen the mouse belongs to the user."""
        self._quiet += 1 if asking else -1
        self._home = self._mouse()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def checkpoint(self) -> None:
        """The agent calls this before every step."""
        self._go.wait()
        if self._stop.is_set():
            raise Stopped

    def _watch(self) -> None:
        was_down, last_press = self._esc(), -10.0
        while self._watching:
            down, now = self._esc(), time.monotonic()
            if down and not was_down:
                if now - last_press <= ESC_GAP:
                    self.stop()
                last_press = now
            was_down = down
            self._look_at_mouse(now)
            time.sleep(0.015)

    def _look_at_mouse(self, now: float) -> None:
        at = self._mouse()
        if self._quiet or now - self._own_move() < 0.3 or not self._go.is_set():
            self._home = at
        elif abs(at[0] - self._home[0]) + abs(at[1] - self._home[1]) > MOVED:
            self._go.clear()
            self._on_pause()
