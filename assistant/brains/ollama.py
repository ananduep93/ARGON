"""The free brain: an open model running on this laptop, through Ollama."""

import base64
import json
import os
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from . import BrainError
from .listening import HEARD, LISTENING, as_wav, read_heard, text64

ADDRESS = "http://127.0.0.1:11434"


class Ollama:
    """Nothing leaves the laptop: every request goes to 127.0.0.1."""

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
        """Get the model. Ollama checks the files itself, and picks up a broken download where it left off."""
        request = self._request("/api/pull", {"model": self.model})
        sizes: dict[str, tuple[int, int]] = {}
        try:
            with urllib.request.urlopen(request, timeout=120) as reply:
                for line in reply:
                    if cancelled():
                        return
                    news = json.loads(line)
                    if "error" in news:
                        raise BrainError(f"Ollama couldn't download the model: {news['error']}")
                    if news.get("total"):
                        sizes[news.get("digest", "")] = (news.get("completed", 0), news["total"])
                        progress(sum(d for d, _ in sizes.values()), sum(t for _, t in sizes.values()))
        except OSError as error:
            raise BrainError("The download stopped. Check the internet and press Download again.") from error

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
            raise BrainError("Ollama isn't running, so multi-step tasks can't work. Open Settings to start it.") from error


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
