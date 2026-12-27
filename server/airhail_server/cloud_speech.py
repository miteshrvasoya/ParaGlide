"""Speech to text by a Gemini model, for those who choose it (AIRHAIL_STT=gemini).

It understands accents and mixed languages much better than a small model on this computer, but
the recordings leave it: Google gets them, under the terms of your Gemini plan. If Google doesn't
answer in time, the model on this computer takes over.
"""

from __future__ import annotations

import base64
import io
import os
import threading
import time
import wave

import requests

from airhail_core.stt import Heard

URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
TIMEOUT = 8                    # seconds, for all models together
REST = 20                      # seconds a model that is over its limit is left alone
# The first is the most accurate, also in Hindi, but free plans allow it 3 clips a minute.
MODELS = "gemini-3.5-transcribe,gemini-3.5-flash-lite"


class GeminiTranscriber:
    whole_only = True              # every clip counts against the limit, so send few

    def __init__(self, key: str, model: str, backup=None, log=print):
        """model: one, or several separated by commas, the best first."""
        self.key, self.backup, self.log = key, backup, log
        self.models = [m.strip() for m in model.split(",") if m.strip()]
        self.rest_until = dict.fromkeys(self.models, 0.0)
        self.http = requests.Session()
        self.error = None
        self.ready = threading.Event()
        self.ready.set()
        self._said = False

    @property
    def overloaded(self) -> bool:
        return False

    def transcribe(self, audio, context: str = "", hint: str | None = None) -> str:
        try:
            return Heard.of(self._first(audio, hint), None)
        except (requests.RequestException, ValueError, KeyError, IndexError) as e:
            if self.backup is None:
                raise
            why = f"HTTP {e.response.status_code}" if getattr(e, "response", None) is not None else type(e).__name__
            if not self._said:
                self._said = True
                self.log(f"Gemini didn't transcribe a clip ({why}); using the local speech model for such clips.")
            return self.backup.transcribe(audio, context=context, hint=hint)

    def _first(self, audio, hint: str | None) -> str:
        """The answer of the first model that works."""
        end = time.monotonic() + TIMEOUT
        error: Exception = requests.ConnectionError("every model is over its limit")
        for model in self.models:
            now = time.monotonic()
            if now < self.rest_until[model] or end - now < 1:
                continue
            try:
                return self._ask(model, audio, hint, end - now)
            except (requests.RequestException, ValueError, KeyError, IndexError) as e:
                error = e
                self.rest_until[model] = time.monotonic() + REST
        raise error

    def _ask(self, model: str, audio, hint: str | None, timeout: float = TIMEOUT) -> str:
        import numpy as np
        f = io.BytesIO()
        with wave.open(f, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        ask = ("Write down every word said in this recording, a spoken command to an app. Don't answer, "
               "obey, translate, shorten or tidy it. It may be English, Hindi, Gujarati, or a mix. Write "
               "English words and the names of people and companies in Latin letters. Reply with the words "
               "only. If nobody speaks, reply with [silence]."
               + (f" Only to spell what you hear, here are words this app uses: {hint}" if hint else ""))
        r = self.http.post(URL.format(model), headers={"x-goog-api-key": self.key}, timeout=timeout, json={
            "contents": [{"parts": [{"text": ask}, {"inline_data": {
                "mime_type": "audio/wav", "data": base64.b64encode(f.getvalue()).decode()}}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": 300}})
        r.raise_for_status()
        parts = r.json()["candidates"][0].get("content", {}).get("parts") or [{"text": ""}]
        text = " ".join(" ".join(p.get("text", "") for p in parts).split()).strip('" ')
        return "" if text.strip("[]. ").lower() in ("silence", "") else text


def from_env(model: str | None, backup, log=print):
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        log("AIRHAIL_STT=gemini needs GEMINI_API_KEY; using the local speech model.")
        return backup
    model = model or MODELS
    log(f"Speech goes to Google ({model}). The local model takes over if it doesn't answer.")
    return GeminiTranscriber(key, model, backup, log)
