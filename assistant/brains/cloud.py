"""Free models on the internet, each with the user's own key. Off until the user switches one on.

    Gemini       Google's own service, free tier. It can also listen to a recording.
    Groq         runs the open Qwen model, much bigger than the one that fits on the laptop.

Settings says what each of them does with what it gets before it can be switched on. Windows
with secret boxes are never sent (see Careful), and when a daily limit or the internet runs
out, the model on the laptop takes over.
"""

import base64
import io
import json
import time
import urllib.error
import urllib.request
import wave
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .. import APP_NAME, VERSION
from . import BrainError

GOOGLE = "https://generativelanguage.googleapis.com/v1beta"
GROQ = "https://api.groq.com/openai/v1"
# The first of these that the user's key can use. New names can go in front.
GEMINI_MODELS = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash")
QWEN = "qwen/qwen3.8-27b"


class CloudAway(BrainError):
    """The limit is used up or the service can't be reached. The laptop's model can go on."""

    def __init__(self, words: str, wait: float = 0):
        super().__init__(words)
        self.wait = wait  # seconds until it is worth trying again, when the service says so


@dataclass(frozen=True)
class Provider:
    title: str
    company: str
    key_page: str
    note: str


PROVIDERS = {
    "gemini": Provider("Google Gemini", "Google", "https://aistudio.google.com/apikey",
                       "Free up to a daily limit that Google sets. It can also listen to you. Google may keep what is sent and use it "
                       "to improve its products."),
    "groq": Provider("Qwen 27B in the cloud, on Groq", "Groq", "https://console.groq.com/keys",
                     "Free for 100 steps a day, 2 or 3 a minute. A task takes about 3 to 10 steps. Groq says it doesn't keep what is "
                     "sent, except for up to 30 days when it looks into errors or abuse."),
}
HEARD = {
    "type": "object", "additionalProperties": False, "required": ["heard", "request", "sure"],
    "properties": {
        "heard": {"type": "string", "description": "exactly what was said, word for word"},
        "request": {"type": "string", "description": "the same request with misheard names put right, nothing added"},
        "sure": {"type": "boolean", "description": "false when a name, a person or the action could be something else"},
    },
}


class Gemini:
    def __init__(self, key: str, model: str = "", address: str = GOOGLE):
        self.name, self._key, self._model, self._address, self._old_style = "Gemini", key, model, address, False

    @property
    def model(self) -> str:
        if not self._model:
            self._model = self._choose()
        return self._model

    def check(self) -> str:
        """Try the key. Sends nothing of the user's."""
        return f"Works, with {self.model}."

    def answer(self, system: str, message: str, schema: dict, picture: bytes | None = None) -> str:
        parts = [{"inlineData": {"mimeType": "image/png", "data": _text64(picture)}}] if picture else []
        return self._ask(system, [*parts, {"text": message}], schema)

    def listen(self, sound: np.ndarray, rate: int, names: list[str]) -> dict:
        """What was said in a recording. Names of apps, sites and folders help it to hear them."""
        raw = self._ask(LISTENING, [
            {"inlineData": {"mimeType": "audio/wav", "data": _text64(as_wav(sound, rate))}},
            {"text": "Names on this laptop: " + ", ".join(names[:300])}], HEARD)
        return read_heard(raw)

    def _choose(self) -> str:
        found = _call(f"{self._address}/models?pageSize=1000", None, {"x-goog-api-key": self._key}, "Gemini")
        offered = {str(m.get("name", "")).removeprefix("models/") for m in found.get("models", [])}
        for name in GEMINI_MODELS:
            if name in offered:
                return name
        raise BrainError("Your Gemini key works, but it can't use any model I know. Look for a newer version of this app.")

    def _ask(self, system: str, parts: list[dict], schema: dict) -> str:
        shape = ({"responseMimeType": "application/json", "responseJsonSchema": schema} if self._old_style
                 else {"responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}})
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"maxOutputTokens": 8000, **shape}}
        try:
            reply = _call(f"{self._address}/models/{self.model}:generateContent", body, {"x-goog-api-key": self._key}, "Gemini")
        except _BadRequest as error:
            if self._old_style or "responseFormat" not in str(error) and "response_format" not in str(error):
                raise
            self._old_style = True  # this model still wants the older way of asking for JSON
            return self._ask(system, parts, schema)
        try:
            written = reply["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError, TypeError):
            return ""  # the agent treats an empty answer as unusable and asks again
        return "".join(str(p.get("text", "")) for p in written if not p.get("thought"))


class Groq:
    def __init__(self, key: str, model: str = QWEN, address: str = GROQ, pause: Callable[[float], None] = time.sleep):
        self.name, self.model, self._key, self._address, self._pause = "Qwen in the cloud", model, key, address, pause

    def check(self) -> str:
        """Try the key. Sends nothing of the user's."""
        found = _call(f"{self._address}/models", None, self._headers(), "Groq")
        if self.model not in {m.get("id") for m in found.get("data", [])}:
            raise BrainError("Your key works, but Groq no longer offers this Qwen model. Look for a newer version of this app.")
        return "Works."

    def answer(self, system: str, message: str, schema: dict, picture: bytes | None = None) -> str:
        content: list[dict] = [{"type": "text", "text": message}]
        if picture:
            content.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + _text64(picture)}})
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


LISTENING = """You write down what the owner of a Windows laptop just said to their assistant, and you never act on it.
They speak Malayalam, English, or both in one sentence, with a Kerala accent. App, site and people's names are usually English.
- "heard": the exact words. Malayalam words in Malayalam letters, English words and names in English letters.
- "request": the same sentence, only with names spelled as in the list of names when one clearly fits.
  Never add, drop or change what they asked for. Never answer them.
- "sure": false when you had to guess a name, a person, a number or the action.
If nobody speaks, all texts are empty and "sure" is false."""


def read_heard(raw: str) -> dict:
    try:
        said = json.loads(raw)
        return {"heard": str(said["heard"]).strip(), "request": str(said["request"]).strip() or str(said["heard"]).strip(),
                "sure": said["sure"] is True}
    except (ValueError, KeyError, TypeError) as error:
        raise CloudAway("Gemini's answer about the recording wasn't usable.") from error


class Careful:
    """Puts the laptop's model behind a cloud one.

    A window with a box for passwords, codes or cards is never sent: that step goes to the laptop's model.
    So does everything after the daily limit or the internet runs out.
    """

    def __init__(self, cloud, laptop, tell: Callable[[str], None] = lambda line: None):
        self.cloud, self.laptop, self.tell = cloud, laptop, tell
        self.private, self._gone = False, False

    @property
    def name(self) -> str:
        return self.laptop.name if self.private or self._gone else self.cloud.name

    def answer(self, system: str, message: str, schema: dict, picture: bytes | None = None) -> str:
        if not (self.private or self._gone):
            try:
                return self.cloud.answer(system, message, schema, picture)
            except CloudAway as error:
                if not self._ready():
                    raise BrainError(f"{error} The model on the laptop could go on, but it isn't set up yet.") from error
                self._gone = True
                self.tell(f"{error} Going on with the model on this laptop.")
        elif not self._ready():
            raise BrainError("This window has a box for a password or card, so I don't send it to the cloud. The model on the "
                             "laptop could go on, but it isn't set up yet.")
        return self.laptop.answer(system, message, schema, picture)

    def _ready(self) -> bool:
        return self.laptop.is_running() and self.laptop.has_model()


class _BadRequest(BrainError):
    pass


def _call(address: str, body: dict | None, headers: dict, who: str, timeout: float = 90) -> dict:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(address, data, {
        "Content-Type": "application/json", "User-Agent": f"{APP_NAME}/{VERSION}", **headers})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        try:
            problem = json.loads(error.read(20_000)).get("error") or {}
            told = str(problem.get("message", "")) if isinstance(problem, dict) else str(problem)
        except (ValueError, AttributeError, OSError):
            told = ""
        _raise(error.code, told, who, error.headers.get("Retry-After") or "")
    except (OSError, ValueError) as error:
        raise CloudAway(f"I can't reach {who} right now.") from error
    raise AssertionError  # _raise always raises


def _raise(code: int, told: str, who: str, wait: str = "") -> None:
    if code in (401, 403) or (code == 400 and "api key" in told.lower()):
        raise BrainError(f"{who} didn't accept your key. Check it in Settings.")
    if code == 429:
        raise CloudAway(f"{who}'s free limit is used up for now.", float(wait) if wait.replace(".", "", 1).isdigit() else 0)
    if code == 402:
        raise CloudAway(f"{who} wants payment for this, so I stopped using it.")
    if code == 404:
        raise CloudAway(f"{who} doesn't offer this free model right now.")
    if code == 400:
        raise _BadRequest(f"{who} didn't understand the request: {told[:200]}")
    raise CloudAway(f"{who} has a problem right now (error {code}).")


def _text64(data: bytes) -> str:
    return base64.standard_b64encode(data).decode("ascii")


def as_wav(sound: np.ndarray, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()
