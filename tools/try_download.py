"""Does a model arrive when Ollama's own site can't be reached? python tools/try_download.py qwen3.5:4b

Run it with an Ollama that can't find registry.ollama.ai. It downloads the real files, so it takes a few GB.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assistant import models  # noqa: E402
from assistant.actions import SCHEMA  # noqa: E402
from assistant.agent import RULES  # noqa: E402
from assistant.brains.ollama import Ollama  # noqa: E402


def main():
    brain, last = Ollama(sys.argv[1]), -1

    def progress(done, total):
        nonlocal last
        if (percent := 100 * done // total) // 10 != last // 10:
            print(f"{percent}% of {models.readable(total)}", flush=True)
        last = percent
    try:
        next(iter(brain._news("/api/pull", {"model": brain.model})))
        brain._pull(progress, lambda: False)
        sys.exit("Ollama's own site answered, so this proves nothing")
    except models.CantFind as error:
        print("Ollama's own site:", error)
    last = -1
    brain.download(progress)
    print("On this laptop:", brain.has_model(), "| left behind:", models.BRAINS[brain.model].copy.path.exists())
    window = 'WINDOW IN FRONT:\nWindow: "Desktop"'
    print(brain.answer(RULES, f'TASK FROM THE OWNER:\nopen notepad\n\n{window}\n\nNext step as JSON:', SCHEMA))
    sys.exit(not brain.has_model())


if __name__ == "__main__":
    main()
