"""Every AI model the app can download: what it is, how big, who made it, which licence.

Each speech file is pinned to one version and its SHA-256, so what arrives is
exactly the file that was tested, or it is thrown away.
"""

import hashlib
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
class BrainModel:
    title: str
    maker: str
    licence: str
    size: int
    note: str
    hears: bool = False  # it can listen to a recording, too


# Best first: the app uses the first one that is on the laptop. Marks are from tools/try_model.py.
BRAINS = {
    "gemma4:e4b": BrainModel("Gemma 4 E4B", "Google", "Apache 2.0", 6_600_000_000,
                             "Made the fewest mistakes in my tests, and understands long spoken Malayalam better.", True),
    "qwen3.5:4b": BrainModel("Qwen3.5 4B", "Alibaba's Qwen team", "Apache 2.0", 3_300_000_000, "Half the size, and wrong more often."),
}


class DownloadError(RuntimeError):
    """Shown to the user as it is."""


def download(model: SpeechModel, progress: Callable[[int, int], None], cancelled: Callable[[], bool] = lambda: False) -> bool:
    """Fetch every missing file. Returns False when the user cancelled."""
    model.path.mkdir(parents=True, exist_ok=True)
    before = 0
    for file in model.files:
        target = model.path / file.name
        if not (target.is_file() and target.stat().st_size == file.size):
            address = f"https://huggingface.co/{model.repo}/resolve/{model.revision}/{file.name}"
            if not _fetch(address, target, file, lambda done, start=before: progress(start + done, model.size), cancelled):
                return False
        before += file.size
    progress(model.size, model.size)
    return True


def _fetch(address: str, target: Path, file: File, progress: Callable[[int], None], cancelled: Callable[[], bool]) -> bool:
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    if have >= file.size:
        part.unlink()
        have = 0
    request = urllib.request.Request(address, headers={"Range": f"bytes={have}-"} if have else {})
    try:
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
    except OSError as error:
        raise DownloadError("The download stopped. Check the internet and press Download again.") from error
    if have != file.size or (file.sha256 and _sha256(part) != file.sha256):
        part.unlink(missing_ok=True)
        raise DownloadError(f"{file.name} didn't arrive correctly, so I removed it. Press Download to try again.")
    part.replace(target)
    return True


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def readable(size: int) -> str:
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB"
