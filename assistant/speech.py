"""From the microphone to a command.

Two small models listen to every recording: one for Malayalam and one for English. People mix the two in one
sentence, and nobody should have to choose a language first. decide() puts what both heard together.
"""

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from .hearing import WORDS, Book, Gap, Gaps, Guess, Known, alike, beginnings, endings, in_english, replies, tidy, written
from .models import SPEECH
from .router import Command, of_what, parse
from .words import closeness, key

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

    def so_far(self) -> np.ndarray:
        with self._lock:
            return np.concatenate(self._parts) if self._parts else np.zeros(0, dtype=np.float32)

    def stop(self) -> np.ndarray:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()
        return self.so_far()


class Ending:
    """Hears when the user has finished, so they don't have to press anything."""

    def __init__(self, quiet: float = 0.8, wait: float = 6.0, longest: float = 20.0):
        self.quiet, self.wait, self.longest = quiet, wait, longest
        self.seen = 0  # how many samples were looked at
        self.spoke = self.silent = 0.0  # seconds of speech so far, and of quiet since the last of it
        self._floor: list[float] = []
        self._loudest = 0.0

    def add(self, sound: np.ndarray) -> str:
        """Give it the whole recording so far. Answers "waiting", "speaking", "done" or "nothing"."""
        step = RATE // 50
        while len(sound) - self.seen >= step:
            piece = sound[self.seen:self.seen + step]
            self.seen += step
            level = float(np.sqrt(np.mean((piece - piece.mean()) ** 2)))
            self._floor = sorted([*self._floor, level])[:25] if len(self._floor) < 200 else self._floor
            room = self._floor[len(self._floor) // 2]  # the quietest moments tell how loud the room is
            self._loudest = max(level, self._loudest * 0.999)
            # Music in the background is quieter than somebody talking to the laptop, so it doesn't keep this open.
            if level > max(0.0025, min(room * 3.5, 0.02), self._loudest * 0.12):
                self.spoke, self.silent = self.spoke + 0.02, 0.0
            else:
                self.silent += 0.02
        seconds = len(sound) / RATE
        if self.spoke < 0.12:
            return "nothing" if seconds > self.wait else "waiting"
        return "done" if self.silent >= self.quiet or seconds > self.longest else "speaking"


def _trim(sound: np.ndarray, loudest: float) -> np.ndarray:
    """Leave out most of the quiet before the first word and after the last one. The models need time for every second."""
    step = RATE // 50
    frames = sound[: len(sound) // step * step].reshape(-1, step)
    spoken = np.flatnonzero(np.sqrt((frames**2).mean(axis=1)) > loudest * 0.06)
    if not len(spoken):
        return sound
    return sound[max(0, (spoken[0] - 15) * step):(spoken[-1] + 15) * step]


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
    sound = _trim(sound, loudest)
    quiet = np.zeros(int(RATE * 0.6), dtype=np.float32)
    return np.concatenate([quiet, np.clip(sound * (0.4 / loudest), -1, 1), quiet])


# How well a sentence we know must fit the sound, per letter (see hearing.py), to be believed or to be offered.
SURE, MAYBE, APART = 0.6, 1.0, 0.4  # set on 121 clips, where nothing wrong was believed below 0.67
AGREED = 1.3  # when the English model heard the same command
FITS = 0.75  # for the known part of a sentence with free words
CLOSE = 0.3  # so good a fit that the other model may say something else
SAME = 0.6  # how alike both models' words must sound to be the same English words


@dataclass
class Heard:
    """What the user seems to have said."""

    text: str  # what to do, for the box
    raw: str = ""  # word for word, as the speech model wrote it
    sure: bool = False
    choices: list[str] = field(default_factory=list)  # commands they may have meant, best first
    note: str = ""
    ai: bool = False  # no command fits, and there is an AI model that could try
    commands: list[Command] | None = None  # when they are known already, with the user's own words kept as they were said


@dataclass
class Notes:
    """What both models heard, before anything is decided."""

    malayalam: str = ""
    english: str = ""
    guesses: list[Guess] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    words: list[tuple[str, str, float]] = field(default_factory=list)  # a gap's free words from each model, and how sure of English


class Listener:
    """Turns a recording into a command, on this laptop's processor."""

    def __init__(self):
        self._loaded: dict[str, object] = {}
        self._lock = threading.Lock()  # one recording at a time
        self._known: Known | None = None
        self._logprobs = None
        self.took: list[float] = []  # seconds for Malayalam alone, and for everything

    def warm_up(self, known: Known) -> None:
        """Load everything before the first command, which would otherwise wait some seconds for it."""
        with self._lock:
            self._study(known)
            quiet = np.zeros(RATE, dtype=np.float32)
            for language in SPEECH:
                if SPEECH[language].ready:
                    self._model(language).recognize(quiet, sample_rate=RATE)

    def hear(self, sound: np.ndarray, known: Known, can_do: Callable[[list[Command]], bool]) -> Heard:
        ready = prepare(sound)
        if ready is None:
            return Heard("")
        with self._lock:
            return decide(self.notes(ready, known), known, can_do)

    def notes(self, ready: np.ndarray, known: Known, quick: bool = True) -> Notes:
        self._study(known)
        started = time.monotonic()
        notes = Notes(self._write("ml", ready))
        self.took = [time.monotonic() - started]
        if SPEECH["ml"].ready:
            logprobs = self._logprobs
            asr = self._model("ml").asr
            notes.guesses = self._book.listen(logprobs)
            if quick and notes.guesses and notes.guesses[0].distance <= CLOSE and weigh(notes.malayalam, notes.guesses).sure:
                return notes  # so clear that the bigger English model couldn't change it
            notes.gaps = [gap for gap in self._gaps.listen(logprobs) if gap.distance <= MAYBE]
            each = len(ready) / len(logprobs)  # samples in one of the model's moments
            free = [written(logprobs[g.start:g.end], asr._vocab, asr._blank_idx) for g in notes.gaps]
            if free and _swallowed(free[0]):  # an app was named, so look for the reading that knows which one
                knows = [i for i, g in enumerate(notes.gaps) if g.before and g.before[0] != "place" and g.distance <= FITS]
                if knows and not _swallowed(free[knows[0]]):
                    notes.gaps, free = notes.gaps[knows[0]:], free[knows[0]:]
            for gap in notes.gaps[:1]:
                piece = ready[max(0, int((gap.start - 2) * each)):int((gap.end + 1) * each)]
                notes.words.append((free[0],
                                    *self._write_surely(np.pad(piece, int(RATE * 0.4)))))
        notes.english = self._write("en", ready)
        self.took.append(time.monotonic() - started)
        return notes

    def answer(self, sound: np.ndarray) -> str:
        """A short answer to our own question: "yes", "no", "1", "2", "3" or nothing we know."""
        ready = prepare(sound)
        if ready is None:
            return ""
        with self._lock:
            said = short_answer(self._write("en", ready))
            if not said and SPEECH["ml"].ready:
                self._write("ml", ready)
                asr = self._model("ml").asr
                guesses = Book(replies(), asr._vocab, asr._blank_idx).listen(self._logprobs)
                said = guesses[0].command if guesses and guesses[0].distance <= SURE else ""
        return said

    def _write(self, language: str, sound: np.ndarray) -> str:
        return str(self._model(language).recognize(sound, sample_rate=RATE)).strip() if SPEECH[language].ready else ""

    def _write_surely(self, sound: np.ndarray) -> tuple[str, float]:
        """English words, and how sure the model is: 0 is certain, and below -0.3 it is mostly guessing."""
        if not SPEECH["en"].ready:
            return "", -9.0
        result = self._model("en").with_timestamps().recognize(sound, sample_rate=RATE)
        return result.text.strip(), float(np.mean(result.logprobs)) if result.logprobs else -9.0

    def _study(self, known: Known) -> None:
        if self._known is not known and SPEECH["ml"].ready:
            asr = self._model("ml").asr
            self._book = Book(known.malayalam, asr._vocab, asr._blank_idx)
            self._gaps = Gaps(beginnings(list(known.names), list(known.browsers)), endings(), asr._vocab, asr._blank_idx)
            self._known = known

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
            self._loaded[language] = model
        return self._loaded[language]


YES = {"yes", "yeah", "yep", "ya", "ok", "okay", "sure", "do it", "yes do it", "correct", "right", "athe", "aa", "sheri"}
NO = {"no", "nope", "cancel", "stop", "no stop", "don't", "dont", "venda", "alla", "illa"}
PICK = {"one": "1", "first": "1", "the first one": "1", "first one": "1", "1": "1", "two": "2", "second": "2", "the second one": "2",
        "second one": "2", "to": "2", "2": "2", "three": "3", "third": "3", "the third one": "3", "third one": "3", "3": "3"}


def short_answer(text: str) -> str:
    said = " ".join(re.findall(r"[\w']+", text.lower()))
    return "yes" if said in YES else "no" if said in NO else PICK.get(said, "")


def decide(notes: Notes, known: Known, can_do: Callable[[list[Command]], bool]) -> Heard:
    """Do it, ask, or say it wasn't clear."""
    here = weigh(notes.malayalam, notes.guesses)
    english = notes.english.strip()
    exact = known.sounds.get(key(english), "") if english else ""
    wanted = parse(exact or english, english=True) if english else None
    in_english = Heard(exact or english, english, sure=True, commands=wanted) if wanted and can_do(wanted) else None
    near = alike(english, known.english) if english else []
    if here.sure:
        # Both can be right about a short English command. When they disagree, the closer fit has to be a very good one.
        if in_english is None or parse(here.text) == wanted or notes.guesses[0].distance <= CLOSE:
            return here
        return Heard(here.text, notes.malayalam, choices=[here.text, in_english.text])
    filled = fill(notes.gaps[0], notes.words[0]) if notes.gaps and notes.words else None
    clear = filled and notes.gaps[0].distance <= CLOSE and notes.gaps[0].ended
    if in_english and not clear:
        return in_english
    if notes.guesses and notes.guesses[0].distance <= AGREED and near[:1] == [notes.guesses[0].command]:
        return Heard(near[0], english, sure=True)  # neither was sure alone, but both heard the same one
    if filled and can_do(filled):
        whole = not any(_swallowed(c.value) for c in filled)
        return Heard(tell(filled), notes.malayalam, sure=whole and notes.gaps[0].distance <= FITS, commands=filled)
    as_written = parse(notes.malayalam) if notes.malayalam and not here.choices else None  # chains the book doesn't have
    if as_written and can_do(as_written):
        return Heard(notes.malayalam, notes.malayalam, sure=True, commands=as_written)
    text = english if looks_english(notes) and not here.choices else notes.malayalam
    return Heard(text, text, choices=list(dict.fromkeys([*here.choices, *near]))[:3])


def _swallowed(words: str) -> bool:
    """The free words still hold "... തുറന്ന്", so the name of an app before it wasn't understood."""
    return bool(re.search(r"തുറന്ന(?:്|ിട്ട്)", words))


def looks_english(notes: Notes) -> bool:
    """The English model writes something for any sound. When it heard real English, both models heard the same sounds."""
    return bool(notes.english) and (not notes.malayalam or closeness(notes.malayalam, notes.english) >= SAME)


def is_english(malayalam: str, english: str, sureness: float) -> bool:
    """Were these free words English? Then the English model's spelling is the right one."""
    return bool(english) and sureness > -0.3 and closeness(malayalam, english) >= SAME


def fill(gap: Gap, words: tuple[str, str, float]) -> list[Command] | None:
    """The commands of a sentence with free words in it."""
    known = next((word for word, ways in WORDS.items() if any(tidy(words[0]) == tidy(way) for way in ways.split("|"))), "")
    clear_words = gap.kind == "type" and words[2] > -0.25 and len(words[1].split()) > 2 and closeness(*words[:2]) >= 0.5
    in_letters = clear_words or is_english(*words)
    said = known or (re.sub(r"[.?!,]+$", "", words[1]).strip() if in_letters else words[0].lstrip(" ്").strip())
    if not said:
        return None
    if gap.kind != "type":  # in a search, English words are better in English letters
        said = in_english(said)
    kind, name = gap.before or ("", "")
    app, place = name.split("|") if kind == "browser place" else ("", name) if kind == "place" else (name, "google")
    before = [Command("open", app)] if app else []
    if gap.kind == "type":
        return [*before, Command("type", said), *([Command("key", "enter")] if gap.more == "enter" else [])]
    if gap.kind == "search":
        return [*before, Command("search", said, place)]
    return [*before, Command("image", " ".join([*said.split()[:-1], of_what(said.split()[-1])]), gap.more)]


def tell(commands: list[Command]) -> str:
    """Commands as an English sentence that parse() understands."""
    ways = {"open": "open {0}", "type": "type {0}", "search": "search {1} for {0}", "key": "press {0}"}
    after = {"show": "", "copy": " and copy it", "paste": ", copy it and paste it here"}
    return " and ".join(f"find an image of {c.value}{after[c.place]}" if c.kind == "image" else ways[c.kind].format(c.value, c.place)
                        for c in commands)


def weigh(text: str, guesses: list[Guess]) -> Heard:
    """Believe the best sentence, offer a few, or leave the words as they are."""
    if not guesses or guesses[0].distance > MAYBE or len(tidy(text)) > 2 * len(guesses[0].said) + 4:
        return Heard(text, text)
    best = guesses[0]
    second = guesses[1].distance if len(guesses) > 1 else 9.0
    if best.distance <= SURE and second - best.distance >= APART or best.distance <= 0.25 and second >= max(1.7 * best.distance, 0.2):
        return Heard(best.command, text, sure=True)
    return Heard(text, text, choices=[g.command for g in guesses if g.distance <= min(MAYBE, best.distance + 0.35)][:3])
