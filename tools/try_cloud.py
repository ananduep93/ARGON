"""Checks, with no key, that the internet services still look the way cloud.py expects: python tools/try_cloud.py"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assistant.actions import SCHEMA  # noqa: E402
from assistant.brains import BrainError  # noqa: E402
from assistant.brains.cloud import GOOGLE, Gemini, Groq  # noqa: E402


def main():
    problems = 0
    for name, call in {
        "Gemini, list of models": lambda: Gemini("not-a-key", address=GOOGLE).check(),
        "Gemini, a step": lambda: Gemini("not-a-key", "gemini-3.8-flash").answer("rules", "task", SCHEMA),
        "Gemini, listening": lambda: Gemini("not-a-key", "gemini-3.8-flash").listen(np.zeros(16000, np.float32), 16000, ["Chrome"]),
        "Groq, the key": lambda: Groq("not-a-key").check(),
        "Groq, a step": lambda: Groq("not-a-key").answer("rules", "task", SCHEMA),
    }.items():
        try:
            print(name, "->", call())
            problems += 1
        except BrainError as error:
            print(name, "->", error)
            problems += "didn't accept your key" not in str(error)
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
