"""Hearing people right: from the first word, whole sentences, names, and doubts."""

import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_dashboard import numbers, reasons, server  # noqa: E402
from test_session import HELLO, MANIFEST, FakeTranscriber, connect, until  # noqa: E402

from airhail_core import protocol  # noqa: E402
from airhail_core.hearing import common_words, fix_names, names_of  # noqa: E402
from airhail_core.stt import Dictation, Heard, SpeechDetector  # noqa: E402
from airhail_server import cloud_speech  # noqa: E402
from airhail_server.app import create_app  # noqa: E402,F401
from airhail_server.config import Settings  # noqa: E402
from airhail_server.speech import BLOCK, Utterance, vocabulary_hint  # noqa: E402

NAMES = ["Ravi Sharma", "Ravi Shah", "Mehta Stores", "Apex Traders", "Krishna Agencies", "Om Stores"]


class Listener(FakeTranscriber):
    """Remembers what it was given to transcribe."""

    def __init__(self, text="ok", confidence=None, slow=0.0):
        super().__init__(text)
        self.clips, self.confidence, self.slow = [], confidence, slow

    def transcribe(self, audio, context="", hint=None):
        self.clips.append(len(audio))
        time.sleep(self.slow)
        return Heard.of(self.text, self.confidence)


def tone(seconds, level=0.3):
    n = int(seconds * 16000)
    return (np.sin(np.arange(n) / 5) * level * 32767).astype("<i2").tobytes()


def quiet(seconds):
    return bytes(int(seconds * 16000) * 2)


def feed(u, pcm):
    for i in range(0, len(pcm), 3200):
        if (status := u.feed(pcm[i:i + 3200])):
            return status
    return None


# -- when someone is talking -------------------------------------------------------
@pytest.fixture(scope="module")
def spoken(tmp_path_factory):
    """A real sentence, by a voice that comes with Windows."""
    if sys.platform != "win32":
        pytest.skip("uses the voices of Windows")
    file = tmp_path_factory.mktemp("voice") / "a.wav"
    done = subprocess.run(["powershell", "-NoProfile", "-Command",
                           "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis."
                           "SpeechSynthesizer; $f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo("
                           "16000, 'Sixteen', 'Mono'); $s.SetOutputToWaveFile($env:PG_WAV, $f); "
                           "$s.Speak('open purchase invoices from last month'); $s.Dispose()"],
                          env={**__import__("os").environ, "PG_WAV": str(file)}, capture_output=True)
    if done.returncode or not file.exists():
        pytest.skip("no Windows voice")
    with wave.open(str(file)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), "<i2")
    loud = np.where(np.abs(a) > 300)[0]
    return a[loud[0]:loud[-1]]


@pytest.mark.real_speech
def test_speech_from_the_very_first_moment_is_all_heard(spoken):
    ear = Listener()
    u = Utterance(ear, "")
    assert u.detect is not None
    assert feed(u, spoken.tobytes() + quiet(1.5)) == "end"
    assert u.finish() == "ok"
    assert ear.clips[-1] >= len(spoken) - 2 * BLOCK          # nothing cut off, at either end


@pytest.mark.real_speech
def test_quiet_speech_is_heard_and_a_noisy_room_is_not_speech(spoken):
    soft = Utterance(Listener(), "")
    assert feed(soft, (spoken // 12).astype("<i2").tobytes() + quiet(1.5)) == "end" and soft.heard
    noise = (np.random.default_rng(1).normal(size=16000 * 3) * 900).astype("<i2").tobytes()
    for sound in (noise, tone(3, 0.2)):
        u = Utterance(Listener(), "", no_speech_timeout=2)
        assert feed(u, sound) == "no_speech"
        u.close()


def test_without_the_detector_talking_right_away_still_works():
    ear = Listener()
    u = Utterance(ear, "")
    assert u.detect is None
    assert feed(u, tone(1.5) + quiet(1.5)) == "end"
    assert u.finish() == "ok" and ear.clips[-1] >= 1.4 * 16000


def test_a_click_is_not_speech():
    u = Utterance(Listener(), "", no_speech_timeout=1)
    assert feed(u, quiet(0.3) + tone(0.04) + quiet(1.5)) == "no_speech"
    u.close()


# -- whole sentences ---------------------------------------------------------------
def test_after_a_pause_the_whole_sentence_is_heard_again():
    ear = Listener("whole sentence")
    u = Utterance(ear, "")
    feed(u, tone(1) + quiet(0.5) + tone(1))
    time.sleep(0.1)
    assert feed(u, quiet(1.5)) == "end"
    assert u.finish() == "whole sentence"                    # once, not "whole sentence whole sentence"
    assert len(ear.clips) == 2 and ear.clips[1] > 2.4 * 16000


def test_a_busy_model_skips_to_the_latest():
    ear = Listener(slow=0.3)
    u = Utterance(ear, "")
    feed(u, (tone(0.6) + quiet(0.5)) * 6)
    assert feed(u, quiet(1.5)) == "end" and u.finish() == "ok"
    assert len(ear.clips) <= 3                               # not all six


def test_long_dictation_is_split_before_whispers_limit():
    ear = Listener("part")
    d = Dictation(ear, whole=True)
    block, chunks, voice = np.zeros(BLOCK, np.float32), [], []
    for _ in range(12):                                      # 12 x 3 s
        for said, n in ((1.0, 80), (0.0, 14)):
            chunks += [block] * n
            voice += [said] * n
            d.update(chunks, voice, 0.5)
    d.update(chunks, voice, 0.5, final=True)
    assert d.finish() == "part part" and max(ear.clips) < 30 * 16000


# -- names -------------------------------------------------------------------------
@pytest.mark.parametrize("heard, meant", [
    ("Show me sales invoices for Ravishama.", "Show me sales invoices for Ravi Sharma."),
    ("Show invoices from MetaStores since Monday.", "Show invoices from Mehta Stores since Monday."),
    ("Show invoices from Melta Stores since Monday.", "Show invoices from Mehta Stores since Monday."),
    ("Show overdue invoices of Krishna Agency", "Show overdue invoices of Krishna Agencies"),
    ("open invoices of ravi sharma", "open invoices of Ravi Sharma"),
    ("What were the totals ills last month?", "What were the Total sales last month?"),
    # and what must stay as it is
    ("Show invoices for Ravi Shah since Monday", "Show invoices for Ravi Shah since Monday"),
    ("Open the stores", "Open the stores"),
    ("Show sales invoices for last month", "Show sales invoices for last month"),
    ("Find invoice 4521", "Find invoice 4521"),
    ("Show invoices for Ravi", "Show invoices for Ravi"),
    ("Call Rahul Sharma", "Call Rahul Sharma"),
    ("", ""),
])
def test_names_are_put_right(heard, meant):
    m = protocol.normalize_manifest({**MANIFEST, "vocabulary": NAMES, "queries": [{"id": "s", "title": "Total sales"}]})
    assert fix_names(heard, names_of(m), common_words(m)) == (meant, True)


@pytest.mark.parametrize("heard, likely", [("invoices for Rave Shema", "invoices for Ravi Sharma"),
                                           ("invoices from Metro Stores", "invoices from Mehta Stores"),
                                           ("invoices for Ravi Shah Irma", "invoices for Ravi Sharma")])
def test_a_likely_name_is_asked_about_not_assumed(heard, likely):
    assert fix_names(heard, NAMES) == (likely, False)
    hello = {**HELLO, "manifest": {**MANIFEST, "vocabulary": NAMES}}
    for asks, kind, text in ((True, "unsure", likely), (False, "heard", heard)):
        with server(transcriber=Listener(heard, -0.05)) as c, connect(c) as ws:
            ws.send_json({**hello, "asks": asks})
            until(ws, "ready")
            assert speak(ws, kind)["text"] == text


def test_two_equally_likely_names_are_not_guessed():
    assert fix_names("call Anil Kumer", ["Anil Kumar", "Anil Kumor"]) == ("call Anil Kumer", True)


def test_many_names_are_quick():
    names = [f"{a}{b} {c}" for a in "BDGKLMNPRS" for b in ("aran", "ohit", "eena", "isha", "avin")
             for c in ("Traders", "Shah", "Patel", "Stores", "Iyer", "Nair", "Joshi", "Rao", "Desai", "Mart")]
    t = time.perf_counter()
    fix_names("show me the unpaid invoices from Rohid Traders and Meena Pattel since last month", names)
    assert len(names) == 500 and time.perf_counter() - t < 0.5


def test_the_hint_has_the_apps_words_and_stays_short():
    m = protocol.normalize_manifest({**MANIFEST, "vocabulary": [f"Customer Number {i}" for i in range(900)]})
    hint = vocabulary_hint(m)
    assert len(m["vocabulary"]) == 500 and len(hint) <= 600
    assert "unpaid" in hint and "Purchase invoices" in hint and hint.startswith("Customer Number 0")
    assert protocol.normalize_manifest({**MANIFEST, "vocabulary": "x"})["vocabulary"] == []


# -- doubts ------------------------------------------------------------------------
def speak(ws, kind):
    ws.send_json({"type": "audio_start"})
    until(ws, "listening")
    ws.send_bytes(tone(1) + quiet(1.5))
    return until(ws, kind)[0]


def test_unsure_asks_first_and_the_admin_sees_what_was_misheard():
    ear = Listener("open purchase invoices", confidence=-0.6)
    with server(transcriber=ear) as c:
        with connect(c) as ws:
            ws.send_json({**HELLO, "asks": True})
            until(ws, "ready")
            assert speak(ws, "unsure")["text"] == "open purchase invoices"
            ws.send_json({"type": "misheard"})
            ws.send_json({"type": "misheard"})               # counted once
            speak(ws, "unsure")
            ws.send_json({"type": "text", "text": "open purchase invoices", "voice": True})
            call = until(ws, "call")[0]
            ws.send_json({"type": "result", "id": call["id"], "ok": True})
            until(ws, "done")
        n = numbers(c)
        assert reasons(n) == {"misheard": 1}
        assert n["totals"]["worked"] == 1 and n["totals"]["voice"] == 2


@pytest.mark.parametrize("asks, confidence", [(True, -0.1), (True, None), (False, -0.9)])
def test_no_question_when_sure_or_when_the_page_cannot_ask(asks, confidence):
    with server(transcriber=Listener("make me a sandwich", confidence)) as c, connect(c) as ws:
        ws.send_json({**HELLO, "asks": asks})
        until(ws, "ready")
        assert speak(ws, "heard")["text"] == "make me a sandwich"


# -- Gemini, for those who choose it ------------------------------------------------
class Reply:
    def __init__(self, text="", status=200):
        self.text, self.status_code = text, status

    def raise_for_status(self):
        if self.status_code != 200:
            raise cloud_speech.requests.HTTPError(response=self)

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self.text}]}}]}


def test_gemini_speech_and_its_backup(monkeypatch):
    log, sent = [], []
    monkeypatch.setattr(cloud_speech, "REST", 0)
    g = cloud_speech.GeminiTranscriber("secret-key", "m", backup=Listener("local"), log=log.append)
    replies = [Reply(" open  customers "), Reply("[silence]"), Reply(status=429), Reply(status=429)]
    g.http.post = lambda url, **kw: (sent.append((url, kw)), replies.pop(0))[1]
    audio = np.zeros(16000, np.float32)
    assert [g.transcribe(audio, hint="Apex") for _ in range(4)] == ["open customers", "", "local", "local"]
    assert "secret-key" not in sent[0][0] and "Apex" in str(sent[0][1]["json"])
    assert len(log) == 1 and "429" in log[0] and "secret-key" not in log[0]


def test_a_model_over_its_limit_rests_while_the_next_one_works():
    asked = []
    g = cloud_speech.GeminiTranscriber("k", "best, second", backup=Listener("local"), log=lambda m: None)

    def post(url, **kw):
        model = url.split("/models/")[1].split(":")[0]
        asked.append(model)
        return Reply(status=429) if model == "best" else Reply("dashboard kholo")
    g.http.post = post
    audio = np.zeros(16000, np.float32)
    assert g.transcribe(audio) == g.transcribe(audio) == "dashboard kholo"
    assert asked == ["best", "second", "second"]                # the first isn't asked again at once
    g.rest_until["second"] = float("inf")
    assert g.transcribe(audio) == "local" and len(asked) == 3
    g.rest_until["best"] = 0
    g.transcribe(audio)
    assert asked[-1] == "best"


def test_always_listening_sends_only_what_was_meant_for_us():
    local, sent = Listener("we should have lunch"), []

    class Cloud(cloud_speech.GeminiTranscriber):
        def _ask(self, model, audio, hint, timeout=8):
            sent.append(len(audio))
            return "Acme, customers dikhao"
    with server(transcriber=Cloud("k", "m", backup=local, log=lambda m: None)) as c, connect(c) as ws:
        ws.send_json({**HELLO, "wake": ["Acme"]})
        until(ws, "ready")
        ws.send_json({"type": "audio_start", "wake": True})
        until(ws, "listening")
        ws.send_bytes(tone(1) + quiet(1.5))
        assert until(ws, "ignored")[0]["text"] == "we should have lunch" and sent == []
        local.text = "Acme, customers the cow"
        ws.send_bytes(tone(1) + quiet(1.5))
        assert until(ws, "heard")[0]["text"] == "customers dikhao" and len(sent) == 1


def test_a_command_the_small_model_left_out_is_not_lost():
    class Cloud(cloud_speech.GeminiTranscriber):
        def _ask(self, model, audio, hint, timeout=8):
            assert "Hey RX" in hint
            return "Hey RX, customers dikhao"
    with server(transcriber=Cloud("k", "m", backup=Listener("Hey RX."), log=lambda m: None)) as c, connect(c) as ws:
        ws.send_json({**HELLO, "wake": ["Hey RX"]})
        until(ws, "ready")
        ws.send_json({"type": "audio_start", "wake": True})
        ws.send_bytes(tone(0.8) + quiet(1.5))            # too short to be more than the wake word
        assert until(ws, "heard")[0]["wake_only"]
        ws.send_bytes(tone(3) + quiet(1.5))
        assert until(ws, "heard")[0]["text"] == "customers dikhao"


@pytest.mark.parametrize("wake", [[], ["Hey"], "Hey RX", None])
def test_without_a_usable_wake_word_nothing_listens(wake):
    with server(transcriber=Listener("open customers")) as c, connect(c) as ws:
        ws.send_json({**HELLO, "wake": wake})
        until(ws, "ready")
        ws.send_json({"type": "audio_start", "wake": True})
        assert until(ws, "error")[0]["code"] == "no_wake"


def test_always_listening_is_refused_without_a_local_model():
    cloud = cloud_speech.GeminiTranscriber("k", "m", backup=None, log=lambda m: None)
    with server(transcriber=cloud) as c, connect(c) as ws:
        ws.send_json({**HELLO, "wake": ["Acme"]})
        until(ws, "ready")
        ws.send_json({"type": "audio_start", "wake": True})
        assert until(ws, "error")[0]["code"] == "no_wake"


def test_speech_stays_here_unless_chosen(monkeypatch):
    for name in ("AIRHAIL_STT", "AIRHAIL_SERVER_KEYS", "AIRHAIL_SERVER_ADMINS"):
        monkeypatch.delenv(name, raising=False)
    assert Settings.from_env().stt_provider == "local"
    assert any("AIRHAIL_STT" in p for p in Settings(stt_provider="cloud").problems())


@pytest.mark.real_speech
def test_the_detector_keeps_no_state_between_people():
    a, b = SpeechDetector(), SpeechDetector()
    a(np.ones(512, np.float32) * 0.5)
    assert not np.any(b._h) and not np.any(b._before)


# -- a name nobody mentioned is asked about, not used ------------------------------
def test_tidy_joins_a_number_and_its_unit():
    from airhail_core.hearing import tidy
    assert tidy("stock of paracetamol 500 mg") == "stock of paracetamol 500mg"
    assert tidy("take 5 ml or 10 gm, 3 mgs") == "take 5ml or 10gm, 3 mgs"
    assert tidy("room 5 gold") == "room 5 gold"


def unknown(text, names=NAMES, **extra):
    from airhail_core.hearing import unknown_values
    m = protocol.normalize_manifest({**MANIFEST, "vocabulary": names, **extra})
    return unknown_values(text, m, names_of(m), None)


def test_a_name_the_app_never_mentioned_is_unknown():
    assert unknown("show sales invoices for Voices") == ["Voices"]
    assert unknown("show sales invoices for Ravi") == []                 # part of Ravi Sharma
    assert unknown("show sales invoices for Apex Traders") == []
    assert unknown("show sales invoices for 1042") == []                  # numbers can't be listed
    assert unknown("open purchase invoices") == []                  # no name at all
    assert unknown("show sales invoices for Voices", names=[]) == []      # the app listed nothing: nothing to compare


def test_a_new_name_in_a_spoken_command_is_asked_about_and_a_typed_one_is_not():
    hello = {**HELLO, "manifest": {**MANIFEST, "vocabulary": NAMES}}
    for asks, kind in ((True, "unsure"), (False, "heard")):
        with server(transcriber=Listener("show sales invoices for Voices", -0.05)) as c, connect(c) as ws:
            ws.send_json({**hello, "asks": asks})
            until(ws, "ready")
            assert speak(ws, kind)["text"] == "show sales invoices for Voices"
    with server(transcriber=Listener("show sales invoices for Ravi Sharma", -0.05)) as c, connect(c) as ws:
        ws.send_json({**hello, "asks": True})
        until(ws, "ready")
        assert speak(ws, "heard")["text"] == "show sales invoices for Ravi Sharma"      # known: no question
