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
    # Manglish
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
    "open notepad and type hello",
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
