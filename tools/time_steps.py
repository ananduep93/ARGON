"""How long everything except the AI takes, on a real Windows desktop: python tools/time_steps.py <folder of a version>

A scripted "model" answers at once, so what is left is reading windows, clicking, typing and waiting for windows to react.
"""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else str(HERE))
sys.coinit_flags = 0

from assistant import VERSION  # noqa: E402
from assistant.agent import Agent, Talk  # noqa: E402
from assistant.instant import Instant  # noqa: E402
from assistant.win.laptop import WindowsHands, WindowsLaptop  # noqa: E402


class Script:
    name, asked = "script", 0

    def __init__(self, *steps, plans=False):
        self.steps, self.plans = list(steps), plans

    def _number(self, message, name):
        line = next(row for row in message.splitlines() if f'"{name}"' in row and row.startswith("["))
        return int(line[1:line.index("]")])

    def answer(self, system, message, schema, picture=None):
        self.asked += 1
        if "finished" in schema["properties"]:
            return json.dumps({"proof": "", "missing": "", "finished": True})
        steps = self.steps.pop(0) if self.plans else [self.steps.pop(0)]
        made = [{"why": "", "action": a, "target": self._number(message, n) if n else 0, "text": t} for a, n, t in steps]
        return json.dumps({"why": "", "steps": made} if self.plans else made[0])


def wait_for(laptop, title):
    for _ in range(80):
        screen = laptop.screen()
        if title.lower() in screen.title.lower() and screen.elements:
            return screen
        time.sleep(0.25)
    raise SystemExit(f"no window called {title}")


def main():
    hands = WindowsHands()
    laptop = WindowsLaptop(hands, Instant(hands, {}))
    folder = Path(tempfile.mkdtemp())
    several = hasattr(sys.modules["assistant.agent"], "PLAN_RULES")
    one_by_one = [("type", "Search", "sql joins"), ("press", "", "enter"), ("click", "Meera", ""), ("type", "Type a message", "hi"),
                  ("click", "Send", ""), ("done", "", "Sent.")]
    plans = [one_by_one[:2], one_by_one[2:3], one_by_one[3:]]
    for name, script in {"one step for each question": lambda: Script(*one_by_one),
                         **({"several steps": lambda: Script(*plans, plans=True)} if several else {})}.items():
        practice = subprocess.Popen([sys.executable, str(HERE / "tests_windows" / "practice_window.py"), str(folder / "state.json")])
        wait_for(laptop, "Practice Chat")
        time.sleep(1)
        script, started = script(), time.monotonic()
        result = Agent(script, laptop, Talk(confirm=lambda *_: True)).run("message Meera hi")
        spent = time.monotonic() - started
        print(f"{VERSION} {name}: {spent:.1f}s without the AI, {script.asked} questions, done: {result.done}", flush=True)
        practice.kill()

    page = folder / "big.html"
    page.write_text("<!doctype html><title>Big page</title>" + "".join(
        f"<p>Some words number {i}</p><button>Button {i}</button><a href='#{i}'>Link {i}</a>" for i in range(300)), "utf-8")
    subprocess.Popen(["cmd", "/c", "start", "msedge", "--no-first-run", "--force-renderer-accessibility", page.as_uri()])
    wait_for(laptop, "Big page")
    time.sleep(4)
    spent = []
    for _ in range(10):
        started = time.monotonic()
        screen = laptop.screen()
        spent.append(time.monotonic() - started)
    print(f"{VERSION} reading a big page: {sorted(spent)[5]:.2f}s for {len(screen.elements)} controls", flush=True)
    subprocess.run(["taskkill", "/f", "/im", "msedge.exe"], check=False, capture_output=True)


if __name__ == "__main__":
    main()
