"""Speech from the browser, turned into text while the person is still talking.

The SDK streams 16 kHz mono 16-bit PCM. Each 32 ms block is checked for speech; phrases that
end in a short pause are transcribed in the background (airhail_core.stt.Dictation),
and the request ends after a second of quiet, so the text is usually ready by then.
"""

from __future__ import annotations

import queue
import time

import numpy as np

from airhail_core.stt import Dictation, Heard, SpeechDetector, VoiceUnavailable

RATE = 16000
BLOCK = SpeechDetector.FRAME    # 32 ms
VOICED = 3                      # blocks of speech before it counts: a click is shorter


class Utterance:
    """One spoken request (or, in wake-word mode, one sentence)."""

    def __init__(self, transcriber, hint: str | None, silence_after: float = 1.0,
                 no_speech_timeout: float = 8.0, max_seconds: float = 30.0,
                 threshold: float | None = None):
        self.dictation = Dictation(transcriber, hint=hint, whole=True)
        if getattr(transcriber, "whole_only", False):
            self.dictation.PAUSE_BLOCKS = 16            # 0.5 s: fewer clips, each costs something
        try:
            self.detect = SpeechDetector()
        except Exception:                   # not installed: go by loudness
            self.detect = None
        self.voice: list[float] = []        # 1 for blocks with speech in them, 0 for others
        self.chunks: list[np.ndarray] = []
        self.rms: list[float] = []
        self._pending = b""
        self.threshold = threshold          # None: listen to the room first
        self.heard = False
        self.last_voice = 0
        self.silence_blocks = int(silence_after * RATE / BLOCK)
        self.no_speech_blocks = int(no_speech_timeout * RATE / BLOCK)
        self.max_blocks = int(max_seconds * RATE / BLOCK)
        self.started = time.perf_counter()
        self.ended_at: float | None = None
        self.level = 0.0
        self._shown = ""

    def feed(self, data: bytes) -> str | None:
        """Add audio. Returns 'end' (speech then silence), 'no_speech', 'max', or None."""
        data = self._pending + data
        usable = len(data) // (BLOCK * 2) * (BLOCK * 2)
        self._pending = data[usable:]
        if not usable:
            return None
        samples = np.frombuffer(data[:usable], dtype="<i2").astype(np.float32) / 32768.0
        for block in samples.reshape(-1, BLOCK):
            self.chunks.append(block)
            self.rms.append(float(np.sqrt(np.mean(block * block)) + 1e-9))
        if self.detect is None and self.threshold is None:
            if len(self.rms) < 8:              # ~0.25 s to hear the room
                return None
            # Someone may be talking already, so never expect a loud room.
            self.threshold = min(0.03, max(float(np.median(self.rms[:8])) * 3.0, 0.012))
        for i in range(len(self.voice), len(self.rms)):
            speech = self.detect(self.chunks[i]) if self.detect else self.rms[i] > self.threshold
            self.voice.append(1.0 if speech else 0.0)
            if speech:
                self.last_voice = i
                self.heard = self.heard or sum(self.voice[-VOICED:]) >= VOICED
        peak = max(self.rms[-(len(samples) // BLOCK):])
        self.level = min(1.0, peak / 0.05)
        self.dictation.update(self.chunks, self.voice, 0.5)
        n = len(self.rms)
        if self.heard and n - 1 - self.last_voice >= self.silence_blocks:
            return "end"
        if not self.heard and n >= self.no_speech_blocks:
            return "no_speech"
        if n >= self.max_blocks:
            return "max"
        return None

    def room(self) -> float | None:
        """The level that counts as speech, judged by the last second of quiet."""
        return max(float(np.median(self.rms[-33:])) * 3.0, 0.012) if len(self.rms) >= 33 else None

    def partial(self) -> str | None:
        """New text so far, if it changed since the last call."""
        text = self.dictation.partial()
        if text and text != self._shown:
            self._shown = text
            return text
        return None

    def finish(self) -> str:
        """Transcribe what's left and return the whole text (blocks; run in a thread)."""
        self.ended_at = time.perf_counter()
        self.dictation.update(self.chunks, self.voice, 0.5, final=self.heard)
        if not self.heard:
            self.close()
            return ""
        text = self.dictation.finish()
        if not self.dictation.complete:
            # Half a sentence could be a different command: don't act on it.
            raise VoiceUnavailable(f"part of it is missing: {self.dictation.error or 'too slow'}")
        return Heard.of(text, self.dictation.confidence)

    def said(self) -> np.ndarray:
        """The sound from the first word to the last."""
        spoken = [i for i, v in enumerate(self.voice) if v]
        if not spoken:
            return np.zeros(0, np.float32)
        return np.concatenate(self.chunks[max(0, spoken[0] - 10):spoken[-1] + 11])

    def close(self) -> None:
        """Throw this utterance away (stops its background worker)."""
        jobs = self.dictation._jobs
        while not jobs.empty():
            try:
                jobs.get_nowait()
            except queue.Empty:
                break
        jobs.put(None)


def vocabulary_hint(manifest: dict, limit: int = 600) -> str:
    """The app's own words, so Whisper spells screen, status and product names right. It keeps
    about 150 words, so names come last and are the first to be cut."""
    titles, choices = [], []
    for kind in ("screens", "queries", "actions", "tasks"):
        for item in manifest.get(kind, []):
            titles.append(item["title"])
            for spec in item["params"].values():
                choices += [str(c) for c in spec.get("enum") or [] if len(str(c)) > 2]
    def some(words, size):
        out = ""
        for w in dict.fromkeys(words):
            if len(out) + len(w) + 2 > size:
                break
            out += (", " if out else "") + w
        return out
    parts = [manifest["app"]["name"] + ".", some(titles, limit // 2) + ".", some(choices, limit // 5) + ".",
             "Open it for last month. Who owes the most? What were the totals this week?"]
    text = " ".join(p for p in parts if p != ".")
    names = some(manifest.get("vocabulary") or [], limit - len(text) - 2)
    return (names + ". " if names else "") + text
