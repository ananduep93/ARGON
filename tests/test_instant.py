from pathlib import Path

import pytest

from assistant.instant import Instant, find_files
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
