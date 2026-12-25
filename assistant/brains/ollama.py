"""The free brain: an open model running on this laptop, through Ollama."""

import base64
import json
import logging
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from .. import models
from . import BrainError
from .listening import HEARD, LISTENING, as_wav, read_heard, text64

ADDRESS = "http://127.0.0.1:11434"
NOT_RUNNING = "Ollama isn't running, so multi-step tasks can't work. Open Settings to start it."
# What Ollama says when this laptop can't get to its download site.
AWAY = re.compile(r"no such host|dial tcp|i/o timeout|connection (?:refused|reset)|forcibly closed|unreachable|no route to host|"
                  r"tls handshake|\bEOF\b", re.IGNORECASE)
log = logging.getLogger(__name__)


class Ollama:
    """Nothing leaves the laptop: every request goes to 127.0.0.1."""

    plans = True  # in tools/try_tasks.py both models got more tasks right this way, with fewer questions

    def __init__(self, model: str, keep_minutes: int = 5, address: str = ADDRESS):
        self.name, self.model, self.keep_minutes, self.address = "On this laptop", model, keep_minutes, address
        self.used = model

    def answer(self, system: str, message: str, schema: dict, picture: bytes | None = None) -> str:
        user = {"role": "user", "content": message}
        if picture:
            user["images"] = [base64.standard_b64encode(picture).decode("ascii")]
        reply = self._post("/api/chat", {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, user],
            "format": schema,  # Ollama then only lets the model write JSON of this shape
            "think": False,
            "stream": False,
            "keep_alive": f"{self.keep_minutes}m",  # then the GPU memory is free again, for games
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 800},
        }, timeout=300)
        return reply.get("message", {}).get("content", "")

    def listen(self, sound, rate: int, names: list[str]) -> dict | None:
        """What was said in a recording, for a model with ears. None when it has none or gives no usable answer."""
        try:
            reply = self._post("/v1/chat/completions", {
                "model": self.model, "temperature": 0, "max_tokens": 600, "reasoning_effort": "none",
                "response_format": {"type": "json_schema", "json_schema": {"name": "heard", "schema": HEARD}},
                "messages": [
                    {"role": "system", "content": LISTENING + "\nWrite every word in Malayalam letters."},
                    {"role": "user", "content": [
                        {"type": "input_audio", "input_audio": {"data": text64(as_wav(sound, rate)), "format": "wav"}},
                        {"type": "text", "text": "Names on this laptop: " + ", ".join(names[:45])}]}],
            }, timeout=120)
            return read_heard(reply["choices"][0]["message"]["content"])
        except (BrainError, KeyError, IndexError, TypeError):
            return None

    def is_running(self) -> bool:
        try:
            with urllib.request.urlopen(self.address + "/api/version", timeout=2):
                return True
        except OSError:
            return False

    def has_model(self) -> bool:
        return self.model in on_this_laptop(self.address)

    def download(self, progress: Callable[[int, int], None], cancelled: Callable[[], bool] = lambda: False) -> None:
        """Get the model from Ollama's site, or from Hugging Face when this laptop can't reach that site."""
        known = models.BRAINS.get(self.model)
        ways = [lambda: self._pull(progress, cancelled)]
        if known:
            ways.append(lambda: self._add_copy(known, progress, cancelled))
            if known.copy.path.is_dir():  # started before, so it goes on there
                ways.reverse()
        for way in ways:
            try:
                return way()
            except models.CantFind as error:
                log.warning("%s: %s", self.model, error.__cause__ or error)
        raise models.DownloadError(models.NO_SITE)

    def _pull(self, progress: Callable[[int, int], None], cancelled: Callable[[], bool]) -> None:
        """Ollama checks the files itself, and picks up a broken download where it left off."""
        sizes: dict[str, tuple[int, int]] = {}
        for news in self._news("/api/pull", {"model": self.model}):
            if cancelled():
                return
            if "error" in news:
                raise _pull_problem(str(news["error"]), started=any(done for done, _ in sizes.values()))
            if news.get("total"):
                sizes[news.get("digest", "")] = (news.get("completed", 0), news["total"])
                progress(sum(d for d, _ in sizes.values()), sum(t for _, t in sizes.values()))

    def _add_copy(self, model: models.BrainModel, progress: Callable[[int, int], None], cancelled: Callable[[], bool]) -> None:
        """The same model as plain files: fetch each one, check it, hand it to Ollama."""
        copy, before = model.copy, 0
        for file in copy.files:
            if not self._has_file(file):
                here = models.fetch_copy(copy, file, lambda done, start=before: progress(start + done, copy.size), cancelled)
                if here is None or cancelled():
                    return
                self._hand_over(here, file)
                here.unlink()
            before += file.size
        for news in self._news("/api/create", {"model": self.model, "files": {f.name: f"sha256:{f.sha256}" for f in copy.files},
                                               "license": f"{model.title} by {model.maker}, {model.licence}", **copy.settings}):
            if "error" in news:
                log.warning("%s: %s", self.model, news["error"])
                raise BrainError("Ollama couldn't add the model. Install the newest Ollama from ollama.com and press Try again.")
        shutil.rmtree(copy.path, ignore_errors=True)

    def _has_file(self, file: models.File) -> bool:
        question = urllib.request.Request(f"{self.address}/api/blobs/sha256:{file.sha256}", method="HEAD")
        try:
            with urllib.request.urlopen(question, timeout=10):
                return True
        except urllib.error.HTTPError:
            return False
        except OSError as error:
            raise BrainError(NOT_RUNNING) from error

    def _hand_over(self, path: Path, file: models.File) -> None:
        try:
            with path.open("rb") as data:
                request = urllib.request.Request(f"{self.address}/api/blobs/sha256:{file.sha256}", data,
                                                 {"Content-Length": str(file.size), "Content-Type": "application/octet-stream"})
                urllib.request.urlopen(request, timeout=900).close()
        except OSError as error:
            raise BrainError("Ollama didn't take the model file. Restart Ollama, check that the disk isn't full, and press "
                             "Try again.") from error

    def _news(self, path: str, body: dict):
        """Ollama tells how a long job goes, one line at a time."""
        try:
            with urllib.request.urlopen(self._request(path, body), timeout=300) as reply:
                for line in reply:
                    yield json.loads(line)
        except urllib.error.HTTPError as error:
            yield {"error": error.read(500).decode("utf-8", "replace") or f"error {error.code}"}
        except ConnectionRefusedError as error:
            raise BrainError(NOT_RUNNING) from error
        except OSError as error:
            if isinstance(getattr(error, "reason", None), ConnectionRefusedError):
                raise BrainError(NOT_RUNNING) from error
            raise BrainError("The download stopped. Check the internet and press Try again. It goes on where it was.") from error

    def _request(self, path: str, body: dict) -> urllib.request.Request:
        return urllib.request.Request(self.address + path, json.dumps(body).encode(), {"Content-Type": "application/json"})

    def _post(self, path: str, body: dict, timeout: float) -> dict:
        try:
            with urllib.request.urlopen(self._request(path, body), timeout=timeout) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise BrainError("The AI model isn't on this laptop yet. Open Settings and press Download.") from error
            raise BrainError(f"Ollama had a problem (error {error.code}). Restarting Ollama usually fixes it.") from error
        except TimeoutError as error:
            raise BrainError("The AI model took too long to answer, so I stopped.") from error
        except OSError as error:
            raise BrainError(NOT_RUNNING) from error


def _pull_problem(said: str, started: bool) -> Exception:
    """Ollama's own words are for programmers. These are for the person who has to do something about it."""
    if AWAY.search(said):
        if started:
            return BrainError("The download stopped on the way. Press Try again. It goes on where it was.")
        return models.CantFind(said)
    if "newer version" in said or "requires a" in said:
        return BrainError("This model needs a newer Ollama. Install the newest one from ollama.com, then press Try again.")
    if "space" in said:
        return BrainError("The disk is full. Make some room and press Try again.")
    return BrainError(f"Ollama couldn't download the model. It said: {said[:160]}")


def on_this_laptop(address: str = ADDRESS) -> set[str]:
    """The names of the models Ollama already has."""
    try:
        with urllib.request.urlopen(address + "/api/tags", timeout=5) as reply:
            return {str(m.get("name")) for m in json.load(reply).get("models", [])}
    except (OSError, ValueError):
        return set()


def best(wanted: list[str], address: str = ADDRESS) -> Ollama:
    """The first of these models that is on the laptop, or the first one when none is."""
    have = on_this_laptop(address)
    return Ollama(next((name for name in wanted if name in have), wanted[0]), address=address)


def installed_program() -> Path | None:
    """Where Ollama's own installer puts it on Windows."""
    path = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama app.exe"
    return path if path.is_file() else None


def start() -> bool:
    program = installed_program()
    if program is None:
        return False
    subprocess.Popen([str(program), "hidden"], close_fds=True)
    return True
