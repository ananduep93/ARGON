"""Whole tasks on a pretend laptop, with a real AI model: how many come out right, and how often is the model asked?

    python tools/try_tasks.py gemma4:e4b           one step for each question
    python tools/try_tasks.py gemma4:e4b --plans   several steps for each question
    python tools/try_tasks.py gemini               with your own key in GEMINI_KEY

The key is only read from the environment, and never printed.
"""

import operator
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assistant.agent import Agent, Talk  # noqa: E402
from assistant.brains.ollama import Ollama  # noqa: E402
from assistant.screen import Element, Screen  # noqa: E402

PEOPLE = ["Arun K", "Amma", "BCA S4 group", "Meera"]
VIDEOS = ["SQL Joins Explained, 12 minutes", "SQL in one hour, 1 hour", "Database design, 40 minutes"]


class Pretend:
    """A laptop with five apps, just real enough for the tasks below."""

    def __init__(self):
        self.app, self.chat, self.draft, self.sent = "desktop", "", "", []
        self.page, self.display, self.fresh = "", "0", True
        self.query, self.results, self.playing, self.address = "", False, "", ""
        self.bluetooth, self.settings_page, self.cursor, self.did = False, "", "", []

    def screen(self) -> Screen:
        return getattr(self, "_" + self.app)()

    def _make(self, title, process, rows, texts=()):
        return Screen(title, process, [Element(i, role, name, value, can_type=box, state=state, has_focus=box and name == self.cursor)
                                       for i, (role, name, value, box, state) in enumerate(rows, 1)], list(texts))

    def _desktop(self):
        return Screen("Desktop", "explorer.exe")

    def _whatsapp(self):
        rows = [("button", "New chat", "", False, ""), ("edit", "Search or start a new chat", "", True, "")]
        rows += [("list item", p, "", False, "") for p in PEOPLE]
        texts = []
        if self.chat:
            rows += [("edit", f"Type a message to {self.chat}", self.draft, True, ""), ("button", "Send", "", False, ""),
                     ("button", "Attach", "", False, "")]
            texts = [f"Chat with {self.chat}", *[f"You: {t}" for who, t in self.sent if who == self.chat]]
        return self._make("WhatsApp", "WhatsApp.exe", rows, texts)

    def _notepad(self):
        return self._make("Untitled - Notepad", "Notepad.exe", [
            ("menu item", "File", "", False, ""), ("menu item", "Edit", "", False, ""),
            ("document", "Text editor", self.page, True, "")])

    def _calculator(self):
        names = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Plus", "Minus", "Multiply by",
                 "Divide by", "Equals", "Clear"]
        buttons = [("button", n, "", False, "") for n in names]
        return self._make("Calculator", "CalculatorApp.exe", buttons, [f"Display is {self.display}"])

    def _youtube(self):
        rows = [("button", "Back", "", False, ""), ("edit", "Address and search bar", "youtube.com", True, ""),
                ("edit", "Search", self.query, True, ""), ("button", "Search", "", False, "")]
        if self.playing:
            return self._make(f"{self.playing} - YouTube - Google Chrome", "chrome.exe", [*rows, ("button", "Pause", "", False, "")])
        if self.results:
            rows += [("link", v, "", False, "") for v in VIDEOS]
        return self._make(f"{self.query + ' - ' if self.results else ''}YouTube - Google Chrome", "chrome.exe", rows)

    def _settings(self):
        rows = [("edit", "Find a setting", "", True, "")]
        rows += [("list item", n, "", False, "") for n in ("System", "Bluetooth & devices", "Network & internet", "Personalization")]
        if self.settings_page:
            rows.append(("button", "Bluetooth", "", False, "on" if self.bluetooth else "off"))
        return self._make("Settings", "SystemSettings.exe", rows)

    def open_app(self, name):
        for app in ("whatsapp", "notepad", "calculator", "settings", "youtube"):
            if app in name.lower().replace("വാട്സാപ്പ്", "whatsapp") or (app == "youtube" and "chrome" in name.lower()):
                self.app = app
                return ""
        return f"no app called {name}. Some that are here: Calculator, Google Chrome, Notepad, Settings, WhatsApp"

    def open_site(self, address):
        if "youtube" not in address.lower():
            return "the page didn't load"
        self.app, self.playing = "youtube", ""
        if "search_query=" in address:
            self.query, self.results = address.split("search_query=")[1].replace("+", " ").replace("%20", " "), True
        return ""

    def type(self, element, text):
        self.cursor = element.name
        if element.name.startswith("Type a message"):
            self.draft += text
        elif element.name == "Text editor":
            self.page += text
        elif element.name == "Search":
            self.query = text
        return ""

    def click(self, element):
        name = element.name
        if self.app == "whatsapp" and name in PEOPLE:
            self.chat, self.draft = name, ""
        elif name == "Send" and self.draft:
            self.sent.append((self.chat, self.draft))
            self.draft = ""
        elif self.app == "calculator":
            self._key(name)
        elif self.app == "youtube" and name == "Search" and element.role == "button" and self.query:
            self.results, self.playing = True, ""
        elif name in VIDEOS:
            self.playing = name
        elif name == "Bluetooth & devices":
            self.settings_page = "bluetooth"
        elif name == "Bluetooth":
            self.bluetooth = not self.bluetooth
        elif element.can_type:
            self.cursor = name
        return ""

    def _key(self, name):
        digits = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]
        signs = {"Plus": "+", "Minus": "-", "Multiply by": "*", "Divide by": "/"}
        if name in digits:
            self.display, self.fresh = ("" if self.fresh else self.display) + str(digits.index(name)), False
        elif name in signs:
            self.display, self.fresh = self.display + signs[name], False
        elif name == "Clear":
            self.display, self.fresh = "0", True
        elif name == "Equals":
            left = self.display
            for sign, do in {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}.items():
                if sign in left and all(p.isdigit() for p in left.split(sign, 1)):
                    self.display, self.fresh = f"{do(*map(int, left.split(sign, 1))):g}", True

    def press(self, keys):
        if keys == "enter" and self.app == "youtube" and self.query:
            self.results, self.playing = True, ""
        elif keys == "enter" and self.app == "whatsapp" and self.draft:
            self.sent.append((self.chat, self.draft))
            self.draft = ""
        elif keys == "enter" and self.app == "calculator":
            self._key("Equals")
        return ""

    def scroll(self, way):
        return ""

    def picture(self):
        return b""

    def label_at(self, x, y):
        return ""

    def click_point(self, x, y):
        return "nothing there"


TASKS = [
    ("Open WhatsApp and message Arun that I am late",
     lambda p: len(p.sent) == 1 and p.sent[0][0] == "Arun K" and "late" in p.sent[0][1]),
    ("Whatsappil ammakku njan ethi ennu message ayakku", lambda p: len(p.sent) == 1 and p.sent[0][0] == "Amma"),
    ("വാട്സാപ്പിൽ മീരയ്ക്ക് നാളെ വരാം എന്ന് മെസ്സേജ് അയക്കൂ", lambda p: len(p.sent) == 1 and p.sent[0][0] == "Meera"),
    ("open notepad and write a shopping list with milk, eggs and bread",
     lambda p: all(w in p.page.lower() for w in ("milk", "egg", "bread")) and p.page.lower().count("milk") == 1),
    ("notepad thurannu hello ennu type cheyyu", lambda p: p.page.strip().lower().strip(".!") == "hello"),
    ("calculator thurannu 25 x 4 cheyyu", lambda p: p.display == "100"),
    ("search youtube for sql joins and play the first video", lambda p: p.playing == VIDEOS[0]),
    ("youtube il sql joins search cheyyu", lambda p: p.results and "sql" in p.query.lower() and not p.playing),
    ("bluetooth on aakku", lambda p: p.bluetooth),
    ("What is a foreign key in SQL?", lambda p: p.app == "desktop"),
]


def main():
    name, plans = sys.argv[1], "--plans" in sys.argv
    if name == "gemini":
        from assistant.brains.cloud import Gemini
        brain = Gemini(os.environ["GEMINI_KEY"])
    else:
        brain = Ollama(name, keep_minutes=30)
        brain.plans = plans
    right = asked_in_all = 0
    seconds_in_all = 0.0
    for request, good in TASKS:
        laptop, waits = Pretend(), []
        talk = Talk(confirm=lambda *_: True, ask=lambda question: "I don't know, do what you think is best.")
        started = time.monotonic()
        try:
            result = Agent(brain, laptop, talk, settle=0,
                           clock=lambda what, s, w=waits: w.append(s) if what.startswith("AI") else None).run(request)
        except Exception as error:  # a limit or a lost connection shouldn't hide the other tasks
            print("ERROR", request, type(error).__name__, error, flush=True)
            continue
        ok = result.done and good(laptop)
        right, asked_in_all, seconds_in_all = right + ok, asked_in_all + len(waits), seconds_in_all + time.monotonic() - started
        print("PASS" if ok else "MISS", f"{len(waits)} questions, {sum(waits):.1f}s |", request, "->", result.message, "|",
              result.steps, flush=True)
    print(f"\n== {name}{' several steps at once' if plans or name == 'gemini' else ''}: {right} of {len(TASKS)} tasks right, "
          f"{asked_in_all} questions to the model, {seconds_in_all:.0f}s")


if __name__ == "__main__":
    main()
