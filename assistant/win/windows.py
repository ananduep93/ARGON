"""Which window is in front, and which program it belongs to."""

import ctypes
import os
from ctypes import wintypes
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindow.restype = wintypes.HWND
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
