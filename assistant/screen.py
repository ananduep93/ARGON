"""What the assistant knows about the window in front: a numbered list of controls.

The model never sees raw Windows data. It sees lines like these, and answers with
a number:

    [4] edit "Search" = "sql joins"
    [5] button "Search"
"""

import re
from dataclasses import dataclass, field

Rect = tuple[int, int, int, int]  # left, top, right, bottom, in screen pixels


@dataclass
class Element:
    number: int
    role: str
    name: str = ""
    value: str = ""
    rect: Rect = (0, 0, 0, 0)
    is_password: bool = False
    has_focus: bool = False
    can_type: bool = False
    state: str = ""  # "on", "off" or empty
    help: str = ""
    handle: object = field(default=None, repr=False, compare=False)  # the live Windows object

    def line(self) -> str:
        text = f'[{self.number}] {self.role} "{_short(self.name or self.help)}"'
        if self.is_password:
            return text + " (password box, never touch)"
        if self.value and self.value != self.name:
            text += f' = "{_short(self.value, 120)}"'
        if self.state:
            text += f" ({self.state})"
        return text + (" *cursor is here*" if self.has_focus else "")


@dataclass
class Screen:
    title: str = ""
    process: str = ""  # such as "chrome.exe"
    elements: list[Element] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)  # words shown that are not controls
    rect: Rect = (0, 0, 0, 0)

    def find(self, number: int) -> Element | None:
        return next((e for e in self.elements if e.number == number), None)

    @property
    def focused(self) -> Element | None:
        return next((e for e in self.elements if e.has_focus), None)

    def describe(self, most_controls: int = 90, most_texts: int = 40) -> str:
        lines = [f'Window: "{_short(self.title, 120)}" ({self.process or "unknown"})', "Controls:"]
        lines += [e.line() for e in self.elements[:most_controls]] or ["(none found)"]
        if len(self.elements) > most_controls:
            lines.append(f"({len(self.elements) - most_controls} more further down; scroll to reach them)")
        if self.texts:
            lines.append("Text on it: " + " | ".join(_short(t, 100) for t in self.texts[:most_texts]))
        return "\n".join(lines)

    def fingerprint(self) -> tuple:
        """Two equal fingerprints mean nothing visible has changed."""
        return (self.title, self.process,
                tuple((e.role, e.name, e.value, e.state, e.has_focus) for e in self.elements), tuple(self.texts))

    def outline(self) -> tuple:
        """The controls without what is in them. A clock, a counter or a playing video doesn't change it."""
        return re.sub(r"\d+", "0", self.title), self.process, tuple((e.role, re.sub(r"\d+", "0", e.name)) for e in self.elements)


def _short(text: str, limit: int = 70) -> str:
    text = " ".join(text.split()).replace('"', "'")
    return text if len(text) <= limit else text[: limit - 1] + "…"
