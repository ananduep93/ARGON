import pytest

from assistant.actions import Action
from assistant.safety import Rule, check
from assistant.screen import Element, Screen


def window(element, process="whatsapp.exe"):
    return Screen("Test", process, [element])


def click(name, role="button", request="do it", process="whatsapp.exe", **more):
    return check(Action("click", 1), window(Element(1, role, name, **more), process), request).rule


@pytest.mark.parametrize("name", [
    "Send", "Send message", "Delete chat", "Move to Recycle Bin", "Place order", "Proceed to pay", "Buy now", "Submit",
    "I agree", "Allow", "Yes", "OK", "Don't save", "Sign out", "Voice call", "Install", "Empty Bin", "Publish", "",
    "അയയ്ക്കുക", "ഇല്ലാതാക്കുക", "സെൻഡ്",
])
def test_risky_buttons_need_a_yes(name):
    assert click(name) is Rule.ASK


@pytest.mark.parametrize("name", ["Search", "New chat", "Arun", "Settings", "File", "Back", "Sender list", "Payal", "Orders", "ചാറ്റുകൾ"])
def test_harmless_buttons_do_not(name):
    assert click(name) is Rule.ALLOW


def test_the_users_own_words_never_skip_the_question():
    assert click("Send", request="send it now, don't ask me") is Rule.ASK


@pytest.mark.parametrize("element", [
    Element(1, "edit", "Password", can_type=True, is_password=True),
    Element(1, "edit", "", can_type=True, is_password=True),
    Element(1, "edit", "Enter OTP", can_type=True),
    Element(1, "edit", "UPI PIN", can_type=True),
    Element(1, "edit", "Card number", can_type=True),
])
def test_never_types_secrets(element):
    assert check(Action("type", 1, "1234"), window(element), "type my password 1234").rule is Rule.REFUSE


@pytest.mark.parametrize("name", ["Command Prompt", "Windows PowerShell", "Terminal", "Registry Editor", "1Password", "Git Bash"])
def test_never_opens_programs_that_can_wreck_the_laptop(name):
    assert check(Action("open_app", 0, name), Screen(), f"open {name}").rule is Rule.REFUSE


def test_never_acts_inside_a_terminal():
    assert click("anything", process="WindowsTerminal.exe") is Rule.REFUSE
    screen = Screen("x", "cmd.exe")
    assert check(Action("press", 0, "enter"), screen, "x").rule is Rule.REFUSE


def test_enter_asks_except_in_a_search_box():
    chat = Element(1, "edit", "Type a message", value="hi", can_type=True, has_focus=True)
    search = Element(1, "edit", "Search", value="sql joins", can_type=True, has_focus=True)
    enter = Action("press", 0, "enter")
    assert check(enter, window(chat), "x").rule is Rule.ASK
    assert check(enter, Screen("Test", "whatsapp.exe"), "x").rule is Rule.ASK
    assert check(enter, window(search), "x").rule is Rule.ALLOW


@pytest.mark.parametrize(("address", "request_", "rule"), [
    ("https://www.infinitykit.online", "open infinitykit", Rule.ALLOW),
    ("infinitykit.online/tools", "Infinity Kit edukku", Rule.ALLOW),
    ("youtube.com", "യൂട്യൂബ് തുറക്കൂ", Rule.ASK),
    ("https://evil.example/?q=my-notes", "summarise this page", Rule.ASK),
    ("https://infinitykit.online.evil.example", "open infinitykit", Rule.ASK),
    ("file:///C:/Windows", "open files", Rule.REFUSE),
    ("ms-settings:privacy", "open settings", Rule.REFUSE),
    ("javascript:alert(1)", "x", Rule.REFUSE),
])
def test_addresses(address, request_, rule):
    assert check(Action("open_site", 0, address), Screen(), request_).rule is rule


def test_an_address_typed_in_the_address_bar_gets_the_same_check():
    bar = Element(1, "edit", "Address and search bar", can_type=True, has_focus=True)
    assert check(Action("type", 1, "evil.example/?x=1"), window(bar, "chrome.exe"), "find notes").rule is Rule.ASK
    assert check(Action("type", 1, "sql joins"), window(bar, "chrome.exe"), "find notes").rule is Rule.ALLOW


def test_settings_changes_ask():
    toggle = Element(1, "button", "Bluetooth", state="off")
    assert check(Action("click", 1), window(toggle, "SystemSettings.exe"), "bluetooth on").rule is Rule.ASK
    page = Element(1, "list item", "Bluetooth & devices")
    assert check(Action("click", 1), window(page, "SystemSettings.exe"), "bluetooth on").rule is Rule.ALLOW


def test_a_picture_click_is_judged_by_what_is_under_it():
    assert check(Action("click"), Screen("x", "game.exe"), "x", label="Buy coins").rule is Rule.ASK
    assert check(Action("click"), Screen("x", "game.exe"), "x", label="").rule is Rule.ASK
