"""Measures the two speech models: python tools/try_speech.py <folder>

The folder holds .wav files with a .txt beside each, named en-*.wav or ml-*.wav.
Prints what was heard, how many letters were wrong, and how long it took.
"""

import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

BROWSERS = ["Google Chrome", "Microsoft Edge"]

from try_commands import APPS  # noqa: E402

from assistant import models  # noqa: E402
from assistant.hearing import english, sentences, tidy  # noqa: E402
from assistant.instant import SITES, Instant  # noqa: E402
from assistant.router import parse  # noqa: E402
from assistant.speech import RATE, Listener  # noqa: E402


def load(path):
    with wave.open(str(path)) as f:
        sound = np.frombuffer(f.readframes(f.getnframes()), np.int16).reshape(-1, f.getnchannels())[:, 0] / 32768
        if f.getframerate() != RATE:
            sound = np.interp(np.arange(0, len(sound), f.getframerate() / RATE), np.arange(len(sound)), sound)
    return sound.astype(np.float32)


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        before, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (x != y))
    return row[-1]


def clean(text):
    return "".join(c for c in text.lower() if c.isalnum() or c == " " or "\u0d00" <= c <= "\u0d7f").split()


class Hands:
    apps = dict.fromkeys(APPS, "id")


def same(command, wish):
    """Compare what would happen, not how it was worded."""
    instant = Instant(Hands(), {"InfinityKit": "https://www.infinitykit.online"})

    def plan(words):
        return [(c.kind, instant.target(c.value) if c.kind == "open" else c.value, c.place) for c in parse(words) or ()]
    return plan(command) == plan(wish) != []


def main():
    listener = Listener()
    for language, model in models.SPEECH.items():
        folder = Path(sys.argv[1])
        if not list(folder.glob(f"{language}-*.wav")):
            continue
        if not model.ready:
            print("downloading", model.title, models.readable(model.size))
            models.download(model, lambda done, total: None)
        listener.words(np.random.default_rng(0).normal(0, 0.05, RATE).astype(np.float32), language)  # warm up
        for kind in ("read", "command"):
            measure(listener, language, kind, sorted(folder.glob(f"{language}-{kind}-*.wav")))
        print(flush=True)


def measure(listener, language, kind, files):
    words = letters = wrong_words = wrong_letters = understood = offered = 0
    book = {"ml": sentences, "en": english}[language](APPS, ["InfinityKit", *SITES], BROWSERS)
    for path in files:
        wanted, sound = clean(path.with_suffix(".txt").read_text("utf-8")), load(path)
        started = time.monotonic()
        result = listener.hear(sound, language, book)
        heard = result.raw
        took = time.monotonic() - started
        got = clean(heard)
        words, letters = words + len(wanted), letters + len(" ".join(wanted))
        wrong_words += distance(wanted, got)
        wrong_letters += distance(" ".join(wanted), " ".join(got))
        wish = path.with_suffix(".txt").read_text("utf-8")
        wish = book.get(tidy(wish), wish)
        does = result.text if result.sure or not result.choices else ""
        understood += (right := bool(does) and same(does, wish))
        offered += not right and any(same(c, wish) for c in result.choices)
        print(f"{path.stem} {len(sound) / RATE:.1f}s, {took:.1f}s | {heard} | does: {does or '?'} | asks: {result.choices}",
              flush=True)
    if files:
        print(f"== {language} {kind}: {len(files)} clips, {100 * wrong_words / words:.0f}% of words and "
              f"{100 * wrong_letters / letters:.0f}% of letters wrong"
              + (f", {understood} done right at once, {offered} right among the choices" if kind == "command" else ""))


if __name__ == "__main__":
    main()
