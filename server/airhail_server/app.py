"""The HTTP/WebSocket app: voice sessions, plus the sample app and SDK for local trials."""

from __future__ import annotations

import importlib.util
import os
import re
import sys
import threading

from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from airhail_core.planner import Planner

from .admin import add_dashboard
from fastapi.middleware.cors import CORSMiddleware

from .portal import add_portal
from .config import ROOT, Settings
from .db import Database
from .keystore import KeyStore
from .modelstore import ModelStore
from .limits import Limits
from .memory import MemoryStore
from .mail import Mail
from .metrics import Stats
from .phrases import Phrases
from .routines import Routines
from .usage import site_problem, warn as warn_limit
from .session import Session


def _fast_gemini_models(client) -> list[str]:
    """Voice needs quick answers: the "flash-lite" Gemini models, newest first."""
    try:
        names = [m.split("/")[-1] for m in client.list_models()]
    except Exception:
        return []
    lite = [n for n in names if "flash-lite" in n and not any(
        x in n for x in ("image", "preview", "tts", "live", "audio"))]

    def version(n: str) -> tuple:
        # gemini-3.1-flash-lite beats gemini-flash-lite-latest (an alias that may lag)
        nums = re.findall(r"\d+(?:\.\d+)?", n)
        return (1, float(nums[0])) if nums else (0, 0.0)
    return sorted(lite, key=version, reverse=True)


def build_llm(log=print):
    """The same providers as the desktop app (Gemini, OpenRouter, any OpenAI-compatible
    server). Returns None when no key is set: the instant matcher still works.

    Tuned for voice: light models, plain JSON replies (the call arguments are
    free-form), a short timeout and no waiting on a busy model."""
    from airhail_core.llm import LLMClient, LLMError, get_provider, parse_fallbacks, pick_provider
    from airhail_core.model_pool import ModelPool

    def maker(provider_name: str, model: str | None):
        def make():
            # Good replies take 0.5-4 s. Longer than this and someone is waiting for nothing.
            try:
                timeout = max(1.0, float(os.environ.get("AIRHAIL_MODEL_TIMEOUT") or 6.0))
            except ValueError:
                timeout = 6.0
            client = LLMClient(get_provider(provider_name), model, timeout=timeout)
            client.json_mode = "object"
            # No "thinking" by default: 0.6-1 s instead of 6-14 s per step on Gemini.
            client.reasoning = os.environ.get("AIRHAIL_SERVER_REASONING", "none")
            return client
        return f"{provider_name}:{model or 'default'}", make

    try:
        provider = get_provider(pick_provider(os.environ.get("AIRHAIL_SERVER_PROVIDER")))
        model = os.environ.get("AIRHAIL_SERVER_MODEL") or None
        choices: list[tuple[str, str | None]] = [(provider.name, model)]
        client = LLMClient(provider, model or "probe", timeout=20)      # checks the key is set
        if provider.name == "gemini" and not model:
            # Newest lite model first, then older ones, then the regular model.
            lite = _fast_gemini_models(client)
            choices = [("gemini", m) for m in lite[:3]] + [("gemini", None)]
        choices += parse_fallbacks(os.environ.get("AIRHAIL_FALLBACK", ""))
        try:
            hedge = max(0.0, float(os.environ.get("AIRHAIL_HEDGE_SECONDS") or 2.0))
        except ValueError:
            hedge = 2.0
        pool = ModelPool([maker(*c) for c in choices], log, hedge=hedge)
        log(f"Language models, in order: {pool.describe()}")
        return pool
    except (LLMError, ValueError) as e:
        log(f"No language model ({e}). Only instant commands will work.")
        return None


def build_transcriber(settings: Settings, log=print):
    local = build_local_transcriber(settings, log)
    if settings.stt_provider != "gemini":
        return local
    from .cloud_speech import from_env
    return from_env(os.environ.get("AIRHAIL_STT_GEMINI_MODEL"), local, log)


def build_local_transcriber(settings: Settings, log=print):
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        log("Speech recognition off: pip install faster-whisper (or use the browser's).")
        return None
    from airhail_core.stt import Transcriber
    if settings.stt_language != "en" and settings.stt_model.split(".")[0] in ("tiny", "base"):
        log(f"The speech model '{settings.stt_model}' is too small for languages other than English: it got "
            "4 of 24 Hindi and Hinglish commands right in tests. See AIRHAIL_STT in docs/integration-guide.md.")
    # Two cores per clip is as fast as all of them for one person, and serves more people.
    workers = settings.stt_workers or max(1, min(8, (os.cpu_count() or 4) // 2))
    log(f"Loading speech model '{settings.stt_model}' in the background "
        f"({workers} at a time on {settings.stt_device})...")
    return Transcriber(settings.stt_model, settings.stt_language, workers, settings.stt_device)


def mount_examples(app: FastAPI) -> None:
    """More sample apps: two that tell AirHail nothing, and one with only a config file."""
    for folder, path in (("classic-app", "/classic"), ("config-app", "/library")):
        file = ROOT / "examples" / folder / "app.py"
        if file.is_file():
            spec = importlib.util.spec_from_file_location(f"airhail_example{path[1:]}", file)
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module          # pydantic looks its types up there
            spec.loader.exec_module(module)
            app.mount(path, module.create_app(), name=path[1:])
    mocks = ROOT / "examples" / "mocks"            # stand-ins for the pilot customers' apps
    if mocks.is_dir():
        app.mount("/mocks", StaticFiles(directory=mocks, html=True), name="mocks")
    # The same small app wired up with each framework package (built by `npm run build` in each).
    for kit in ("react", "vue", "angular"):
        folder = ROOT / "examples" / "frameworks" / kit
        if (folder / "dist" / "app.js").is_file():
            app.mount(f"/frameworks/{kit}/dist", StaticFiles(directory=folder / "dist"), name=f"fw-{kit}-dist")

            def page(folder=folder):
                return FileResponse(folder / "index.html")
            app.get(f"/frameworks/{kit}/")(page)
    react = ROOT / "examples" / "react-app"
    if (react / "dist" / "app.js").is_file():
        @app.get("/react/dist/app.js")
        def react_script():
            return FileResponse(react / "dist" / "app.js")

        @app.get("/react/{path:path}")          # the app does its own routing
        def react_page(path: str):
            return FileResponse(react / "index.html")


def create_app(settings: Settings | None = None, llm=..., transcriber=..., log=print,
               stats: Stats | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    if llm is ...:
        llm = build_llm(log) if settings.llm else None
    if transcriber is ...:
        transcriber = build_transcriber(settings, log) if settings.stt else None
    if warm := getattr(llm, "warm_up", None):     # now, not while the first person waits
        threading.Thread(target=warm, daemon=True).start()
    planner = Planner(llm, log=log)
    limits = Limits(settings.commands_per_minute, settings.connections_per_user)
    memories = MemoryStore(ttl=settings.resume_minutes * 60)
    app = FastAPI(title="AirHail voice server", version="0.2.0")
    app.state.settings = settings
    database = app.state.database = Database(settings.database_url, settings.database_schema)
    stats = app.state.stats = stats or Stats(database, settings.stats_days, settings.stats_text, log)
    store = app.state.store = KeyStore(settings, database)
    stats.words = settings.keep_unmet
    memory_of_phrases = Phrases(database, log) if settings.phrases else None
    mine = app.state.routines = Routines(database, log)
    add_dashboard(app, settings, stats, store)
    model = app.state.model = ModelStore(database, agree=settings.share_agree)
    mail = app.state.mail = Mail(settings, log)
    add_portal(app, settings, stats, store, model, mail, mine)
    app.add_middleware(CORSMiddleware, allow_origin_regex=r"chrome-extension://[a-p]{32}", allow_methods=["GET", "POST"],
                       allow_headers=["Authorization", "Content-Type", "If-None-Match"], expose_headers=["ETag"])
    if settings.demo and transcriber is not None and settings.host in ("127.0.0.1", "localhost", "::1"):
        from .voice_check import add_voice_check
        add_voice_check(app, settings, transcriber)

    @app.get("/v1/health")
    def health():
        return {"ok": True, "llm": bool(llm),
                "stt": bool(transcriber) and transcriber.ready.is_set() and not transcriber.error}

    @app.websocket("/v1/session")
    async def session(ws: WebSocket, key: str = ""):
        await ws.accept()            # first, or the browser never learns the reason
        origin = ws.headers.get("origin") or ""
        if not settings.key_allows(key, origin):
            if key in settings.keys:                 # a known app, from an address it didn't list
                store.record_seen(key, "bad_origin", origin)
            await ws.close(code=4401, reason="unknown key or origin not allowed")
            return
        if mail.on and key in settings.unverified:
            store.record_seen(key, "unverified", origin)
            await ws.close(code=4403, reason="confirm your email address first (see the portal)")
            return
        if key in settings.paused:
            store.record_seen(key, "paused", origin)
            await ws.close(code=4403, reason="voice is switched off for this app")
            return
        await Session(ws, planner, transcriber, log, memories, key, settings, limits,
                      stats, registry=store, model=model, phrases=memory_of_phrases, routines=mine,
                      warn=lambda k: warn_limit(settings, stats, store, mail, k),
                      tell=lambda k: site_problem(store, mail, k)).serve()

    if settings.demo:
        demo = ROOT / "examples" / "business-app"
        sdk = ROOT / "sdk" / "web" / "dist"
        if sdk.is_dir():
            app.mount("/sdk", StaticFiles(directory=sdk), name="sdk")
        if demo.is_dir():
            app.mount("/demo", StaticFiles(directory=demo, html=True), name="demo")

        mount_examples(app)

        @app.get("/")
        def root():
            return RedirectResponse("/demo/")

    return app
