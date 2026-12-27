"""Voice: local speech-to-text (faster-whisper), mic level meter, beeps and spoken replies.

Nothing here sends audio anywhere: speech is turned into text on this PC.
"""

from __future__ import annotations

import importlib
import importlib.util
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

VOICE_MODULES = {"numpy": "numpy", "sounddevice": "sounddevice",
                 "faster_whisper": "faster-whisper", "pyttsx3": "pyttsx3"}
REQUIREMENTS = Path(__file__).resolve().parent.parent / "requirements-voice.txt"

# Speech-to-text and phrase handling are shared with the server (airhail_core).
from airhail_core.stt import (COMMAND_HINT, STOP_PHRASES, WAKE_RE, Dictation,  # noqa: E402,F401
                                Transcriber, VoiceUnavailable, is_stop_phrase, split_wake)

def missing_voice_packages() -> list[str]:
    return [pkg for mod, pkg in VOICE_MODULES.items() if importlib.util.find_spec(mod) is None]


def ensure_voice_packages(ask=input) -> None:
    """Offer to install the voice extras instead of just failing."""
    missing = missing_voice_packages()
    if not missing:
        return
    print(f"Voice mode needs a few extra packages: {', '.join(missing)}")
    print("(local speech recognition; about 300 MB including the speech model on first use)")
    answer = ask("Install them now? [Y/n] ").strip().lower()
    if answer not in ("", "y", "yes"):
        raise VoiceUnavailable(f"Skipped. You can install later with:\n"
                               f"  {sys.executable} -m pip install -r {REQUIREMENTS}")
    print("Installing... this can take a minute.\n")
    result = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(REQUIREMENTS)])
    importlib.invalidate_caches()
    if result.returncode != 0 or missing_voice_packages():
        raise VoiceUnavailable("Installing the voice packages failed; see the messages above.")
    print("\nVoice packages installed.\n")


# -- feedback sounds ----------------------------------------------------------
def beep(kind: str) -> None:
    """Short non-blocking beeps: start / stop / error."""
    tones = {"start": [(880, 90), (1175, 110)], "stop": [(1175, 90), (784, 110)],
             "error": [(330, 250)]}.get(kind, [])

    def play():
        try:
            import winsound
            for freq, ms in tones:
                winsound.Beep(freq, ms)
        except Exception:
            pass

    threading.Thread(target=play, daemon=True).start()


# -- recording ------------------------------------------------------------------
class Recorder:
    """Records until you stop talking (silence), or until stop() is called."""

    RATE = 16000

    def __init__(self, silence_after_speech: float = 0.8, no_speech_timeout: float = 8.0,
                 max_seconds: float = 30.0):
        import numpy as np
        import sounddevice as sd
        self.np, self.sd = np, sd
        self.silence_after_speech = silence_after_speech
        self.no_speech_timeout = no_speech_timeout
        self.max_seconds = max_seconds
        self.level = 0.0          # 0..1, for meters
        self._stop = threading.Event()
        self.recording = False
        try:
            sd.query_devices(kind="input")
        except Exception as e:
            raise VoiceUnavailable(f"No microphone found ({e}).") from e

    def stop(self) -> None:
        self._stop.set()

    def record(self, on_tick=None, dictation=None, on_audio=None,
               no_speech_timeout: float | None = None):
        """Returns (audio, reason). on_tick(level, seconds, heard_speech) runs ~12x/second.
        no_speech_timeout: give up after this long without speech (default: the
        recorder's own setting).
        dictation: a Dictation that transcribes finished phrases while you talk.
        on_audio(samples): gets the new audio every ~80 ms while recording (live mode)."""
        np = self.np
        chunks: list = []
        rms_values: list[float] = []

        def callback(indata, frames, t, status):
            block = indata[:, 0].copy()
            chunks.append(block)
            rms_values.append(float(np.sqrt(np.mean(block * block)) + 1e-9))

        self._stop.clear()
        self.recording = True
        start = time.monotonic()
        heard_speech = False
        last_voice = start
        reason = "silence"
        try:
            with self.sd.InputStream(samplerate=self.RATE, channels=1, dtype="float32",
                                     blocksize=480, callback=callback):
                time.sleep(0.25)  # measure background noise for a moment
                noise = float(np.median(rms_values)) if rms_values else 0.003
                # Someone may be talking already. A room is steady; speech has quieter moments.
                quietest = min(rms_values, default=noise)
                threshold = max(min(noise * 3.0, max(quietest * 3.0, 0.03)), 0.012)
                seen = 0
                sent = 0
                while True:
                    time.sleep(0.08)
                    now = time.monotonic()
                    recent = rms_values[seen:]
                    seen = len(rms_values)
                    if dictation is not None:
                        dictation.update(chunks, rms_values, threshold)
                    if on_audio is not None and len(chunks) > sent:
                        upto = len(chunks)
                        try:
                            on_audio(np.concatenate(chunks[sent:upto]))
                        except Exception:
                            pass
                        sent = upto
                    peak = max(recent) if recent else 0.0
                    self.level = min(1.0, peak / max(threshold * 4, 0.05))
                    if peak > threshold:
                        heard_speech = True
                        last_voice = now
                    if on_tick:
                        on_tick(self.level, now - start, heard_speech)
                    if self._stop.is_set():
                        reason = "stopped"
                        break
                    if heard_speech and now - last_voice > self.silence_after_speech:
                        reason = "silence"
                        break
                    if not heard_speech and now - start > (no_speech_timeout or
                                                           self.no_speech_timeout):
                        reason = "no_speech"
                        break
                    if now - start > self.max_seconds:
                        reason = "max_length"
                        break
        except Exception as e:
            raise VoiceUnavailable(f"Microphone error: {e}") from e
        finally:
            self.recording = False
            self.level = 0.0
        if dictation is not None:
            dictation.update(chunks, rms_values, threshold, final=heard_speech)
        if not chunks or not heard_speech:
            return None, "no_speech"
        # Trim the silence before and after the words: shorter audio transcribes faster.
        voiced = [i for i, r in enumerate(rms_values) if r > threshold]
        first = max(0, voiced[0] - 10)                  # keep ~0.3 s before
        last = min(len(chunks), voiced[-1] + 11)        # and ~0.3 s after
        return np.concatenate(chunks[first:last]), reason






def _pump_messages() -> None:
    """Handle any waiting window messages for the current thread."""
    try:
        import ctypes
        import ctypes.wintypes
        user32 = ctypes.windll.user32
        msg = ctypes.wintypes.MSG()
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):   # PM_REMOVE
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    except Exception:
        pass


class Speaker:
    """Speaks replies with the built-in Windows voice, on its own thread."""

    def __init__(self):
        self._q: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._pending = 0              # replies queued or being spoken
        self._quiet_since = 0.0
        self.available = importlib.util.find_spec("pyttsx3") is not None
        if self.available:
            threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pass
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.setProperty("rate", 185)
        except Exception:
            self.available = False
            return
        while True:
            text = self._next_text()
            try:
                engine.say(text[:300])
                engine.runAndWait()
            except Exception:
                pass
            finally:
                with self._lock:
                    self._pending -= 1
                    self._quiet_since = time.monotonic()

    def _next_text(self) -> str:
        """Wait for the next reply while keeping this thread's window messages moving.
        The speech engine owns a hidden window on this thread; if nothing handles its
        messages, Windows accessibility calls that list windows (used to read the
        screen) wait 10-30 s for it to answer."""
        while True:
            try:
                return self._q.get(timeout=0.05)
            except queue.Empty:
                _pump_messages()

    def say(self, text: str) -> None:
        if self.available and text:
            with self._lock:
                self._pending += 1
            self._q.put(text)

    def wait_quiet(self, timeout: float = 20.0, after: float = 0.3) -> None:
        """Wait until it has finished speaking (plus a moment for the room to go
        quiet), so the microphone doesn't hear AirHail's own reply as a command."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self._lock:
                busy, since = self._pending > 0, self._quiet_since
            if not busy and time.monotonic() - since >= after:
                return
            time.sleep(0.05)
