"""The rules that hold whatever the AI model says.

The model is small, it makes mistakes, and a web page can contain words written to
trick it. So these checks are plain code, they run before every single step, and
the model cannot switch them off. Each check gives one of three answers:

    ALLOW   do it
    ASK     show the exact step and wait for the user's click
    REFUSE  never do it, even with a yes; the user does this step themselves
"""

import re
from dataclasses import dataclass
from enum import Enum
from urllib.parse import urlsplit

from .actions import Action
from .screen import Element, Screen
from .words import has_malayalam, key, romanise


class Rule(Enum):
    ALLOW = "allow"
    ASK = "ask"
    REFUSE = "refuse"


@dataclass(frozen=True)
class Verdict:
    rule: Rule
    reason: str = ""


ALLOW = Verdict(Rule.ALLOW)

# Words on a button that make us stop and ask, by what the button would do.
RISKY = {
    "This may send something to other people.":
        "send post reply publish share tweet comment submit upload forward invite call dial video-call voice-call "
        "message-all connect follow like react apply book rsvp",
    "This may delete or lose something.":
        "delete remove erase discard trash bin recycle uninstall format empty reset clear overwrite replace "
        "don't-save dont-save revert unsend block cancel-subscription wipe",
    "This may spend money.":
        "buy pay purchase order checkout check-out subscribe donate recharge upgrade renew place-order proceed-to-pay "
        "add-money top-up transfer withdraw bid claim redeem",
    "This agrees to something or changes a setting.":
        "accept agree allow grant authorize authorise approve install enable disable turn-on turn-off log-out logout "
        "sign-out signout sign-up signup register create-account confirm yes ok okay continue proceed merge deploy "
        "restart shut-down shutdown sleep update-now",
}
# The same, for buttons in Malayalam.
RISKY_MALAYALAM = {
    "This may send something to other people.": ["അയയ്ക്കുക", "അയക്കുക", "പങ്കിടുക", "പോസ്റ്റ്", "സമർപ്പിക്കുക"],
    "This may delete or lose something.": ["ഇല്ലാതാക്കുക", "നീക്കം", "മായ്ക്കുക"],
    "This may spend money.": ["വാങ്ങുക", "പണമടയ്ക്കുക", "ഓർഡർ"],
    "This agrees to something or changes a setting.": ["അംഗീകരിക്കുക", "അനുവദിക്കുക", "സ്ഥിരീകരിക്കുക", "ശരി", "തുടരുക"],
}
_RISKY = [(reason, re.compile(r"(?<![a-z])(?:" + "|".join(w.replace("-", r"[\s\-]*") for w in words.split())
                              + r")(?![a-z])")) for reason, words in RISKY.items()]

SECRET_FIELD = re.compile(
    r"pass\s*word|pass\s*code|pass\s*phrase|\bpin\b|\botp\b|one[\s-]*time|\bcvv\b|\bcvc\b|security code|card number|"
    r"\bupi\b|account number|recovery|seed phrase|secret|api key|token|aadhaar|aadhar|\bpan\b|verification code",
    re.IGNORECASE)
SEARCH_FIELD = re.compile(r"search|address and search|address bar|find|filter|url|തിരയ", re.IGNORECASE)

# Programs where one wrong line can wreck the laptop or open every account.
OFF_LIMITS = {
    "cmd.exe", "powershell.exe", "pwsh.exe", "powershell_ise.exe", "windowsterminal.exe", "openconsole.exe",
    "conhost.exe", "wsl.exe", "bash.exe", "mintty.exe", "regedit.exe", "mmc.exe", "taskmgr.exe", "diskpart.exe",
    "1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe", "lastpass.exe", "dashlane.exe",
    "credentialuibroker.exe", "consent.exe", "securityhealthui.exe",
}
OFF_LIMITS_NAMES = re.compile(
    r"command prompt|power\s*shell|\bterminal\b|\bcmd\b|registry|regedit|git bash|\bwsl\b|ubuntu|computer management|"
    r"task manager|disk management|1password|bitwarden|keepass|lastpass|windows security|group policy", re.IGNORECASE)
SETTINGS_PROGRAMS = {"systemsettings.exe", "control.exe", "armourycrate.exe", "msiexec.exe"}


def check(action: Action, screen: Screen, request: str, label: str = "") -> Verdict:
    """Decide on one step. label is what a click on a picture turned out to hit."""
    kind = action.kind
    if kind in ("wait", "scroll", "look", "ask", "done", "give_up"):
        return ALLOW
    if kind == "open_app":
        if OFF_LIMITS_NAMES.search(action.text):
            return Verdict(Rule.REFUSE, f"I don't open {action.text}, because a mistake there can damage the laptop.")
        return ALLOW
    if kind == "open_site":
        return _check_address(action.text, request)

    if screen.process.lower() in OFF_LIMITS:
        return Verdict(Rule.REFUSE, f"I don't click or type in {screen.process}. Please do this part yourself.")
    element = screen.find(action.target)
    if kind == "press":
        return _check_key(action.text.lower().strip(), screen, request)
    if kind == "type":
        return _check_typing(action, element, request)
    return _check_click(element, screen, label)


MONEY_PAGE = re.compile(r"\bbank(?:ing)?\b|net\s*banking|\bupi\b|paytm|phonepe|google pay|\bgpay\b|paypal|razorpay|billdesk|"
                        r"payment|check\s*out|credit card|debit card|digilocker|incognito|inprivate|private browsing", re.IGNORECASE)


def is_private(screen: Screen) -> bool:
    """True for a window that must never go to a model on the internet: one with a box for a password,
    code or card, a page about money, or a private browser window."""
    if screen.process.lower() in OFF_LIMITS or MONEY_PAGE.search(screen.title):
        return True
    for e in screen.elements:
        if e.is_password or (e.can_type and SECRET_FIELD.search(f"{e.name} {e.help}")):
            return True
        if e.can_type and "address" in e.name.lower() and MONEY_PAGE.search(e.value):
            return True
    return False


def _check_click(element: Element | None, screen: Screen, label: str) -> Verdict:
    names = " ".join(filter(None, [label, element and element.name, element and element.help])).strip()
    if element is not None and (element.is_password or (element.can_type and SECRET_FIELD.search(names))):
        return Verdict(Rule.REFUSE, "That is a box for a password or code. Please fill it yourself.")
    if element is not None and element.can_type:
        return ALLOW  # putting the cursor in a box changes nothing
    if not re.search(r"\w", names):
        return Verdict(Rule.ASK, "This button has no name, so I can't tell what it does.")
    if reason := risky_words(names):
        return Verdict(Rule.ASK, reason)
    if screen.process.lower() in SETTINGS_PROGRAMS and (element is None or element.role not in ("list item", "tab", "edit")):
        return Verdict(Rule.ASK, "This changes a setting on the laptop.")
    if element is not None and element.state and element.role in ("check box", "button"):
        return Verdict(Rule.ASK, "This switches something on or off.")
    return ALLOW


def _check_typing(action: Action, element: Element | None, request: str) -> Verdict:
    if element is None:
        return ALLOW  # the agent reports a wrong number by itself
    if element.is_password or SECRET_FIELD.search(f"{element.name} {element.help}"):
        return Verdict(Rule.REFUSE, "That is a box for a password or code. Please type it yourself.")
    if is_search_box(element) and _looks_like_address(action.text):
        return _check_address(action.text, request)
    return ALLOW


def _check_key(pressed: str, screen: Screen, request: str) -> Verdict:
    if pressed in ("delete", "ctrl+w", "ctrl+s"):
        return Verdict(Rule.ASK, {"delete": "This may delete something.", "ctrl+w": "This closes the tab or file.",
                                  "ctrl+s": "This saves over the file."}[pressed])
    if pressed == "enter":
        box = screen.focused
        if box is not None and box.can_type and is_search_box(box):
            return _check_address(box.value, request) if _looks_like_address(box.value) else ALLOW
        return Verdict(Rule.ASK, "Enter can send a message or submit a form.")
    return ALLOW


def risky_words(names: str) -> str:
    """Why a button with this name needs a yes, or an empty string."""
    lowered = names.lower().replace("’", "'")
    for reason, pattern in _RISKY:
        if pattern.search(lowered):
            return reason
    if has_malayalam(names):
        sound = key(names)
        for reason, words in RISKY_MALAYALAM.items():
            if any(key(word).rstrip("aiu") in sound for word in words):
                return reason
        # Many Malayalam buttons are English words in Malayalam letters: "സെൻഡ്".
        for reason, words in RISKY.items():
            if any(key(word) in (key(w) for w in romanise(names).split()) for word in words.split() if len(word) > 3):
                return reason
    return ""


def is_search_box(element: Element) -> bool:
    return bool(SEARCH_FIELD.search(f"{element.name} {element.help}"))


def _looks_like_address(text: str) -> bool:
    text = text.strip()
    return " " not in text and bool(re.match(r"(?:[a-z][a-z0-9+.-]*:|[\w-]+(?:\.[\w-]+)+(?:[/:?#]|$))", text, re.IGNORECASE))


def _check_address(address: str, request: str) -> Verdict:
    """A site is fine when the user named it. A site only a web page named is not."""
    address = address.strip()
    if "://" not in address and not re.match(r"[a-z][a-z0-9+.-]*:(?!\d)", address, re.IGNORECASE):
        address = "https://" + address
    parts = urlsplit(address)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return Verdict(Rule.REFUSE, "I only open web pages, not other kinds of links.")
    names = [n for n in parts.hostname.split(".") if n not in ("www", "com", "in", "org", "net", "co", "app", "online", "live")]
    said = [key(w) for w in re.split(r"[^\w\u0d00-\u0d7f]+", request) if w]
    together = "".join(said)
    if names and key(names[-1]) and (key(names[-1]) in said or (len(key(names[-1])) > 4 and key(names[-1]) in together)):
        return ALLOW
    return Verdict(Rule.ASK, f"You didn't mention {parts.hostname}, so please check it first.")
