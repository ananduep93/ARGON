import pytest

from assistant.router import Command, parse
from assistant.words import best_match, key, romanise

C = Command


@pytest.mark.parametrize(("said", "wanted"), [
    # English
    ("Open Chrome", [C("open", "Chrome")]),
    ("open chrome and go to infinitykit", [C("open", "chrome"), C("open", "infinitykit")]),
    ("search for bca 4th semester notes", [C("search", "bca 4th semester notes", "google")]),
    ("search youtube for sql joins", [C("search", "sql joins", "youtube")]),
    ("play malare on youtube", [C("search", "malare", "youtube")]),
    ("set volume to 40%", [C("volume", "40")]),
    ("Set volume to forty.", [C("volume", "40")]),
    ("turn the volume down", [C("volume", "down")]),
    ("mute", [C("mute")]),
    ("pause the music", [C("media", "play")]),
    ("next song", [C("media", "next")]),
    ("take a screenshot", [C("screenshot")]),
    ("open my downloads folder", [C("folder", "downloads")]),
    ("find my dbms notes", [C("file", "dbms notes")]),
    ("what time is it?", [C("time")]),
    ("how much battery is left", [C("battery")]),
    ("lock my laptop", [C("lock")]),
    ("minimise this window", [C("window", "minimize")]),
    ("close chrome", [C("window", "close", "chrome")]),
    ("switch to whatsapp", [C("window", "switch", "whatsapp")]),
    ("minimize everything", [C("desktop")]),
    ("close this tab", [C("key", "close tab")]),
    ("copy that and paste it here", [C("key", "copy"), C("key", "paste")]),
    ("type hello, how are you and bye", [C("type", "hello, how are you and bye")]),
    ("open notepad, type hello world and press enter", [C("open", "notepad"), C("type", "hello world"), C("key", "enter")]),
    ("open chrome and search for kerala psc", [C("open", "chrome"), C("search", "kerala psc", "google")]),
    ("go to google and find a picture of a lion", [C("image", "lion", "show")]),
    ("open chrome and find an image of a lion", [C("open", "chrome"), C("image", "lion", "show")]),
    # Manglish
    ("ithu minimize cheyyu", [C("window", "minimize")]),
    ("chrome close aakku", [C("window", "close", "chrome")]),
    ("whatsappilekku switch cheyyu", [C("window", "switch", "whatsapp")]),
    ("naale varaam ennu type cheythu enter adikku", [C("type", "naale varaam"), C("key", "enter")]),
    ("chrome thurannu kerala psc search cheyyu", [C("open", "chrome"), C("search", "kerala psc", "google")]),
    ("poochayude photo copy cheythu ivide paste cheyyu", [C("image", "poocha", "paste")]),
    ("copy cheythu paste cheyyu", [C("key", "copy"), C("key", "paste")]),
    ("chrome thurakku", [C("open", "chrome")]),
    ("Chrome open cheyyu", [C("open", "Chrome")]),
    ("Chrome thurannu InfinityKit edukku", [C("open", "Chrome"), C("open", "InfinityKit")]),
    ("youtubil malare search cheyyu", [C("search", "malare", "youtube")]),
    ("volume koottu", [C("volume", "up")]),
    ("sound kurakku", [C("volume", "down")]),
    ("volume 30 aakku", [C("volume", "30")]),
    ("screenshot edukku", [C("screenshot")]),
    ("paattu nirthu", [C("media", "play")]),
    ("adutha paattu", [C("media", "next")]),
    ("downloads folder thurakku", [C("folder", "downloads")]),
    ("samayam ethrayaayi", [C("time")]),
    ("resume file thurakku", [C("file", "resume")]),
    ("google maps thurakku", [C("open", "google maps")]),
    ("Spotify thurannu oru paattu vekku", [C("open", "Spotify"), C("media", "play")]),
    ("ഇത് മിനിമൈസ് ചെയ്യൂ", [C("window", "minimize")]),
    ("വാട്സാപ്പിലേക്ക് സ്വിച്ച് ചെയ്യ്", [C("window", "switch", "വാട്സാപ്പ")]),
    ("താഴേക്ക് സ്ക്രോൾ ചെയ്യൂ", [C("scroll", "down")]),
    ("പൂച്ചയുടെ ഫോട്ടോ കോപ്പി ചെയ്ത് ഇവിടെ പേസ്റ്റ് ചെയ്യൂ", [C("image", "പൂച്ച", "paste")]),
    ("ക്രോം തുറന്ന് കേരള പിഎസ്‌സി സെർച്ച് ചെയ്യൂ", [C("open", "ക്രോം"), C("search", "കേരള പിഎസ്‌സി", "google")]),
    # Malayalam letters, the way the speech model writes them
    ("ക്രോം തുറക്കൂ", [C("open", "ക്രോം")]),
    ("ശബ്ദം കുറയ്ക്കൂ", [C("volume", "down")]),
    ("യൂട്യൂബിൽ മലരേ സെർച്ച് ചെയ്യൂ", [C("search", "മലരേ", "youtube")]),
    ("സ്ക്രീൻഷോട്ട് എടുക്കൂ", [C("screenshot")]),
    ("അടുത്ത പാട്ട്", [C("media", "next")]),
    ("സ്ക്രീൻ ഷോട്ട് എടുക്കൂ", [C("screenshot")]),
])
def test_known_commands(said, wanted):
    assert parse(said) == wanted


@pytest.mark.parametrize("said", [
    "",
    "reply to Arun that I am late",
    "open whatsapp and message Arun that I am late",

    "delete the old photos",
    "whatsappil arunu late aakum ennu message ayakku",
    "fill this form with my details",
    "summarise this page",
    "find a cheap flight to delhi",
    "ee page thurakku",
    "ithu delete cheyyu",
])
def test_the_rest_goes_to_the_model(said):
    assert parse(said) is None


def test_spellings_meet():
    assert key("thurakku") == key("turakkoo") == key("തുറക്കൂ")
    assert romanise("ക്രോം") == "krom"


def test_names_that_are_only_a_bit_alike_do_not_match():
    apps = ["Google Chrome", "Notepad", "Calculator", "Blender 5.0"]
    assert best_match("note pad", apps) == "Notepad"
    assert best_match("notes", apps) is None
