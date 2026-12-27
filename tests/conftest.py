import pytest


@pytest.fixture(autouse=True)
def judge_speech_by_loudness(request, monkeypatch):
    """Tests "speak" with plain tones, which the real speech detector rightly ignores."""
    if "real_speech" in request.keywords:
        return
    try:
        from airhail_server import speech
    except ImportError:
        return

    def none():
        raise ImportError("not in this test")
    monkeypatch.setattr(speech, "SpeechDetector", none)
