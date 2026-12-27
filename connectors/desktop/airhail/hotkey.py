"""System-wide hotkey through the Windows RegisterHotKey API.

Compared with a keyboard hook this has two advantages:
- Windows tells us right away if another app already owns the shortcut.
- The key press is consumed, so the app in front never receives it.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import threading

DEFAULT_HOTKEY = "ctrl+alt+shift+a"   # "A" for assistant

MODIFIERS = {"ctrl": 0x2, "control": 0x2, "alt": 0x1, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

NAMED_KEYS = {
    "space": 0x20, "enter": 0x0D, "tab": 0x09, "pause": 0x13, "insert": 0x2D,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "scrolllock": 0x91,
    **{f"f{i}": 0x6F + i for i in range(1, 25)},
}


class HotkeyError(RuntimeError):
    pass


def parse_hotkey(spec: str) -> tuple[int, int]:
    """'ctrl+alt+shift+a' -> (modifier flags, virtual key code)."""
    parts = [p for p in spec.lower().replace(" ", "").split("+") if p]
    if not parts:
        raise HotkeyError("empty hotkey")
    *mods, key = parts
    flags = 0
    for m in mods:
        if m not in MODIFIERS:
            raise HotkeyError(f"unknown modifier {m!r} (use ctrl, alt, shift, win)")
        flags |= MODIFIERS[m]
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key in NAMED_KEYS:
        vk = NAMED_KEYS[key]
    else:
        raise HotkeyError(f"unknown key {key!r}")
    if not flags and key not in ("pause", "scrolllock") and not key.startswith("f"):
        raise HotkeyError("a hotkey needs at least one modifier (ctrl, alt, shift or win)")
    return flags, vk


def pretty(spec: str) -> str:
    """'ctrl+alt+shift+a' -> 'Ctrl+Alt+Shift+A'."""
    return "+".join(p.capitalize() if len(p) > 1 else p.upper()
                    for p in spec.lower().replace(" ", "").split("+"))


def is_free(spec: str) -> bool:
    """True if no other app has registered this shortcut right now."""
    mods, vk = parse_hotkey(spec)
    user32 = ctypes.windll.user32
    if user32.RegisterHotKey(None, 0xBEEF, mods | MOD_NOREPEAT, vk):
        user32.UnregisterHotKey(None, 0xBEEF)
        return True
    return False


class GlobalHotkey:
    """Calls `callback` (on a background thread) each time the shortcut is pressed."""

    def __init__(self, spec: str, callback):
        self.spec = spec
        self.mods, self.vk = parse_hotkey(spec)
        self.callback = callback
        self._thread_id = None
        self._started = threading.Event()
        self._error: str | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()
        self._started.wait(2)
        if self._error:
            raise HotkeyError(self._error)

    def _run(self) -> None:
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, 1, self.mods | MOD_NOREPEAT, self.vk):
            err = ctypes.GetLastError()
            self._error = (f"{pretty(self.spec)} is already used by another app"
                           if err == ERROR_HOTKEY_ALREADY_REGISTERED
                           else f"could not register {pretty(self.spec)} (error {err})")
            self._started.set()
            return
        self._started.set()
        msg = ctypes.wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    try:
                        self.callback()
                    except Exception:
                        pass
        finally:
            user32.UnregisterHotKey(None, 1)

    def stop(self) -> None:
        if self._thread_id and self._thread.is_alive():
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=1)
