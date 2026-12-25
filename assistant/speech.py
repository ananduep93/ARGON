"""Push to talk. The microphone is open only while the user holds the key or button."""

import threading

import numpy as np

from .models import SPEECH

RATE = 16_000
LONGEST = 30  # seconds


class Microphone:
    def __init__(self):
        self._stream, self._parts, self._lock, self._open = None, [], threading.Lock(), threading.Event()

    def start(self) -> None:
        import sounddevice
        self._parts = []
        self._open.clear()
        self._stream = sounddevice.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=self._heard)
        self._stream.start()
        self._open.wait(1.5)  # a microphone takes a moment to open; "Listening" must not show before it hears

    def _heard(self, block, frames, when, status) -> None:
        self._open.set()
        with self._lock:
            if sum(len(p) for p in self._parts) < RATE * LONGEST:
                self._parts.append(block[:, 0].copy())

    def level(self) -> float:
        """0 to 1, for the moving bar on the screen."""
        with self._lock:
            last = self._parts[-1] if self._parts else np.zeros(1)
        return min(1.0, float(np.sqrt(np.mean(last**2))) * 12)

    def stop(self) -> np.ndarray:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()
        with self._lock:
            return np.concatenate(self._parts) if self._parts else np.zeros(0, dtype=np.float32)


def prepare(sound: np.ndarray) -> np.ndarray | None:
    """Make a recording easy to hear: even loudness, and quiet at both ends.

    Speech models swallow the first word when a clip starts in the middle of a sound,
    and short commands have no words to spare. None means there was nothing to hear.
    """
    if len(sound) < RATE * 0.3:
        return None
    sound = sound.astype(np.float32) - float(sound.mean())
    loudest = float(np.percentile(np.abs(sound), 99.5))
    if loudest < 0.0008:
        return None  # silence; speech models invent words for it
    quiet = np.zeros(int(RATE * 0.6), dtype=np.float32)
    return np.concatenate([quiet, np.clip(sound * (0.4 / loudest), -1, 1), quiet])


class Listener:
    """Turns a recording into words, on this laptop's processor."""

    def __init__(self):
        self._loaded: dict[str, object] = {}
        self._lock = threading.Lock()

    def words(self, sound: np.ndarray, language: str) -> str:
        ready = prepare(sound)
        if ready is None:
            return ""
        with self._lock:
            return str(self._model(language).recognize(ready, sample_rate=RATE)).strip()

    def _model(self, language: str):
        if language not in self._loaded:
            import onnx_asr
            wanted = SPEECH[language]
            self._loaded = {language: onnx_asr.load_model(  # one at a time, to save memory
                wanted.kind, wanted.path, quantization="int8", providers=["CPUExecutionProvider"])}
        return self._loaded[language]
