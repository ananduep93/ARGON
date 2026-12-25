"""Free models on the internet, each with the user's own key. Off until the user switches one on.

    Gemini       Google's own service, free tier. It can also listen to a recording.
    Groq         runs the open Qwen model, much bigger than the one that fits on the laptop.

Settings says what each of them does with what it gets before it can be switched on. Windows
with secret boxes are never sent (see Careful), and when a daily limit or the internet runs
out, the model on the laptop takes over.
"""

import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import numpy as np

from .. import APP_NAME, VERSION
from ..actions import SCHEMA
from . import BrainError
from .listening import HEARD, LISTENING, as_wav, read_heard, text64

GOOGLE = "https://generativelanguage.googleapis.com/v1beta"
GROQ = "https://api.groq.com/openai/v1"
# (model, how long it thinks). The first one the key can use right now takes the step. New names can go in front.
# Thinking is most of the waiting: Gemini 3.8 Flash left to itself thinks for about 11 seconds before each step.
QUICK = (("gemini-3.5-flash-lite", "minimal"), ("gemini-3.1-flash-lite", "minimal"), ("gemini-3.8-flash", "low"),
         ("gemini-3.6-flash", "low"))
STRONG = (("gemini-4-hydrogen", "low"), ("gemini-3.8-flash", "low"))  # for a step after one that went wrong, and for listening
QWEN = "qwen/qwen3.8-27b"


class CloudAway(BrainError):
    """The limit is used up or the service can't be reached. The laptop's model can go on."""

    def __init__(self, words: str, wait: float = 0, code: int = 0):
        super().__init__(words)
        self.wait = wait  # seconds until it is worth trying again, when the service says so
        self.code = code  # the service's answer, or 0 when it couldn't be reached


@dataclass(frozen=True)
class Provider:
    title: str
    company: str
    key_page: str
    note: str


PROVIDERS = {
    "gemini": Provider("Google Gemini", "Google", "https://aistudio.google.com/apikey",
                       "Free up to a daily limit that Google sets, and quick. It can also listen to you. Google may keep what is sent "
                       "and use it to improve its products."),
    "groq": Provider("Qwen 27B in the cloud, on Groq", "Groq", "https://console.groq.com/keys",
                     "Free for 100 steps a day, 2 or 3 a minute. A task takes about 3 to 10 steps. Groq says it doesn't keep what is "
                     "sent, except for up to 30 days when it looks into errors or abuse."),
}


class Gemini:
    """Each model has its own free limit, so when one has to rest the next one takes over."""

    plans, harder = True, False

    def __init__(self, key: str, quick=QUICK, strong=STRONG, address: str = GOOGLE, pause: Callable[[float], None] = time.sleep):
        self.name, self.used, self._key, self._address, self._pause = "Gemini", "", key, address, pause
        self._quick, self._strong = quick, strong
        self._rests: dict[str, float] = {}  # when a model can be asked again
        self._simpler: set[str] = set()  # models that don't take the thinking setting
        self._old_style: set[str] = set()  # models that want the older way of asking for JSON

    def check(self) -> str:
        """Try the key on a made-up window, and time it. Sends nothing of the user's."""
        from ..agent import RULES
        started = time.monotonic()
        self.answer(RULES, 'TASK FROM THE OWNER:\nopen notepad\n\nWINDOW IN FRONT:\nWindow: "Desktop"\n\nNext step as JSON:', SCHEMA)
        return f"Works. One step took {time.monotonic() - started:.1f} seconds with {self.used}."

    def answer(self, system: str, message: str, schema: dict, picture: bytes | None = None) -> str:
        parts = [{"inlineData": {"mimeType": "image/png", "data": text64(picture)}}] if picture else []
        models = (*self._strong, *self._quick) if self.harder or picture else self._quick
        return self._ask(system, [*parts, {"text": message}], schema, models)

    def listen(self, sound: np.ndarray, rate: int, names: list[str]) -> dict:
        """What was said in a recording. Names of apps, sites and folders help it to hear them."""
        raw = self._ask(LISTENING, [
            {"inlineData": {"mimeType": "audio/wav", "data": text64(as_wav(sound, rate))}},
            {"text": "Names on this laptop: " + ", ".join(names[:300])}], HEARD, (*self._strong, *self._quick))
        if (said := read_heard(raw)) is None:
            raise CloudAway("Gemini's answer about the recording wasn't usable.")
        return said

    def _ask(self, system: str, parts: list[dict], schema: dict, models) -> str:
        for _ in range(3):
            problem = None
            for model, thinking in models:
                if self._rests.get(model, 0) > time.monotonic():
                    continue
                try:
                    return self._ask_one(model, thinking, system, parts, schema)
                except CloudAway as error:
                    if not error.code:
                        raise  # no internet: another model can't help
                    problem = error
                    # A limit for one minute, a busy server, or gone for today.
                    self._rests[model] = time.monotonic() + (error.wait or (20 if error.code >= 500 else 3600))
            rest = min(self._rests[model] for model, _ in models) - time.monotonic()
            if rest > 70:
                raise problem or CloudAway("Gemini's free limit is used up for now.", code=429)
            self._pause(max(0.0, rest))
        raise CloudAway("Gemini's free limit is used up for now.", code=429)

    def _ask_one(self, model: str, thinking: str, system: str, parts: list[dict], schema: dict) -> str:
        for _ in range(3):
            shape = ({"responseMimeType": "application/json", "responseJsonSchema": schema} if model in self._old_style
                     else {"responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}})
            think = {} if model in self._simpler else {"thinkingConfig": {"thinkingLevel": thinking}}
            body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"maxOutputTokens": 8000, **shape, **think}}
            try:
                reply = _call(f"{self._address}/models/{model}:generateContent", body, {"x-goog-api-key": self._key}, "Gemini")
            except _BadRequest as error:
                told = str(error).lower()
                if "responseformat" in told or "response_format" in told:
                    self._old_style.add(model)
                elif "thinking" in told and model not in self._simpler:
                    self._simpler.add(model)
                else:
                    raise
                continue
            self.used = model
            try:
                written = reply["candidates"][0]["content"]["parts"]
            except (KeyError, IndexError, TypeError):
                return ""  # the agent treats an empty answer as unusable and asks again
            return "".join(str(p.get("text", "")) for p in written if not p.get("thought"))
        raise CloudAway("Gemini didn't understand the request.", code=400)


class Groq:
    plans = True

    def __init__(self, key: str, model: str = QWEN, address: str = GROQ, pause: Callable[[float], None] = time.sleep):
        self.name, self.model, self._key, self._address, self._pause = "Qwen in the cloud", model, key, address, pause
        self.used = model

    def check(self) -> str:
        """Try the key. Sends nothing of the user's."""
        found = _call(f"{self._address}/models", None, self._headers(), "Groq")
        if self.model not in {m.get("id") for m in found.get("data", [])}:
            raise BrainError("Your key works, but Groq no longer offers this Qwen model. Look for a newer version of this app.")
        return "Works."

    def answer(self, system: str, message: str, schema: dict, picture: bytes | None = None) -> str:
        content: list[dict] = [{"type": "text", "text": message}]
        if picture:
            content.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + text64(picture)}})
        body = {"model": self.model, "max_completion_tokens": 2000, "temperature": 0, "reasoning_effort": "low",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}}
        for _ in range(3):
            try:
                reply = _call(f"{self._address}/chat/completions", body, self._headers(), "Groq")
                return str(reply["choices"][0]["message"]["content"] or "")
            except (KeyError, IndexError, TypeError):
                return ""
            except CloudAway as error:  # the limit for one minute is small, and waiting for the next minute is fine
                if not 0 < error.wait <= 70:
                    raise
                self._pause(error.wait)
        raise CloudAway("Groq's free limit is used up for now.")

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._key}"}


class Careful:
    """Puts the laptop's model behind a cloud one.

    A window with a box for passwords, codes or cards is never sent: that step goes to the laptop's model.
    So does everything after the daily limit or the internet runs out.
    """

    def __init__(self, cloud, laptop: Callable[[], object], tell: Callable[[str], None] = lambda line: None):
        self.cloud, self._find_laptop, self.tell = cloud, laptop, tell  # Ollama is only asked when it is needed
        self.private, self._gone, self.used = False, False, ""

    @property
    def name(self) -> str:
        return "On this laptop" if self.private or self._gone else self.cloud.name

    @property
    def plans(self) -> bool:
        return getattr(self.cloud, "plans", False) and not (self.private or self._gone)

    @property
    def harder(self) -> bool:
        return getattr(self.cloud, "harder", False)

    @harder.setter
    def harder(self, yes: bool) -> None:
        if hasattr(self.cloud, "harder"):
            self.cloud.harder = yes

    def answer(self, system: str, message: str, schema: dict, picture: bytes | None = None) -> str:
        if not (self.private or self._gone):
            try:
                reply = self.cloud.answer(system, message, schema, picture)
                self.used = getattr(self.cloud, "used", "")
                return reply
            except CloudAway as error:
                if (laptop := self._laptop()) is None:
                    raise BrainError(f"{error} The model on the laptop could go on, but it isn't set up yet.") from error
                self._gone = True
                self.tell(f"{error} Going on with the model on this laptop.")
        elif (laptop := self._laptop()) is None:
            raise BrainError("This window has a box for a password or card, so I don't send it to the cloud. The model on the "
                             "laptop could go on, but it isn't set up yet.")
        self.used = getattr(laptop, "model", "laptop")
        return laptop.answer(system, message, schema, picture)

    def _laptop(self):
        found = self._find_laptop()
        return found if found.is_running() and found.has_model() else None


class _BadRequest(BrainError):
    pass


_open = threading.local()  # one kept connection to each service for each thread: a new one costs a few round trips every step


def _call(address: str, body: dict | None, headers: dict, who: str, timeout: float = 40) -> dict:
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json", "User-Agent": f"{APP_NAME}/{VERSION}", **headers}
    try:
        code, answered, raw = _send(address, data, headers, timeout)
    except (OSError, http.client.HTTPException) as error:
        raise CloudAway(f"I can't reach {who} right now.") from error
    try:
        reply = json.loads(raw)
    except ValueError:
        reply = None
    if code == 200 and isinstance(reply, dict):
        return reply
    problem = (reply.get("error") if isinstance(reply, dict) else None) or {}
    told = str(problem.get("message", "")) if isinstance(problem, dict) else str(problem)
    _raise(code, told, who, _wait(answered.get("Retry-After") or "", problem))
    raise AssertionError  # _raise always raises


def _send(address: str, data: bytes | None, headers: dict, timeout: float) -> tuple[int, dict, bytes]:
    place = urlsplit(address)
    if urllib.request.getproxies().get(place.scheme):  # urllib knows how to go through a proxy
        try:
            with urllib.request.urlopen(urllib.request.Request(address, data, headers), timeout=timeout) as reply:
                return reply.status, dict(reply.headers), reply.read()
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers), error.read()
    lines = _open.__dict__.setdefault("lines", {})
    kept = lines.pop((place.scheme, place.netloc), None)
    for line in filter(None, (kept, "new")):
        if line == "new":
            kind = http.client.HTTPSConnection if place.scheme == "https" else http.client.HTTPConnection
            line = kind(place.netloc, timeout=timeout)
        try:
            line.request("GET" if data is None else "POST", place.path + (f"?{place.query}" if place.query else ""), data, headers)
            reply = line.getresponse()
            raw = reply.read()
        except (ConnectionError, http.client.HTTPException):
            line.close()
            if line is not kept:
                raise
            continue  # the service had closed the kept connection, which is normal after a pause
        lines[place.scheme, place.netloc] = line
        return reply.status, dict(reply.getheaders()), raw
    raise AssertionError


def _wait(header: str, problem) -> float:
    """How many seconds until the next try makes sense. 0 when the service doesn't say, or when a whole day is used up."""
    details = problem.get("details") if isinstance(problem, dict) else None
    told = json.dumps(details or [])
    if "PerDay" in told or '"quotaValue": "0"' in told:
        return 0
    found = re.search(r'"retryDelay": "(\d+(?:\.\d+)?)s"', told) or re.fullmatch(r"(\d+(?:\.\d+)?)", header.strip())
    return float(found[1]) if found else 0


def _raise(code: int, told: str, who: str, wait: float = 0) -> None:
    if code in (401, 403) or (code == 400 and "api key" in told.lower()):
        raise BrainError(f"{who} didn't accept your key. Check it in Settings.")
    if code == 429:
        raise CloudAway(f"{who}'s free limit is used up for now.", wait, code)
    if code == 402:
        raise CloudAway(f"{who} wants payment for this, so I stopped using it.", code=code)
    if code == 404:
        raise CloudAway(f"{who} doesn't offer this free model right now.", code=code)
    if code == 400:
        raise _BadRequest(f"{who} didn't understand the request: {told[:200]}")
    raise CloudAway(f"{who} has a problem right now (error {code}).", wait, code)
