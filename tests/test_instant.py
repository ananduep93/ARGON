from pathlib import Path

import pytest

from assistant.instant import Instant, find_files, window_fits
from assistant.router import parse


class PretendHands:
    def __init__(self, root: Path = Path("/nowhere")):
        self.apps = {"Google Chrome": "Chrome", "Notepad": "np!App", "Blender 5.0": "blender", "Calculator": "calc!App",
                     "Spotify": "spot!Spotify", "Windows PowerShell": "ps", "Visual Studio Code": "code", "Blend Tools": "bt"}
        self.root, self.did = root, []

    def __getattr__(self, name):
        return lambda *what: self.did.append((name, *what))

    def folder(self, name):
        return self.root / name

    def screenshot(self):
        return Path("shot.png")

    def battery(self):
        return "Battery is at 80%."

    # What the user's own window answers. problems = {"type": "no box"} makes one of these go wrong.
    problems: dict = {}
    harmless = True
    page = 0

    def _note(self, name, *what):
        self.did.append((name, *what))
        return self.problems.get(name, "")

    def wait_open(self, name):
        self.did.append(("wait_open", name))
        return "wait_open" not in self.problems

    def window(self, way, name=""):
        return self._note("window", way, name)

    def has_window(self, name):
        return False

    def key(self, keys):
        return self._note("key", keys)

    def type(self, text, patience=0.5):
        return self._note("type", text)

    def scroll(self, way):
        return self._note("scroll", way)

    def enter_is_harmless(self):
        return self.harmless

    def copy_picture(self, addresses, browser, paste, tell):
        return "Tabby cat", addresses[self.page], self._note("copy_picture", addresses[0], browser, paste)


def do(said, hands=None):
    hands = hands or PretendHands()
    return Instant(hands, {"InfinityKit": "https://www.infinitykit.online"}).run(parse(said)), hands.did


@pytest.mark.parametrize(("said", "did"), [
    ("open chrome", ("open_id", "Chrome")),
    ("ക്രോം തുറക്കൂ", ("open_id", "Chrome")),
    ("open blender", ("open_id", "blender")),
    ("vs code thurakku", ("open_id", "code")),
    ("open infinity kit", ("open_page", "https://www.infinitykit.online", "")),
    ("Chrome thurannu InfinityKit edukku", ("open_page", "https://www.infinitykit.online", "chrome.exe")),
    ("ക്രോം തുറന്ന് ഇൻഫിനിറ്റി കിറ്റ് എടുക്കൂ", ("open_page", "https://www.infinitykit.online", "chrome.exe")),
    ("open whatsapp", ("open_page", "https://web.whatsapp.com", "")),
    ("വാട്സ്ആപ്പ് തുറക്ക്", ("open_page", "https://web.whatsapp.com", "")),
    ("open spotify", ("open_id", "spot!Spotify")),
    ("search youtube for sql joins", ("open_page", "https://www.youtube.com/results?search_query=sql+joins", "")),
])
def test_opens_the_right_thing(said, did):
    assert do(said)[1] == [did]


def test_an_unknown_name_is_left_for_the_ai():
    outcome, did = do("open the first result")
    assert outcome is None and did == []


def test_nothing_happens_when_one_half_is_unknown():
    outcome, did = do("open chrome and open the first result")
    assert outcome is None and did == []


def test_never_opens_powershell():
    outcome, did = do("open windows powershell")
    assert did == [] and "don't open" in outcome.message


def test_volume_lands_on_the_number():
    _, did = do("volume 40")
    assert did.count(("press", "volume down")) == 50 and did.count(("press", "volume up")) == 20


def test_files(tmp_path):
    for name in ("documents/BCA/DBMS notes unit 2.pdf", "documents/node_modules/dbms notes.pdf", "downloads/setup.exe",
                 "downloads/resume old.pdf", "desktop/Resume.pdf"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x")
    folders = [tmp_path / f for f in ("documents", "downloads", "desktop")]
    assert [f.name for f in find_files("dbms notes", folders)] == ["DBMS notes unit 2.pdf"]
    outcome, did = do("find my resume", PretendHands(tmp_path))
    assert did == [("open_path", tmp_path / "desktop/Resume.pdf")]
    outcome, did = do("find setup", PretendHands(tmp_path))
    assert did == [] and [c[0] for c in outcome.choices] == ["setup.exe"]
    outcome.choices[0][1]()
    assert did == [("open_path", tmp_path / "downloads")]


CATS = "https://www.google.com/search?udm=2&q="


@pytest.mark.parametrize(("said", "did"), [
    ("minimize", [("window", "minimize", "")]),
    ("ഇത് മിനിമൈസ് ചെയ്യൂ", [("window", "minimize", "")]),
    ("chrome minimize cheyyu", [("window", "minimize", "Google Chrome")]),
    ("ക്രോം അടയ്ക്കൂ", [("window", "close", "Google Chrome")]),
    ("open cloud", [("open_page", "https://claude.ai", "")]),
    ("ക്ലൗഡ് ഓപ്പൺ ആക്കൂ", [("open_page", "https://claude.ai", "")]),
    ("type hello Arun, I am late", [("type", "hello Arun, I am late")]),
    ("open notepad and type hello", [("open_id", "np!App"), ("wait_open", "Notepad"), ("type", "hello")]),
    ("നോട്ട്പാഡ് തുറന്ന് ഹലോ എന്ന് ടൈപ്പ് ചെയ്യൂ", [("open_id", "np!App"), ("wait_open", "Notepad"), ("type", "ഹലോ")]),
    ("copy cheyyu", [("key", "ctrl+c")]), ("പേസ്റ്റ് ചെയ്യൂ", [("key", "ctrl+v")]),
    ("select all and copy", [("key", "ctrl+a"), ("key", "ctrl+c")]),
    ("puthiya tab edukku", [("key", "ctrl+t")]), ("scroll down", [("scroll", "down")]),
    ("open chrome and search sql joins", [("open_page", "https://www.google.com/search?q=sql+joins", "chrome.exe")]),
    ("find an image of a cat, copy it and paste it here", [("copy_picture", CATS + "cat", "", True)]),
    ("ഗൂഗിളിൽ പോയി പൂച്ചയുടെ ഇമേജ് സെർച്ച് ചെയ്ത് കോപ്പി ചെയ്ത് ഇവിടെ പേസ്റ്റ് ചെയ്യൂ",
     [("copy_picture", CATS + "%E0%B4%AA%E0%B5%82%E0%B4%9A%E0%B5%8D%E0%B4%9A", "", True)]),
    ("chrome thurannu cat image search cheyyu", [("open_page", CATS + "cat", "chrome.exe")]),
])
def test_works_the_window_in_front(said, did):
    assert do(said)[1] == did


def test_the_picked_picture_is_named():
    assert do("find an image of a cat, copy it and paste it here")[0].message == "Copied “Tabby cat” and pasted it here."
    hands = PretendHands()
    hands.page = 1
    assert "from Bing, because Google gave none" in do("find an image of a cat, copy it and paste it here", hands)[0].message


def test_enter_asks_when_it_could_send_something():
    hands = PretendHands()
    hands.harmless = False
    outcome, did = do("type I am late and press enter", hands)
    assert did == [("type", "I am late")] and "press it?" in outcome.message
    outcome.choices[0][1]()
    assert did[-1] == ("key", "enter")
    assert do("type sql joins and press enter")[1] == [("type", "sql joins"), ("key", "enter")]


def test_one_problem_stops_the_rest():
    hands = PretendHands()
    hands.problems = {"type": "There is no text box."}
    outcome, did = do("type hello and press enter", hands)
    assert did == [("type", "hello")] and outcome.message == "There is no text box."
    hands = PretendHands()
    hands.problems = {"wait_open": True}
    outcome, did = do("open notepad and type hello", hands)
    assert did[-1] == ("wait_open", "Notepad") and "didn't come up" in outcome.message


def test_switching_to_an_app_that_is_closed_opens_it():
    hands = PretendHands()
    hands.problems = {"window": "Spotify isn't open."}
    assert do("switch to spotify", hands)[1] == [("window", "switch", "Spotify"), ("open_id", "spot!Spotify")]
    outcome, _ = do("close spotify", hands)
    assert outcome.message == "Spotify isn't open."


@pytest.mark.parametrize(("name", "title", "program", "fits"), [
    ("Google Chrome", "InfinityKit - Google Chrome", "chrome.exe", True), ("Notepad", "*hello - Notepad", "Notepad.exe", True),
    ("Claude", "Claude", "claude.exe", True), ("Visual Studio Code", "app.py - argon - Visual Studio Code", "Code.exe", True),
    ("WhatsApp", "WhatsApp", "ApplicationFrameHost.exe", True), ("File Explorer", "Downloads", "explorer.exe", True),
    ("Word", "Notes - Notepad", "Notepad.exe", False), ("Spotify", "Chill Mix", "Spotify.exe", True),
    ("Paint", "Painting ideas - Google Chrome", "chrome.exe", False),
    ("YouTube", "sql joins - YouTube - Google Chrome", "chrome.exe", True),
])
def test_finds_the_window_a_name_means(name, title, program, fits):
    assert window_fits(name, title, program) is fits
