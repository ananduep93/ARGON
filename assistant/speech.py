"""Push to talk. The microphone is open only while the user holds the key or button."""

import threading
from dataclasses import dataclass, field

import numpy as np

from .hearing import Book, Guess, alike, tidy
from .models import SPEECH
from .words import key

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


# How well a sentence we know must fit the sound, per letter (see hearing.py), to be believed or to be offered.
SURE, MAYBE, APART = 0.6, 1.0, 0.4  # set on 121 clips, where nothing wrong was believed below 0.67


@dataclass
class Heard:
    """What the user seems to have said."""

    text: str  # what to do, for the box
    raw: str = ""  # word for word, as the speech model wrote it
    sure: bool = False
    choices: list[str] = field(default_factory=list)  # commands they may have meant, best first
    note: str = ""
    ask: bool = False  # show the words first, even when they are a command


class Listener:
    """Turns a recording into words, on this laptop's processor."""

    def __init__(self):
        self._loaded: dict[str, object] = {}
        self._lock = threading.Lock()
        self._book: Book | None = None
        self._logprobs = None

    def words(self, sound: np.ndarray, language: str) -> str:
        ready = prepare(sound)
        if ready is None:
            return ""
        with self._lock:
            return str(self._model(language).recognize(ready, sample_rate=RATE)).strip()

    def hear(self, sound: np.ndarray, language: str, book: dict[str, str]) -> Heard:
        """The words, held against every command that is possible on this laptop."""
        text = self.words(sound, language)
        if not text:
            return Heard("")
        if language != "ml":  # this model gives only words, so compare how they sound
            exact = next((command for said, command in book.items() if key(said) == key(text)), "")
            return Heard(exact, text, sure=True) if exact else Heard(text, text, choices=alike(text, book))
        with self._lock:
            asr = self._model(language).asr
            if self._book is None or self._book.book is not book:
                self._book = Book(book, asr._vocab, asr._blank_idx)
            return weigh(text, self._book.listen(self._logprobs))

    def _model(self, language: str):
        if language not in self._loaded:
            import onnx_asr
            wanted = SPEECH[language]
            model = onnx_asr.load_model(wanted.kind, wanted.path, quantization="int8", providers=["CPUExecutionProvider"])
            if language == "ml":
                encode = model.asr._encode

                def keep(*args, **options):  # the model's opinion of every moment, for hearing.py
                    logprobs, lengths = encode(*args, **options)
                    self._logprobs = logprobs[0][:int(lengths[0])]
                    return logprobs, lengths
                model.asr._encode = keep
            self._loaded = {language: model}  # one at a time, to save memory
        return self._loaded[language]


def weigh(text: str, guesses: list[Guess]) -> Heard:
    """Believe the best sentence, offer a few, or leave the words as they are."""
    if not guesses or guesses[0].distance > MAYBE or len(tidy(text)) > 2 * len(guesses[0].said) + 4:
        return Heard(text, text)
    best = guesses[0]
    if best.distance <= SURE and (len(guesses) == 1 or guesses[1].distance - best.distance >= APART):
        return Heard(best.command, text, sure=True)
    return Heard(text, text, choices=[g.command for g in guesses if g.distance <= min(MAYBE, best.distance + 0.35)][:3])
