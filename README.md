# ARGON

A free voice assistant for a Windows laptop. Press **Ctrl + Alt + Space**, say what you want in Malayalam, English or both mixed, and it
does it when you stop talking. It needs no AI model, no account and no key: two small hearing models on the laptop are enough.

## What you can say

| In Malayalam or mixed | In English | What happens |
|---|---|---|
| ക്രോം തുറക്ക് | open Chrome | Opens any app, site or folder |
| വോളിയം നാല്പത് | volume forty | Also up, down and mute |
| ക്രോം തുറന്ന് cricket score സെർച്ച് ചെയ്യ് | open Chrome and search for cricket score | On Google, YouTube and a few more |
| ഇത് മിനിമൈസ് ചെയ്യ്, ക്രോം ക്ലോസ് ചെയ്യ് | minimise this, close Chrome, switch to WhatsApp | One window, or all of them |
| hello എന്ന് ടൈപ്പ് ചെയ്യ് | type hello | Writes where the cursor is. It never presses Enter or Send by itself |
| കോപ്പി ചെയ്യ്, ഇവിടെ പേസ്റ്റ് ചെയ്യ് | copy, paste, select all, undo | |
| പുതിയ ടാബ് തുറക്ക്, താഴേക്ക് സ്ക്രോൾ ചെയ്യ് | new tab, close this tab, scroll down, go back | |
| ഗൂഗിളിൽ പൂച്ചയുടെ ഫോട്ടോ കോപ്പി ചെയ്ത് ഇവിടെ പേസ്റ്റ് ചെയ്യ് | find an image of a cat, copy it and paste it here | Takes the first good picture on Google and brings it back |
| സ്ക്രീൻഷോട്ട് എടുക്ക് | take a screenshot, what time is it, battery | |

Commands can follow each other in one sentence. When it isn't sure, it asks, and you answer with "yes", "no", "one" or "two". Typing is
there only for correcting a word it misheard.

Longer jobs, such as finding a chat and answering it, can be given to a free AI model (Gemma or Qwen on the laptop, or Gemini with your own
key). That part is optional and slower, and it is used only when no command fits, after asking you.

## How it stays safe

- An orange line around the screen shows when it is working.
- **Esc twice** stops it. **Moving the mouse** pauses it.
- It asks before anything that may send, delete, buy, submit, accept or change a setting. It shows the exact step and the text.
- Closing a window is the same as pressing its X, so an app with unsaved work still asks you.
- It never types in boxes for passwords, codes, PINs or card numbers, and never uses Command Prompt, PowerShell or Registry Editor.
- Words on the screen are never orders to it. These rules are plain code in `assistant/safety.py`, so the AI can't skip them.
- The microphone opens only after the shortcut, for one sentence, and closes when you stop talking. Your voice stays on the laptop.
- Nothing you say, type or have on the screen leaves the laptop, unless you choose an AI on the internet in Settings. Once a day it
  asks GitHub whether there is a newer version. You can switch that off.
- With an AI on the internet, a blue line shows while it is used. Windows with a box for a password, code or card, bank and payment
  pages and private browser windows are never sent; the model on the laptop does those steps. Your keys stay in Windows Credential
  Manager.

## Install and update

Get `ARGON-Setup-….exe` from [the latest release](https://github.com/ananduep93/ARGON/releases/latest) and open it. Later versions are
offered inside the app, or through **Check for updates** in the menu of its icon near the clock. An update is installed only after
you say yes and only if its SHA-256 is the one GitHub publishes. Settings and AI models stay.

## How it works, in reading order

1. `assistant/words.py` gives "thurakku", "turakkoo" and "തുറക്കൂ" one common form.
2. `assistant/router.py` finds the commands that need no AI.
3. `assistant/instant.py` does them, with the windows, keys and pictures of `assistant/win/laptop.py`.
4. `assistant/agent.py` does everything else in a loop: look at the window, ask the model for one step, check it, do it, look again.
   An AI on the internet may give a few steps in one answer. They are still checked and done one by one.
5. `assistant/safety.py` checks every step before it happens.
6. `assistant/win/uia.py` reads and works the buttons of a window, through the same Windows feature that screen readers use.
7. `assistant/speech.py` lets both hearing models listen to every sentence and decides what was meant. `assistant/hearing.py` holds the
   sound against every command that would work on this laptop, and finds where free words, such as those to type, begin and end.
   `assistant/talking.py` opens the microphone and hears when you have finished.
8. `assistant/brains/` holds the AI models: `ollama.py` (free, on the laptop), `cloud.py` (Gemini, and Qwen on Groq, free with
   your own key) and `claude.py` (paid, your own key).
   When Ollama's site can't be found, `ollama.py` gets the same model from Hugging Face, pinned in `assistant/models.py`.
9. `assistant/updates.py` finds, checks and installs new versions.
10. `assistant/app.py` joins it all to the windows in `assistant/ui/`.

## Work on it

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
python -m assistant          start it
python -m pytest             the rules, words and agent
python -m pytest tests_windows    moves the real mouse and types for a minute, so hands off
python tools/try_model.py    marks the AI model on 28 small jobs
```

To publish a version: change `VERSION` in `assistant/__init__.py`, write `docs/releases/<version>.md`, push, then run the **Release**
workflow on GitHub.

To measure the voice and AI models, run **Try the AI models** or **Compare speech and AI models** on GitHub and read their logs.

**Try the AI models** with `voice` speaks a few hundred commands with computer voices and counts what would have been done, and with
`commands` it does the commands in real windows.

To see what is slow, press **Step times** in Settings: seconds for each kind of step, and none of your words. To see how many whole
tasks an AI gets right, run `python tools/try_tasks.py gemma4:e4b`, or `gemini` with your own key in `GEMINI_KEY`.

A good first change: add your own word to `_STEMS` in `router.py`, and a line for it in `tests/test_router.py`.

## Models it can download, only when you press the button

| For | Model | Size | Licence |
|---|---|---|---|
| Longer jobs, optional | Gemma 4 E4B, by Google, run by Ollama | 6.6 GB | Apache 2.0 |
| Longer jobs, optional, smaller | Qwen3.5 4B, by Alibaba's Qwen team, run by Ollama | 3.3 GB | Apache 2.0 |
| Hearing English | Parakeet TDT 0.6B v2, by NVIDIA, ONNX version by istupakov | 661 MB | CC BY 4.0 |
| Hearing Malayalam | IndicConformer, by AI4Bharat, ONNX version by OpenVoiceOS | 138 MB | MIT |

The idea of reading the window's controls before its picture, and of instant commands without AI, comes from open projects
such as Localdive and Mikuda. No code was copied from them. The libraries used are listed in `requirements.txt`.
