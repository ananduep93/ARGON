"""Checks, with no key, that the internet services still look the way cloud.py expects: python tools/try_cloud.py"""

import json
import sys
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assistant.actions import SCHEMA  # noqa: E402
from assistant.brains import BrainError  # noqa: E402
from assistant.brains.cloud import GOOGLE, QWEN, ROUTER, Gemini, OpenRouter  # noqa: E402


def main():
    with urllib.request.urlopen(f"{ROUTER}/models", timeout=30) as reply:
        models = {m["id"]: m for m in json.load(reply)["data"]}
    free = [name for name in models if name.endswith(":free")]
    print(len(free), "free models;", [name for name in free if "qwen" in name])
    for name in free:
        m = models[name]
        print("  ", name, m["architecture"]["input_modalities"], m["context_length"],
              [p for p in m["supported_parameters"] if p in ("structured_outputs", "response_format", "reasoning")],
              m.get("expiration_date"))
    for name, m in models.items():
        if "qwen3" in name and float(m["pricing"]["prompt"]) < 5e-7 and "image" in m["architecture"]["input_modalities"]:
            print("  paid", name, m["pricing"]["prompt"], m["pricing"]["completion"])
    if found := models.get(QWEN):
        print(QWEN, found["architecture"]["input_modalities"], found["supported_parameters"], found.get("expiration_date"))
    problems = 0
    for name, call in {
        "Gemini, list of models": lambda: Gemini("not-a-key", address=GOOGLE).check(),
        "Gemini, a step": lambda: Gemini("not-a-key", "gemini-3.8-flash").answer("rules", "task", SCHEMA),
        "Gemini, listening": lambda: Gemini("not-a-key", "gemini-3.8-flash").listen(np.zeros(16000, np.float32), 16000, ["Chrome"]),
        "OpenRouter, the key": lambda: OpenRouter("not-a-key").check(),
        "OpenRouter, a step": lambda: OpenRouter("not-a-key").answer("rules", "task", SCHEMA),
    }.items():
        try:
            print(name, "->", call())
            problems += 1
        except BrainError as error:
            print(name, "->", error)
            problems += "didn't accept your key" not in str(error)
    sys.exit(bool(problems or QWEN not in models))


if __name__ == "__main__":
    main()
