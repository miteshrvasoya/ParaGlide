"""Hands-free voice: wake phrase, stop phrases, and not hearing our own reply."""

import threading
import time

from airhail import voice


def test_wake_phrase_variants():
    assert voice.split_wake("AirHail, open notepad.") == (True, "open notepad.")
    assert voice.split_wake("Hey Airhail open chrome") == (True, "open chrome")
    assert voice.split_wake("Air hail. Search for shoes") == (True, "Search for shoes")
    assert voice.split_wake("Airhale, scroll down") == (True, "scroll down")
    assert voice.split_wake("okay airhail") == (True, "")


def test_ordinary_speech_is_not_a_command():
    assert voice.split_wake("I was telling him about lunch")[0] is False
    assert voice.split_wake("Airhailers are cool")[0] is False
    assert voice.split_wake("Open notepad") == (False, "Open notepad")


def test_stop_phrases():
    assert voice.is_stop_phrase("Stop listening.")
    assert voice.is_stop_phrase("Never mind!")
    assert not voice.is_stop_phrase("Stop the music")
    assert not voice.is_stop_phrase("Cancel")          # could mean a Cancel button


def test_wait_quiet_waits_for_the_spoken_reply():
    sp = voice.Speaker.__new__(voice.Speaker)       # no speech engine needed
    sp._lock = threading.Lock()
    sp._pending, sp._quiet_since = 1, 0.0

    def finish():
        time.sleep(0.3)
        with sp._lock:
            sp._pending, sp._quiet_since = 0, time.monotonic()
    threading.Thread(target=finish).start()
    t = time.perf_counter()
    sp.wait_quiet(timeout=5, after=0.2)
    assert 0.45 < time.perf_counter() - t < 2
