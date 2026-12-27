"""Speech-to-text shared by the desktop app and the server: Whisper on the CPU,
phrase-by-phrase dictation while someone is still talking, wake and stop phrases."""

from __future__ import annotations

import queue
import re
import threading
import time

# Helps Whisper spell app names and command words correctly.
COMMAND_HINT = ("AirHail, open Notepad. Click the Send button. Open Chrome and search for weather. "
                "Type hello world. Scroll down. Close this window.")


class VoiceUnavailable(RuntimeError):
    pass


# Wake phrase for always-listening mode: "AirHail, open notepad", "Hey AirHail ...".
# Whisper spells the name a few ways, so be forgiving.
WAKE_RE = re.compile(r"^\W*(?:(?:hey|hi|ok|okay)\W+)?(?:air|ayr|aire|ear|hair|err)\W?\s*(?:hail|hale|hell|heil)s?\b[\s,.:;!?-]*",
                     re.IGNORECASE)
# Saying one of these ends hands-free listening until the talk shortcut is pressed.
STOP_PHRASES = {"stop listening", "go to sleep", "that's all", "that is all", "nothing",
                "never mind", "nevermind", "no thanks", "no thank you", "stop",
                "goodbye", "bye"}


def split_wake(text: str) -> tuple[bool, str]:
    """(said the wake phrase?, the rest of the sentence)."""
    m = WAKE_RE.match(text or "")
    if not m:
        return False, (text or "").strip()
    return True, text[m.end():].strip()


def is_stop_phrase(text: str) -> bool:
    return re.sub(r"[^a-z' ]", "", (text or "").lower()).strip() in STOP_PHRASES


class Heard(str):
    """Text from speech, with how sure the model was: the average log probability of a word
    piece, so 0 is certain and -1 is a guess. None if the model doesn't say."""
    confidence: float | None = None

    @classmethod
    def of(cls, text: str, confidence: float | None) -> "Heard":
        h = cls(text)
        h.confidence = confidence
        return h


class SpeechDetector:
    """Tells speech from other sound with the small Silero network that comes with
    faster-whisper (about 0.2 ms per frame). Unlike a loudness limit it needs no quiet moment
    first, so people can talk the instant they press the button."""

    FRAME = 512                 # samples at 16 kHz (32 ms)
    START, STAY = 0.5, 0.3      # it takes more to begin speech than to continue it

    def __init__(self):
        import numpy as np
        from faster_whisper.vad import get_vad_model
        self._run = get_vad_model().session.run
        self._h = self._c = np.zeros((1, 1, 128), np.float32)
        self._before = np.zeros(64, np.float32)
        self.talking = False

    def __call__(self, frame) -> bool:
        import numpy as np
        out, self._h, self._c = self._run(None, {
            "input": np.concatenate([self._before, frame])[None].astype(np.float32),
            "h": self._h, "c": self._c})
        self._before = frame[-64:]
        self.talking = float(np.ravel(out)[0]) > (self.STAY if self.talking else self.START)
        return self.talking


class Dictation:
    """Transcribes while you talk: each phrase that ends in a short pause is turned
    into text in the background, so when you stop only the last phrase is left, and
    even that one starts 0.3 s into the silence instead of after the 0.8 s cutoff.

    Works on the recorder's 30 ms blocks. Phrases are cut in the middle of pauses,
    never inside words. Each phrase gets the previous text as context.

    whole=True: each time, transcribe everything said so far instead of only the new phrase.
    Whisper hears a sentence better than its pieces, and takes as long for 2 s as for 25."""

    BLOCK = 480                 # samples per recorder block (30 ms at 16 kHz)
    PAUSE_BLOCKS = 10           # 0.3 s of quiet ends a phrase
    MIN_VOICED = 8              # shorter blips (a click, a breath) join the next phrase
    PAD = 7                     # keep ~0.2 s of quiet around each phrase
    LONGEST = 780               # blocks (~25 s): Whisper can't take more than 30 s at once

    def __init__(self, transcriber, hint: str | None = None, whole: bool = False):
        self.whole = whole
        self._from = None         # whole: first block of the part being redone
        self._part = 0            # whole: which part that is
        self.t = transcriber
        self.hint = hint          # vocabulary to help spelling; None = the default hint
        self._jobs: queue.Queue = queue.Queue()
        self._texts: dict[int, str] = {}
        self._submitted = 0       # phrases queued
        self._done = 0
        self._start = None        # first block of the current phrase (None = no voice yet)
        self._last_voice = -1
        self._voiced = 0
        self._scanned = 0
        self.error: Exception | None = None
        self.phrases = 0
        self.finished_at: float | None = None   # when the last phrase was done
        self._worker = threading.Thread(target=self._work, daemon=True)
        self._worker.start()

    def update(self, chunks, rms_values, threshold, final: bool = False) -> None:
        n = len(rms_values)
        for i in range(self._scanned, n):
            if rms_values[i] > threshold:
                if self._start is None:
                    self._start = i
                self._last_voice = i
                self._voiced += 1
            elif self._start is not None and i - self._last_voice >= self.PAUSE_BLOCKS \
                    and self._voiced >= self.MIN_VOICED:
                self._submit(chunks, self._start, self._last_voice)
        self._scanned = n
        if final and self._start is not None and self._voiced >= 1:
            self._submit(chunks, self._start, self._last_voice, tail=11)

    def _submit(self, chunks, first: int, last: int, tail: int | None = None) -> None:
        import numpy as np
        part = self._submitted
        if self.whole:
            if self._from is None or last - self._from > self.LONGEST:
                self._from = first
                self._part += 1
            first, part = self._from, self._part
        a = max(0, first - self.PAD)
        b = min(len(chunks), last + 1 + (tail or self.PAD))
        if b <= a:
            self._start, self._voiced = None, 0
            return
        self._jobs.put((part, np.concatenate(chunks[a:b])))
        self._submitted += 1
        self._start, self._voiced = None, 0

    def _work(self) -> None:
        context = ""
        part = None
        while True:
            job = self._jobs.get()
            if job is None:
                return
            idx, audio = job
            if self.whole:
                if idx != part and part is not None:
                    context = " ".join(self._texts[i] for i in sorted(self._texts))[-200:]
                part = idx
                newer = self._jobs.queue[0] if self._jobs.queue else None
                if newer is not None and newer[0] == idx:
                    self._done += 1               # it has all of this and more
                    continue
            try:
                text = (self.t.transcribe(audio, context=context, hint=self.hint)
                        if self.hint is not None else self.t.transcribe(audio, context=context))
            except Exception as e:
                self.error, text = e, ""
            self._texts[idx] = text
            self._done += 1
            if text and not self.whole:
                context = (context + " " + text).strip()[-200:]
            self.finished_at = time.monotonic()

    def partial(self) -> str:
        """Text of the phrases finished so far (for showing progress)."""
        texts = dict(self._texts)
        return " ".join(texts[i] for i in sorted(texts) if texts[i]).strip()

    @property
    def complete(self) -> bool:
        """Everything said was transcribed."""
        return self.error is None and self._done >= self._submitted

    @property
    def confidence(self) -> float | None:
        """Of the least certain part."""
        known = [c for t in self._texts.values() if (c := getattr(t, "confidence", None)) is not None]
        return min(known) if known else None

    def finish(self, timeout: float = 30.0) -> str:
        """Wait for the phrases still being transcribed and return the whole text."""
        end = time.monotonic() + timeout
        while self._done < self._submitted and time.monotonic() < end:
            time.sleep(0.01)
        self._jobs.put(None)
        self.phrases = self._submitted
        if self.error and not any(self._texts.values()):
            raise VoiceUnavailable(f"Speech-to-text failed: {self.error}")
        return " ".join(self._texts[i] for i in sorted(self._texts) if self._texts[i]).strip()


class Transcriber:
    """Loads Whisper in the background so it's ready by the time you speak."""

    """Settings chosen by benchmark on a 12-thread laptop CPU (short commands):
    base + fixed language + all cores + no extra VAD pass  ~0.9 s
    base with auto language detection (old settings)       ~3.4 s
    base.en / tiny.en were no faster here and misheard Indian place names."""

    def __init__(self, model_size: str = "base", language: str | None = "en",
                 workers: int = 1, device: str = "cpu", beam: int = 1):
        """workers: how many clips may be transcribed at the same time (a server uses
        several; for one person, one worker with all cores is as fast)."""
        self.workers = max(1, workers)
        self.device, self.beam = device, beam
        self.waiting = 0          # clips queued or being transcribed
        self._count = threading.Lock()
        self.model_size = model_size
        self.language = None if language in (None, "", "auto") else language
        self.model = None
        self.error: Exception | None = None
        self.ready = threading.Event()
        self._slots = threading.Semaphore(self.workers)
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        try:
            import os

            import numpy as np
            from faster_whisper import WhisperModel
            self.model = WhisperModel(self.model_size, device=self.device,
                                      compute_type="int8" if self.device == "cpu" else "default",
                                      cpu_threads=max(2, (os.cpu_count() or 4) // self.workers),
                                      num_workers=self.workers)
            # Warm-up run so the first real command isn't slower than the rest.
            list(self.model.transcribe(np.zeros(16000, dtype=np.float32), beam_size=1,
                                       language=self.language or "en")[0])
        except Exception as e:
            self.error = e
        finally:
            self.ready.set()

    def transcribe(self, audio, context: str = "", hint: str | None = None) -> str:
        """context: what was said just before (earlier phrases), for better guesses.
        hint: words the speaker is likely to use (an app's screen names); default is
        the desktop command hint."""
        self.ready.wait()
        if self.error:
            raise VoiceUnavailable(f"Speech model failed to load: {self.error}")
        with self._count:
            self.waiting += 1
        try:
            return self._transcribe(audio, context, hint)
        finally:
            with self._count:
                self.waiting -= 1

    @property
    def overloaded(self) -> bool:
        """More clips are waiting than can be done in a few seconds."""
        return self.waiting >= self.workers * 4

    def _transcribe(self, audio, context: str, hint: str | None) -> str:
        with self._slots:
            # On unclear sound Whisper can repeat itself for half a minute, and then try again
            # five times. Nobody says more than 7 word pieces a second, so stop there.
            most = int(12 + len(audio) / 16000 * 7)
            segments, _ = self.model.transcribe(
                audio, language=self.language, beam_size=self.beam, vad_filter=False,
                without_timestamps=True, condition_on_previous_text=False,
                temperature=0.0, max_new_tokens=most,
                initial_prompt=((COMMAND_HINT if hint is None else hint) + " " + context).strip()
                or None)
            segments = list(segments)
        if any(s.compression_ratio > 2.4 for s in segments):
            return Heard.of("", None)                    # "the the the the": not speech
        return Heard.of(" ".join(s.text.strip() for s in segments).strip(),
                        min((s.avg_logprob for s in segments), default=None))


GREETINGS = {"hey", "hay", "hi", "ok", "okay", "hello"}
LIKE_HEY = {"he", "hei", "eh", "ay"}             # how "hey" is misheard; counts before an exact name
# How spoken letters are written when they aren't recognised as letters: "he or X" for "hey RX".
LETTERS = {"or": "r", "are": "r", "our": "r", "ar": "r", "ex": "x", "see": "c", "sea": "c", "bee": "b",
           "be": "b", "tea": "t", "tee": "t", "pee": "p", "jay": "j", "kay": "k", "el": "l", "em": "m",
           "en": "n", "es": "s", "gee": "g", "dee": "d", "why": "y", "vee": "v", "ef": "f", "cue": "q"}


def wake_matcher(names: list[str]):
    """For apps with their own wake words ("Acme", "Hey RX"): returns a function
    text -> (does it start with one?, the rest), or None if there are no usable names.

    A name may be spelled a little differently, but short ones ("RX") must be right, or every
    second sentence would count. "Hey" may be left out only if the name was given without it."""
    import difflib
    wanted = []
    for name in names:
        words = re.findall(r"\w+", str(name).lower())
        greeting = len(words) > 1 and words[0] in GREETINGS
        core = "".join(words[greeting:])
        if len(core) >= 2 and core not in GREETINGS:
            wanted.append((greeting, len(words) - greeting, core))
    if not wanted:
        return None

    def split(text: str) -> tuple[bool, str]:
        words = list(re.finditer(r"[\w']+", text or ""))
        lows = [m.group(0).lower() for m in words]
        alike = len(lows) > 1 and lows[0] in LIKE_HEY
        greeted = alike or lows[:1] and lows[0] in GREETINGS
        start = 1 if greeted else 0
        best = (0.0, 0)
        for greeting, n, core in wanted:
            if greeting and not greeted:
                continue
            letters = greeted and len(core) <= 4 and not re.search(r"[aeiou\W]", core) and core.isascii()
            for take in {n, n + 1, max(1, n - 1), len(core) if letters else n}:          # "Acme Books" heard as "acmebooks"
                if start + take > len(words):
                    continue
                said = "".join(lows[start:start + take])
                if letters and "".join(LETTERS.get(w, w) for w in lows[start:start + take]) == core:
                    said = core
                if said.endswith("'s") and said != core:    # "Acme's bill is late": about, not to
                    continue
                ratio = difflib.SequenceMatcher(None, said, core).ratio()
                if ratio == 1 or len(core) > 3 and ratio >= 0.75 and not alike:
                    best = max(best, (ratio, take))
        if best[0]:
            rest = text[words[start + best[1] - 1].end():]
            return True, rest.lstrip(" ,.:;!?-").strip()
        return False, (text or "").strip()

    return split
