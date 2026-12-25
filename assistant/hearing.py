"""Hears the commands ARGON knows more surely than a speech model can alone.

A speech model writes down whatever the sounds were most like. Short commands with English
names inside Malayalam give it little to go on, so "ക്രോം തുറക്കൂ" can come back as
"ക തുറക്കോ". But we know what can be asked: open one of the apps on this laptop, open a
site, turn the volume up... So here the model's opinion about every moment of the sound is
held against each of those sentences, and we see how well each one fits.

    book = Book(names of apps and sites)
    book.listen(logprobs, vocab)   -> [Guess("open Google Chrome", "ക്രോം തുറക്കൂ", 0.04), ...]

The number is how much worse the sentence fits than the best free writing of the same sound,
per letter. 0 is a perfect fit. Nothing here can do anything; it only proposes words.
"""

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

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
    "Supabase": "സൂപ്പാബേസ്|സൂപ്പബേസ്", "ChatGPT": "ചാറ്റ് ജിപിടി", "Claude": "ക്ലോഡ്", "Amazon": "ആമസോൺ", "Flipkart": "ഫ്ലിപ്കാർട്ട്",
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
    "hello": "ഹലോ", "class": "ക്ലാസ്സ്", "college": "കോളേജ്", "Python": "പൈത്തൺ", "Java": "ജാവ", "React": "റിയാക്ട്", "code": "കോഡ്",
    "play": "പ്ലേ",
}
FOLDERS = {"downloads": "ഡൗൺലോഡ്സ്|ഡൗൺലോഡ്", "documents": "ഡോക്യുമെന്റ്സ്", "pictures": "പിക്ചേഴ്സ്|ഫോട്ടോസ്", "videos": "വീഡിയോസ്",
           "music": "മ്യൂസിക്", "desktop": "ഡെസ്ക്ടോപ്പ്"}
_OPEN = ("തുറക്കൂ|തുറക്ക്|തുറക്കുക|തുറക്കാമോ|തുറക്കുമോ|തുറന്നേ|ഓപ്പൺ ചെയ്യൂ|ഓപ്പൺ ചെയ്യ്|ഓപ്പൺ ചെയ്യാമോ|ഓപ്പൺ ആക്ക്|ഓപ്പൺ ആക്കൂ|ഓപ്പൺ|"
         "എടുക്കൂ|എടുക്ക്|എടുക്കാമോ").split("|")
_HAVING = "തുറന്ന്|തുറന്നിട്ട്|ഓപ്പൺ ചെയ്ത്|എടുത്ത്".split("|")
_SOUND, _DO = ("ശബ്ദം", "വോളിയം", "സൗണ്ട്"), ("ചെയ്യൂ", "ചെയ്യ്", "ആക്ക്", "ആക്കൂ")
_FIXED = {
    "volume up": [f"{s} {v}" for s in _SOUND for v in ("കൂട്ടൂ", "കൂട്ട്", "കൂട്ടാമോ")],
    "volume down": [f"{s} {v}" for s in _SOUND for v in ("കുറയ്ക്കൂ", "കുറയ്ക്ക്", "കുറക്ക്", "കുറയ്ക്കാമോ")],
    "mute": [f"മ്യൂട്ട് {v}" for v in _DO],
    "screenshot": [f"സ്ക്രീൻഷോട്ട് {v}" for v in ("എടുക്കൂ", "എടുക്ക്", "എടുക്കാമോ")],
    "pause": [f"{s} {v}" for s in ("പാട്ട്", "മ്യൂസിക്") for v in ("നിർത്തൂ", "നിർത്ത്", "പോസ് ചെയ്യൂ", "പോസ് ചെയ്യ്")],
    "next song": [f"അടുത്ത പാട്ട് {v}" for v in ("വെക്കൂ", "വെക്ക്", "ഇടൂ", "ഇട്")] + ["അടുത്ത പാട്ട്"],
    "what time is it": ["സമയം എത്രയായി", "സമയം എത്ര", "സമയം എന്തായി", "മണി എത്രയായി"],
    "battery": ["ബാറ്ററി എത്രയുണ്ട്", "ബാറ്ററി എത്ര", "ചാർജ് എത്രയുണ്ട്", "ചാർജ് എത്ര", "ബാറ്ററി എത്ര ശതമാനം"],
    "lock the laptop": [f"{s} ലോക്ക് {v}" for s in ("ലാപ്ടോപ്പ്", "സ്ക്രീൻ") for v in _DO],
    "show desktop": ["ഡെസ്ക്ടോപ്പ് കാണിക്കൂ", "ഡെസ്ക്ടോപ്പ് കാണിക്ക്"],
}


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
    for browser in browsers:
        for first in said(browser):
            for having in _HAVING:
                for site in sites:
                    for way in said(site):
                        for verb in ("എടുക്കൂ", "എടുക്ക്", "തുറക്കൂ", "തുറക്ക്", "ഓപ്പൺ ചെയ്യ്", "ഓപ്പൺ ചെയ്യൂ"):
                            add(f"{first} {having} {way} {verb}", f"open {browser} and open {site}")
    return book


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


def english(names: list[str], sites: list[str], browsers: list[str]) -> dict[str, str]:
    """The same for English, where the router needs no translation."""
    said = ["volume up", "volume down", "mute", "take a screenshot", "pause the music", "next song", "what time is it", "battery",
            "lock the laptop", "show desktop", *(f"open my {folder} folder" for folder in FOLDERS)]
    said += [f"open {name}" for name in dict.fromkeys([*sites, *names])]
    said += [f"open {name.split(' ', 1)[1]}" for name in names if name.startswith(("Google ", "Microsoft "))]
    said += [f"open {browser} and open {site}" for browser in browsers for site in sites]
    return {sentence: sentence for sentence in said}


class Book:
    """The sentences as one tree of letters, with every way the model's pieces can spell them."""

    def __init__(self, book: dict[str, str], vocab: dict[int, str], blank: int):
        self.blank, self.book = blank, book
        children: list[dict[str, int]] = [{}]
        self.ends: dict[int, str] = {}
        for said in book:
            node = 0
            for letter in said:
                node = children[node].setdefault(letter, len(children))
                if node == len(children):
                    children.append({})
            self.ends[node] = said
        pieces: dict = {}
        for number, piece in vocab.items():
            piece = tidy(piece.replace("▁", " "))
            if piece and number != blank and not piece.startswith("<"):
                place = pieces
                for letter in piece:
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
        free, best = float(logprobs.max(axis=1).sum()), np.maximum(rest, said)
        found: dict[str, Guess] = {}
        for node, sentence in self.ends.items():
            if np.isfinite(best[node]):
                guess = Guess(self.book[sentence], sentence, (free - float(best[node])) / len(sentence))
                if guess.command not in found or guess.distance < found[guess.command].distance:
                    found[guess.command] = guess
        return sorted(found.values(), key=lambda g: g.distance)[:most]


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
