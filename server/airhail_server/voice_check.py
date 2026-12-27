"""http://127.0.0.1:8780/voice-check: say a command and see what each speech model hears.

For whoever sets AirHail up, on their own computer only. Recordings are kept in
data/voice-check, so that settings can be judged by real voices. They go to Google only if
AIRHAIL_STT=gemini was chosen.
"""

from __future__ import annotations

import io
import json
import re
import threading
import time
import wave
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from airhail_core.stt import SpeechDetector, Transcriber

from .config import ROOT, Settings

PAGE = Path(__file__).parent / "dashboard" / "voice-check.html"
FOLDER = ROOT / "data" / "voice-check"
RATE = 16000
MAX_BYTES = RATE * 2 * 31
HERE = {"127.0.0.1", "localhost", "[::1]"}


def downloaded() -> list[str]:
    """Whisper models that are on this computer already. Nothing is downloaded here."""
    try:
        from faster_whisper.utils import _MODELS, download_model
    except ImportError:
        return []
    out = []
    for name in ("base", "small.en", "small", "medium", "large-v3-turbo"):
        if name in _MODELS:
            try:
                download_model(name, local_files_only=True)
                out.append(name)
            except Exception:
                pass
    return out


def judge(audio: np.ndarray) -> dict:
    """What can be said about the sound itself."""
    blocks = audio[:len(audio) // 512 * 512].reshape(-1, 512)
    detect = SpeechDetector()
    voiced = np.array([detect(b) for b in blocks], bool)
    rms = np.sqrt((blocks ** 2).mean(axis=1)) if len(blocks) else np.zeros(1)
    speech = float(np.median(rms[voiced])) if voiced.any() else 0.0
    noise = float(np.median(rms[~voiced])) if (~voiced).any() else 0.0
    if voiced.sum() < 5:
        advice = "No speech was found. Check which microphone the browser uses."
    elif (np.abs(audio) > 0.99).mean() > 0.001:
        advice = "Too loud: the sound is cut off. Turn the microphone down or move away."
    elif speech < 0.01:
        advice = "Very quiet. Move closer or turn the microphone up."
    elif noise and speech / noise < 5:
        advice = "A lot of background noise compared with your voice."
    elif voiced[:3].any():
        advice = "You were already talking when recording began, so the first word may be cut."
    else:
        advice = "The sound is good."
    return {"seconds": round(len(audio) / RATE, 1), "speech": round(float(voiced.sum()) * 512 / RATE, 1),
            "level": round(speech, 4), "noise": round(noise, 4), "advice": advice}


def add_voice_check(app: FastAPI, settings: Settings, transcriber, folder: Path | None = None) -> None:
    folder = folder or FOLDER
    models: dict[str, Transcriber] = {}
    lock = threading.Lock()                       # one local model at a time: they are heavy
    gemini = transcriber if getattr(transcriber, "models", None) else None

    def ours(request: Request) -> None:
        """Only pages of this server on this computer, whatever name a site gives itself."""
        host = re.sub(r":\d+$", "", request.headers.get("host", ""))
        origin = request.headers.get("origin")
        if host not in HERE or (origin and origin.split("://")[-1] != request.headers["host"]):
            raise HTTPException(403)

    def load(clip: str) -> tuple[Path, np.ndarray]:
        file = folder / f"{clip}.wav"
        if not re.fullmatch(r"[\d-]+", clip) or not file.is_file():
            raise HTTPException(404)
        with wave.open(str(file)) as w:
            return file, np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768

    def note(clip: str, **values) -> None:
        file = folder / f"{clip}.json"
        old = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
        heard = {**old.get("heard", {}), **values.pop("heard", {})}
        file.write_text(json.dumps({**old, **values, "heard": heard}, ensure_ascii=False, indent=1),
                        encoding="utf-8")

    def hear(engine: str, audio: np.ndarray, words: str) -> dict:
        t = time.perf_counter()
        try:
            if gemini and engine in gemini.models:
                text, sure = gemini._ask(engine, audio, words or None), None
            else:
                with lock:
                    if engine not in models:
                        models[engine] = Transcriber(engine, settings.stt_language if not engine.endswith(".en")
                                                     else "en")
                        models[engine].ready.wait()
                    t = time.perf_counter()              # loading doesn't count
                    got = models[engine].transcribe(audio, hint=words)
                    text, sure = str(got), getattr(got, "confidence", None)
        except Exception as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            return {"error": "over its limit, wait a minute" if code == 429 else type(e).__name__}
        return {"text": text, "seconds": round(time.perf_counter() - t, 1),
                **({"sure": round(sure, 2)} if sure is not None else {})}

    @app.get("/voice-check", include_in_schema=False)
    def page(request: Request):
        ours(request)
        return FileResponse(PAGE, headers={"Cache-Control": "no-store"})

    @app.get("/voice-check/engines", include_in_schema=False)
    def engines(request: Request):
        ours(request)
        return {"google": list(gemini.models) if gemini else [], "local": downloaded(),
                "folder": str(folder)}

    @app.post("/voice-check/clips", include_in_schema=False)
    async def add(request: Request):
        ours(request)
        # Another site can't send this type without asking first.
        if request.headers.get("content-type") != "application/x-pcm16":
            raise HTTPException(415)
        data = b""
        async for part in request.stream():
            data += part
            if len(data) > MAX_BYTES:
                raise HTTPException(413)
        data = data[:len(data) // 2 * 2]
        if len(data) < RATE // 2:
            raise HTTPException(422, "too short")
        clip = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() // 1_000_000 % 1000:03d}"
        folder.mkdir(parents=True, exist_ok=True)
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(data)
        (folder / f"{clip}.wav").write_bytes(out.getvalue())
        sound = await run_in_threadpool(judge, np.frombuffer(data, "<i2").astype(np.float32) / 32768)
        note(clip, sound=sound)
        return {"id": clip, "sound": sound}

    @app.post("/voice-check/clips/{clip}", include_in_schema=False)
    async def use(clip: str, request: Request):
        """{engine, words?}: let one model listen. {said}: what was really said."""
        ours(request)
        if request.headers.get("content-type") != "application/json":
            raise HTTPException(415)
        body = await request.json()
        _, audio = load(clip)
        if "said" in body:
            note(clip, said=str(body["said"])[:500])
            return {"ok": True}
        engine = str(body.get("engine"))
        if engine not in [*(gemini.models if gemini else []), *downloaded()]:
            raise HTTPException(404)
        words = str(body.get("words") or "")[:600]
        result = await run_in_threadpool(hear, engine, audio, words)
        note(clip, words=words, heard={engine: result})
        return result
