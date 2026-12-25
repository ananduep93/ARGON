"""Can the laptop's own AI model listen, too? python tools/try_ears.py <folder of compare_speech.py --make> [model]

Sends the clips of one voice to Ollama as sound, with the names of the apps, and counts what comes back right.
"""

import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from try_commands import APPS  # noqa: E402
from try_speech import clean, distance, load  # noqa: E402

from assistant.brains.cloud import HEARD, LISTENING, _text64, as_wav  # noqa: E402
from assistant.speech import RATE, prepare  # noqa: E402


def main():
    folder, model = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "gemma4:e4b"
    words = letters = wrong_words = wrong_letters = 0
    for path in sorted([*folder.glob("ml-said-meera-*.wav"), *folder.glob("ml-said-google-*.wav")]):
        said = path.with_suffix(".txt").read_text("utf-8")
        data = _text64(as_wav(prepare(load(path)), RATE))
        body = {"model": model, "temperature": 0, "max_tokens": 600, "reasoning_effort": "none",
                "response_format": {"type": "json_schema", "json_schema": {"name": "heard", "schema": HEARD}},
                "messages": [{"role": "system", "content": LISTENING + "\nWrite every word in Malayalam letters."},
                             {"role": "user", "content": [
                    {"type": "input_audio", "input_audio": {"data": data, "format": "wav"}},
                    {"type": "text", "text": "Names on this laptop: InfinityKit, YouTube, " + ", ".join(APPS[:40])}]}]}
        request = urllib.request.Request("http://127.0.0.1:11434/v1/chat/completions", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=300) as reply:
                answer = json.load(reply)["choices"][0]["message"]["content"]
            heard = json.loads(answer)
        except (OSError, ValueError, KeyError) as error:
            print(path.stem, "!!", error, getattr(error, "read", lambda: b"")()[:300])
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
