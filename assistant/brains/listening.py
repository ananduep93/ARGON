"""What an AI model is told when it listens to a recording. Gemini and the Gemma model on the laptop share this."""

import base64
import io
import json
import wave

import numpy as np

HEARD = {
    "type": "object", "additionalProperties": False, "required": ["heard", "request", "sure"],
    "properties": {
        "heard": {"type": "string", "description": "exactly what was said, word for word"},
        "request": {"type": "string", "description": "the same request with misheard names put right, nothing added"},
        "sure": {"type": "boolean", "description": "false when a name, a person or the action could be something else"},
    },
}

LISTENING = """You write down what the owner of a Windows laptop just said to their assistant, and you never act on it.
They speak Malayalam, English, or both in one sentence, with a Kerala accent. App, site and people's names are usually English.
- "heard": the exact words. Malayalam words in Malayalam letters, English words and names in English letters.
- "request": the same sentence, only with names spelled as in the list of names when one clearly fits.
  Never add, drop or change what they asked for. Never answer them.
- "sure": false when you had to guess a name, a person, a number or the action.
If nobody speaks, all texts are empty and "sure" is false."""


def read_heard(raw: str) -> dict | None:
    """The answer as a dict, or None when it isn't usable."""
    try:
        said = json.loads(raw)
        return {"heard": str(said["heard"]).strip(), "request": str(said["request"]).strip() or str(said["heard"]).strip(),
                "sure": said["sure"] is True}
    except (ValueError, KeyError, TypeError):
        return None


def text64(data: bytes) -> str:
    return base64.standard_b64encode(data).decode("ascii")


def as_wav(sound: np.ndarray, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()
