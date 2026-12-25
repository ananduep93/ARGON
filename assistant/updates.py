"""Updates from this project's own GitHub releases, and from nowhere else.

    newest()   asks GitHub which release is the latest
    fetch()    downloads its installer and checks the SHA-256 that GitHub publishes for it
    install()  starts the installer quietly; it waits for this copy to close, then opens the new one

Settings and AI models live in another folder than the app, so an update never touches them.
"""

import hashlib
import json
import re
import subprocess
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import APP_NAME, REPO, VERSION
from .settings import folder

LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
OUR_FILES = f"https://github.com/{REPO}/releases/download/"
BIGGEST = 1_000_000_000


class UpdateError(RuntimeError):
    """Shown to the user as it is."""


@dataclass(frozen=True)
class Release:
    version: str
    address: str
    size: int
    sha256: str
    notes: str = ""


def number(version: str) -> tuple[int, int, int] | None:
    """'v0.2.10' becomes (0, 2, 10), so that 0.2.10 counts as newer than 0.2.9."""
    found = re.fullmatch(r"v?(\d{1,5})\.(\d{1,5})\.(\d{1,5})", version.strip())
    return tuple(int(part) for part in found.groups()) if found else None


def newest(current: str = VERSION, latest: str = LATEST, files: str = OUR_FILES) -> Release | None:
    """The latest release if it is newer than this copy, otherwise None."""
    request = urllib.request.Request(latest, headers={"Accept": "application/vnd.github+json", "User-Agent": "laptop-assistant"})
    try:
        with urllib.request.urlopen(request, timeout=15) as reply:
            data = json.loads(reply.read(2_000_000))
    except (OSError, ValueError) as error:
        raise UpdateError("I couldn't ask GitHub about updates. Check the internet and try again.") from error
    version = number(str(data.get("tag_name", "")))
    if version is None or version <= number(current) or data.get("draft") or data.get("prerelease"):
        return None
    plain = ".".join(map(str, version))
    wanted = f"{APP_NAME}-Setup-{plain}.exe"
    for asset in data.get("assets", []):
        checksum = re.fullmatch(r"sha256:([0-9a-f]{64})", str(asset.get("digest") or ""))
        address, size = str(asset.get("browser_download_url", "")), int(asset.get("size") or 0)
        if asset.get("name") == wanted and checksum and address.startswith(files) and 0 < size < BIGGEST:
            return Release(plain, address, size, checksum[1], str(data.get("body") or "")[:2000])
    return None  # a release without a complete installer is not ready to offer


def fetch(release: Release, progress: Callable[[int, int], None] = lambda done, total: None) -> Path:
    """Download the installer. It gets its real name only after its checksum is right."""
    place = folder() / "updates"
    place.mkdir(exist_ok=True)
    for old in place.iterdir():
        old.unlink()
    part, seen, done = place / "download.part", hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(urllib.request.Request(release.address, headers={"User-Agent": "laptop-assistant"}),
                                    timeout=60) as reply, part.open("wb") as out:
            while chunk := reply.read(1 << 20):
                done += len(chunk)
                if done > release.size:
                    break
                out.write(chunk)
                seen.update(chunk)
                progress(done, release.size)
    except OSError as error:
        part.unlink(missing_ok=True)
        raise UpdateError("The update didn't finish downloading. Check the internet and try again.") from error
    if done != release.size or seen.hexdigest() != release.sha256:
        part.unlink(missing_ok=True)
        raise UpdateError("The update didn't arrive correctly, so I threw it away. Nothing changed.")
    return part.rename(place / f"{APP_NAME}-Setup-{release.version}.exe")


def install(installer: Path) -> None:
    """Start the installer and return. The caller must close the app right after this."""
    subprocess.Popen([str(installer), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/UPDATE=1"], close_fds=True)


def clean_up() -> None:
    """Remove the installer of the update that brought us here."""
    for old in (folder() / "updates").glob("*"):
        try:
            old.unlink()
        except OSError:
            pass  # the installer is still closing; it goes the next time
