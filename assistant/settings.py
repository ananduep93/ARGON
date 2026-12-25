"""The user's choices, kept in one small file on the laptop."""

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import APP_NAME


class Shortcut:
    """The keys that start the listening. Another app may own the first choice, as the Claude app does on some laptops."""

    choices = (("Ctrl + Alt + Space", 0x20), ("Ctrl + Alt + A", 0x41), ("Ctrl + Alt + J", 0x4A))
    name, code = choices[0]


def folder() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Settings:
    set_up: bool = False
    brain: str = "laptop"  # "laptop", "gemini", "groq" or "claude"
    cloud_voice: bool = False  # sends recordings to Google; needs the Gemini key
    voice: bool = True  # the microphone opens only for one sentence at a time, after the shortcut
    welcomed: bool = False  # the first start got the hearing models and tried the microphone
    learned: dict[str, str] = field(default_factory=dict)  # how something sounded, and the command they picked for it
    start_with_windows: bool = False
    look_for_updates: bool = True  # asks GitHub once a day whether there is a newer version
    sites: dict[str, str] = field(default_factory=lambda: {"InfinityKit": "https://www.infinitykit.online"})

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or folder() / "settings.json"
        try:
            saved = json.loads(path.read_text("utf-8"))
            known = {f.name: type(getattr(cls(), f.name)) for f in fields(cls)}
            return cls(**{k: v for k, v in saved.items() if k in known and isinstance(v, known[k])})
        except (OSError, ValueError, AttributeError):
            return cls()

    def save(self, path: Path | None = None) -> None:
        path = path or folder() / "settings.json"
        part = path.with_suffix(".part")
        part.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), "utf-8")
        part.replace(path)


def api_key(service: str) -> str | None:
    """Keys live in Windows Credential Manager, never in a file."""
    import keyring
    return keyring.get_password(APP_NAME, service)


def set_api_key(service: str, value: str | None) -> None:
    import keyring
    if value:
        keyring.set_password(APP_NAME, service, value.strip())
    elif keyring.get_password(APP_NAME, service):
        keyring.delete_password(APP_NAME, service)
