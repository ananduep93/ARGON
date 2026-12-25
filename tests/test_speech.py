import numpy as np
import pytest
from test_instant import PretendHands

from assistant.hearing import Gap, Guess
from assistant.instant import Instant
from assistant.router import Command, parse
from assistant.speech import RATE, Ending, Notes, decide, fill, prepare, short_answer, tell


def tone(level, seconds=1.0):
    return (level * np.sin(np.arange(int(RATE * seconds)) * 0.1)).astype(np.float32)


def test_silence_and_a_tap_are_not_speech():
    assert prepare(np.zeros(RATE, dtype=np.float32)) is None
    assert prepare(tone(0.3, 0.1)) is None


def test_a_quiet_microphone_is_made_louder_and_gets_quiet_ends():
    ready = prepare(tone(0.01))
    assert 0.35 < np.abs(ready).max() < 0.5
    assert not ready[: RATE // 2].any() and not ready[-RATE // 2:].any() and len(ready) > 2 * RATE


def test_a_loud_one_is_not_clipped():
    assert np.abs(prepare(tone(1.0))).max() < 0.5


KNOWN = Instant(PretendHands(), {"InfinityKit": "https://www.infinitykit.online"})


def decided(malayalam="", english="", guesses=(), gaps=(), words=()):
    return decide(Notes(malayalam, english, list(guesses), list(gaps), list(words)), KNOWN.known(), KNOWN.can_do)


def test_malayalam_that_fits_well_is_done():
    heard = decided("ക്രോം തുറക്കൂ", "Chrome to rock", [Guess("open Google Chrome", "ക്രോംതുറക്കൂ", 0.1)])
    assert heard.sure and heard.text == "open Google Chrome"


def test_english_is_done_without_choosing_a_language():
    poor = [Guess("open YouTube", "ഓപ്പൺയൂട്യൂബ്", 1.6)]
    assert decided("ടേക്ക് എ സ്ക്രീൻ ഷോട്ട്", "Take a screenshot.", poor).text == "take a screenshot"
    heard = decided("സേർച്ച് യൂട്യൂബ് ഫോർ", "Search YouTube for SQL joins.", poor)
    assert heard.sure and heard.commands == [Command("search", "SQL joins", "youtube")]


def test_two_different_answers_are_asked_about():
    heard = decided("ഓപ്പൺ ക്രോം", "Open Notepad.", [Guess("open Google Chrome", "ഓപ്പൺക്രോം", 0.5)])
    assert not heard.sure and heard.choices == ["open Google Chrome", "open Notepad"]


def test_free_words_are_kept_as_the_better_model_wrote_them():
    gap = Gap("type", ("app", "Notepad"), "", 10, 30, 0.2)
    heard = decided("നോട്ട്പാഡ് തുറന്ന് ഹലോ എന്ന് ടൈപ്പ് ചെയ്യ്", "Not bad turn", [], [gap], [("ഹലോ", "Hello.", -0.2)])
    assert heard.sure and heard.commands == [Command("open", "Notepad"), Command("type", "hello")]
    heard = decided("നാളെ വരാം എന്ന് ടൈപ്പ് ചെയ്യ്", "", [], [Gap("type", None, "", 0, 9, 0.2)], [("നാളെ വരാം", "Nala Varam", -0.59)])
    assert heard.commands == [Command("type", "നാളെ വരാം")]


def test_a_place_and_a_browser_in_one_sentence():
    gap = Gap("search", ("browser place", "Google Chrome|youtube"), "", 10, 30, 0.2)
    assert fill(gap, ("മലരേ", "", -9)) == [Command("open", "Google Chrome"), Command("search", "മലരേ", "youtube")]
    gap = Gap("image", ("place", "google"), "paste", 10, 30, 0.2)
    assert fill(gap, ("പൂച്ചയുടെ", "Poor child day", -0.7)) == [Command("image", "പൂച്ച", "paste")]


@pytest.mark.parametrize("commands", [
    [Command("open", "Google Chrome"), Command("search", "sql joins", "youtube")], [Command("image", "a red car", "paste")],
    [Command("open", "Notepad"), Command("type", "I am late"), Command("key", "enter")],
])
def test_what_it_understood_can_be_read_back(commands):
    again = parse(tell(commands))
    assert [(c.kind, c.value.removeprefix("a ")) for c in again] == [(c.kind, c.value.removeprefix("a ")) for c in commands]


def test_misheard_english_offers_what_sounds_like_it():
    heard = decided("ഹോൽബൻ ക്രോം", "Holpen Chrome")
    assert not heard.sure and "open Google Chrome" in heard.choices


@pytest.mark.parametrize(("said", "means"), [("Yes.", "yes"), ("Yeah", "yes"), ("No, stop.", "no"), ("The second one.", "2"),
                                             ("Two.", "2"), ("open chrome", "")])
def test_short_answers(said, means):
    assert short_answer(said) == means


def talking(*parts):
    """Seconds of speech and of quiet, in a room that hums a little."""
    room = np.random.default_rng(1)
    made = [(0.05 if loud else 0.0008) * room.normal(0, 1, int(RATE * seconds)) for loud, seconds in parts]
    return np.concatenate(made).astype(np.float32)


def heard_until(ending, sound):
    for end in range(RATE // 20, len(sound), RATE // 20):
        if (state := ending.add(sound[:end])) in ("done", "nothing"):
            return state, end / RATE
    return state, len(sound) / RATE


def test_it_stops_by_itself_after_the_last_word():
    state, when = heard_until(Ending(), talking((0, 0.5), (1, 1.0), (0, 0.4), (1, 0.6), (0, 3)))
    assert state == "done" and 3.2 < when < 3.5  # the short pause inside the sentence didn't end it


def test_it_gives_up_when_nobody_speaks():
    assert heard_until(Ending(wait=3), talking((0, 5)))[0] == "nothing"
    assert heard_until(Ending(wait=3), talking((0, 1), (1, 0.05), (0, 5)))[0] == "nothing"  # a click of the mouse


def test_a_loud_room_does_not_keep_it_open():
    fan = np.random.default_rng(2).normal(0, 0.004, RATE * 6).astype(np.float32)
    speech = talking((0, 1), (1, 1.5), (0, 3.5))
    state, when = heard_until(Ending(), speech + fan)
    assert state == "done" and when < 4


def test_what_the_english_model_makes_of_malayalam_is_no_command():
    poor = [Guess("close Notepad", "നോട്ട്പാഡ്അടയ്ക്ക്", 0.9)]
    for english in ("Not a pada adake.", "Volume Quote.", "Come minimize.", "Minimize score."):
        assert not decided("നോട്ട പാട് അടക്കെ", english, poor).sure


def test_two_unsure_ears_that_agree_are_sure():
    heard = decided("ടോസ് നോട്ട പാ", "Close note pad", [Guess("close Notepad", "ക്ലോസ്നോട്ട്പാഡ്", 1.1)])
    assert heard.sure and heard.text == "close Notepad"


def test_an_app_name_that_was_not_understood_is_never_typed():
    gap = Gap("type", None, "", 0, 20, 0.1)
    heard = decided("വാർഡ തുറന്ന് ഹലോ എന്ന് ടൈപ്പ് ചെയ്യ്", "", [], [gap], [("വാർഡ തുറന്ന് ഹലോ", "", -9)])
    assert not heard.sure


def test_english_words_to_type_are_written_in_english_letters():
    gap = Gap("type", None, "", 0, 9, 0.2, None, True)
    assert fill(gap, ("യ് ആം ലേറ്ററ് ദഡേ", "I am late today.", -0.12)) == [Command("type", "I am late today")]
    assert fill(gap, ("നാളെ രാവിലെ വരാം", "Nali Ravili Vadam.", -0.55)) == [Command("type", "നാളെ രാവിലെ വരാം")]


def test_music_in_the_background_does_not_keep_it_open():
    music = np.sin(np.arange(RATE * 8) * 0.2).astype(np.float32) * 0.006  # begins with the recording, about 18 dB under the voice
    state, when = heard_until(Ending(), talking((0, 0.3), (1, 1.5), (0, 6.2)) * 1.5 + music)
    assert state == "done" and when < 3


def test_a_clear_malayalam_sentence_beats_what_english_made_of_it():
    gap = Gap("image", ("place", "google"), "paste", 0, 20, 0.15, 30, True)
    heard = decided("ഗൂഗിളിൽ പോയിട്ട് പൂച്ചയുടെ ഇമേജ്", "Google Poet image search,", [], [gap], [("പൂച്ചയുടെ", "Fuji day.", -0.6)])
    assert heard.sure and heard.commands == [Command("image", "പൂച്ച", "paste")]


def test_a_malayalam_search_beats_what_english_made_of_it():
    gap = Gap("search", ("place", "google"), "", 0, 20, 0.1, 16, True)
    heard = decided("ഗൂഗിളിൽ കേരള പി എസ് സി സെർച്ച് ചെയ്യ്", "Google Kerala SOC SECHTA", [], [gap], [("കേരള പി എസ് സി", "", -9)])
    assert heard.sure and heard.commands == [Command("search", "Kerala PSC", "google")]
