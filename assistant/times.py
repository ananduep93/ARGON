"""Where the seconds go. One line for each task, for finding out what is slow.

It holds only kinds of steps, seconds and names of AI models: nothing you said, nothing that was on the screen.

    2026-12-25 19:52  look 0.1 | AI gemini-3.5-flash-lite 0.8 | type 0.3 | press 0.5 | in all 1.9
"""

import time
from datetime import datetime
from pathlib import Path

from .settings import folder

KEPT = 300  # lines


def path() -> Path:
    return folder() / "times.txt"


class Times:
    def __init__(self):
        self._parts: list[str] = []
        self._started = time.monotonic()

    def add(self, what: str, seconds: float) -> None:
        self._parts.append(f"{what} {seconds:.1f}")

    @property
    def total(self) -> float:
        return time.monotonic() - self._started

    def save(self) -> None:
        line = " | ".join([*self._parts, f"in all {self.total:.1f}"])
        try:
            old = path().read_text("utf-8").splitlines() if path().is_file() else []
            path().write_text("\n".join([*old[1 - KEPT:], f"{datetime.now():%Y-%m-%d %H:%M}  {line}"]) + "\n", "utf-8")
        except OSError:
            pass  # a list of times is never worth a failed task
