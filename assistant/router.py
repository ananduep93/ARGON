"""Decides, with no AI at all, whether a sentence is a command we already know.

parse("open chrome and go to youtube")  -> [Command("open", "chrome"), Command("open", "youtube")]
parse("reply to Arun that I am late")   -> None, so the AI model gets it

Nothing here touches the computer. That makes it quick and easy to test.
"""

import re
from dataclasses import dataclass

from .words import has_malayalam, key, romanise


@dataclass(frozen=True)
class Command:
    kind: str
    value: str = ""
    place: str = ""  # for a search: where to search. For a window: which app. For an image: what to do with it


# Places that can be searched straight from a web address.
SEARCHABLE = {
    "google": ["gugil", "googil", "web", "internet"],
    "youtube": ["yutyub", "yutub", "yt"],
    "github": ["githab"],
    "amazon": ["aamason", "amason"],
    "flipkart": ["flipkarttu", "flipcart"],
    "wikipedia": ["vikkipeediya", "wiki"],
    "maps": ["google maps", "maap"],
    "spotify": ["spottifai"],
}

# How a Malayalam or Manglish word starts, and what it means here. "thurak" covers
# thurakku, thurakkoo, thurakkamo... They are written the way people type them;
# key() turns them into sounds.
_STEMS = {key(stem): meaning for meaning, stems in {
    "open": "thurak thuran open oppan",
    "take": "eduk eduth",
    "search": "search serch thiray thappu thappi",
    "find": "kandupid kandpid",
    "up": "koottu kootti koott",
    "down": "kurak kuray kurach",
    "pause": "nirth niruth",
    "play": "play vekk vach vechu kelp",
    "volume": "volume volyam shabd sabd sound saund",
    "song": "paatt music myoosik song",
    "next": "adutha adth",
    "time": "samay mani",
    "do": "chey cheyth aakk aakku",
    "screenshot": "screenshot skreenshot",
    "minimize": "minimis minimais minimaiz cheruthaakk cheruthakk",
    "maximize": "maximis maksimais maximaiz valuthaakk valuthakk",
    "restore": "restore ristor",
    "close": "close klos klosu adakk adaykk pootti poott",
    "switch": "switch svich",
    "scroll": "scroll skrol",
    "press": "press pras adikk adich",
    "type": "type taip",
    "copy": "copy koppi kopi",
    "paste": "paste pest peyst peist",
    "select": "select selakt",
    "image": "image imej imeej chithra chitra foto photo picture pikchar",
}.items() for stem in stems.split()}
_STEMS = dict(sorted(_STEMS.items(), key=lambda stem: -len(stem[0])))  # "adakku" is close, not a kind of "adutha"
_EXACT = {key(word): meaning for meaning, words in {
    "folder": "folder foldar foldur",
    "file": "file fayal phayal",
    "time": "time taim",
    "do": "do",
    "battery": "battery baattari batteri charge chaarj chaarju",
    "mute": "mute myoott",
    "next": "next nekst",
    "pause": "pause stop stopp",
    "up": "up mukalilekku mukalil mele melekku",
    "down": "down thaazhe thazhe thaazhekku thazhekku thaazhott",
    "tab": "tab taab",
    "new": "new puthiya puthiy nyoo",
    "previous": "previous munpathe munpilathe pazhaya",
    "window": "window vindo windo",
    "enter": "enter entar",
    "undo": "undo andoo",
    "redo": "redo reedoo",
    "cut": "cut katt",
    "all": "all ellaam ellam ellaa",
    "back": "back baakk purakott",
    "refresh": "refresh riphrash reload reelod",
    "here": "ivide ividekk ividek ividekku here",
}.items() for word in words.split()}
_FILLERS = {
    key(w) for w in (
        "please", "pls", "onnu", "onn", "oru", "ente", "enikku", "ippo", "ippol", "kurachu", "kurachoode",
        "ithil", "ath", "athu", "ithu", "app", "application", "website", "site", "page", "poyi", "poyittu",
        "da", "eda", "hey", "ennu", "ennittu", "the", "my", "a", "an", "for", "me", "is", "ethra", "ethraya",
        "enthaa", "entha", "ethrayaayi", "aayi", "aanu", "undu", "undo", "nte", "cheythu", "tharu", "tharo", "vendi",
        "venam", "enna", "nna", "ee", "aa",
    )
}

KEYS = {"copy": "ctrl+c", "cut": "ctrl+x", "paste": "ctrl+v", "undo": "ctrl+z", "redo": "ctrl+y", "select all": "ctrl+a",
        "new tab": "ctrl+t", "close tab": "ctrl+w", "next tab": "ctrl+tab", "previous tab": "ctrl+shift+tab", "back": "alt+left",
        "forward": "alt+right", "refresh": "f5", "enter": "enter"}
_THIS = r"(?:(?:this|that|it|the|current|my)(?: (?:window|app|one))?|window)"


def _window(way: str, name: str | None) -> Command | None:
    if name and len(name.split()) > 3:
        return None  # "close the deal with my client" is not about a window
    return Command("window", way, "" if not name or re.fullmatch(_THIS, name, re.IGNORECASE) else name.strip())


_ENGLISH = [
    (r"(?:open |make )?(?:a )?new tab", lambda m: Command("key", "new tab")),
    (r"(close|next|previous) (?:the |this )?tab|(?:go to |switch to )(?:the )?(next|previous) tab",
     lambda m: Command("key", f"{(m[1] or m[2]).lower()} tab")),
    (r"(copy|cut|paste|undo|redo|select all|refresh)(?: (?:this|that|it|the page|everything))?(?: here)?",
     lambda m: Command("key", m[1].lower())),
    (r"(?:go )?(back|forward)", lambda m: Command("key", m[1].lower())),
    (r"(?:press |hit )?enter", lambda m: Command("key", "enter")),
    (r"(?:scroll|page) (up|down)(?: a (?:bit|little))?", lambda m: Command("scroll", m[1].lower())),
    (r"minimi[sz]e(?: (?!all$|everything)(.+?))?(?: window| app)?", lambda m: _window("minimize", m[1])),
    (r"maximi[sz]e(?: (.+?))?(?: window| app)?", lambda m: _window("maximize", m[1])),
    (r"(?:restore|bring back)(?: (.+?))?(?: window| app)?", lambda m: _window("restore", m[1])),
    (r"(?:close|quit|exit)(?: (.+?))?(?: window| app)?", lambda m: _window("close", m[1])),
    (r"(?:switch|go back|change) to (.+?)(?: window| app)?", lambda m: _window("switch", m[1])),
    (r"switch(?: the)? windows?", lambda m: _window("switch", "")),
    (r"(?:take|grab|get) (?:a |me a )?screen ?shot|screen ?shot(?: this)?", lambda m: Command("screenshot")),
    (r"(?:set |make |put )?(?:the )?(?:volume|sound) (?:to |at )?(\d{1,3})\s*(?:%|percent)?",
     lambda m: Command("volume", m[1])),
    (r"(?:turn |put )?(?:the )?(?:volume|sound) (up|down)", lambda m: Command("volume", m[1].lower())),
    (r"(?:turn|put) (up|down) (?:the )?(?:volume|sound)", lambda m: Command("volume", m[1].lower())),
    (r"(increase|raise) (?:the )?(?:volume|sound)|louder", lambda m: Command("volume", "up")),
    (r"(decrease|lower|reduce) (?:the )?(?:volume|sound)|quieter", lambda m: Command("volume", "down")),
    (r"(?:mute|unmute)(?: (?:the )?(?:sound|volume|laptop|pc))?", lambda m: Command("mute")),
    (r"(?:pause|stop|resume|play)(?: (?:the |this )?(?:music|song|video|media|audio))?", lambda m: Command("media", "play")),
    (r"(?:play )?(?:the )?next (?:song|track|video)|skip(?: (?:this )?(?:song|track))?", lambda m: Command("media", "next")),
    (r"(?:play )?(?:the )?(?:previous|last) (?:song|track|video)", lambda m: Command("media", "previous")),
    (r"(?:what(?:'s| is) the |what )?time(?: is it)?(?: now)?|what(?:'s| is) the (?:date|day)(?: today)?", lambda m: Command("time")),
    (r"(?:what(?:'s| is) (?:my |the )?|how much )?(?:battery|charge)(?: level| percentage| left)?(?: do i have)?(?: is left)?",
     lambda m: Command("battery")),
    (r"lock (?:my |the )?(?:pc|laptop|computer|screen)", lambda m: Command("lock")),
    (r"(?:show (?:me )?(?:the )?desktop|minimi[sz]e (?:all|everything)(?: windows)?)", lambda m: Command("desktop")),
    (r"(?:open|show)(?: me)? (?:my |the )?(downloads?|documents?|pictures?|photos|music|videos?|desktop)(?: folder)?",
     lambda m: Command("folder", m[1].lower())),
    (r"(?:find|locate|where(?:'s| is)) (?:my |the )?(?:file (?:called |named )?)?(?!an? )(.+?)(?: file| pdf| document)?",
     lambda m: Command("file", m[1])),
    (r"open (?:my |the )?(?:file (?:called |named )?(.+)|(.+?) file)", lambda m: Command("file", m[1] or m[2])),
]
_ENGLISH = [(re.compile(p, re.IGNORECASE), make) for p, make in _ENGLISH]
_OPEN = re.compile(r"(?:open|launch|start|run|go to|visit)(?: up)? (?:the |my )?(.+?)(?: app| website| site)?", re.IGNORECASE)
_SEARCH = [
    re.compile(r"(?:search|look up|google)(?: for)? (?P<q>.+?) (?:on|in) (?P<place>[\w ]+)", re.IGNORECASE),
    re.compile(r"search (?P<place>\w+) for (?P<q>.+)", re.IGNORECASE),
    re.compile(r"play (?P<q>.+?) (?:on|in) (?P<place>youtube|spotify)", re.IGNORECASE),
    re.compile(r"(?:search(?: for)?|google|look up) (?P<q>.+)", re.IGNORECASE),
]
_JOIN = re.compile(r"\s*(?:,|\band then\b|\bthen\b|\band\b|\bennittu\b|\bennitt\b|\bpinne\b|എന്നിട്ട്|പിന്നെ)\s*", re.IGNORECASE)
_HAVING_OPENED = re.compile(r"(?<=\S)\s+(?:th?ura?nn?(?:u|ittu|itt)|തുറന്നിട്ട്|തുറന്ന്)\s+(?=\S)", re.IGNORECASE)


# "ennu type cheyyu": what stands before it is written word for word. The same in Malayalam letters.
_W = r"[\w\u0d00-\u0d7f]"  # a letter of either language; \w alone leaves out the Malayalam vowel signs
_VERB = rf"(?:che?yy?{_W}*|cheyth?{_W}*|aa?kk{_W}*|adi(?:kk|ch){_W}*|ചെയ്{_W}*|ചെയ്യ{_W}*|ആക്ക{_W}*|അടിക്ക{_W}*|അടിച്ച{_W}*)"
_TYPE = r"(?:type|taip(?:p?u)?|ടൈപ്പ്?|ടയ്പ്പ്?|ടയപ്പ്?|റ്റൈപ്പ്?)"
_TYPE_LAST = re.compile(rf"(?P<words>.+?)[\s,]+(?:(?:ennu|enn|nnu|ennoru|എന്ന്|ന്ന്|എന്നു)\s+)?{_TYPE}\s*{_VERB}(?:[\s,]+(?P<rest>.+))?",
                        re.IGNORECASE | re.DOTALL)
_TYPE_FIRST = re.compile(rf"{_TYPE}(?:\s+{_VERB}(?=[\s:,]))?[\s:,]+(?P<words>.+)", re.IGNORECASE | re.DOTALL)
_THEN_TYPE = re.compile(r"(?P<head>.+?)(?:\s*,\s*(?:(?:and then|and|then)\s+)?|\s+(?:and then|and|then)\s+)(?P<type>type\s.+)",
                        re.IGNORECASE | re.DOTALL)
_THEN_ENTER = re.compile(r"(?P<words>.+?)[\s,]+(?:and|then|and then) (?:press|hit) enter", re.IGNORECASE | re.DOTALL)

_PICTURE = r"(?:image|picture|photo|pic)s?"
_IMAGE = re.compile(
    rf"(?:(?:go to|open) google(?: and|,)? )?(?:find|search(?: google)?(?: for)?|get|copy|google|look up) (?:me )?(?:an? |the |some )?"
    rf"(?:{_PICTURE} of (?:an? |the )?(?P<a>.+?)|(?P<b>.+?) {_PICTURE})(?: (?:on|from|in) google)?"
    r"(?:,? (?:and )?(?P<copy>copy)(?: (?:it|one|that))?)?"
    r"(?:,? (?:and )?(?P<paste>paste)(?: (?:it|one|that))?(?: (?:here|there|in here))?)?",
    re.IGNORECASE)


_NUMBERS = {w: str(n) for n, w in ((0, "zero"), (10, "ten"), (20, "twenty"), (30, "thirty"), (40, "forty"), (50, "fifty"),
                                  (60, "sixty"), (70, "seventy"), (80, "eighty"), (90, "ninety"), (100, "hundred"))}


def parse(text: str, english: bool = False) -> list[Command] | None:
    """The known commands in a sentence, or None if any part of it needs the AI.

    english leaves out Manglish. A speech model for English writes something for any sound, and "Volume quote" for
    a Malayalam sentence must not become a command because it looks a little like Manglish."""
    text = text.strip().strip(".?!").strip()
    text = re.sub(r"(?i)\bscreen shot\b", "screenshot", text).replace("സ്ക്രീൻ ഷോട്ട", "സ്ക്രീൻഷോട്ട")
    if re.search(r"(?i)\b(volume|sound)\b", text):  # speech writes "volume to forty"
        text = re.sub(r"(?i)\b(?:one )?(" + "|".join(_NUMBERS) + r")\b", lambda m: _NUMBERS[m[1].lower()], text)
    if not text:
        return None
    if (found := _picture(text, english)) or (found := _typing(text, english)):
        return found
    text = re.sub(r"(?i)\s+(?:cheyth(?:u|ittu|itt)|ചെയ്ത്|ചെയ്തിട്ട്)(?=\s+\S)", " cheyyu, ", text)  # "copy cheythu paste cheyyu"
    split = _HAVING_OPENED.sub(" open, ", text)  # "chrome thurannu infinitykit edukku"
    whole = _one(text, english) if split == text else None
    text = split
    if whole and (whole.kind != "open" or not _JOIN.search(text)):
        return [whole]
    parts = [p for p in _JOIN.split(text) if p and p.strip()]
    commands = [_one(p.strip(), english) for p in parts]
    if not commands or any(c is None for c in commands):
        return None
    return commands


def _typing(text: str, english: bool = False) -> list[Command] | None:
    """Words to write exactly as they were said, and what comes before and after them."""
    if m := _THEN_TYPE.fullmatch(text):
        before, after = parse(m["head"], english), _typing(m["type"], english)
        return [*before, *after] if before and after else None
    if m := _TYPE_FIRST.fullmatch(text):
        words, enter = m["words"], False
        if last := _THEN_ENTER.fullmatch(words):
            words, enter = last["words"], True
        typed = [Command("type", _bare(words))]
        return typed + [Command("key", "enter")] if enter else typed
    if not english and (m := _TYPE_LAST.fullmatch(text)):
        words, before = m["words"], []
        if split := _HAVING_OPENED.search(words):  # "notepad thurannu hello ennu type cheyyu"
            before, words = parse(words[:split.start()] + " open"), words[split.end():]
        after = parse(m["rest"]) if m["rest"] else []
        if before is None or after is None or not _bare(words):
            return None
        return [*before, Command("type", _bare(words)), *after]
    return None


def _bare(words: str) -> str:
    return words.strip().strip("\"“”'‘’").strip()


def _picture(text: str, english: bool = False) -> list[Command] | None:
    """'Find a picture of a cat, copy it and paste it here', in one of three languages."""
    if m := _IMAGE.fullmatch(text):
        copy = m["copy"] or text.lower().startswith("copy")
        return [Command("image", _bare(m["a"] or m["b"]), "paste" if m["paste"] else "copy" if copy else "show")]
    for m in _HAVING_OPENED.finditer(text) if (opened := _HAVING_OPENED.search(text)) else _JOIN.finditer(text):
        before = parse(text[:m.start()] + (" open" if opened else ""), english)  # "chrome thurannu ...", "open notepad and ..."
        if before and all(c.kind == "open" for c in before) and (after := _picture(text[m.end():], english)):
            return after if _place(before[0].value) == "google" else [*before, *after]
    if english:
        return None
    words = [w.strip(".,!?-") for w in text.split()]
    meanings = [_meaning(w) for w in words]
    if "image" not in meanings or not {"copy", "paste", "search"} & set(meanings) or "type" in meanings:
        return None
    at = meanings.index("image")
    skip = {"open", "take", "search", "copy", "paste", "do", "here"}
    thing = [w for w, m in zip(words[:at], meanings[:at], strict=True)
             if m not in skip and not _filler(w) and _place(w) != "google"]
    if not thing:
        return None
    thing[-1] = of_what(thing[-1])
    return [Command("image", " ".join(thing), "paste" if "paste" in meanings else "copy" if "copy" in meanings else "show")]


def of_what(word: str) -> str:
    """'poochayude' and 'പൂച്ചയുടെ' mean 'of a cat'. The search wants the cat."""
    return re.sub(rf"(?i)(?<={_W}{_W})(?:yude|yute|inte|nte|ude|യുടെ|ിന്റെ|ുടെ|ന്റെ)$", "", word)


def _place(word: str) -> str | None:
    """'youtube', 'youtubil' and 'യൂട്യൂബിൽ' all give 'youtube'."""
    sound = key(word)
    for place, others in SEARCHABLE.items():
        for name in (place, *others):
            k = key(name)
            if sound in (k, k + "il", k.rstrip("iu") + "il", k + "i", k + "u"):
                return place
    return None


_ENGLISH_WORDS = {"open", "search", "play", "music", "song", "volume", "sound", "up", "down", "next", "time", "screenshot",
                  "file", "folder", "battery", "charge", "mute", "pause", "stop", "do", "minimize", "minimise", "maximize", "maximise",
                  "restore", "close", "switch", "scroll", "type", "copy", "paste", "tab", "new", "window", "enter", "undo", "redo",
                  "cut", "all", "back", "refresh", "image", "picture", "photo", "photos", "pictures", "here", "press", "select",
                  "previous"}


def _is_manglish(text: str) -> bool:
    """True when the last word is a Malayalam one, such as thurakku or cheyyu."""
    last = text.split()[-1].lower()
    return has_malayalam(text) or (last not in _ENGLISH_WORDS and _meaning(last) not in (None, "song", "search", "play"))\
        or last.startswith(("vekk", "vech", "thapp", "thira"))


def _one(text: str, english: bool = False) -> Command | None:
    if english or not _is_manglish(text) or re.match(r"(?i)search (?:for |\w+ for )", text):
        for pattern, make in _ENGLISH:
            if (m := pattern.fullmatch(text)) and (found := make(m)):
                return found
        for pattern in _SEARCH:
            if m := pattern.fullmatch(text):
                place = _place(m["place"]) if "place" in pattern.groupindex else "google"
                if place:
                    return Command("search", m["q"].strip(), place)
        if m := _OPEN.fullmatch(text):
            return Command("open", m[1].strip())
    return None if english else _manglish(text)


def _meaning(word: str) -> str | None:
    sound = key(word)
    if exact := _EXACT.get(sound) or _EXACT.get(sound + "u"):  # Malayalam letters leave a last short u out
        return exact
    return next((meaning for stem, meaning in _STEMS.items() if sound.startswith(stem)), None)


def _filler(word: str) -> bool:
    sound = key(word)
    return sound in _FILLERS or sound + "u" in _FILLERS


_FOLDERS = {key(word): folder for word, folder in {
    "downloads": "downloads", "download": "downloads", "daunlods": "downloads", "documents": "documents",
    "pictures": "pictures", "photos": "pictures", "videos": "videos", "music": "music", "desktop": "desktop",
}.items()}


def _manglish(text: str) -> Command | None:
    """Malayalam word order: the thing comes first and the verb comes last."""
    words = [w.strip(".,!?-") for w in text.split()]
    words = [w for w in words if w and not _filler(w)]
    if not words:
        return None
    meanings = [_meaning(w) for w in words]
    has = set(meanings)
    number = next((w.rstrip("%") for w in words if w.rstrip("%").isdigit()), None)

    if "screenshot" in has and len(words) <= 3:
        return Command("screenshot")
    if "volume" in has and len(words) <= 4:
        if number:
            return Command("volume", number)
        for way in ("up", "down"):
            if way in has:
                return Command("volume", way)
        if "mute" in has or "pause" in has:
            return Command("mute")
    if has <= {"mute", "do"} and "mute" in has:
        return Command("mute")
    if has <= {"song", "next", "play", "do"} and "next" in has:
        return Command("media", "next")
    if has <= {"song", "pause", "play", "do"} and has & {"pause", "song"}:
        return Command("media", "play")
    if has <= {"time"}:
        return Command("time")
    if has <= {"battery"}:
        return Command("battery")

    if found := _hand(words, meanings, has):
        return found

    verb = meanings[-1]
    if verb == "do" and len(words) >= 2:  # "open cheyyu", "search cheyyu"
        words, meanings = words[:-1], meanings[:-1]
        verb = meanings[-1]
    thing = words[:-1]
    if not thing or verb not in ("open", "take", "search", "play", "find"):
        return None

    if verb in ("search", "play"):
        place = _place(thing[0])
        if place:
            thing = thing[1:]
        elif verb == "play":
            place = "youtube"
        query = " ".join(thing)
        return Command("search", query, place or "google") if query else None
    if meanings[len(thing) - 1] == "folder" and len(thing) == 2:
        folder = _FOLDERS.get(key(thing[0]), romanise(thing[0]).lower())
        return Command("folder", folder)
    if meanings[len(thing) - 1] == "file":
        return Command("file", " ".join(thing[:-1])) if len(thing) > 1 else None
    if verb == "find":
        return Command("file", " ".join(thing)) if len(thing) <= 4 else None
    if len(thing) > 3:
        return None  # a long sentence is a task, not the name of an app
    return Command("open", " ".join(thing))


def _hand(words: list[str], meanings: list[str | None], has: set) -> Command | None:
    """Windows, tabs and keys: "ithu minimize cheyyu", "chrome close aakku", "puthiya tab edukku", "copy cheyyu"."""
    acts = has - {"do", "press", "window", "here", None}
    if "tab" in has and len(words) <= 4 and None not in has:
        way = next((w for w in ("close", "previous", "next", "new") if w in has), "new" if has & {"open", "take"} else "")
        return Command("key", f"{way} tab") if way else None
    if None not in has:
        if acts == {"select", "all"}:
            return Command("key", "select all")
        if len(acts) == 1 and (act := next(iter(acts))) in ("copy", "paste", "cut", "undo", "redo", "refresh", "enter"):
            return Command("key", act)
        if acts <= {"scroll", "up", "down"} and acts & {"up", "down"} and ("scroll" in acts or len(words) == 1):
            return Command("scroll", "up" if "up" in acts else "down")
    way = next((w for w in ("minimize", "maximize", "restore", "close", "switch") if w in has), None)
    if way and (meanings[-1] == way or meanings[-1] == "do" and meanings[-2:-1] == [way]):
        thing = [w for w, m in zip(words, meanings, strict=True) if m not in (way, "do", "window")]
        if way == "minimize" and [_meaning(w) for w in thing] == ["all"]:
            return Command("desktop")
        if way == "switch" and thing:
            thing[-1] = re.sub(r"(?i)(?:ilekk?u?|lekk?u?|ിലേക്ക്|ലേക്ക്)$", "", thing[-1]) or thing[-1]
        return Command("window", way, " ".join(thing)) if len(thing) <= 3 else None
    return None
