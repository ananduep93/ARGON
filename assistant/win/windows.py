"""Which windows are open, which one is in front, and moving them about."""

import ctypes
import os
import time
from ctypes import wintypes
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindow.restype = wintypes.HWND
user32.GetAncestor.restype = wintypes.HWND
user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
kernel32.OpenProcess.restype = wintypes.HANDLE
_EACH = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def process_id(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return pid.value


def program(hwnd: int) -> str:
    """The program's file name, such as chrome.exe."""
    handle = kernel32.OpenProcess(0x1000, False, process_id(hwnd))
    if not handle:
        return ""
    try:
        size, name = wintypes.DWORD(1024), ctypes.create_unicode_buffer(1024)
        ok = kernel32.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, name, ctypes.byref(size))
        return Path(name.value).name if ok else ""
    finally:
        kernel32.CloseHandle(wintypes.HANDLE(handle))


def title(hwnd: int) -> str:
    text = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(wintypes.HWND(hwnd), text, 512)
    return text.value


def rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    if dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)):
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _is_real(hwnd: int) -> bool:
    """Visible, not minimised, not one of the hidden windows Windows keeps around."""
    if not user32.IsWindowVisible(wintypes.HWND(hwnd)) or user32.IsIconic(wintypes.HWND(hwnd)):
        return False
    cloaked = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
    left, top, right, bottom = rect(hwnd)
    return not cloaked.value and right - left > 1 and bottom - top > 1


def all_windows() -> list[int]:
    """Every real window from front to back."""
    found: list[int] = []

    def each(hwnd, _):
        if _is_real(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(_EACH(each), 0)
    return found


def in_front() -> int:
    """The front window that is not our own. 0 when there is only the desktop."""
    ours = os.getpid()
    front = user32.GetForegroundWindow()
    if front and process_id(front) != ours:
        return front
    return next((w for w in all_windows() if process_id(w) != ours and title(w) and title(w) != "Program Manager"), 0)


def bring_forward(hwnd: int) -> bool:
    if user32.GetForegroundWindow() == hwnd:
        return True
    # Windows lets a program change the front window only right after some input.
    user32.keybd_event(0x12, 0, 0, 0)
    user32.SetForegroundWindow(wintypes.HWND(hwnd))
    user32.keybd_event(0x12, 0, 2, 0)
    return user32.GetForegroundWindow() == hwnd


# The desktop, the taskbar and the Start menu are windows too, but nobody means them by "this window".
_SHELL = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "XamlExplorerHostIslandWindow", "NotifyIconOverflowWindow",
          "TopLevelWindowForOverflowXamlIsland"}
_SHELL_PROGRAMS = {"searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe", "textinputhost.exe", "lockapp.exe"}


def kind(hwnd: int) -> str:
    text = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(wintypes.HWND(hwnd), text, 256)
    return text.value


def is_shell(hwnd: int) -> bool:
    return kind(hwnd) in _SHELL or program(hwnd).lower() in _SHELL_PROGRAMS


def on_taskbar() -> list[int]:
    """Every window the user could switch to, minimised ones included, from front to back."""
    ours, found = os.getpid(), []

    def each(hwnd, _):
        style = user32.GetWindowLongW(wintypes.HWND(hwnd), -20)
        cloaked = wintypes.DWORD()
        dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
        own_button = style & 0x40000 or not (style & 0x80 or user32.GetWindow(wintypes.HWND(hwnd), 4))
        if user32.IsWindowVisible(wintypes.HWND(hwnd)) and own_button and not cloaked.value and title(hwnd)\
                and process_id(hwnd) != ours and not is_shell(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(_EACH(each), 0)
    return found


def in_use() -> int:
    """The window the user is working in, or 0 when they are looking at the desktop."""
    front = user32.GetForegroundWindow()
    if front and process_id(front) != os.getpid() and kind(front) not in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
        return 0 if is_shell(front) else front
    return next((w for w in on_taskbar() if not is_minimized(w)), 0)


def is_minimized(hwnd: int) -> bool:
    return bool(user32.IsIconic(wintypes.HWND(hwnd)))


def exists(hwnd: int) -> bool:
    return bool(user32.IsWindow(wintypes.HWND(hwnd)) and user32.IsWindowVisible(wintypes.HWND(hwnd)))


def main_window(hwnd: int) -> int:
    """A dialog belongs to a bigger window, and that is the one to minimise."""
    return user32.GetAncestor(wintypes.HWND(hwnd), 3) or hwnd


def change(hwnd: int, way: str) -> None:
    """minimize, maximize or restore. The window does it in its own time, so a stuck one can't hold us up."""
    user32.ShowWindowAsync(wintypes.HWND(hwnd), {"minimize": 6, "maximize": 3, "restore": 9}[way])


def ask_to_close(hwnd: int) -> bool:
    """The same as a click on its X, so an app with unsaved work asks the user first."""
    return bool(user32.PostMessageW(hwnd, 0x0112, 0xF060, 0))


def show(hwnd: int, seconds: float = 1.0) -> bool:
    """Bring a window to the front, out of the taskbar if it was there."""
    if is_minimized(hwnd):
        change(hwnd, "restore")
    end = time.monotonic() + seconds
    while not (bring_forward(hwnd) and not is_minimized(hwnd)):
        if time.monotonic() > end:
            return False
        time.sleep(0.03)
    return True


def clipboard_count() -> int:
    """Goes up by one or more whenever something is copied."""
    return user32.GetClipboardSequenceNumber()


def clipboard_has_picture() -> bool:
    return bool(user32.IsClipboardFormatAvailable(2) or user32.IsClipboardFormatAvailable(8))
