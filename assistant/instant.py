"""Does the commands that need no AI. These take a blink, not seconds."""

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import quote_plus

from .hearing import english as spoken_english
from .hearing import sentences as spoken
from .router import Command
from .safety import OFF_LIMITS_NAMES
from .words import best_match, closeness, key

# How people say an app's name, and where it lives on the web when it isn't installed.
SITES = {
    "YouTube": "https://www.youtube.com", "Google": "https://www.google.com", "Gmail": "https://mail.google.com",
    "GitHub": "https://github.com", "WhatsApp": "https://web.whatsapp.com", "Instagram": "https://www.instagram.com",
    "Facebook": "https://www.facebook.com", "LinkedIn": "https://www.linkedin.com", "Vercel": "https://vercel.com",
    "Supabase": "https://supabase.com/dashboard", "ChatGPT": "https://chatgpt.com", "Claude": "https://claude.ai",
    "Google Maps": "https://www.google.com/maps", "Google Drive": "https://drive.google.com", "Spotify": "https://open.spotify.com",
    "Amazon": "https://www.amazon.in", "Flipkart": "https://www.flipkart.com", "Wikipedia": "https://www.wikipedia.org",
    "Hugging Face": "https://huggingface.co", "Google Calendar": "https://calendar.google.com",
}
ALSO_SAID = {
    "Google Chrome": ["chrome", "krom", "kroom", "crom"], "Microsoft Edge": ["edge", "ejj"], "Firefox": ["fayarfoks"],
    "Visual Studio Code": ["vs code", "vscode", "code"], "File Explorer": ["explorer", "files", "my computer", "this pc"],
    "WhatsApp": ["vatsaap", "vatsaappu", "vaatsap", "whatsap"], "YouTube": ["yootyoob", "yt"], "Instagram": ["insta", "instagraam"],
    "Gmail": ["jeemeyil", "jimeyil"], "Google": ["googil"], "Facebook": ["fesbukk", "fb"], "Calculator": ["kaalkulettar", "calc"],
    "Notepad": ["nottpaad", "note pad"], "Settings": ["settings", "settingsu"], "Spotify": ["spottifai"],
    "Google Maps": ["maps"], "Google Drive": ["drive"],
}
BROWSERS = {"Google Chrome": "chrome.exe", "Microsoft Edge": "msedge.exe", "Firefox": "firefox.exe", "Brave": "brave.exe"}
SEARCH = {
    "google": "https://www.google.com/search?q={}", "youtube": "https://www.youtube.com/results?search_query={}",
    "github": "https://github.com/search?q={}", "amazon": "https://www.amazon.in/s?k={}",
    "flipkart": "https://www.flipkart.com/search?q={}", "wikipedia": "https://en.wikipedia.org/w/index.php?search={}",
    "maps": "https://www.google.com/maps/search/{}", "spotify": "https://open.spotify.com/search/{}",
}
SKIP = {"node_modules", ".git", "__pycache__", ".venv", "venv", "AppData", "$RECYCLE.BIN", ".next", "dist", "build"}
# Opening one of these runs it, so a spoken file name may only show where it is.
RUNS = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jse", ".wsf", ".scr", ".com", ".reg", ".hta", ".lnk", ".url",
        ".jar", ".py", ".pyw", ".appx", ".msix", ".cpl", ".msc"}


class Hands(Protocol):
    """What the commands need from Windows. The tests use a pretend one."""

    apps: dict[str, str]

    def open_id(self, app_id: str) -> None: ...
    def open_page(self, address: str, browser: str = "") -> None: ...
    def open_path(self, path: Path) -> None: ...
    def folder(self, name: str) -> Path: ...
    def press(self, keys: str) -> None: ...
    def screenshot(self) -> Path: ...
    def battery(self) -> str: ...
    def lock(self) -> None: ...


@dataclass
class Outcome:
    message: str
    choices: list[tuple[str, Callable[[], None]]] = field(default_factory=list)  # buttons to pick from


@dataclass(frozen=True)
class Target:
    title: str
    app_id: str = ""
    address: str = ""


class Instant:
    def __init__(self, hands: Hands, my_sites: dict[str, str]):
        self.hands, self.my_sites = hands, my_sites
        self._sentences: tuple = ((), {})

    def run(self, commands: list[Command]) -> Outcome | None:
        """Do them in order. None means one of them is beyond us, so nothing was done."""
        jobs = [self._plan(c) for c in commands]
        if any(j is None for j in jobs):
            return None
        targets = [self.target(c.value) if c.kind == "open" else None for c in commands]
        messages, browser, choices = [], "", []
        for i, (command, job) in enumerate(zip(commands, jobs, strict=True)):
            later = commands[i + 1] if i + 1 < len(commands) else None
            if targets[i] and targets[i].title in BROWSERS and later and (
                    later.kind == "search" or (targets[i + 1] and targets[i + 1].address)):
                browser = BROWSERS[targets[i].title]  # "open chrome and go to..." is one step
                continue
            outcome = job(browser)
            messages.append(outcome.message)
            choices += outcome.choices
        return Outcome(" ".join(messages), choices)

    def target(self, name: str) -> Target | None:
        """What a spoken name means: the user's own sites first, then apps, then well-known sites."""
        if mine := best_match(name, list(self.my_sites), 0.8):
            return Target(mine, address=self.my_sites[mine])
        real = next((r for r, said in ALSO_SAID.items() if any(key(name) == key(s) for s in (r, *said))), None)
        installed = best_match(real or name, list(self.hands.apps), 0.86)
        if installed is None and real is None:  # "blender" should find "Blender 5.0"
            starts = [a for a in self.hands.apps if len(key(name)) > 3 and key(a.split()[0]) == key(name.split()[0])
                      and key(a).startswith(key(name))]
            installed = min(starts, key=len, default=None)
        if installed:
            return Target(real if real in BROWSERS else installed, app_id=self.hands.apps[installed])
        if site := best_match(real or name, list(SITES)):
            return Target(site, address=SITES[site])
        return None

    def sentences(self, language: str) -> dict[str, str]:
        """Every spoken command that would work on this laptop. The same object comes back until the apps change."""
        apps = sorted(a for a in self.hands.apps if not OFF_LIMITS_NAMES.search(a) and len(a) < 40)
        now = (language, tuple(apps), tuple(self.my_sites))
        if now != self._sentences[0]:
            browsers = [b for b in BROWSERS if b in self.hands.apps]
            make = spoken if language == "ml" else spoken_english
            self._sentences = (now, make(apps, [*self.my_sites, *SITES], browsers))
        return self._sentences[1]

    def _plan(self, c: Command) -> Callable[[str], Outcome] | None:
        h = self.hands
        if c.kind == "open":
            target = self.target(c.value)
            if target is None:
                return None
            if OFF_LIMITS_NAMES.search(target.title):
                return lambda _: Outcome(f"I don't open {target.title}, because a mistake there can damage the laptop.")
            if target.app_id:
                return lambda _: self._say(f"Opening {target.title}.", h.open_id, target.app_id)
            return lambda b: self._say(f"Opening {target.title}.", h.open_page, target.address, b)
        if c.kind == "search":
            address = SEARCH[c.place].format(quote_plus(c.value))
            return lambda b: self._say(f"Searching {c.place.title()} for “{c.value}”.", h.open_page, address, b)
        if c.kind == "folder":
            name = {"download": "downloads", "document": "documents", "picture": "pictures", "photos": "pictures",
                    "video": "videos"}.get(c.value, c.value)
            if name not in ("downloads", "documents", "pictures", "videos", "music", "desktop"):
                return None
            return lambda _: self._say(f"Opening {name.title()}.", h.open_path, h.folder(name))
        if c.kind == "file":
            return lambda _: self._file(c.value)
        if c.kind == "volume":
            return lambda _: self._volume(c.value)
        simple = {
            "mute": ("Sound switched.", h.press, "mute"), "desktop": ("Here's your desktop.", h.press, "win+d"),
            "media": ("Okay.", h.press, c.value), "lock": ("Locking.", h.lock),
        }
        if c.kind in simple:
            return lambda _: self._say(*simple[c.kind])
        return {
            "screenshot": lambda _: Outcome(f"Saved to {h.screenshot()}"),
            "time": lambda _: Outcome(datetime.now().strftime("It's %I:%M %p, %A %d %B.").replace("It's 0", "It's ")),
            "battery": lambda _: Outcome(h.battery()),
        }.get(c.kind)

    @staticmethod
    def _say(message: str, do: Callable, *what) -> Outcome:
        do(*what)
        return Outcome(message)

    def _volume(self, value: str) -> Outcome:
        if value in ("up", "down"):
            for _ in range(5):
                self.hands.press(f"volume {value}")
            return Outcome(f"Volume {value}.")
        wanted = min(100, int(value))
        for _ in range(50):  # one key press is 2%, so 50 always reach zero
            self.hands.press("volume down")
        for _ in range(wanted // 2):
            self.hands.press("volume up")
        return Outcome(f"Volume at {wanted // 2 * 2}%.")

    def _file(self, name: str) -> Outcome:
        found = find_files(name, [self.hands.folder(f) for f in ("desktop", "documents", "downloads", "pictures")])
        if not found:
            return Outcome(f"I didn't find a file called “{name}” in Desktop, Documents, Downloads or Pictures.")
        best = found[0]
        clear = len(found) == 1 or closeness(name, best.stem) > closeness(name, found[1].stem) + 0.15
        if clear and best.suffix.lower() not in RUNS:
            self.hands.open_path(best)
            return Outcome(f"Opening {best.name}.")
        return Outcome("Which one?" if len(found) > 1 else "This one runs a program, so I'll only show you where it is.",
                       [(f.name, lambda f=f: self.hands.open_path(f.parent if f.suffix.lower() in RUNS else f)) for f in found[:5]])


def find_files(name: str, folders: list[Path], most: int = 60_000) -> list[Path]:
    """Files whose name holds every word that was said, best first."""
    words = [k for k in (key(w) for w in name.split()) if k]
    scored, looked = [], 0
    for folder in dict.fromkeys(folders):
        for place, inside, files in os.walk(folder):
            inside[:] = [d for d in inside if d not in SKIP and not d.startswith(".")]
            for file in files:
                looked += 1
                sound = key(Path(file).stem)
                if words and all(w in sound for w in words):
                    path = Path(place, file)
                    scored.append((closeness(name, path.stem), _changed(path), path))
            if looked > most:
                break
    return [path for *_, path in sorted(scored, key=lambda s: s[:2], reverse=True)]


def _changed(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0
