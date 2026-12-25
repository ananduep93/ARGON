"""Measures hearing.py on the clips of compare_speech.py: python tools/try_commands.py <folder> [int8]

For every clip: was the right command found, was it believed, and was anything believed that nobody said?
The book holds the apps of a usual laptop, so there are many wrong answers to fall for.
"""

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assistant.hearing import Book, sentences, tidy  # noqa: E402
from assistant.instant import SITES  # noqa: E402
from assistant.speech import weigh  # noqa: E402

APPS = """Google Chrome|Microsoft Edge|Visual Studio Code|WhatsApp|Notepad|Settings|Calculator|File Explorer|Spotify|Paint|Camera|Photos
Clock|Discord|Steam|Telegram|Blender|Word|Excel|PowerPoint|OneNote|Outlook|Microsoft Store|Android Studio|Armoury Crate|Snipping Tool
Netflix|Antigravity|Weather|Maps|Xbox|Xbox Game Bar|Voice Recorder|Sticky Notes|Phone Link|Media Player|Movies & TV|OneDrive|Teams|Zoom
VLC media player|OBS Studio|Figma|Postman|MySQL Workbench|Git GUI|Python 3.13|IDLE|Node.js|NVIDIA App|Realtek Audio Console|Feedback Hub
Get Help|Tips|Solitaire Collection|Forza Horizon 4|Epic Games Launcher|Canva|Adobe Acrobat|WinRAR|7-Zip File Manager|Ollama|Claude
Quick Assist|Character Map|Remote Desktop Connection|Magnifier|Narrator|Control Panel|Windows Fax and Scan""".replace("\n", "|")
APPS = APPS.split("|")


def main():
    folder, kind = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "int8"
    tokens = {}
    for line in Path(folder, "vocab.txt").read_text("utf-8").splitlines():
        piece, number = line.rsplit(" ", 1)
        tokens[int(number)] = piece
    blank = next(n for n, piece in tokens.items() if piece in ("<blk>", "<blank>"))
    pages = sentences(APPS, ["InfinityKit", *SITES], ["Google Chrome", "Microsoft Edge"])
    started = time.monotonic()
    book = Book(pages, tokens, blank)
    print(f"{len(pages)} sentences, {book.nodes} letters, {len(book.to)} pieces, built in {time.monotonic() - started:.1f}s")

    counts = dict.fromkeys(("commands", "first is right", "in the first three", "believed and right", "believed and wrong",
                            "other clips", "others believed"), 0)
    took = 0.0
    for path in sorted(folder.glob(f"logits-{kind}/*.npz")):
        said = (folder / f"{path.stem}.txt").read_text("utf-8")
        wanted, logprobs = pages.get(tidy(said)), np.load(path)["logits"].astype(np.float32)
        started = time.monotonic()
        guesses = book.listen(logprobs)
        took += time.monotonic() - started
        best = logprobs.argmax(1)
        letters = [tokens[n] for n, before in zip(best, [-1, *best], strict=False) if n not in (before, blank)]
        plain = "".join(letters).replace("▁", " ").strip()
        heard = weigh(plain, guesses)
        if wanted:
            counts["commands"] += 1
            counts["first is right"] += guesses[0].command == wanted
            counts["in the first three"] += wanted in [g.command for g in guesses[:3]]
            counts["believed and right"] += heard.sure and heard.text == wanted
            counts["believed and wrong"] += heard.sure and heard.text != wanted
        else:
            counts["other clips"] += 1
            counts["others believed"] += heard.sure
        if "said" in path.stem or guesses[0].distance < 1:
            print(f"{path.stem} | {said[:60]} | {plain[:60]} | " + " / ".join(f"{g.command} {g.distance:.2f}" for g in guesses[:3])
                  + (" | BELIEVED" if heard.sure else ""))
    print(counts, f"{took / max(1, counts['commands'] + counts['other clips']):.2f}s each")


if __name__ == "__main__":
    main()
