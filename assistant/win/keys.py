"""Pressing keys and moving the mouse, through the SendInput call in Windows."""

import ctypes
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

VK = {
    "enter": 0x0D, "tab": 0x09, "backspace": 0x08, "delete": 0x2E, "escape": 0x1B, "up": 0x26, "down": 0x28,
    "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23, "page up": 0x21, "page down": 0x22, "f5": 0x74,
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
    "mute": 0xAD, "volume down": 0xAE, "volume up": 0xAF, "next": 0xB0, "previous": 0xB1, "play": 0xB3,
} | {c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz"}
_EXTENDED = {0x2E, 0x26, 0x28, 0x25, 0x27, 0x24, 0x23, 0x21, 0x22, 0x5B, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB3}


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Key(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


class _Either(ctypes.Union):
    _fields_ = [("mouse", _Mouse), ("key", _Key)]


class _Input(ctypes.Structure):
    _anonymous_ = ("either",)
    _fields_ = [("type", wintypes.DWORD), ("either", _Either)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int)


def _send(*inputs: _Input) -> None:
    array = (_Input * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), array, ctypes.sizeof(_Input)) != len(inputs):
        raise OSError("Windows blocked the key press. An app running as administrator may be in front.")


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> _Input:
    if vk in _EXTENDED:
        flags |= 0x0001
    return _Input(1, _Either(key=_Key(vk, scan, flags, 0, 0)))


def press(keys: str) -> None:
    """press("enter"), press("ctrl+f"), press("volume up")"""
    codes = [VK[k] for k in keys.split("+")]
    _send(*[_key(c) for c in codes], *[_key(c, flags=0x0002) for c in reversed(codes)])


def write(text: str) -> None:
    """Type any text, Malayalam included, whatever the keyboard language is."""
    for i, line in enumerate(text.replace("\r\n", "\n").split("\n")):
        if i:
            press("shift+enter")  # a plain Enter would send the message in most chat apps
        for letter in line:
            code = letter.encode("utf-16-le")  # an emoji is two halves, and they must arrive together
            halves = [int.from_bytes(code[j:j + 2], "little") for j in range(0, len(code), 2)]
            _send(*[_key(scan=h, flags=0x0004) for h in halves], *[_key(scan=h, flags=0x0004 | 0x0002) for h in halves])
            time.sleep(0.004)


def let_go(seconds: float = 1.5) -> None:
    """Wait until the shortcut's own keys are up. A held Ctrl would turn typed letters into commands."""
    end = time.monotonic() + seconds
    while time.monotonic() < end and any(is_down(k) for k in ("ctrl", "alt", "shift", "win")):
        time.sleep(0.01)


def is_down(name: str) -> bool:
    return bool(user32.GetAsyncKeyState(VK[name]) & 0x8000)


def mouse_at() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


last_own_move = 0.0  # so the stopper can tell our mouse moves from the user's


def _move(x: int, y: int) -> None:
    global last_own_move
    last_own_move = time.monotonic()
    user32.SetCursorPos(x, y)


def click(x: int, y: int, right: bool = False) -> None:
    """Click, then put the pointer back where the user left it."""
    down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)
    before = mouse_at()
    _move(x, y)
    time.sleep(0.05)
    _send(_Input(0, _Either(mouse=_Mouse(0, 0, 0, down, 0, 0))), _Input(0, _Either(mouse=_Mouse(0, 0, 0, up, 0, 0))))
    time.sleep(0.05)
    _move(*before)


def wheel(x: int, y: int, steps: int) -> None:
    before = mouse_at()
    _move(x, y)
    time.sleep(0.05)
    _send(_Input(0, _Either(mouse=_Mouse(0, 0, (steps * 120) & 0xFFFFFFFF, 0x0800, 0, 0))))
    time.sleep(0.05)
    _move(*before)
