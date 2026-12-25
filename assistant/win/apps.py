"""Finding and opening apps, folders and web pages."""

import ctypes
import json
import os
import subprocess
from pathlib import Path

_LIST = "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"


def installed() -> dict[str, str]:
    """Every app in the Start menu: its name and the id Windows opens it by."""
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + _LIST],
        capture_output=True, timeout=40, creationflags=0x08000000, check=False)
    try:
        found = json.loads(done.stdout.decode("utf-8", "replace") or "[]")
    except ValueError:
        return {}
    return {a["Name"]: a["AppID"] for a in (found if isinstance(found, list) else [found]) if a.get("Name") and a.get("AppID")}


def open_id(app_id: str) -> None:
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])


def open_page(address: str, browser: str = "") -> None:
    """Open a web page, in a certain browser when one was named."""
    if browser:
        result = ctypes.windll.shell32.ShellExecuteW(None, "open", browser, address, None, 1)
        if result > 32:
            return
    os.startfile(address)


def default_browser() -> str:
    """The program file of the browser that opens web links, such as chrome.exe."""
    import winreg
    choice = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, choice) as place:
            code = winreg.QueryValueEx(place, "ProgId")[0].lower()
    except OSError:
        return ""
    return next((program for start, program in (("chrome", "chrome.exe"), ("msedge", "msedge.exe"), ("brave", "brave.exe"),
                                                ("firefox", "firefox.exe")) if code.startswith(start)), "")


def open_new_window(address: str, browser: str = "") -> None:
    """A web page in a window of its own, so the user's tabs stay as they are."""
    browser = browser or default_browser()
    if browser:
        result = ctypes.windll.shell32.ShellExecuteW(None, "open", browser, f'--new-window "{address}"', None, 1)
        if result > 32:
            return
    os.startfile(address)


def open_path(path: Path) -> None:
    os.startfile(path)


def special_folder(name: str) -> Path:
    """Downloads, Documents and so on, even when OneDrive has moved them."""
    import winreg
    ids = {"downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "documents": "Personal", "pictures": "My Pictures",
           "videos": "My Video", "music": "My Music", "desktop": "Desktop"}
    shell = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, shell) as place:
            return Path(os.path.expandvars(winreg.QueryValueEx(place, ids[name])[0]))
    except (OSError, KeyError):
        return Path.home() / name.title()


def battery() -> str:
    class Power(ctypes.Structure):
        _fields_ = [("plugged", ctypes.c_byte), ("flag", ctypes.c_byte), ("percent", ctypes.c_ubyte),
                    ("saver", ctypes.c_byte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]
    power = Power()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power))
    if power.percent > 100:
        return "I can't see a battery."
    return f"Battery is at {power.percent}%" + (", charging." if power.plugged == 1 else ".")


def lock() -> None:
    ctypes.windll.user32.LockWorkStation()


def set_start_with_windows(on: bool, name: str, command: str) -> None:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as run:
        if on:
            winreg.SetValueEx(run, name, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(run, name)
            except FileNotFoundError:
                pass
