"""Every AI model the app can download: what it is, how big, who made it, which licence.

Each file from Hugging Face is pinned to one version and its SHA-256, so what
arrives is exactly the file that was tested, or it is thrown away.
"""

import hashlib
import http.client
import shutil
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .settings import folder


@dataclass(frozen=True)
class File:
    name: str
    size: int
    sha256: str = ""


@dataclass(frozen=True)
class SpeechModel:
    language: str
    title: str
    maker: str
    licence: str
    kind: str  # the name onnx-asr knows it by
    repo: str
    revision: str
    files: tuple[File, ...]

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def path(self) -> Path:
        return folder() / "speech" / f"{self.language}-{self.revision[:8]}"

    @property
    def ready(self) -> bool:
        return all((self.path / f.name).is_file() and (self.path / f.name).stat().st_size == f.size for f in self.files)


SPEECH = {
    "en": SpeechModel(
        "en", "Parakeet 0.6B v2 (English)", "NVIDIA", "CC BY 4.0", "nemo-parakeet-tdt-0.6b-v2",
        "istupakov/parakeet-tdt-0.6b-v2-onnx", "adf8a747f5575a5305f17542fba5c695b2adea18",
        (File("encoder-model.int8.onnx", 652184014, "3e0581fda6ab843888b51e56d7ee78b6d5bc3237ec113af1f732d1d5286aa155"),
         File("decoder_joint-model.int8.onnx", 8998286, "a449f49acd68979d418651dd2dcb737cc0f1bf0225e009e29ee326354edbf7d3"),
         File("vocab.txt", 9384), File("config.json", 97))),
    "ml": SpeechModel(
        "ml", "IndicConformer (Malayalam)", "AI4Bharat, IIT Madras", "MIT", "nemo-conformer-ctc",
        "OpenVoiceOS/ai4bharat-indicconformer-ml-onnx", "e3c79c0a33835432119fd27bf7d53a40138a6401",
        (File("model.int8.onnx", 137677313, "e1d1bfd48ecc92d3731b40f14e4ed68741b7365d42835ae0fab87ea2fdb9a415"),
         File("vocab.txt", 2823), File("config.json", 119))),
}


@dataclass(frozen=True)
class Copy:
    """The same model as plain files on Hugging Face, for when Ollama's own download site can't be reached."""

    repo: str
    revision: str
    files: tuple[File, ...]
    settings: dict  # what Ollama has to know to talk to it

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def path(self) -> Path:
        return folder() / "models" / self.revision[:8]


@dataclass(frozen=True)
class BrainModel:
    title: str
    maker: str
    licence: str
    size: int
    note: str
    copy: Copy
    hears: bool = False  # it can listen to a recording, too


# Best first: the app uses the first one that is on the laptop. Marks are from tools/try_model.py.
BRAINS = {
    "gemma4:e4b": BrainModel(
        "Gemma 4 E4B", "Google", "Apache 2.0", 6_600_000_000,
        "Made the fewest mistakes in my tests, and understands long spoken Malayalam better.",
        Copy("google/gemma-4-E4B-it-qat-q4_0-gguf", "4b4a2c1d584be7264f87aac328a1bc739ce81b6c", (
            File("gemma-4-E4B_q4_0-it.gguf", 5154941280, "676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee"),
            File("gemma-4-E4B-it-mmproj.gguf", 991552256, "7498a37cb619e55f2fcf87eb931f56e99389ed6d432e4c5c66110694c0d65578")),
             {"renderer": "gemma4", "parser": "gemma4"}), hears=True),
    "qwen3.5:4b": BrainModel(
        "Qwen3.5 4B", "Alibaba's Qwen team", "Apache 2.0", 3_300_000_000, "Half the size, and wrong more often.",
        Copy("ggml-org/Qwen3.5-4B-GGUF", "8d43d974efc48399cb58957ad49c8b26bf5a109c", (
            File("Qwen3.5-4B-Q4_K_M.gguf", 3032091584, "217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14"),
            File("mmproj-Qwen3.5-4B-Q8_0.gguf", 366894560, "5a5ba634d46f9888599963bfc52194eadf099e1efdbee46d71957d911cf62654")),
             {"renderer": "qwen3.5", "parser": "qwen3.5"})),
}


class DownloadError(RuntimeError):
    """Shown to the user as it is."""


class CantFind(DownloadError):
    """The laptop couldn't reach the site at all, so another site may still work."""


NO_SITE = ("Your laptop can't find the download sites. Open any website: if none open, the internet is off. If they do, your Wi-Fi "
           "is blocking or losing these sites, so try your phone's hotspot or another Wi-Fi.")


def download(model: SpeechModel, progress: Callable[[int, int], None], cancelled: Callable[[], bool] = lambda: False) -> bool:
    """Fetch every missing file. Returns False when the user cancelled."""
    model.path.mkdir(parents=True, exist_ok=True)
    before = 0
    for file in model.files:
        target = model.path / file.name
        if not (target.is_file() and target.stat().st_size == file.size):
            def told(done: int, start: int = before) -> None:
                progress(start + done, model.size)
            if not _fetch(_address(model, file), target, file, told, cancelled):
                return False
        before += file.size
    progress(model.size, model.size)
    return True


def download_ears(progress: Callable[[int, int], None], cancelled: Callable[[], bool] = lambda: False,
                  waiting: Callable[[str], None] = lambda words: None, pause: Callable[[float], None] = time.sleep) -> bool:
    """Both hearing models, one after the other. When the internet drops, it goes on by itself from where it was."""
    total, before = sum(m.size for m in SPEECH.values()), 0
    for model in SPEECH.values():
        failed, most = 0, 0

        def told(done: int, _size: int, start: int = before) -> None:
            nonlocal failed, most
            if done > most:
                failed, most = 0, done
            progress(start + done, total)
        while True:
            try:
                if not download(model, told, cancelled):
                    return False
                break
            except DownloadError:
                failed += 1
                if failed > 10:
                    raise
                waiting("The internet dropped. I go on from here as soon as it's back.")
                for _ in range(min(6 * failed, 30)):
                    if cancelled():
                        return False
                    pause(0.5)
        before += model.size
    return True


def _address(model: SpeechModel | Copy, file: File) -> str:
    return f"https://huggingface.co/{model.repo}/resolve/{model.revision}/{file.name}"


def fetch_copy(copy: Copy, file: File, progress: Callable[[int], None], cancelled: Callable[[], bool]) -> Path | None:
    """One checked file of a copy, or None when the user cancelled. Ollama gets it next, and then it can go."""
    copy.path.mkdir(parents=True, exist_ok=True)
    target = copy.path / file.name
    if target.is_file() and target.stat().st_size == file.size:
        return target
    part = target.with_name(target.name + ".part")
    needed = 2 * file.size - (part.stat().st_size if part.is_file() else 0) + 1_000_000_000  # once here, once in Ollama
    if shutil.disk_usage(copy.path).free < needed:
        raise DownloadError(f"This needs {readable(needed)} of free space on the disk for a moment. Make some room and try again.")
    return target if _fetch(_address(copy, file), target, file, progress, cancelled) else None


def _fetch(address: str, target: Path, file: File, progress: Callable[[int], None], cancelled: Callable[[], bool]) -> bool:
    part = target.with_name(target.name + ".part")
    while True:
        before = part.stat().st_size if part.is_file() else 0
        try:
            if not _fetch_on(address, part, file, progress, cancelled):
                return False
        except (OSError, http.client.HTTPException) as error:
            if _no_such_site(error):
                raise CantFind(NO_SITE) from error
            if part.is_file() and part.stat().st_size > before:
                continue  # it broke off on the way, so it goes on from there
            raise DownloadError("The download stopped. Check the internet and press Try again. It goes on where it was.") from error
        have = part.stat().st_size
        if have < file.size and have > before:
            continue
        break
    if have != file.size or (file.sha256 and _sha256(part) != file.sha256):
        part.unlink(missing_ok=True)
        raise DownloadError(f"{file.name} didn't arrive correctly, so I removed it. Press Try again.")
    part.replace(target)
    return True


def _fetch_on(address: str, part: Path, file: File, progress: Callable[[int], None], cancelled: Callable[[], bool]) -> bool:
    have = part.stat().st_size if part.is_file() else 0
    if have == file.size:
        return True  # complete, and only the check was missing
    if have > file.size:
        part.unlink()
        have = 0
    request = urllib.request.Request(address, headers={"Range": f"bytes={have}-"} if have else {})
    with urllib.request.urlopen(request, timeout=60) as reply:
        if have and reply.status != 206:  # the server started again from the top
            have = 0
        with part.open("ab" if have else "wb") as out:
            while chunk := reply.read(1 << 20):
                if cancelled():
                    return False
                out.write(chunk)
                have += len(chunk)
                progress(min(have, file.size))
    return True


def _no_such_site(error: Exception) -> bool:
    if isinstance(error, urllib.error.HTTPError):
        return False
    reason = getattr(error, "reason", error)
    return isinstance(reason, (socket.gaierror, ConnectionRefusedError)) or "unreachable" in str(reason).lower()


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def readable(size: int) -> str:
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB"
