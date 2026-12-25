"""Runs on a real Windows desktop, with real windows and real key presses."""

import json
import subprocess
import time

import pytest

from assistant.agent import Agent, Talk
from assistant.win import apps, keys, windows


def by_name(screen, name, role=None):
    return next(e for e in screen.elements if e.name == name and (role is None or e.role == role))


def wait_for(laptop, title):
    for _ in range(60):
        screen = laptop.screen()
        if title.lower() in screen.title.lower() and screen.elements:
            return screen
        time.sleep(0.5)
    raise AssertionError(f"no window called {title}; in front: {screen.title!r}")


def test_reads_the_controls(laptop, practice):
    screen = wait_for(laptop, "Practice Chat")
    print(screen.describe())
    assert by_name(screen, "Send").role == "button"
    assert by_name(screen, "Type a message", "edit").can_type
    assert by_name(screen, "Password", "edit").is_password
    assert by_name(screen, "Arun").role == "list item"
    assert by_name(screen, "Alerts").state == "off"
    assert "No chat open" in screen.texts


def test_types_and_clicks(laptop, practice):
    screen = wait_for(laptop, "Practice Chat")
    assert laptop.type(by_name(screen, "Type a message", "edit"), "നമസ്കാരം Arun, late aakum") == ""
    screen = laptop.screen()
    assert by_name(screen, "Type a message", "edit").value == "നമസ്കാരം Arun, late aakum"
    assert laptop.click(by_name(screen, "Send")) == ""
    assert practice.state()["sent"] == ["നമസ്കാരം Arun, late aakum"]
    laptop.click(by_name(laptop.screen(), "Alerts"))
    assert practice.state()["alerts"] is True
    laptop.click(by_name(laptop.screen(), "Meera"))
    assert practice.state()["opened"] == "Meera"


def test_a_changed_button_is_not_clicked(laptop, practice):
    screen = wait_for(laptop, "Practice Chat")
    button = by_name(screen, "Send")
    button.name = "Save draft"  # as if the user had said yes to a button that then became "Send"
    assert "changed" in laptop.click(button)
    assert practice.state()["sent"] == []


def test_mouse_goes_back_where_it_was(laptop, practice):
    screen = wait_for(laptop, "Practice Chat")
    before = keys.mouse_at()
    left, top, right, bottom = by_name(screen, "Send").rect
    laptop.click_point((left + right) // 2, (top + bottom) // 2)
    assert practice.state()["sent"] == [""]
    assert keys.mouse_at() == before
    assert laptop.label_at((left + right) // 2, (top + bottom) // 2) == "Send"


def test_the_picture_shows_the_window(laptop, practice):
    wait_for(laptop, "Practice Chat")
    assert laptop.picture().startswith(b"\x89PNG")


class Script:
    name = "script"

    def __init__(self, *choose):
        self.choose, self.seen = list(choose), []

    def answer(self, system, message, schema, picture=None):
        if "finished" in schema["properties"]:  # the second look before "done"
            return json.dumps({"proof": "", "missing": "", "finished": True})
        self.seen.append(message)
        action, name, text = self.choose.pop(0)
        number = 0
        if name:
            line = next(row for row in message.splitlines() if f'"{name}"' in row and row.startswith("["))
            number = int(line[1:line.index("]")])
        return json.dumps({"why": "", "action": action, "target": number, "text": text})


def test_the_agent_end_to_end(laptop, practice):
    wait_for(laptop, "Practice Chat")
    asked = []
    script = Script(("type", "Search", "sql joins"), ("press", "", "enter"), ("click", "Meera", ""),
                    ("type", "Type a message", "hi"), ("click", "Send", ""), ("done", "", "Sent."))
    result = Agent(script, laptop, Talk(confirm=lambda what, why: asked.append(what) or True)).run("message Meera hi")
    assert result.done, result
    state = practice.state()
    assert (state["searched"], state["opened"], state["sent"]) == ("sql joins", "Meera", ["hi"])
    assert asked == ['Click "Send" in "Practice Chat"']


def test_notepad(laptop):
    subprocess.Popen(["notepad.exe"])
    screen = wait_for(laptop, "Notepad")
    page = next(e for e in screen.elements if e.can_type)
    laptop.type(page, "first line")
    page = next(e for e in laptop.screen().elements if e.can_type)
    laptop.type(page, " and more 👋 ശരി")
    page = next(e for e in laptop.screen().elements if e.can_type)
    assert page.value.strip() == "first line and more 👋 ശരി"  # typing adds, it never wipes what was there
    subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], check=False)


def test_a_web_page_in_edge(laptop, tmp_path):
    page = tmp_path / "shop.html"
    page.write_text("""<!doctype html><title>Tiny shop</title><h1>Tiny shop</h1><label>Search <input id=q></label>
      <button onclick="document.title='Bought'">Buy now</button><a href="#more">More items</a>""", "utf-8")
    edge = subprocess.Popen(["cmd", "/c", "start", "msedge", "--no-first-run", "--force-renderer-accessibility", page.as_uri()])
    screen = wait_for(laptop, "Tiny shop")
    for _ in range(20):
        if any(e.name == "Buy now" for e in screen.elements):
            break
        time.sleep(0.5)
        screen = laptop.screen()
    print(screen.describe())
    asked = []
    result = Agent(Script(("click", "Buy now", "")), laptop, Talk(confirm=lambda what, why: asked.append(why) or False)).run("x")
    assert not result.done and "spend money" in asked[0]
    assert "Tiny shop" in laptop.screen().title
    edge.wait()
    subprocess.run(["taskkill", "/f", "/im", "msedge.exe"], check=False, capture_output=True)


def test_apps_and_folders():
    found = apps.installed()
    print(len(found), "apps")
    assert found
    assert apps.special_folder("documents").name
    assert "battery" in apps.battery().lower()


def test_volume_keys_do_not_fail():
    keys.press("volume down")
    keys.press("volume up")


def test_window_helpers():
    front = windows.in_front()
    assert front == 0 or windows.program(front)


@pytest.mark.parametrize("name", ["notepad", "nothing called this"])
def test_open_app(laptop, name):
    problem = laptop.open_app(name)
    if name == "notepad" and any("notepad" in a.lower() for a in laptop.hands.apps):
        assert problem == ""
        wait_for(laptop, "Notepad")
        subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], check=False)
    elif name != "notepad":
        assert "no app called" in problem
