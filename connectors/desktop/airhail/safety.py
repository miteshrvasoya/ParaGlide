"""Safety controls copied from Skydive's playbook:
- press Esc twice to stop at once
- move your mouse and the agent pauses (your input always wins)
- risky actions need a yes from you first
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import re
import threading
import time
from contextlib import contextmanager

from airhail_core.safety import RISKY_WORDS  # noqa: E402,F401  (shared with the web SDK planner)
RISKY_KEYS = {"shift+delete", "ctrl+enter", "alt+f4"}


def cursor_pos() -> tuple[int, int]:
    pt = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


@contextmanager
def keep_focus():
    """Asking in the console steals focus from the app being driven; give it back after."""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    try:
        yield
    finally:
        if hwnd:
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.15)


class Guard:
    """Watches for Esc-Esc and for the user moving the mouse."""

    def __init__(self, move_threshold: int = 8, poll: float = 0.05):
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self._acting = threading.Lock()
        self._acting_flag = False
        self._agent_pos = None
        self._last_esc = 0.0
        self._threshold = move_threshold
        self._poll = poll
        self._running = False
        self._kb_listener = None

    # -- lifecycle -------------------------------------------------------
    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._agent_pos = cursor_pos()
        threading.Thread(target=self._watch_mouse, daemon=True).start()
        try:
            from pynput import keyboard
            self._kb_listener = keyboard.Listener(on_press=self._on_key)
            self._kb_listener.daemon = True
            self._kb_listener.start()
        except Exception as e:  # keep working without the hotkey
            print(f"(Esc-Esc stop hotkey unavailable: {e})")

    def stop(self) -> None:
        self._running = False
        if self._kb_listener:
            self._kb_listener.stop()

    def reset(self) -> None:
        self.stop_event.clear()
        self.resync()

    def resync(self) -> None:
        """Accept the current mouse position as the agent's (after the user answered a prompt)."""
        self.pause_event.clear()
        self._agent_pos = cursor_pos()

    # -- signals ---------------------------------------------------------
    def _on_key(self, key) -> None:
        from pynput import keyboard
        if key != keyboard.Key.esc or self._acting_flag:
            return
        now = time.monotonic()
        if now - self._last_esc < 0.6:
            self.stop_event.set()
        self._last_esc = now

    def _watch_mouse(self) -> None:
        while self._running:
            time.sleep(self._poll)
            if self._acting_flag or self._agent_pos is None:
                continue
            x, y = cursor_pos()
            ax, ay = self._agent_pos
            if abs(x - ax) > self._threshold or abs(y - ay) > self._threshold:
                self.pause_event.set()
                self._agent_pos = (x, y)

    @contextmanager
    def acting(self):
        """Wrap the agent's own mouse/keyboard input so it isn't mistaken for the user's."""
        with self._acting:
            self._acting_flag = True
            try:
                yield
            finally:
                time.sleep(0.03)
                self._agent_pos = cursor_pos()
                self._acting_flag = False

    @property
    def stopped(self) -> bool:
        return self.stop_event.is_set()

    @property
    def paused(self) -> bool:
        return self.pause_event.is_set()


def needs_confirmation(action: dict, target_name: str = "") -> str | None:
    """Return a reason if this action should be confirmed by the user."""
    if action.get("confirm"):
        return action.get("reason") or "the model marked this action as risky"
    if action.get("type") == "key" and str(action.get("keys", "")).lower().replace(" ", "") in RISKY_KEYS:
        return f"key combo {action['keys']}"
    if action.get("type") in ("click", "key", "type") and target_name and RISKY_WORDS.search(target_name):
        return f'it targets "{target_name}"'
    return None
