"""Commands picked out of what a speech model thought of each moment, with made-up sounds."""

import numpy as np
import pytest

from assistant.hearing import Book, alike, english, hints, sentences, spell, tidy
from assistant.instant import Instant
from assistant.router import parse
from assistant.speech import weigh

NAMES, SITES = ["Google Chrome", "Notepad", "WhatsApp", "Figma"], ["YouTube", "InfinityKit"]
BOOK = sentences(NAMES, SITES, ["Google Chrome"])
LETTERS = sorted({letter for said in BOOK for letter in said} | set("അആഇഈ"))
VOCAB = {0: "<unk>", 1: "▁", **{i: letter for i, letter in enumerate(LETTERS, 2)}}
BLANK = len(VOCAB)


def sound(text, missing=(), strength=6.0, seed=0):
    """Two moments per letter and a pause after each. At the places in missing the model heard almost nothing."""
    numbers = {letter: i for i, letter in VOCAB.items()}
    rows = []
    for place, letter in enumerate(text):
        for piece in (numbers["▁" if letter == " " else letter], BLANK):
            row = np.random.default_rng(seed + len(rows)).normal(0, 0.5, BLANK + 1)
            row[piece] += strength
            if place in missing:
                row[BLANK] += strength + (0.5 if piece != BLANK else 0)  # a little more like silence than like the letter
            rows.append(row)
    rows = np.array(rows)
    return rows - np.log(np.exp(rows).sum(axis=1, keepdims=True))


@pytest.fixture(scope="module")
def book():
    return Book(BOOK, VOCAB, BLANK)


@pytest.mark.parametrize(("said", "command"), [
    ("ക്രോം തുറക്കൂ", "open Google Chrome"), ("ക്രോം തുറന്ന് ഇൻഫിനിറ്റി കിറ്റ് എടുക്ക്", "open Google Chrome and open InfinityKit"),
    ("ശബ്ദം കൂട്ട്", "volume up"), ("ഡൗൺലോഡ്സ് ഫോൾഡർ തുറക്ക്", "open my downloads folder"),
])
def test_a_clear_command_fits_best(book, said, command):
    guesses = book.listen(sound(said))
    assert guesses[0].command == command and guesses[0].distance < 0.05
    assert weigh(said, guesses).sure


def test_a_swallowed_beginning_is_still_found(book):
    guesses = book.listen(sound("ക്രോം തുറക്കൂ", missing=(1, 2, 3)))
    assert guesses[0].command == "open Google Chrome"


def test_other_words_are_left_alone(book):
    text = "നാളെ രാവിലെ വീട്ടിൽ പോകണം എന്ന് അമ്മ"
    text = "".join(c for c in text if c == " " or c in LETTERS)
    heard = weigh(text, book.listen(sound(text)))
    assert not heard.sure and heard.text == text and heard.choices == []


def test_every_sentence_is_a_command_the_app_understands():
    class Hands:
        apps = dict.fromkeys(NAMES, "id")
    instant = Instant(Hands(), {"InfinityKit": "https://www.infinitykit.online"})
    for command in {*BOOK.values(), *english(NAMES, SITES, ["Google Chrome"]).values()}:
        commands = parse(command)
        assert commands and all(c.kind != "open" or instant.target(c.value) for c in commands), command


def test_misheard_english_gets_suggestions():
    book = english(NAMES, SITES, ["Google Chrome"])
    assert "open Google Chrome" in alike("Holpen Krome", book) and "open Notepad" in alike("Open no pad", book)
    assert alike("I will be late today, tell Arun about it", book) == []


def test_spelling_names_by_rule():
    assert spell("Figma") == "ഫിഗ്മാ" and spell("OBS") == "ഒബിഎസ്"
    assert tidy("വാട്സ് ആപ്പ്") == "വാട്സ്ആപ്പ്"


@pytest.mark.parametrize(("heard", "piece", "name"), [
    ("ബോട്ട് പാർഡ് തുറന്ന് ഹലോ എന്ന് ടൈപ്പ് ചെയ്യ", "ബോട്ട് പാർഡ്", "Notepad"), ("ബൂ ഡൂത്ത് ഓൺ ആക്ക്", "ബൂ ഡൂത്ത്", "Bluetooth"),
    ("ക്രോം തുറന്ന് ഇൻപിനിട്ട കിട്ട് എടുക്ക്", "ഇൻപിനിട്ട കിട്ട്", "InfinityKit"), ("വാട്സാപ്പില അരുണിന് മെസേജ് അയക്ക്", "വാട്സാപ്പില", "WhatsApp"),
])
def test_misheard_pieces_get_a_hint(heard, piece, name):
    assert (piece, name) in hints(heard, ["InfinityKit", *NAMES])


def test_plain_malayalam_gets_no_hints():
    assert hints("അമ്മയെ വിളിക്കണം എന്ന് എന്നെ ഓർമ്മിപ്പിക്ക്", ["InfinityKit", *NAMES]) == []
