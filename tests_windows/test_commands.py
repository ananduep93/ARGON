"""The spoken commands, from their words to what happens in real windows, with the seconds they take."""

import http.server
import subprocess
import threading
import time
from functools import partial

import pytest
from PIL import Image, ImageGrab
from test_real_windows import by_name, wait_for

from assistant import instant as instant_module
from assistant.instant import Instant
from assistant.router import parse
from assistant.win import windows


@pytest.fixture
def say(laptop):
    instant = Instant(laptop.hands, {}, print)

    def do(words):
        commands = parse(words)
        assert instant.can_do(commands), f"{words}: {commands}"
        started = time.monotonic()
        outcome = instant.run(commands)
        print(f"\n   {time.monotonic() - started:5.2f}s  {words}  ->  {outcome.message}")
        return outcome
    return do


@pytest.fixture
def chat(laptop, practice):
    screen = wait_for(laptop, "Practice Chat")
    practice.window = windows.in_use()
    practice.put_cursor = lambda name: laptop.click(by_name(laptop.screen(), name))
    practice.value = lambda name: by_name(laptop.screen(), name).value
    assert screen
    return practice


def test_types_where_the_cursor_is_and_never_sends(say, chat):
    chat.put_cursor("Type a message")
    assert say("type hello Arun, I am late").ok
    assert say("നാളെ വരാം എന്ന് ടൈപ്പ് ചെയ്യ്").ok
    assert chat.value("Type a message") == "hello Arun, I am lateനാളെ വരാം" and chat.state()["sent"] == []
    outcome = say("press enter")
    assert outcome.choices and chat.state()["sent"] == []  # Enter would send it, so it asks
    outcome.choices[0][1]()
    assert len(chat.state()["sent"]) == 1


def test_enter_in_a_search_box_needs_no_question(say, chat):
    chat.put_cursor("Search")
    assert say("type sql joins and press enter").ok
    assert chat.state()["searched"] == "sql joins"


def test_never_types_into_a_password_box_or_nowhere(say, chat):
    chat.put_cursor("Password")
    assert "password" in say("type hello").message
    chat.put_cursor("Arun")
    assert "text box" in say("type hello").message
    assert chat.value("Password") == ""


def test_copy_and_paste(say, chat):
    chat.put_cursor("Type a message")
    say("type good morning")
    assert say("select all and copy").ok
    chat.put_cursor("Search")
    assert say("ഇവിടെ പേസ്റ്റ് ചെയ്യ്").ok
    time.sleep(0.2)
    assert chat.value("Search") == "good morning"
    say("undo")
    time.sleep(0.2)
    assert chat.value("Search") == ""


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def test_moves_windows(say, laptop, chat):
    here = chat.window
    assert say("ഇത് മിനിമൈസ് ചെയ്യ്").ok
    assert until(lambda: windows.is_minimized(here))
    assert say("restore").ok
    assert until(lambda: not windows.is_minimized(here) and windows.in_use() == here)
    small = windows.rect(here)
    assert say("maximize").ok
    assert until(lambda: windows.rect(here)[2] - windows.rect(here)[0] > small[2] - small[0] + 100)
    assert say("minimize practice chat").ok
    assert until(lambda: windows.is_minimized(here))
    assert say("switch to practice chat").ok
    assert until(lambda: windows.in_use() == here)
    assert say("close practice chat").ok
    assert not windows.exists(here)
    assert not Instant(laptop.hands, {}).can_do(parse("close practice chat"))  # nothing is called that any more


def test_open_notepad_and_type(say, laptop):
    if not any("notepad" == a.lower() for a in laptop.hands.apps):
        laptop.hands.apps["Notepad"] = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\notepad.exe"
    assert say("open notepad and type hello from ARGON").ok
    screen = laptop.screen()
    assert next(e for e in screen.elements if e.can_type).value.strip() == "hello from ARGON"
    outcome = say("close notepad")  # not saved: Notepad keeps it or asks, and either way nothing is lost
    print("   ", outcome)
    subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], check=False, capture_output=True)


@pytest.fixture
def chrome():
    subprocess.Popen(["cmd", "/c", "start", "chrome", "--no-first-run", "--no-default-browser-check", "about:blank"])
    assert until(lambda: any(windows.program(w).lower() == "chrome.exe" for w in windows.on_taskbar()), 20)
    time.sleep(2)
    yield
    subprocess.run(["taskkill", "/f", "/im", "chrome.exe"], check=False, capture_output=True)


def title():
    return windows.title(windows.in_use())


def test_open_chrome_and_search_in_one_sentence(say, chrome):
    assert say("ക്രോം തുറന്ന് sql joins സെർച്ച് ചെയ്യ്").ok
    assert until(lambda: "sql joins" in title().lower(), 15), title()
    before = title()
    assert say("new tab").ok
    assert until(lambda: title() != before), title()
    assert say("close tab").ok
    assert until(lambda: title() == before), title()
    assert say("scroll down").ok
    assert say("minimize chrome").ok


@pytest.fixture
def gallery(tmp_path, monkeypatch):
    """A page that behaves like Google's pictures: small ones in rows, and a click opens the big one at the side."""
    for name, size, colour in (("logo", (90, 30), "gray"), ("small", (240, 160), "orange"), ("big", (600, 400), "orange"),
                               ("other", (240, 160), "blue")):
        Image.new("RGB", size, colour).save(tmp_path / f"{name}.png")
    (tmp_path / "index.html").write_text("""<!doctype html><title>cat - Pictures</title><body style="margin:10px">
      <img src=logo.png alt=Logo><p>Results</p>
      <a href="#" onclick="big.hidden=false;return false"><img src=small.png alt="Tabby cat asleep"></a>
      <a href="#"><img src=other.png alt="Blue cat"></a>
      <div style="position:fixed;right:10px;top:60px"><img id=big hidden src=big.png alt="Tabby cat asleep"></div>""", "utf-8")
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    handler.log_message = lambda *_: None
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    monkeypatch.setattr(instant_module, "PICTURES", f"http://127.0.0.1:{web.server_port}/?q={{}}")
    yield
    web.shutdown()


def test_copies_a_picture_and_pastes_it_where_the_user_was(say, chrome, chat, gallery):
    windows.show(chat.window)
    chat.put_cursor("Page")
    outcome = say("chrome thurannu poochayude photo copy cheythu ivide paste cheyyu")
    assert outcome.ok and "Tabby cat asleep" in outcome.message
    picture = ImageGrab.grabclipboard()
    assert picture.size == (600, 400) and picture.getpixel((300, 200))[:3] == (255, 165, 0)  # the big one, not the small one
    assert windows.in_use() == chat.window
    assert until(lambda: chat.state()["pasted"] == [600, 400])


@pytest.mark.parametrize("address", ["", "https://www.bing.com/images/search?q={}"])
def test_real_pages_of_pictures(say, laptop, chrome, chat, monkeypatch, address):
    """Google may refuse a computer in a data centre, so this one only reports. Bing's page works in much the same way."""
    if address:
        monkeypatch.setattr(instant_module, "PICTURES", address)
    windows.show(chat.window)
    chat.put_cursor("Page")
    outcome = say("open chrome and find an image of a cat, copy it and paste it here")
    print("   ", outcome.message, chat.state()["pasted"])
    page = next((w for w in windows.on_taskbar() if "cat" in windows.title(w).lower() and w != chat.window), 0)
    if page:
        screen = laptop.reader.read(page)
        print("   ", screen.title, [t[:60] for t in screen.texts[:12]])
        print("   ", [(p.name[:30], p.rect) for p in laptop.reader.pictures(page)][:12])
