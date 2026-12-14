"""Windows 平台细节：DPI、全局热键、前台窗口。"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x0001, 0x0002, 0x0004, 0x0008
MOD_NOREPEAT = 0x4000


def enable_dpi_awareness() -> None:
    """必须在 QApplication 之前调用，否则截图坐标和高分屏对不上。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def parse_hotkey(text: str) -> tuple[int, int] | None:
    """"ctrl+alt+a" -> (modifiers, vk)。无法解析返回 None。"""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    if not parts:
        return None
    mods = MOD_NOREPEAT
    key = None
    for p in parts:
        if p in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif p == "alt":
            mods |= MOD_ALT
        elif p == "shift":
            mods |= MOD_SHIFT
        elif p in ("win", "meta", "super"):
            mods |= MOD_WIN
        elif len(p) == 1 and (p.isalpha() or p.isdigit()):
            key = ord(p.upper())
        elif p.startswith("f") and p[1:].isdigit():
            key = 0x70 + int(p[1:]) - 1
        elif p in ("space", "esc", "enter"):
            key = {"space": 0x20, "esc": 0x1B, "enter": 0x0D}[p]
        else:
            return None
    if key is None:
        return None
    return mods, key


class HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self) -> None:
        self._ids: dict[int, str] = {}

    def register(self, hwnd: int, hotkey_id: int, text: str) -> bool:
        parsed = parse_hotkey(text)
        if not parsed or not hwnd:
            return False
        mods, vk = parsed
        ok = bool(ctypes.windll.user32.RegisterHotKey(wintypes.HWND(hwnd), hotkey_id, mods, vk))
        if ok:
            self._ids[hotkey_id] = text
        return ok

    def unregister(self, hwnd: int) -> None:
        for hid in list(self._ids):
            ctypes.windll.user32.UnregisterHotKey(wintypes.HWND(hwnd), hid)
            self._ids.pop(hid, None)

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        try:
            msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
        except Exception:
            return False, 0
        if msg.message == WM_HOTKEY:
            text = self._ids.get(int(msg.wParam))
            if text:
                self.fired.emit(text)
                return True, 0
        return False, 0


class HotkeyManager(QObject, HotkeyFilter):
    fired = Signal(str)

    def __init__(self, hwnd_provider) -> None:
        QObject.__init__(self)
        HotkeyFilter.__init__(self)
        self._hwnd = hwnd_provider

    def bind(self, mapping: dict[int, str]) -> list[str]:
        hwnd = int(self._hwnd())
        bad = []
        for hid, text in mapping.items():
            if not self.register(hwnd, hid, text):
                bad.append(text)
        return bad
