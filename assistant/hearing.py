"""Hears the commands ARGON knows more surely than a speech model can alone.

A speech model writes down whatever the sounds were most like. Short commands with English
names inside Malayalam give it little to go on, so "ക്രോം തുറക്കൂ" can come back as
"ക തുറക്കോ". But we know what can be asked: open one of the apps on this laptop, open a
site, turn the volume up... So here the model's opinion about every moment of the sound is
held against each of those sentences, and we see how well each one fits.

    book = Book(names of apps and sites)
    book.listen(logprobs, vocab)   -> [Guess("open Google Chrome", "ക്രോം തുറക്കൂ", 0.04), ...]

Some commands hold words that can be anything: "... എന്ന് ടൈപ്പ് ചെയ്യ്". For those, Gaps finds the known words at
the start and at the end, and says from when to when the free words in the middle were spoken.

The number is how much worse the sentence fits than the best free writing of the same sound,
per letter. 0 is a perfect fit. Nothing here can do anything; it only proposes words.
"""

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cached_property

import numpy as np

from .words import closeness, has_malayalam, key

# Names as they are said in Malayalam. A name that isn't here is spelled by rule.
SPOKEN = {
    "Google Chrome": "ക്രോം|ഗൂഗിൾ ക്രോം", "Microsoft Edge": "എഡ്ജ്", "Firefox": "ഫയർഫോക്സ്", "Brave": "ബ്രേവ്",
    "Visual Studio Code": "വിഎസ് കോഡ്|വിഷ്വൽ സ്റ്റുഡിയോ കോഡ്", "File Explorer": "ഫയൽ എക്സ്പ്ലോറർ|മൈ കമ്പ്യൂട്ടർ",
    "WhatsApp": "വാട്സാപ്പ്|വാട്ട്സ്ആപ്പ്", "YouTube": "യൂട്യൂബ്", "Instagram": "ഇൻസ്റ്റാഗ്രാം|ഇൻസ്റ്റ",
    "Gmail": "ജിമെയിൽ|ജീമെയിൽ", "Google": "ഗൂഗിൾ", "Facebook": "ഫേസ്ബുക്ക്", "Calculator": "കാൽക്കുലേറ്റർ",
    "Notepad": "നോട്ട്പാഡ്", "Settings": "സെറ്റിംഗ്സ്|സെറ്റിങ്സ്", "Spotify": "സ്പോട്ടിഫൈ", "Google Maps": "ഗൂഗിൾ മാപ്പ്|മാപ്പ്",
    "Google Drive": "ഗൂഗിൾ ഡ്രൈവ്|ഡ്രൈവ്", "GitHub": "ഗിറ്റ്ഹബ്ബ്|ഗിറ്റ്ഹബ്", "LinkedIn": "ലിങ്ക്ഡ്ഇൻ|ലിങ്ക്ഡിൻ", "Vercel": "വെർസൽ|വേർസൽ",
    "Supabase": "സൂപ്പാബേസ്|സൂപ്പബേസ്", "ChatGPT": "ചാറ്റ് ജിപിടി", "Claude": "ക്ലോഡ്|ക്ലൗഡ്", "Amazon": "ആമസോൺ", "Flipkart": "ഫ്ലിപ്കാർട്ട്",
    "Wikipedia": "വിക്കിപീഡിയ", "Hugging Face": "ഹഗ്ഗിംഗ് ഫേസ്", "Google Calendar": "ഗൂഗിൾ കലണ്ടർ|കലണ്ടർ", "InfinityKit": "ഇൻഫിനിറ്റി കിറ്റ്",
    "Paint": "പെയിന്റ്", "Camera": "ക്യാമറ", "Photos": "ഫോട്ടോസ്", "Clock": "ക്ലോക്ക്", "Discord": "ഡിസ്കോർഡ്", "Steam": "സ്റ്റീം",
    "Telegram": "ടെലിഗ്രാം", "Blender": "ബ്ലെൻഡർ", "Word": "വേഡ്", "Excel": "എക്സൽ", "PowerPoint": "പവർപോയിന്റ്",
    "Microsoft Store": "മൈക്രോസോഫ്റ്റ് സ്റ്റോർ|സ്റ്റോർ", "Android Studio": "ആൻഡ്രോയിഡ് സ്റ്റുഡിയോ", "Armoury Crate": "ആർമറി ക്രേറ്റ്",
    "Task Manager": "ടാസ്ക് മാനേജർ", "Snipping Tool": "സ്നിപ്പിംഗ് ടൂൾ", "Netflix": "നെറ്റ്ഫ്ലിക്സ്", "Antigravity": "ആന്റിഗ്രാവിറ്റി",
}
# Other English words people use in Malayalam sentences about a laptop.
WORDS = {
    "Bluetooth": "ബ്ലൂടൂത്ത്", "Wi-Fi": "വൈഫൈ", "SQL": "എസ്ക്യുഎൽ|എസ് ക്യൂ എൽ", "PDF": "പിഡിഎഫ്", "message": "മെസ്സേജ്", "download": "ഡൗൺലോഡ്",
    "type": "ടൈപ്പ്", "search": "സെർച്ച്", "video": "വീഡിയോ", "file": "ഫയൽ", "folder": "ഫോൾഡർ", "notes": "നോട്ട്സ്", "email": "ഇമെയിൽ|മെയിൽ",
    "browser": "ബ്രൗസർ", "tab": "ടാബ്", "screen": "സ്ക്രീൻ", "brightness": "ബ്രൈറ്റ്നസ്", "assignment": "അസൈൻമെന്റ്", "project": "പ്രോജക്ട്",
    "hello": "ഹലോ", "hi": "ഹായ്", "okay": "ഓക്കെ", "bye": "ബൈ", "thank you": "താങ്ക് യു|താങ്ക്യൂ", "thanks": "താങ്ക്സ്",
    "good morning": "ഗുഡ് മോർണിംഗ്", "good night": "ഗുഡ് നൈറ്റ്", "sorry": "സോറി", "please": "പ്ലീസ്", 
    "SQL joins": "എസ് ക്യു എൽ ജോയിൻസ്", "joins": "ജോയിൻസ്", "sports": "സ്പോർട്സ്",
    "cricket score": "ക്രിക്കറ്റ് സ്കോർ", "weather": "വെതർ", "news": "ന്യൂസ്", "Kerala PSC": "കേരള പി എസ് സി", "car": "കാർ", "bike": "ബൈക്ക്",
    "cat": "ക്യാറ്റ്", "dog": "ഡോഗ്", "lion": "ലയൺ", "logo": "ലോഗോ", "wallpaper": "വാൾപേപ്പർ", "Malayalam songs": "മലയാളം സോങ്സ്|മലയാളം സോങ്",
    "class": "ക്ലാസ്സ്", "college": "കോളേജ്", "Python": "പൈത്തൺ", "Java": "ജാവ", "React": "റിയാക്ട്", "code": "കോഡ്",
    "play": "പ്ലേ",
}
FOLDERS = {"downloads": "ഡൗൺലോഡ്സ്|ഡൗൺലോഡ്", "documents": "ഡോക്യുമെന്റ്സ്", "pictures": "പിക്ചേഴ്സ്|ഫോട്ടോസ്", "videos": "വീഡിയോസ്",
           "music": "മ്യൂസിക്", "desktop": "ഡെസ്ക്ടോപ്പ്"}
_OPEN = ("തുറക്കൂ|തുറക്ക്|തുറക്കുക|തുറക്കാമോ|തുറക്കുമോ|തുറന്നേ|ഓപ്പൺ ചെയ്യൂ|ഓപ്പൺ ചെയ്യ്|ഓപ്പൺ ചെയ്യാമോ|ഓപ്പൺ ആക്ക്|ഓപ്പൺ ആക്കൂ|ഓപ്പൺ|"
         "എടുക്കൂ|എടുക്ക്|എടുക്കാമോ").split("|")
_HAVING = "തുറന്ന്|തുറന്നിട്ട്|ഓപ്പൺ ചെയ്ത്|എടുത്ത്".split("|")
_SOUND, _DO = ("ശബ്ദം", "വോളിയം", "സൗണ്ട്"), ("ചെയ്യൂ", "ചെയ്യ്", "ആക്ക്", "ആക്കൂ")
_IT = ("", "ഇത് ", "വിൻഡോ ", "ഈ വിൻഡോ ")


# What the speech model often writes for a word when it is said quickly.
_SLIPS = {"ടൈപ്പ്": "തയപ്പ്|തൈപ്പ്|ടയപ്പ്", "സെർച്ച്": "സെച്ച്|സർച്ച്", "ക്രോം": "കോം", "നോട്ട്പാഡ്": "നോട്ടപ്പാട്|നോറ്റപ്പാട്", "അൺഡു": "അണ്ട്",
          "എന്റർ": "എന്റ|എന്ത്", "സ്ക്രോൾ": "സ്കോൾ", "ടാബ്": "ടാപ്പ്", "ഫോർട്ടി": "പോർട്ടി", "മിനിമൈസ്": "മിനിമയ്സ്"}


def _with_slips(book: dict) -> dict:
    more = {}
    for word, ways in _SLIPS.items():
        for said, meaning in [*book.items(), *more.items()]:
            if word in said:
                for way in ways.split("|"):
                    more[said.replace(word, way)] = meaning
    return more | book


def _said(things: tuple[str, ...], verbs: tuple[str, ...] = ("",)) -> list[str]:
    return [f"{thing} {verb}".strip() for thing in things for verb in verbs]


_FIXED = {
    "minimize": _said(tuple(f"{it}മിനിമൈസ്" for it in _IT), (*_DO, "")) + ["മിനിമൈസ് ദിസ് വിൻഡോ", "മിനിമൈസ് ദ വിൻഡോ", "ഇത് ചെറുതാക്ക്"],
    "maximize": _said(tuple(f"{it}മാക്സിമൈസ്" for it in _IT), (*_DO, "")) + ["ഇത് വലുതാക്ക്"],
    "close the window": _said(tuple(f"{it}ക്ലോസ്" for it in _IT), _DO) + _said(("ഇത്", "വിൻഡോ", "ഈ വിൻഡോ"), ("അടയ്ക്ക്", "അടയ്ക്കൂ"))
    + ["ക്ലോസ് ദിസ് വിൻഡോ", "ക്ലോസ് ദ വിൻഡോ"],
    "minimize all": _said(("എല്ലാം മിനിമൈസ്", "എല്ലാ വിൻഡോയും മിനിമൈസ്"), _DO) + ["മിനിമൈസ് ഓൾ"],
    "switch window": _said(("വിൻഡോ സ്വിച്ച്",), _DO) + ["സ്വിച്ച് വിൻഡോ", "അടുത്ത വിൻഡോ"],
    "copy": _said(("കോപ്പി", "ഇത് കോപ്പി", "അത് കോപ്പി"), _DO),
    "paste": _said(("പേസ്റ്റ്", "ഇവിടെ പേസ്റ്റ്", "അത് ഇവിടെ പേസ്റ്റ്", "അത് പേസ്റ്റ്"), _DO),
    "cut": _said(("കട്ട്", "ഇത് കട്ട്"), _DO),
    "select all": _said(("എല്ലാം സെലക്ട്", "ഫുൾ സെലക്ട്", "സെലക്ട് ഓൾ"), (*_DO, "")),
    "undo": _said(("അൺഡു", "അണ്ടു"), (*_DO, "")),
    "redo": _said(("റീഡു",), (*_DO, "")),
    "new tab": _said(("പുതിയ ടാബ്", "ന്യൂ ടാബ്", "ഒരു പുതിയ ടാബ്"), ("തുറക്ക്", "തുറക്കൂ", "എടുക്ക്", "എടുക്കൂ", "ഓപ്പൺ ചെയ്യ്", "ഓപ്പൺ ആക്ക്", ""))
    + ["ഓപ്പൺ ന്യൂ ടാബ്", "ഓപ്പൺ എ ന്യൂ ടാബ്"],
    "close tab": _said(("ടാബ് ക്ലോസ്", "ഈ ടാബ് ക്ലോസ്"), _DO) + _said(("ടാബ്", "ഈ ടാബ്"), ("അടയ്ക്ക്", "അടയ്ക്കൂ"))
    + ["ക്ലോസ് ടാബ്", "ക്ലോസ് ദിസ് ടാബ്"],
    "next tab": ["അടുത്ത ടാബ്", "നെക്സ്റ്റ് ടാബ്", *_said(("അടുത്ത ടാബ്",), ("എടുക്ക്", "തുറക്ക്"))],
    "previous tab": ["പഴയ ടാബ്", "മുൻപത്തെ ടാബ്", "പ്രീവിയസ് ടാബ്"],
    "scroll down": _said(("താഴേക്ക്", "താഴോട്ട്"), ("സ്ക്രോൾ ചെയ്യ്", "സ്ക്രോൾ ചെയ്യൂ", "പോ", "")) + ["സ്ക്രോൾ ഡൗൺ", "സ്ക്രോൾ ചെയ്യ്"],
    "scroll up": _said(("മുകളിലേക്ക്", "മേലേക്ക്"), ("സ്ക്രോൾ ചെയ്യ്", "സ്ക്രോൾ ചെയ്യൂ", "പോ", "")) + ["സ്ക്രോൾ അപ്പ്"],
    "refresh": _said(("റിഫ്രഷ്", "പേജ് റിഫ്രഷ്"), (*_DO, "")),
    "go back": ["ബാക്ക് പോ", "പുറകോട്ട് പോ", "തിരിച്ച് പോ", "ഗോ ബാക്ക്", "ബാക്ക് അടിക്ക്"],
    "press enter": _said(("എന്റർ",), ("അടിക്ക്", "അടിക്കൂ", "പ്രസ് ചെയ്യ്", "")) + ["പ്രസ് എന്റർ"],
    "volume up": [f"{s} {v}" for s in _SOUND for v in ("കൂട്ടൂ", "കൂട്ട്", "കൂട്ടാമോ", "അപ്പ്")],
    "volume down": [f"{s} {v}" for s in _SOUND for v in ("കുറയ്ക്കൂ", "കുറയ്ക്ക്", "കുറക്ക്", "കുറയ്ക്കാമോ", "ഡൗൺ")],
    "mute": [f"മ്യൂട്ട് {v}" for v in _DO],
    "screenshot": [f"സ്ക്രീൻഷോട്ട് {v}" for v in ("എടുക്കൂ", "എടുക്ക്", "എടുക്കാമോ")],
    "pause": [f"{s} {v}" for s in ("പാട്ട്", "മ്യൂസിക്") for v in ("നിർത്തൂ", "നിർത്ത്", "പോസ് ചെയ്യൂ", "പോസ് ചെയ്യ്")],
    "next song": [f"അടുത്ത പാട്ട് {v}" for v in ("വെക്കൂ", "വെക്ക്", "ഇടൂ", "ഇട്")] + ["അടുത്ത പാട്ട്"],
    "what time is it": ["സമയം എത്രയായി", "സമയം എത്ര", "സമയം എന്തായി", "മണി എത്രയായി"],
    "battery": ["ബാറ്ററി എത്രയുണ്ട്", "ബാറ്ററി എത്ര", "ചാർജ് എത്രയുണ്ട്", "ചാർജ് എത്ര", "ബാറ്ററി എത്ര ശതമാനം"],
    "lock the laptop": [f"{s} ലോക്ക് {v}" for s in ("ലാപ്ടോപ്പ്", "സ്ക്രീൻ") for v in _DO],
    "show desktop": ["ഡെസ്ക്ടോപ്പ് കാണിക്കൂ", "ഡെസ്ക്ടോപ്പ് കാണിക്ക്"],
}
_TENS = {0: "സീറോ|പൂജ്യം", 10: "ടെൻ|പത്ത്", 20: "ട്വന്റി|ഇരുപത്", 30: "തേർട്ടി|മുപ്പത്", 40: "ഫോർട്ടി|നാല്പത്|നാൽപ്പത്", 50: "ഫിഫ്റ്റി|അമ്പത്",
         60: "സിക്സ്റ്റി|അറുപത്", 70: "സെവന്റി|എഴുപത്", 80: "എയ്റ്റി|എൺപത്", 90: "നയന്റി|തൊണ്ണൂറ്", 100: "ഹൺഡ്രഡ്|നൂറ്"}
_FIXED |= {f"volume {n}": [f"{s} {way}{verb}" for s in _SOUND for way in ways.split("|") for verb in ("", " ആക്ക്", " ആക്കൂ")]
           for n, ways in (_TENS | {n + 5: "|".join(f"{way} ഫൈവ്" for way in ways.split("|")[:1]) for n, ways in _TENS.items()
                            if 10 < n < 100}).items()}
# What can be done to the window of an app that was named.
_WINDOWS = {"minimize": ("മിനിമൈസ് ചെയ്യ്|മിനിമൈസ് ചെയ്യൂ|മിനിമൈസ് ആക്ക്", "മിനിമൈസ്"), "maximize": ("മാക്സിമൈസ് ചെയ്യ്|മാക്സിമൈസ് ചെയ്യൂ", "മാക്സിമൈസ്"),
            "close": ("ക്ലോസ് ചെയ്യ്|ക്ലോസ് ചെയ്യൂ|ക്ലോസ് ആക്ക്|അടയ്ക്ക്|അടയ്ക്കൂ", "ക്ലോസ്"),
            "switch to": ("സ്വിച്ച് ചെയ്യ്|സ്വിച്ച് ആക്ക്", "സ്വിച്ച് ടു")}
YES = "അതെ|ആ|ആം|ഉം|ഓക്കെ|യെസ്|ശരി|ചെയ്യ്|ചെയ്തോ|അതേ".split("|")
NO = "അല്ല|ഇല്ല|വേണ്ട|നോ|ക്യാൻസൽ|നിർത്ത്".split("|")
PICKS = {"1": "ഒന്ന്|ഒന്നാമത്തെ|ഫസ്റ്റ്|വൺ", "2": "രണ്ട്|രണ്ടാമത്തെ|സെക്കൻഡ്|ടു", "3": "മൂന്ന്|മൂന്നാമത്തെ|തേർഡ്|ത്രീ"}


@dataclass(frozen=True)
class Guess:
    command: str  # what the router understands: "open Google Chrome"
    said: str
    distance: float


def tidy(text: str) -> str:
    """One way of writing every letter, and no spaces: a speech model puts them where it likes."""
    text = unicodedata.normalize("NFC", text)
    for old, new in (("ന്\u200d", "ൻ"), ("ര്\u200d", "ർ"), ("ല്\u200d", "ൽ"), ("ള്\u200d", "ൾ"), ("ണ്\u200d", "ൺ"), ("ൌ", "ൗ"), ("ൊ", "ൊ")):
        text = text.replace(old, new)
    return re.sub(r"[\s\u200c\u200d]", "", text)


_SOUNDS = [("tion", "ഷൻ"), ("sch", "സ്ക്"), ("igh", "ഐ"), ("ck", "ക്ക്"), ("sh", "ഷ്"), ("ch", "ച്"), ("th", "ത്"), ("ph", "ഫ്"), ("oo", "ൂ"),
           ("ee", "ീ"), ("ea", "ീ"), ("ou", "ൗ"), ("ow", "ൗ"), ("ai", "െയി"), ("ay", "േ"), ("er", "ർ"), ("qu", "ക്വ്"), ("x", "ക്സ്"),
           ("ng", "ങ്"), ("a", "ാ"), ("e", "െ"), ("i", "ി"), ("o", "ോ"), ("u", "ു"), ("b", "ബ്"), ("c", "ക്"), ("d", "ഡ്"), ("f", "ഫ്"),
           ("g", "ഗ്"), ("h", "ഹ്"), ("j", "ജ്"), ("k", "ക്"), ("l", "ല്"), ("m", "മ്"), ("n", "ന്"), ("p", "പ്"), ("q", "ക്"),
           ("r", "ര്"), ("s", "സ്"), ("t", "റ്റ്"), ("v", "വ്"), ("w", "വ്"), ("y", "യ്"), ("z", "സ്")]
_ALONE = {"ാ": "ആ", "െ": "എ", "ി": "ഇ", "ോ": "ഓ", "ു": "അ", "ൂ": "ഊ", "ീ": "ഈ", "ൗ": "ഔ", "േ": "ഏ"}
_LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz0123456789", (
    "എ ബി സി ഡി ഇ എഫ് ജി എച്ച് ഐ ജെ കെ എൽ എം എൻ ഒ പി ക്യു ആർ എസ് ടി യു വി ഡബ്ല്യു എക്സ് വൈ സെഡ് സീറോ വൺ ടു ത്രീ ഫോർ ഫൈവ് സിക്സ് സെവൻ "
    "എയ്റ്റ് നയൻ").split(), strict=True))


def spell(name: str) -> str:
    """A rough Malayalam spelling of an English name: "Figma" gives "ഫിഗ്മാ"."""
    return " ".join(_spell_word(word) for word in re.findall(r"[A-Za-z]+|\d", name))


def _spell_word(word: str) -> str:
    if len(word) == 1 or (word.isupper() and len(word) < 5):  # letters said one by one, as in OBS
        return "".join(_LETTERS[c] for c in word.lower())
    word, out = re.sub(r"(?<=[^aeiou])e$", "", re.sub(r"([bdfglmnprstz])\1", r"\1", word.lower())), ""
    while word:
        letters, sound = next((s for s in _SOUNDS if word.startswith(s[0])), (word[0], ""))
        word = word[len(letters):]
        if sound[:1] in _ALONE:
            if out.endswith("്"):
                out = out[:-1] + sound
            else:
                out += _ALONE[sound[0]] + sound[1:]
        else:
            out += sound
    for old, new in (("ന്", "ൻ"), ("ല്", "ൽ"), ("ര്", "ർ"), ("മ്", "ം")):
        out = re.sub(old + "$", new, out)
    return out


def _inside(name: str) -> str:
    """"ഗൂഗിൾ" as it stands before "ൽ" (in) and "ലേക്ക്" (to): "ഗൂഗിളി"."""
    if name[-1] in "്ാിീുൂെേോൗ":
        return name[:-1] + "ി" if name[-1] in "്ു" else name + "യി"
    return name[:-1] + _FULL[name[-1]] + "ി" if name[-1] in _FULL else name + "യി"


_FULL = {"ൾ": "ള", "ൽ": "ല", "ൻ": "ന", "ർ": "റ", "ൺ": "ണ", "ം": "മ"}


def sentences(names: list[str], sites: list[str], browsers: list[str]) -> dict[str, str]:
    """Every sentence that can be recognised, and the command it means."""
    book: dict[str, str] = {}

    def add(said: str, command: str) -> None:
        book.setdefault(tidy(said), command)

    def said(name: str) -> list[str]:
        return SPOKEN[name].split("|") if name in SPOKEN else [name] if has_malayalam(name) else [spell(name)]
    for command, ways in _FIXED.items():
        for way in ways:
            add(way, command)
    for folder, spoken in FOLDERS.items():
        for name in spoken.split("|"):
            for verb in _OPEN:
                add(f"{name} ഫോൾഡർ {verb}", f"open my {folder} folder")
    for name in dict.fromkeys([*sites, *names]):
        for way in said(name):
            if len(tidy(way)) < 2:
                continue
            for verb in _OPEN:
                add(f"{way} {verb}", f"open {name}")
            add(f"ഓപ്പൺ {way}", f"open {name}")
            for verb in ("പോ", "പോകൂ", "പോവൂ", "മാറ്", "സ്വിച്ച് ചെയ്യ്", "സ്വിച്ച് ചെയ്യൂ"):
                add(f"{_inside(way)}ലേക്ക് {verb}", f"switch to {name}")
                if verb.startswith("പോ"):
                    add(f"{_inside(way)}ൽ {verb}", f"open {name}")
            for act, (malayalam, english_way) in _WINDOWS.items():
                for verb in malayalam.split("|"):
                    add(f"{way} {verb}", f"{act} {name}")
                add(f"{english_way} {way}", f"{act} {name}")
    for browser in browsers:
        for first in said(browser):
            for having in _HAVING:
                for site in sites:
                    for way in said(site):
                        for verb in ("എടുക്കൂ", "എടുക്ക്", "തുറക്കൂ", "തുറക്ക്", "ഓപ്പൺ ചെയ്യ്", "ഓപ്പൺ ചെയ്യൂ"):
                            add(f"{first} {having} {way} {verb}", f"open {browser} and open {site}")
    return _with_slips(book)


@dataclass(frozen=True)
class Known:
    """Everything that can be said on this laptop. Compared by identity, because making it takes a moment."""

    malayalam: dict[str, str]
    english: dict[str, str]
    names: tuple[str, ...]  # the apps that can be opened before typing
    browsers: tuple[str, ...]

    @cached_property
    def sounds(self) -> dict[str, str]:
        """The English sentences by how they sound."""
        return {key(said): command for said, command in reversed(self.english.items())}


def replies() -> dict[str, str]:
    """Short answers to a question of ours."""
    book = {tidy(word): "yes" for word in YES} | {tidy(word): "no" for word in NO}
    return book | {tidy(word): number for number, ways in PICKS.items() for word in ways.split("|")}


# Sentences with free words in the middle. What stands before them...
_PLACES = {"google": "ഗൂഗിളിൽ|ഗൂഗിളിൽ പോയി|ഗൂഗിളിൽ പോയിട്ട്|ഗൂഗിൾ തുറന്ന്", "youtube": "യൂട്യൂബിൽ|യൂട്യൂബിൽ പോയി|യൂട്യൂബ് തുറന്ന്|യൂട്യൂബ് തുറന്നിട്ട്"}
_PICTURE = ("ഇമേജ്", "ഫോട്ടോ", "ചിത്രം", "പിക്ചർ")
_PASTE = ("പേസ്റ്റ് ചെയ്യ്", "പേസ്റ്റ് ചെയ്യൂ", "പേസ്റ്റ് ആക്ക്")


def beginnings(names: list[str], browsers: list[str]) -> dict[str, tuple[str, str]]:
    """{what is said: (kind, app or place)}"""
    book: dict[str, tuple[str, str]] = {}
    for place, ways in _PLACES.items():
        book |= {tidy(way): ("place", place) for way in ways.split("|")}
    for name in names:
        for way in (SPOKEN[name].split("|") if name in SPOKEN else [spell(name)]):
            if len(tidy(way)) > 1:
                for having in _HAVING:
                    book.setdefault(tidy(f"{way} {having}"), ("browser" if name in browsers else "app", name))
                    if name in browsers:  # "ക്രോം തുറന്ന് യൂട്യൂബിൽ ..."
                        for place, places in _PLACES.items():
                            for there in places.split("|"):
                                book.setdefault(tidy(f"{way} {having} {there}"), ("browser place", f"{name}|{place}"))
    return _with_slips(book | {tidy("ടൈപ്പ്"): ("type", ""), tidy("സെർച്ച്"): ("search", ""), tidy("സെർച്ച് ഫോർ"): ("search", "")})


def endings() -> dict[str, tuple[str, str]]:
    """...and what stands after them. {what is said: (kind, more)}"""
    book = {tidy(f"{that}ടൈപ്പ് {do}"): ("type", "") for that in ("എന്ന് ", "ന്ന് ", "") for do in _DO}
    book |= {tidy(f"{that}ടൈപ്പ് ചെയ്ത് എന്റർ {do}"): ("type", "enter") for that in ("എന്ന് ", "ന്ന് ", "") for do in ("അടിക്ക്", "അടിക്കൂ")}
    book |= {tidy(f"സെർച്ച് {do}"): ("search", "") for do in _DO}
    for picture in _PICTURE:
        for middle in ("സെർച്ച് ചെയ്ത് കോപ്പി ചെയ്ത് ", "സെർച്ച് ചെയ്തിട്ട് അത് കോപ്പി ചെയ്തിട്ട് ", "കോപ്പി ചെയ്ത് ", "കോപ്പി ചെയ്തിട്ട് ", "എടുത്ത് ", ""):
            for here in ("ഇവിടെ ", "ഇവിടെ കൊണ്ട് ", ""):
                book |= {tidy(f"{picture} {middle}{here}{paste}"): ("image", "paste") for paste in _PASTE}
        book |= {tidy(f"{picture} {middle}കോപ്പി {do}"): ("image", "copy") for middle in ("", "സെർച്ച് ചെയ്ത് ") for do in _DO}
        book |= {tidy(f"{picture} സെർച്ച് {do}"): ("image", "show") for do in _DO}
    return _with_slips(book)


_ENDINGS = re.compile(r"(?:ിലേക്ക്|ിലെ|ിൽ|ില|ിനെ|ിന്റെ|ിന്|ിനോട്|ിനും|ും|ിലും|ു്|ു)$")


def hints(text: str, names: list[str], most: int = 6) -> list[tuple[str, str]]:
    """Pieces of a misheard Malayalam sentence, and the English name or word each one sounds like."""
    known = [(name, way) for name in dict.fromkeys(names) for way in (SPOKEN[name].split("|") if name in SPOKEN else [spell(name)])]
    known += [(word, way) for word, ways in WORDS.items() for way in ways.split("|")]
    def rough(word: str) -> str:  # f and p are one sound to a Malayalam speech model
        return key(word.replace(" ", "")).replace("f", "p")
    sounds = [(name, rough(way)) for name, way in known if len(key(way)) > 3 or name in WORDS]
    words, found = text.split(), []
    for size in (3, 2, 1):
        for start in range(len(words) - size + 1):
            piece = " ".join(words[start:start + size])
            for said in {piece, _ENDINGS.sub("", piece)}:
                sound = rough(said)
                for name, other in sounds:
                    if len(sound) > 2 and abs(len(sound) - len(other)) <= 3:
                        score = SequenceMatcher(None, sound, other).ratio()
                        if score >= 0.76:
                            found.append((score + size * 0.02, start, size, piece, name))
    taken: set[int] = set()
    best: list[tuple[int, str, str]] = []
    for _, start, size, piece, name in sorted(found, key=lambda f: -f[0]):
        spots = set(range(start, start + size))
        if not spots & taken:
            taken |= spots
            best.append((start, piece, name))
    return [(piece, name) for _, piece, name in sorted(best)][:most]


_ENGLISH_WAYS = {
    "minimize": "minimize this|minimize this window|minimize the window|minimize it", "maximize": "maximize this window|maximize it",
    "close the window": "close this window|close window|close it", "close tab": "close this tab|close the tab",
    "new tab": "open a new tab|open new tab", "copy": "copy this|copy it|copy that", "select all": "select everything",
    "paste": "paste it|paste here|paste it here|paste this here",
    "go back": "back", "scroll down": "go down", "scroll up": "go up", "press enter": "enter", "minimize all": "minimize everything",
    "take a screenshot": "screenshot", "volume up": "increase the volume|volume of",
    "volume down": "decrease the volume|reduce the volume",
}
_NUMBERS = dict(zip(range(0, 101, 10), "zero ten twenty thirty forty fifty sixty seventy eighty ninety hundred".split(), strict=True))


def english(names: list[str], sites: list[str], browsers: list[str]) -> dict[str, str]:
    """The same for English, where the router needs no translation. {what is said: command}"""
    said = ["volume up", "volume down", "mute", "take a screenshot", "pause the music", "next song", "what time is it", "battery",
            "lock the laptop", "show desktop", *(f"open my {folder} folder" for folder in FOLDERS)]
    said += [command for command in _FIXED if command not in said]
    said += [f"{act} {name}" for name in dict.fromkeys([*sites, *names]) for act in ("open", *_WINDOWS)]
    said += [f"open {browser} and open {site}" for browser in browsers for site in sites]
    book = {sentence: sentence for sentence in said}
    for command, ways in _ENGLISH_WAYS.items():
        book |= dict.fromkeys(ways.split("|"), command)
    for number, word in _NUMBERS.items():
        book |= dict.fromkeys((f"volume {word}", f"set the volume to {word}"), f"volume {number}")
    for name in names:
        if name.startswith(("Google ", "Microsoft ")):
            for act in ("open", *_WINDOWS):
                book.setdefault(f"{act} {name.split(' ', 1)[1]}", f"{act} {name}")
    return book


class Book:
    """The sentences as one tree of letters, with every way the model's pieces can spell them."""

    def __init__(self, book: dict, vocab: dict[int, str], blank: int, backwards: bool = False):
        self.blank, self.book, self.backwards = blank, book, backwards
        turn = -1 if backwards else 1
        children: list[dict[str, int]] = [{}]
        self.ends: dict[int, str] = {}
        for said in book:
            node = 0
            for letter in said[::turn]:
                node = children[node].setdefault(letter, len(children))
                if node == len(children):
                    children.append({})
            self.ends[node] = said
        pieces: dict = {}
        for number, piece in vocab.items():
            piece = tidy(piece.replace("▁", " "))
            if piece and number != blank and not piece.startswith("<"):
                place = pieces
                for letter in piece[::turn]:
                    place = place.setdefault(letter, {})
                place.setdefault("", []).append(number)
        arcs = []
        for start in range(len(children)):
            walk = [(start, pieces)]
            while walk:
                node, place = walk.pop()
                for letter, after in children[node].items():
                    if letter in place:
                        arcs += [(after, start, number) for number in place[letter].get("", ())]
                        walk.append((after, place[letter]))
        arcs.sort()
        self.to, self.start, self.piece = (np.array([a[i] for a in arcs], dtype=np.int64) for i in range(3))
        self.nodes = len(children)
        self.reached, self.first = np.unique(self.to, return_index=True)
        self.space = [n for n, piece in vocab.items() if not tidy(piece.replace("▁", " ")) and n != blank]

    def listen(self, logprobs: np.ndarray, most: int = 5) -> list[Guess]:
        """The best path through the tree for this sound, the way CTC models are read."""
        for best in self._walk(logprobs):
            pass
        free = float(np.asarray(logprobs, dtype=np.float32).max(axis=1).sum())
        found: dict[str, Guess] = {}
        for node, sentence in self.ends.items():
            if np.isfinite(best[node]):
                guess = Guess(self.book[sentence], sentence, (free - float(best[node])) / len(sentence))
                if guess.command not in found or guess.distance < found[guess.command].distance:
                    found[guess.command] = guess
        return sorted(found.values(), key=lambda g: g.distance)[:most]

    def costs(self, logprobs: np.ndarray) -> tuple[list[str], np.ndarray]:
        """For every sentence and every moment: how much worse than free writing is it to have said just this by then?
        With backwards, the moments count from the end."""
        logprobs = np.asarray(logprobs, dtype=np.float32)[::-1 if self.backwards else 1]
        nodes = np.array(list(self.ends), dtype=np.int64)
        table = np.stack([best[nodes] for best in self._walk(logprobs)])
        return list(self.ends.values()), np.cumsum(logprobs.max(axis=1))[:, None] - table

    def _walk(self, logprobs: np.ndarray):
        logprobs = np.asarray(logprobs, dtype=np.float32)
        nothing = logprobs[:, [self.blank, *self.space]].max(axis=1)  # a bare space says as little as a pause
        rest = np.full(self.nodes, -np.inf, dtype=np.float32)  # best score with this much said, then a pause
        rest[0] = 0
        saying = np.full(len(self.to), -np.inf, dtype=np.float32)  # best score while saying this piece
        said = np.full(self.nodes, -np.inf, dtype=np.float32)
        for row, pause in zip(logprobs, nothing, strict=True):
            here = np.maximum(rest, said)
            saying = np.maximum(saying, here[self.start]) + row[self.piece]
            rest = here + pause
            said[self.reached] = np.maximum.reduceat(saying, self.first)
            yield np.maximum(rest, said)


@dataclass(frozen=True)
class Gap:
    kind: str  # "type", "search" or "image"
    before: tuple[str, str] | None  # from beginnings()
    more: str  # from endings()
    start: int  # the moments between which the free words were said
    end: int
    distance: float
    known: int = 1  # letters in the known part
    ended: bool = False  # it closes with a verb, as only a Malayalam sentence does

    @property
    def cost(self) -> float:
        return self.distance * self.known


WORTH = 0.6  # for each letter of a known part


class Gaps:
    def __init__(self, first: dict, last: dict, vocab: dict[int, str], blank: int):
        self.first, self.last = Book(first, vocab, blank), Book(last, vocab, blank, backwards=True)

    # What may stand before each kind of ending, when anything does.
    _FITS = {"type": ("app", "browser"), "search": ("place", "browser", "browser place"),
             "image": ("place", "browser", "browser place")}

    def listen(self, logprobs: np.ndarray, most: int = 8) -> list[Gap]:
        moments = len(logprobs)
        starts, ends = self._best(*self.first.costs(logprobs)), self._best(*self.last.costs(logprobs))
        found = []
        for last, back, cost_after in ends:
            kind, more = self.last.book[last]
            fitting = [s for s in starts if self.first.book[s[0]][0] in self._FITS[kind]]
            options = [(None, "", 0, 0.0)] + [(self.first.book[f], f, at, c) for f, at, c in fitting]
            for before, said, at, cost in options:
                if at < moments - back - 1:
                    known = len(said + last)
                    found.append(Gap(kind, before, more, at, moments - back, (cost + cost_after) / known, known, True))
        for said, at, cost in starts:  # "type hello": nothing after the free words
            kind = self.first.book[said][0]
            if kind in ("type", "search") and at < moments - 2:
                found.append(Gap(kind, None, "", at, moments, cost / len(said), len(said)))
        # A known part is worth its cost when it fits, because sounds don't look like "നോട്ട്പാഡ് തുറന്ന്" by chance.
        return sorted(found, key=lambda g: g.cost - WORTH * g.known)[:most]

    @staticmethod
    def _best(sentences: list[str], costs: np.ndarray, most: int = 12) -> list[tuple[str, int, float]]:
        """The likeliest sentences, and the first moment at which each was complete."""
        least = costs.min(axis=0)
        when = (costs <= least + 0.05).argmax(axis=0)
        order = np.argsort(least / [len(s) for s in sentences])[:most]
        return [(sentences[i], int(when[i]) + 1, float(least[i])) for i in order if np.isfinite(least[i])]


def written(logprobs: np.ndarray, vocab: dict[int, str], blank: int) -> str:
    """The model's own words for a stretch of sound."""
    best = np.asarray(logprobs).argmax(axis=1).tolist()
    pieces = [vocab[n] for n, before in zip(best, [-1, *best], strict=False) if n not in (before, blank)]
    return " ".join("".join(pieces).replace("▁", " ").split())


def in_english(words: str, at_least: float = 0.85) -> str:
    """English words that were written in Malayalam letters, back in English letters: "എസ്ക്യൂ എൽ ജോയിൻസ്" gives "SQL joins"."""
    said, out, at = words.split(), [], 0
    while at < len(said):
        for size in (5, 4, 3, 2, 1):
            piece = "".join(said[at:at + size])
            fits = [(closeness(piece, way), word) for word, ways in WORDS.items() for way in ways.split("|") if has_malayalam(piece)]
            if at + size <= len(said) and fits and max(fits)[0] >= at_least:
                out.append(max(fits)[1])
                break
        else:
            size = 1
            out.append(said[at])
        at += size
    return " ".join(out)


def alike(heard: str, book: dict[str, str], most: int = 3, at_least: float = 0.72) -> list[str]:
    """For a model that only gives words: the commands whose sentences sound most like what it wrote."""
    sound = key(heard.replace(" ", ""))
    if len(sound) < 4:
        return []
    scored: dict[str, float] = {}
    for said, command in book.items():
        if abs(len(key(said)) - len(sound)) <= 4:
            scored[command] = max(scored.get(command, 0), closeness(heard, said))
    return [c for c, s in sorted(scored.items(), key=lambda item: -item[1]) if s >= at_least][:most]
