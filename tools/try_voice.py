"""Whole spoken commands, from sound to action: python tools/try_voice.py <folder> [--make]

The clips are computer voices: Malayalam ones that say English names inside Malayalam sentences, as people in Kerala do,
and English ones with an Indian accent. Some have a noisy room added. Real people reading aloud, who give no commands,
show whether anything is done that nobody asked for.
Only this test needs: pip install piper-tts torch transformers scipy
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from compare_speech import PIPER, put  # noqa: E402
from make_clips import read_aloud  # noqa: E402
from try_commands import APPS  # noqa: E402
from try_speech import load  # noqa: E402

from assistant.instant import Instant  # noqa: E402
from assistant.models import SPEECH, download  # noqa: E402
from assistant.router import parse  # noqa: E402
from assistant.speech import RATE, Listener, decide, prepare  # noqa: E402
from assistant.words import closeness  # noqa: E402

MALAYALAM = {
    "ക്രോം തുറക്ക്": "open chrome", "ഓപ്പൺ ക്രോം": "open chrome", "ക്ലൗഡ് ഓപ്പൺ ആക്ക്": "open claude", "ക്ലോഡ് തുറക്ക്": "open claude",
    "വോളിയം ഫോർട്ടി": "volume 40", "വോളിയം നാല്പത് ആക്ക്": "volume 40", "ശബ്ദം കുറയ്ക്ക്": "volume down", "വോളിയം കൂട്ട്": "volume up",
    "മിനിമൈസ് ചെയ്യ്": "minimize", "ഇത് മിനിമൈസ് ചെയ്യ്": "minimize", "ക്രോം മിനിമൈസ് ചെയ്യ്": "minimize chrome",
    "എല്ലാം മിനിമൈസ് ചെയ്യ്": "minimize all", "മാക്സിമൈസ് ചെയ്യ്": "maximize", "ക്രോം ക്ലോസ് ചെയ്യ്": "close chrome",
    "ഈ വിൻഡോ ക്ലോസ് ചെയ്യ്": "close the window", "നോട്ട്പാഡ് അടയ്ക്ക്": "close notepad", "വാട്സാപ്പ് തുറക്ക്": "open whatsapp",
    "വാട്സാപ്പിലേക്ക് പോ": "switch to whatsapp", "കോപ്പി ചെയ്യ്": "copy", "അത് ഇവിടെ പേസ്റ്റ് ചെയ്യ്": "paste", "എല്ലാം സെലക്ട് ചെയ്യ്": "select all",
    "അൺഡു ചെയ്യ്": "undo", "പുതിയ ടാബ് തുറക്ക്": "new tab", "ടാബ് ക്ലോസ് ചെയ്യ്": "close tab", "താഴേക്ക് സ്ക്രോൾ ചെയ്യ്": "scroll down",
    "മുകളിലേക്ക് സ്ക്രോൾ ചെയ്യ്": "scroll up", "ബാക്ക് പോ": "go back", "എന്റർ അടിക്ക്": "press enter", "സ്ക്രീൻഷോട്ട് എടുക്ക്": "screenshot",
    "ക്രോം തുറന്ന് യൂട്യൂബ് എടുക്ക്": "open chrome and open youtube", "ഗൂഗിളിൽ പോ": "open google", "ഗൂഗിൾ തുറക്ക്": "open google",
    "ക്രോം തുറന്നിട്ട് എസ് ക്യു എൽ ജോയിൻസ് സെർച്ച് ചെയ്യ്": "open chrome and search for sql joins",
    "ക്രോം തുറന്ന് ഇന്നത്തെ കാലാവസ്ഥ സെർച്ച് ചെയ്യ്": "open chrome and search for ഇന്നത്തെ കാലാവസ്ഥ",
    "ഗൂഗിളിൽ കേരള പി എസ് സി സെർച്ച് ചെയ്യ്": "search google for kerala psc",
    "യൂട്യൂബിൽ മലയാളം സോങ്സ് സെർച്ച് ചെയ്യ്": "search youtube for malayalam songs",
    "ഹലോ എന്ന് ടൈപ്പ് ചെയ്യ്": "type hello", "നാളെ രാവിലെ വരാം എന്ന് ടൈപ്പ് ചെയ്യ്": "type നാളെ രാവിലെ വരാം",
    "ഐ ആം ലേറ്റ് ടുഡേ എന്ന് ടൈപ്പ് ചെയ്യ്": "type I am late today",
    "നോട്ട്പാഡ് തുറന്ന് ഹലോ എന്ന് ടൈപ്പ് ചെയ്യ്": "open notepad and type hello",
    "നോട്ട്പാഡ് തുറന്നിട്ട് എന്റെ പേര് അനന്തു എന്ന് ടൈപ്പ് ചെയ്യ്": "open notepad and type എന്റെ പേര് അനന്തു",
    "ഗൂഗിളിൽ പോയിട്ട് പൂച്ചയുടെ ഇമേജ് സെർച്ച് ചെയ്തിട്ട് അത് കോപ്പി ചെയ്തിട്ട് ഇവിടെ കൊണ്ട് പേസ്റ്റ് ചെയ്യ്":
        "find an image of പൂച്ച, copy it and paste it here",
    "സ്പോർട്സ് കാർ ഇമേജ് കോപ്പി ചെയ്ത് ഇവിടെ പേസ്റ്റ് ചെയ്യ്": "find an image of sports car, copy it and paste it here",
    "ആനയുടെ ഫോട്ടോ സെർച്ച് ചെയ്യ്": "find an image of ആന",
}
ENGLISH = [
    "open chrome", "open claude", "volume forty", "set the volume to forty", "minimize", "minimize this window", "minimize chrome",
    "close notepad", "switch to whatsapp", "maximize", "copy", "paste it here", "select all", "undo", "new tab", "close this tab",
    "scroll down", "go back", "press enter", "take a screenshot", "open chrome and go to youtube",
    "open chrome and search for sql joins",
    "search youtube for malayalam songs", "search google for kerala psc results", "type hello how are you", "type I will be late today",
    "open notepad and type my name is Anandu",
    "find an image of a cat, copy it and paste it here",
    "go to google and find a picture of a lion",
    "open visual studio code", "open downloads folder", "volume up", "mute", "next song",
]
ACCENTED = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/l2arctic/medium/en_US-l2arctic-medium.onnx"
INDIAN = ("ASI", "RRBI", "SVBI", "TNI")  # the speakers in that set whose first language is Hindi


def make(folder):
    from piper import PiperVoice, SynthesisConfig
    folder.mkdir(parents=True, exist_ok=True)

    def fetch(address, name):
        for ending in ("", ".json"):
            urllib.request.urlretrieve(address + ending, str(folder / f"{name}.onnx") + ending)
        return PiperVoice.load(str(folder / f"{name}.onnx"))

    def say(voice, name, words, **how):
        sound = np.concatenate([p.audio_float_array for p in voice.synthesize(words, syn_config=SynthesisConfig(**how))])
        put(folder, name, voice.config.sample_rate, sound, words)
        return sound
    noise = np.random.default_rng(5)
    for who in ("meera", "arjun", "google"):
        voice = fetch(PIPER.format(who), who)
        for i, words in enumerate(MALAYALAM):
            sound = say(voice, f"ml-{who}-{i:02}", words)
            if who != "google":  # the same in a noisy room, a little faster
                sound = say(voice, f"ml-{who}-noisy-{i:02}", words, length_scale=0.85)
                put(folder, f"ml-{who}-noisy-{i:02}", voice.config.sample_rate, in_a_room(sound, noise), words)
    voice = fetch(ACCENTED, "l2arctic")
    numbers = json.loads(Path(folder, "l2arctic.onnx.json").read_text("utf-8"))["speaker_id_map"]
    for who in INDIAN:
        for i, words in enumerate(ENGLISH):
            say(voice, f"en-{who}-{i:02}", words, speaker_id=numbers[who])
    read_aloud(folder, "read-ml", "ml_in")
    read_aloud(folder, "read-en", "en_us")


def in_a_room(sound, noise):
    """A fan and an echo, about 15 dB under the voice."""
    hum = np.cumsum(noise.normal(0, 1, len(sound)))
    hum = hum - np.convolve(hum, np.ones(400) / 400, "same")
    echo = np.concatenate([np.zeros(700), sound])[:len(sound)] * 0.25
    loud = np.sqrt(np.mean(sound**2))
    return np.clip(sound + echo + hum / np.sqrt(np.mean(hum**2)) * loud * 0.18, -1, 1)


class Laptop:
    apps = dict.fromkeys(APPS, "id")

    def has_window(self, name):
        return False

    def __getattr__(self, name):
        return lambda *what: name


def same(got, wanted, instant):
    """The same commands. Free words count as right when they sound alike, and exact when they are spelled alike."""
    if not got or [(c.kind) for c in got] != [(c.kind) for c in wanted]:
        return False, False
    exact = True
    for a, b in zip(got, wanted, strict=True):
        if a.kind == "open" or a.kind == "window" and b.place:
            if a.kind == "window" and a.value != b.value:
                return False, False
            one, other = (instant.target(c.value if c.kind == "open" else c.place) for c in (a, b))
            if not one or not other or one.title != other.title:
                return False, False
        elif a.kind in ("type", "search", "image"):
            if a.place != b.place or closeness(a.value, b.value) < 0.7:
                return False, False
            exact = exact and a.value.lower().strip(" .") == b.value.lower()
        elif (a.value, a.place) != (b.value, b.place):
            return False, False
    return True, exact


def main():
    folder = Path(sys.argv[1])
    if "--make" in sys.argv:
        make(folder)
    for model in SPEECH.values():
        download(model, lambda done, total: None)
    instant, listener = Instant(Laptop(), {"InfinityKit": "https://www.infinitykit.online"}), Listener()
    known = instant.known()
    started = time.monotonic()
    listener.warm_up(known)
    print(f"{len(known.malayalam)} Malayalam and {len(known.english)} English sentences. "
          f"Both models ready in {time.monotonic() - started:.1f}s")
    wanted_by_words = MALAYALAM | {words: words for words in ENGLISH}
    counts, took, ways = {}, [], ("clips", "done right", "words exact", "done wrong", "right one offered", "not understood")
    for path in sorted(folder.glob("*.wav"), key=lambda p: (p.stem.startswith("read"), p.stem)):
        words = path.with_suffix(".txt").read_text("utf-8")
        ready = prepare(load(path))
        started = time.monotonic()
        notes = listener.notes(ready, known, quick=False)
        heard = decide(notes, known, instant.can_do)
        took.append((time.monotonic() - started, len(ready) / RATE))
        kind = path.stem.rsplit("-", 1)[0]
        count = counts.setdefault(kind, dict.fromkeys(ways, 0))
        count["clips"] += 1
        got = heard.commands or parse(heard.text) if heard.sure else None
        if kind.startswith("read"):
            count["done wrong"] += bool(got)
            result = "WRONG" if got else "ok"
        else:
            wanted = parse(wanted_by_words[words])
            right, exact = same(got, wanted, instant)
            offered = any(same(parse(c), wanted, instant)[0] for c in heard.choices)
            result = "ok" if right else "WRONG" if got else "offered" if offered else "missed"
            count["done right"] += right
            count["words exact"] += exact
            count["done wrong"] += bool(got) and not right
            count["right one offered"] += not got and offered
            count["not understood"] += not got and not offered
        facts = {"said": words, "ml": notes.malayalam, "en": notes.english,
                 "guesses": [(g.command, round(g.distance, 2)) for g in notes.guesses[:3]],
                 "gaps": [(g.kind, g.before, g.more, g.start, g.end, round(g.distance, 2)) for g in notes.gaps],
                 "words": [(a, b, round(c, 2), round(closeness(a, b), 2)) for a, b, c in notes.words],
                 "got": heard.text, "choices": heard.choices}
        facts["seconds"] = round(took[-1][0], 2)
        print(result, path.stem, json.dumps(facts, ensure_ascii=False), flush=True)
    for kind, count in counts.items():
        print(kind, count)
    print(f"{np.mean([t for t, _ in took]):.2f}s for a clip of {np.mean([s for _, s in took]):.1f}s; slowest {max(took)[0]:.2f}s")


if __name__ == "__main__":
    main()
