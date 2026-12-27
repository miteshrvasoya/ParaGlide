"""One reader for the console plus the global talk hotkey.

All typed lines and hotkey presses arrive in a single queue, so the idle prompt,
the "Allow?" questions and push-to-talk never fight over the keyboard.
"""

from __future__ import annotations

import queue
import sys
import threading
import time

TALK = "__talk__"   # hotkey or empty Enter: start (or stop) talking
EOF = "__eof__"
ANSWER = "__answer__:"   # prefix of answers fed in by overlay buttons


class Console:
    def __init__(self, voice: bool, hotkey: str | None = None, stdin: bool = True,
                 on_hotkey=None):
        """stdin=False: no console (tray mode); commands arrive through put().
        on_hotkey: what the shortcut does instead of talking (e.g. open a text box)."""
        self.voice = voice
        self._q: queue.Queue = queue.Queue()
        self.recorder = None  # set while voice mode is on; lets Enter/hotkey stop a recording
        self._hotkey = None
        self.hotkey_ok = False
        if stdin:
            threading.Thread(target=self._read_stdin, daemon=True).start()
        if hotkey and (voice or on_hotkey):
            from .hotkey import GlobalHotkey, HotkeyError
            try:
                self._hotkey = GlobalHotkey(hotkey, self._talk_pressed if voice else on_hotkey)
                self._hotkey.start()
                self.hotkey_ok = True
            except HotkeyError as e:
                self._hotkey = None
                print(f"(Talk shortcut unavailable: {e}. Use Enter, or pick another "
                      f"with --hotkey or AIRHAIL_HOTKEY in .env)")

    def _read_stdin(self) -> None:
        while True:
            try:
                line = sys.stdin.readline()
            except Exception:
                line = ""
            if line == "":
                self._q.put(EOF)
                return
            line = line.rstrip("\r\n")
            if self.voice and not line.strip():
                self._talk_pressed()
            else:
                self._q.put(line)

    def _talk_pressed(self) -> None:
        rec = self.recorder
        if rec is not None and rec.recording:
            rec.stop()          # second press ends the recording early
        else:
            self._q.put(TALK)

    def next(self, prompt: str = "") -> str:
        """Next line or TALK event. Prints the prompt first."""
        if prompt:
            print(prompt, end="", flush=True)
        while True:
            item = self._q.get()
            if not item.startswith(ANSWER):   # a late button click from an old question
                return item

    def ask(self, prompt: str, timeout: float | None = None, cancel=None) -> str | None:
        """A question answered by a typed line or by feed() (e.g. an overlay button).
        Talk presses are ignored. Returns None on timeout or when cancel() is true."""
        if prompt:
            print(prompt, end="", flush=True)
        end = time.monotonic() + timeout if timeout else None
        while True:
            if cancel is not None and cancel():
                return None
            wait = 0.2 if end is None else min(0.2, end - time.monotonic())
            if wait <= 0:
                return None
            try:
                item = self._q.get(timeout=wait)
            except queue.Empty:
                continue
            if item == TALK:
                continue
            if item == EOF:
                self._q.put(EOF)
                return ""
            return item

    def put(self, text: str) -> None:
        """A command from elsewhere (tray menu, text box)."""
        if text.strip():
            self._q.put(text)

    def talk(self) -> None:
        """Start (or end) talking, like pressing the shortcut."""
        self._talk_pressed()

    def quit(self) -> None:
        self._q.put(EOF)

    def feed(self, text: str) -> None:
        """Answer the current question from elsewhere (an overlay button)."""
        self._q.put(ANSWER + text)

    def drain(self) -> None:
        """Forget keys pressed while the agent was busy."""
        try:
            while True:
                item = self._q.get_nowait()
                if item == EOF:
                    self._q.put(EOF)
                    return
        except queue.Empty:
            pass

    def close(self) -> None:
        if self._hotkey:
            self._hotkey.stop()
