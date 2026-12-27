"""The voice check page: for the person setting AirHail up, on their own computer only."""

import json

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from airhail_server import cloud_speech, voice_check
from airhail_server.app import create_app
from airhail_server.config import Settings

PCM = {"Content-Type": "application/x-pcm16"}
SOUND = (np.sin(np.arange(16000) / 5) * 9000).astype("<i2").tobytes()


class Cloud(cloud_speech.GeminiTranscriber):
    def _ask(self, model, audio, hint, timeout=8):
        if model == "bad":
            raise ValueError("no")
        return f"{model}: {hint}"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(voice_check, "downloaded", lambda: [])
    app = FastAPI()
    voice_check.add_voice_check(app, Settings(), Cloud("k", "good,bad", log=lambda m: None), tmp_path)
    return TestClient(app, base_url="http://127.0.0.1:8780")


def test_a_recording_is_kept_with_what_each_model_heard(client, tmp_path):
    assert client.get("/voice-check").status_code == 200
    assert client.get("/voice-check/engines").json()["google"] == ["good", "bad"]
    clip = client.post("/voice-check/clips", content=SOUND, headers=PCM).json()
    url = f"/voice-check/clips/{clip['id']}"
    assert client.post(url, json={"engine": "good", "words": "Ravi"}).json()["text"] == "good: Ravi"
    assert client.post(url, json={"engine": "bad"}).json() == {"error": "ValueError"}
    client.post(url, json={"said": "दिखाओ"})
    saved = json.loads((tmp_path / f"{clip['id']}.json").read_text(encoding="utf-8"))
    assert saved["said"] == "दिखाओ" and set(saved["heard"]) == {"good", "bad"}
    assert (tmp_path / f"{clip['id']}.wav").stat().st_size == 44 + len(SOUND)


def test_other_sites_and_bad_requests_are_refused(client, tmp_path):
    post = client.post
    assert post("/voice-check/clips", content=SOUND,
                headers={**PCM, "Origin": "https://evil.example"}).status_code == 403
    assert client.get("/voice-check", headers={"Host": "evil.example"}).status_code == 403
    assert post("/voice-check/clips", content=SOUND, headers={"Content-Type": "text/plain"}).status_code == 415
    assert post("/voice-check/clips", content=b"12", headers=PCM).status_code == 422
    assert post("/voice-check/clips", content=bytes(voice_check.MAX_BYTES + 2), headers=PCM).status_code == 413
    assert post("/voice-check/clips/..%5Cx", json={"said": "x"}).status_code == 404
    assert not list(tmp_path.iterdir())
    clip = post("/voice-check/clips", content=SOUND, headers=PCM).json()["id"]
    assert post(f"/voice-check/clips/{clip}", json={"engine": "someone/model"}).status_code == 404


def test_only_on_this_computer():
    def there(**kw):
        app = create_app(Settings(stats_file=None, **kw), llm=None, transcriber=Cloud("k", "m"), log=lambda m: None)
        return any(getattr(r, "path", "") == "/voice-check" for r in app.routes)
    assert there() and not there(host="0.0.0.0") and not there(demo=False)
