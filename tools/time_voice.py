"""The whole app on real Windows, from a spoken sentence to what happens: python tools/time_voice.py

Computer voices play into the place of the microphone, at the speed of real speech. Everything after that is the app as it
is: hearing the end of the sentence, both hearing models, the command and the window it works on.
It writes the settings of the app anew, so run it on a test machine only. It needs: pip install piper-tts scipy
"""

import ctypes
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import numpy as np

sys.coinit_flags = 0
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication  # noqa: E402
from try_speech import load  # noqa: E402
from try_voice import ACCENTED, PIPER  # noqa: E402

from assistant import app, models  # noqa: E402
from assistant.settings import Settings  # noqa: E402
from assistant.speech import RATE  # noqa: E402
from assistant.win import windows  # noqa: E402

SAY = [("en", "open notepad"), ("en", "type hello how are you"), ("ml", "നാളെ വരാം എന്ന് ടൈപ്പ് ചെയ്യ്"),
       ("en", "select all"), ("ml", "കോപ്പി ചെയ്യ്"), ("ml", "മിനിമൈസ് ചെയ്യ്"), ("en", "switch to notepad"),
       ("ml", "വോളിയം നാല്പത് ആക്ക്"), ("ml", "നോട്ട്പാഡ് മിനിമൈസ് ചെയ്യ്"), ("en", "take a screenshot")]


class Recorded:
    """Stands in for the microphone: gives a recording at the speed at which it was spoken, then silence."""

    def __init__(self):
        self.sound, self.at = np.zeros(RATE), 0.0

    def start(self):
        self.at = time.monotonic()

    def so_far(self):
        return self.sound[:int((time.monotonic() - self.at) * RATE)].astype(np.float32)

    def level(self):
        return 0.3

    def stop(self):
        return self.so_far()


def voices(folder):
    from piper import PiperVoice, SynthesisConfig
    made = {}
    for language, address in (("en", ACCENTED), ("ml", PIPER.format("meera"))):
        for ending in ("", ".json"):
            urllib.request.urlretrieve(address + ending, str(folder / f"{language}.onnx") + ending)
        made[language] = PiperVoice.load(str(folder / f"{language}.onnx"))

    def say(language, words):
        from make_clips import save
        voice = made[language]
        sound = np.concatenate([p.audio_float_array for p in voice.synthesize(words, syn_config=SynthesisConfig(length_scale=1.0))])
        save(folder / "clip.wav", voice.config.sample_rate, sound)
        clip = load(folder / "clip.wav")
        loud = np.flatnonzero(np.abs(clip) > 0.02)
        return clip[: loud[-1] + 1]
    return say


def main():
    say = voices(Path(tempfile.mkdtemp()))
    for model in models.SPEECH.values():
        models.download(model, lambda done, total: None)
    Settings(set_up=True, welcomed=True).save()
    qt = QApplication(sys.argv)
    ctypes.windll.user32.GetAsyncKeyState.restype = ctypes.c_short
    here = app.Assistant(qt, quiet_start=True)
    here.turn.microphone = microphone = Recorded()
    print("shortcut:", app.Shortcut.name if here.shortcut.works else "none")

    def until(check, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            qt.processEvents()
            if check():
                return True
            time.sleep(0.002)
        return False
    started = time.monotonic()
    until(lambda: here.listener._known is not None and len(here.listener._loaded) == 2, 120)
    until(lambda: False, 3)
    print(f"ready after {time.monotonic() - started:.1f}s with {len(here.hands.apps)} apps")
    if not any(a.lower() == "notepad" for a in here.hands.apps):
        here.hands.apps["Notepad"] = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\notepad.exe"
    done = []
    original = here._finished
    here.news.finished.disconnect()

    def finished(message, choices, stay):
        done.append((time.monotonic(), message))
        original(message, choices, stay)
    here.news.finished.connect(finished)
    delays = []
    for language, words in SAY:
        done.clear()
        clip = say(language, words)
        microphone.sound = np.concatenate([np.random.default_rng(1).normal(0, 0.0008, RATE // 4), clip,
                                           np.random.default_rng(2).normal(0, 0.0008, RATE * 9)])
        here.listen()
        last_word = microphone.at + 0.25 + len(clip) / RATE
        worked = until(lambda: done and not here.busy, 12)
        if worked:
            delays.append(done[0][0] - last_word)
        result = done[0][1] if worked else f"asks: {here.bar.line.text()} {[c[0] for c in here.offered]}"
        hearing = " ".join(f"{t:.2f}" for t in here.listener.took)
        print(f"{words}  ->  {result}  |  {delays[-1] if worked else 0:.2f}s after the last word, hearing {hearing}  |  "
              f"in front: {windows.title(windows.in_use())!r}", flush=True)
        here.turn.cancel()
        until(lambda: False, 1.2)
    print(f"from the last word to done: {np.mean(delays):.2f}s on average, {max(delays):.2f}s at most, "
          f"{len(delays)} of {len(SAY)} done")
    subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], check=False, capture_output=True)
    os._exit(0)


if __name__ == "__main__":
    main()
