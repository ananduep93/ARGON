"""Push to talk. The microphone is open only while the user holds the key or button."""

import threading

import numpy as np

from .models import SPEECH

RATE = 16_000
LONGEST = 30  # seconds


class Microphone:
    def __init__(self):
        self._stream, self._parts, self._lock = None, [], threading.Lock()

    def start(self) -> None:
        import sounddevice
        self._parts = []
        self._stream = sounddevice.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=self._heard)
        self._stream.start()

    def _heard(self, block, frames, when, status) -> None:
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


class Listener:
    """Turns a recording into words, on this laptop's processor."""

    def __init__(self):
        self._loaded: dict[str, object] = {}
        self._lock = threading.Lock()

    def words(self, sound: np.ndarray, language: str) -> str:
        if len(sound) < RATE * 0.3 or float(np.abs(sound).max()) < 0.005:
            return ""  # too short or silent; speech models invent words for silence
        with self._lock:
            return str(self._model(language).recognize(sound.astype(np.float32), sample_rate=RATE)).strip()

    def _model(self, language: str):
        if language not in self._loaded:
            import onnx_asr
            wanted = SPEECH[language]
            self._loaded = {language: onnx_asr.load_model(  # one at a time, to save memory
                wanted.kind, wanted.path, quantization="int8", providers=["CPUExecutionProvider"])}
        return self._loaded[language]
