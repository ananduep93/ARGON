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

from assistant import models  # noqa: E402
from assistant.speech import RATE, Listener, prepare  # noqa: E402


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


def main():
    listener = Listener()
    for language, model in models.SPEECH.items():
        if not (files := sorted(Path(sys.argv[1]).glob(f"{language}-*.wav"))):
            continue
        if not model.ready:
            print("downloading", model.title, models.readable(model.size))
            models.download(model, lambda done, total: None)
        for kind in ("read", "command"):
            measure(listener, language, kind, [f for f in files if f"-{kind}-" in f.name])
        print(flush=True)


def measure(listener, language, kind, files):
    words = letters = wrong_words = wrong_letters = 0
    for path in files:
        wanted, sound = clean(path.with_suffix(".txt").read_text("utf-8")), prepare(load(path))
        started = time.monotonic()
        heard = listener._write(language, sound)
        took = time.monotonic() - started
        got = clean(heard)
        words, letters = words + len(wanted), letters + len(" ".join(wanted))
        wrong_words += distance(wanted, got)
        wrong_letters += distance(" ".join(wanted), " ".join(got))
        print(f"{path.stem} {len(sound) / RATE:.1f}s, {took:.1f}s | {heard}", flush=True)
    if files:
        print(f"== {language} {kind}: {len(files)} clips, {100 * wrong_words / words:.0f}% of words and "
              f"{100 * wrong_letters / letters:.0f}% of letters wrong")


if __name__ == "__main__":
    main()
