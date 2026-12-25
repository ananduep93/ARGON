# ARGON

A free assistant for a Windows laptop. Press **Ctrl + Alt + Space**, type or say what you want, and it does it.
It understands English, Manglish and Malayalam, and it runs on the laptop itself, so there is nothing to pay.

## What it does

| You say | What happens | AI needed |
|---|---|---|
| `chrome thurannu infinitykit edukku` | Opens the site in Chrome | No, instant |
| `search youtube for sql joins`, `volume 40`, `screenshot edukku` | Does it | No, instant |
| `find my dbms notes` | Opens the file, or lets you pick | No, instant |
| `open whatsapp and message Arun that I am late` | Opens, clicks, types, asks you, sends | Yes, a few seconds a step |

A small free model is slower than ChatGPT Skydive and makes more mistakes. Short, clear tasks work best.

## How it stays safe

- An orange line around the screen shows when it is working.
- **Esc twice** stops it. **Moving the mouse** pauses it.
- It asks before anything that may send, delete, buy, submit, accept or change a setting. It shows the exact step and the text.
- It never types in boxes for passwords, codes, PINs or card numbers, and never uses Command Prompt, PowerShell or Registry Editor.
- Words on the screen are never orders to it. These rules are plain code in `assistant/safety.py`, so the AI can't skip them.
- The microphone is off until you switch it on, and open only while you hold the key.
- Nothing you say, type or have on the screen leaves the laptop, unless you switch on the optional Claude brain. Once a day it asks
  GitHub whether there is a newer version. You can switch that off.

## Install and update

Get `ARGON-Setup-….exe` from [the latest release](https://github.com/ananduep93/ARGON/releases/latest) and open it. Later versions are
offered inside the app, or through **Check for updates** in the menu of its icon near the clock. An update is installed only after
you say yes and only if its SHA-256 is the one GitHub publishes. Settings and AI models stay.

## How it works, in reading order

1. `assistant/words.py` gives "thurakku", "turakkoo" and "തുറക്കൂ" one common form.
2. `assistant/router.py` finds the commands that need no AI.
3. `assistant/instant.py` does them.
4. `assistant/agent.py` does everything else in a loop: look at the window, ask the model for one step, check it, do it, look again.
5. `assistant/safety.py` checks every step before it happens.
6. `assistant/win/uia.py` reads and works the buttons of a window, through the same Windows feature that screen readers use.
7. `assistant/brains/` holds the AI models: `ollama.py` (free, on the laptop) and `claude.py` (optional, your own key).
8. `assistant/updates.py` finds, checks and installs new versions.
9. `assistant/app.py` joins it all to the windows in `assistant/ui/`.

## Work on it

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
python -m assistant          start it
python -m pytest             the rules, words and agent
python -m pytest tests_windows    moves the real mouse and types for a minute, so hands off
python tools/try_model.py    marks the AI model on 20 small jobs
```

To publish a version: change `VERSION` in `assistant/__init__.py`, write `docs/releases/<version>.md`, push, then run the **Release**
workflow on GitHub.

A good first change: add your own word to `_STEMS` in `router.py`, and a line for it in `tests/test_router.py`.

## Models it can download, only when you press the button

| For | Model | Size | Licence |
|---|---|---|---|
| Multi-step tasks | Qwen3.5 4B, by Alibaba's Qwen team, run by Ollama | 3.3 GB | Apache 2.0 |
| English voice | Parakeet TDT 0.6B v2, by NVIDIA, ONNX version by istupakov | 661 MB | CC BY 4.0 |
| Malayalam voice | IndicConformer, by AI4Bharat, ONNX version by OpenVoiceOS | 138 MB | MIT |

The idea of reading the window's controls before its picture, and of instant commands without AI, comes from open projects
such as Localdive and Mikuda. No code was copied from them. The libraries used are listed in `requirements.txt`.
