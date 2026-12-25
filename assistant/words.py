"""Turns Malayalam, Manglish and English words into one common form.

Malayalam speech comes back in Malayalam letters, even for English words:
"ക്രോം തുറക്കൂ". Typed Manglish has no fixed spelling: "thurakku", "turakkoo".
So every word goes through two steps before it is compared with anything:

    romanise("തുറക്കൂ")  -> "thurakkoo"
    key("thurakkoo")     -> "turaku"
    key("thurakku")      -> "turaku"      the same, so they match
"""

import re
import unicodedata
from difflib import SequenceMatcher

_VOWELS = {
    "അ": "a", "ആ": "aa", "ഇ": "i", "ഈ": "ee", "ഉ": "u", "ഊ": "oo", "ഋ": "ri",
    "എ": "e", "ഏ": "e", "ഐ": "ai", "ഒ": "o", "ഓ": "o", "ഔ": "au",
}
_SIGNS = {
    "ാ": "aa", "ി": "i", "ീ": "ee", "ു": "u", "ൂ": "oo", "ൃ": "ri",
    "െ": "e", "േ": "e", "ൈ": "ai", "ൊ": "o", "ോ": "o", "ൌ": "au", "ൗ": "au",
}
_CONSONANTS = {
    "ക": "k", "ഖ": "kh", "ഗ": "g", "ഘ": "gh", "ങ": "ng", "ച": "ch", "ഛ": "ch",
    "ജ": "j", "ഝ": "jh", "ഞ": "nj", "ട": "t", "ഠ": "t", "ഡ": "d", "ഢ": "d",
    "ണ": "n", "ത": "th", "ഥ": "th", "ദ": "d", "ധ": "dh", "ന": "n", "പ": "p",
    "ഫ": "f", "ബ": "b", "ഭ": "bh", "മ": "m", "യ": "y", "ര": "r", "റ": "r",
    "ല": "l", "ള": "l", "ഴ": "zh", "വ": "v", "ശ": "sh", "ഷ": "sh", "സ": "s", "ഹ": "h",
}
_FINALS = {"ൻ": "n", "ൽ": "l", "ർ": "r", "ൾ": "l", "ൺ": "n", "ൿ": "k", "ം": "m", "ഃ": "h"}
_VIRAMA = "്"


def has_malayalam(text: str) -> bool:
    return any("\u0d00" <= ch <= "\u0d7f" for ch in text)


def romanise(text: str) -> str:
    """Malayalam letters to the way people type them in English letters."""
    text = unicodedata.normalize("NFC", text).replace("\u200d", "").replace("\u200c", "")
    out = []
    for i, ch in enumerate(text):
        after = text[i + 1] if i + 1 < len(text) else ""
        if ch in _CONSONANTS:
            out.append(_CONSONANTS[ch])
            # A consonant carries its own "a" unless a sign or virama follows it.
            if after not in _SIGNS and after != _VIRAMA:
                out.append("a")
        elif ch == _VIRAMA:
            continue
        else:
            out.append(_VOWELS.get(ch) or _SIGNS.get(ch) or _FINALS.get(ch) or ch)
    # റ്റ is said "tt", as in പാറ്റേൺ (pattern).
    return "".join(out).replace("rra", "tta").replace("rre", "tte").replace("rri", "tti").replace("rru", "ttu")


_SPELLINGS = [
    ("ck", "k"), ("ch", "c"), ("sh", "s"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("ph", "f"),
    ("kh", "k"), ("gh", "g"), ("zh", "l"), ("aa", "a"), ("ee", "i"), ("oo", "u"), ("ou", "u"),
    ("ea", "i"), ("w", "v"), ("z", "s"), ("x", "ks"), ("q", "k"), ("y", "i"), ("e", "i"), ("o", "u"),
    ("d", "t"),  # "adutha" and "അടുത്ത" are one word
]


def key(word: str) -> str:
    """A rough sound of the word. Two spellings of one word get the same key."""
    word = re.sub(r"[^a-z0-9]", "", romanise(word).lower())
    for old, new in _SPELLINGS:
        word = word.replace(old, new)
    return re.sub(r"(.)\1+", r"\1", word)


def closeness(a: str, b: str) -> float:
    """0 to 1: how alike two names sound."""
    ka, kb = key(a), key(b)
    if not ka or not kb:
        return 0.0
    return 1.0 if ka == kb else SequenceMatcher(None, ka, kb).ratio()


def best_match(name: str, choices: list[str], at_least: float = 0.84) -> str | None:
    """The choice that sounds most like name, or None when none is close."""
    scored = sorted(((closeness(name, c), -len(c), c) for c in choices), reverse=True)
    return scored[0][2] if scored and scored[0][0] >= at_least else None
