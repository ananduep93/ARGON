"""Can the laptop's own AI model listen, too? python tools/try_ears.py <folder of compare_speech.py --make> [model]

Sends the clips of one voice to Ollama as sound, with the names of the apps, and counts what comes back right.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from try_commands import APPS  # noqa: E402
from try_speech import clean, distance, load  # noqa: E402

from assistant.brains.ollama import Ollama  # noqa: E402
from assistant.speech import RATE, prepare  # noqa: E402


def main():
    folder, model = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "gemma4:e4b"
    brain, names = Ollama(model, keep_minutes=30), ["InfinityKit", "YouTube", *APPS]
    words = letters = wrong_words = wrong_letters = 0
    for path in sorted([*folder.glob("ml-said-meera-*.wav"), *folder.glob("ml-said-google-*.wav")]):
        said = path.with_suffix(".txt").read_text("utf-8")
        heard = brain.listen(prepare(load(path)), RATE, names)
        if heard is None:
            print(path.stem, "!! no answer")
            continue
        want, got = clean(said), clean(heard.get("heard", ""))
        words, letters = words + len(want), letters + len("".join(want))
        wrong_words += distance(want, got)
        wrong_letters += distance("".join(want), "".join(got))
        print(f"{path.stem} | {said} | {heard}", flush=True)
    if words:
        print(f"== {model} listening: {100 * wrong_words / words:.0f}% of words and "
              f"{100 * wrong_letters / letters:.0f}% of letters wrong")


if __name__ == "__main__":
    main()
