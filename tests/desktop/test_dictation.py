"""Transcribing while you talk, and streaming audio while recording (no microphone)."""

import threading
import time

import numpy as np

from airhail import voice
from airhail.voice import Dictation, Recorder

RATE, BLOCK = 16000, 480


class FakeTranscriber:
    def __init__(self, delay=0.05):
        self.calls = []          # (seconds of audio, context)
        self.delay = delay

    def transcribe(self, audio, context=""):
        time.sleep(self.delay)
        self.calls.append((round(len(audio) / RATE, 2), context))
        return f"phrase{len(self.calls)}"


def blocks(pattern):
    """'v' = voiced 30 ms block, '.' = quiet block."""
    out = []
    for ch in pattern:
        level = 0.2 if ch == "v" else 0.001
        out.append(np.full(BLOCK, level, np.float32))
    return out


def feed(d, pattern, final=True):
    chunks = blocks(pattern)
    rms = [float(np.sqrt(np.mean(c * c))) for c in chunks]
    for n in range(1, len(chunks) + 1):        # grows like a live recording
        d.update(chunks[:n], rms[:n], 0.012)
    d.update(chunks, rms, 0.012, final=final)


def test_phrases_are_sent_at_pauses_with_context():
    t = FakeTranscriber()
    d = Dictation(t)
    feed(d, "...." + "v" * 20 + "." * 12 + "v" * 15 + "." * 5)
    assert d.finish() == "phrase1 phrase2"
    assert d.phrases == 2
    assert t.calls[0][1] == ""                 # first phrase: no context
    assert t.calls[1][1] == "phrase1"          # second phrase knows the first


def test_first_phrase_is_transcribed_while_still_talking():
    t = FakeTranscriber()
    d = Dictation(t)
    pattern = "v" * 20 + "." * 11 + "v" * 40
    feed(d, pattern, final=False)                          # still talking
    time.sleep(0.2)
    assert d.partial() == "phrase1"
    chunks = blocks(pattern)
    d.update(chunks, [float(np.sqrt(np.mean(c * c))) for c in chunks], 0.012, final=True)
    assert d.finish() == "phrase1 phrase2"


def test_short_blip_joins_the_next_phrase():
    t = FakeTranscriber()
    d = Dictation(t)
    feed(d, "vvv" + "." * 12 + "v" * 20 + "...")           # a click, then words
    d.finish()
    assert d.phrases == 1
    assert t.calls[0][0] > 1.0                              # blip + pause + words together


def test_recorder_streams_and_dictates_with_a_fake_microphone():
    """The real Recorder.record loop, fed by a fake sounddevice in real time."""
    speech = np.concatenate([np.zeros(int(0.4 * RATE)),          # noise measurement
                             0.2 * np.sin(np.arange(int(0.7 * RATE)) / 5),   # phrase 1
                             np.zeros(int(0.45 * RATE)),          # short pause
                             0.2 * np.sin(np.arange(int(0.6 * RATE)) / 5),   # phrase 2
                             np.zeros(int(2.0 * RATE))]).astype(np.float32)

    class FakeStream:
        def __init__(self, samplerate, channels, dtype, blocksize, callback):
            self.cb, self.stop_flag = callback, threading.Event()

        def __enter__(self):
            def run():
                for i in range(0, len(speech) - BLOCK, BLOCK):
                    if self.stop_flag.is_set():
                        return
                    self.cb(speech[i:i + BLOCK].reshape(-1, 1), BLOCK, None, None)
                    time.sleep(BLOCK / RATE)
            threading.Thread(target=run, daemon=True).start()
            return self

        def __exit__(self, *a):
            self.stop_flag.set()

    rec = Recorder.__new__(Recorder)
    rec.np, rec.sd = np, type("SD", (), {"InputStream": FakeStream})
    rec.silence_after_speech, rec.no_speech_timeout, rec.max_seconds = 0.8, 8.0, 30.0
    rec.level, rec._stop, rec.recording = 0.0, threading.Event(), False

    t = FakeTranscriber()
    d = Dictation(t)
    streamed = []
    audio, reason = rec.record(dictation=d, on_audio=streamed.append)
    assert reason == "silence"
    assert d.finish() == "phrase1 phrase2"
    total = sum(len(s) for s in streamed) / RATE
    assert total > 2.0                          # the audio went out while recording
    assert len(streamed) > 15                   # in many small pieces, not at the end
    assert audio is not None and len(audio) / RATE < 2.6   # trimmed result still returned


def test_change_detection_ignores_airhail_boxes():
    from PIL import Image
    from airhail.stream import ScreenStream
    s = ScreenStream.__new__(ScreenStream)
    s.ignore = lambda: [(800, 400, 1040, 480)]              # a status box, screen px
    thumb = Image.new("L", (240, 135), 200)                 # 1920x1080 / 8
    s._mask(thumb, {"left": 0, "top": 0})
    assert thumb.getpixel((110, 55)) == 0                   # inside the box: masked
    assert thumb.getpixel((10, 10)) == 200                  # elsewhere untouched
    s.ignore = lambda: [(-5000, -5000, -4000, -4000)]       # on another monitor
    s._mask(thumb, {"left": 0, "top": 0})                   # no error, nothing drawn
