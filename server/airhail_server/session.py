"""One connected app user: their app's manifest, their voice, their commands.

Messages from the SDK (JSON text frames, plus binary frames of 16 kHz PCM audio):
    hello        {manifest, today?, locale?, wake?: [names], resume?: token,
                  token?: signed sign-in token (needed when the app key has a secret),
                  page?: id of this page load}
    text         {text, context}                    a typed or browser-recognized command
    audio_start  {context, wake?: bool, purpose?: "answer"}   then binary audio frames
                 (purpose "answer": a reply to a confirmation; comes back as `answer`)
    audio_end    {}                                 stop listening now (button released)
    result       {id, ok, data?, error?, declined?} the outcome of a call
    used       {used}                              which saved ways of finding things worked, sent at once
    leaving      {}                                 another page is about to replace this one
    cancel       {}                                 stop the current command
    context      {context}                          the screen changed (between commands)

The extension, for a signed-in customer, also sends `site` with hello, gets `target` with a call for a
learned screen or button (learned.py), and reports in `used` which ways of finding things worked.

Messages to the SDK:
    ready        {session, stt, llm, protocol, resume: token, resumed: bool,
                  history: [{text, say}],       (history only when resumed)
                  expires_in?: seconds until a new hello with a fresh token is needed,
                  running?: {text, voice}}     (a command from the last page goes on here)
    listening / level {level} / partial {text} / heard {text} / no_speech / ignored {text}
    unsure {text}: ask the person; send it as "text" if it's right, or "misheard"
    answer       {text, yes: bool|None}             reply to a confirmation question
    thinking     {}
    call         {id, tool, args, confirm, names?}  run this inside the app
    say          {text}                             progress, while working
    done         {ok, say, path, timing}
    error        {message, code?}

Closing codes: 4401 key or origin not allowed, 4403 sign-in token missing, wrong or expired,
4408 no hello in time, 4429 too many connections or messages.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import itertools
import json
import re
import secrets
import time
from datetime import date

from fastapi import WebSocket, WebSocketDisconnect

from airhail_core import intents, phrases, protocol, routines
from airhail_core.hearing import common_words, fix_names, names_of, tidy, unknown_values
from airhail_core import words as lang
from airhail_core.planner import Outcome, Planner
from airhail_core.stt import wake_matcher

from . import learned
from .auth import LEEWAY, TokenError, check_token
from .config import Settings
from .limits import Bucket, Limits
from .memory import Memory, MemoryStore
from .metrics import Stats, result_of
from .phrases import Phrases
from .speech import Utterance, vocabulary_hint

YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "do", "go", "confirm", "correct",
       "right", "proceed", "please"} | lang.YES
NO = {"no", "nope", "nah", "don't", "dont", "cancel", "stop", "wait", "never", "not"} | lang.NO


def yes_or_no(text: str) -> bool | None:
    """True for "yes, do it" / "haan", False for "no" / "cancel", None if unclear."""
    words = {w.strip("'") for w in re.findall(rf"[{lang.WORD_CHARS}']+",
                                              lang.normalize(text).lower())}
    if words & NO:
        return False             # "no" wins: "yes... no, wait" must not go ahead
    if words & YES:
        return True
    return None


# Threads are only used while a model or the speech engine works, never while waiting
# for a person.
MODELS = concurrent.futures.ThreadPoolExecutor(64, "model")
SPEECH = concurrent.futures.ThreadPoolExecutor(64, "speech")
CALL_TIMEOUT = 30.0
CONFIRM_TIMEOUT = 120.0
HELLO_TIMEOUT = 10.0
MAX_COMMAND = 1000                  # characters
UNSURE = -0.35             # below this confidence, speech was often misheard: ask first
WAKE_ONLY = 1.8                     # seconds; saying just the wake word takes less
WAKE_CHUNK = 30.0                   # seconds of quiet kept while waiting for the wake word
AUDIO_RATE = 32000                  # bytes per second of 16 kHz, 16-bit sound


PAGE_LOAD = 15.0                    # seconds a command waits for the next page to connect


# Dictating into a field: the words show up there to be read, so nothing is asked first.
DICTATION = re.compile(r"\s*(please\s+)?(type|write|enter|fill|put|set|add|reply|search for|note)\b", re.I)
STOP_LISTENING = re.compile(r"\s*(please\s+)?(stop|pause) listening[\s.!]*", re.I)
WHAT_CAN_I_SAY = re.compile(r"(?:help(?: me)?|what (?:can|do) (?:i|you) (?:say|do)(?: here)?)[\s?.!]*", re.I)


class Run:
    """A command being carried out. It outlives the page it was given on."""

    def __init__(self, text: str, voice: bool):
        self.text, self.voice = text, voice
        self.stop = asyncio.Event()
        self.kind = self.target = ""        # what its last call was about
        self.waited = 0.0                   # seconds spent waiting for the person's yes
        self.unanswered = False
        self.seen: dict | None = None       # the screen as its last call left it
        self.reason = ""                    # why it didn't simply work


class Refused(Exception):
    """Close the connection with this code."""

    def __init__(self, code: int, reason: str):
        super().__init__(reason)
        self.code = code


class Session:
    def __init__(self, ws: WebSocket, planner: Planner, transcriber=None, log=print,
                 memories: MemoryStore | None = None, key: str = "",
                 settings: Settings | None = None, limits: Limits | None = None,
                 stats: Stats | None = None, registry=None, model=None,
                 phrases: Phrases | None = None, warn=None, tell=None, routines=None):
        self.routines = routines                   # "my commands" of this app's account
        self.tell = tell                           # email the owner: a site stopped matching
        self.product = None                        # the learned app of this page's site
        self.warn = warn                           # email the owner near the monthly limit
        self.phrases = phrases                     # what worked before, to skip the model
        self.learnt: dict = {}                     # reply ref -> the phrase to forget if it was wrong
        self.model = model                         # what was learned about sites, for personal accounts
        self.targets: dict = {}                    # (tool, id) -> where a learned screen or button is
        self.locatable: dict = {}
        self.ws = ws
        self.registry = registry                   # notes how connections went, for the customer's check
        self.planner = planner
        self.transcriber = transcriber
        # Always-listening hears the whole room, so that part never leaves this computer.
        cloud = getattr(transcriber, "whole_only", False)
        self.wake_transcriber = transcriber.backup if cloud else transcriber
        self.log = log
        self.id = "s_" + secrets.token_hex(6)
        self.loop: asyncio.AbstractEventLoop | None = None
        self.manifest: dict | None = None
        self.hint: str | None = None
        self.names: list[str] = []
        self.common: set[str] = set()
        self.can_ask = False                       # the page can show "Did you say ...?"
        self.asked = False
        self.today: date | None = None
        self.context: dict = {}
        self.memories = memories or MemoryStore()
        self.key = key
        self.settings = settings or Settings()
        self.limits = limits or Limits()
        self.stats = stats or Stats(days=0)        # numbers for the dashboard; 0 days = off
        self.who = ""                              # app key + person, for limits and resuming
        self.expires: float | None = None          # when the sign-in token runs out
        self.messages = Bucket(rate=20, burst=200)
        # A little faster than real time, with room for a minute caught up after a stall.
        self.audio = Bucket(rate=AUDIO_RATE * 1.25, burst=AUDIO_RATE * 60)
        self.gone = False
        self._tasks: set[asyncio.Task] = set()
        self.memory: Memory | None = None          # the conversation; may outlive this connection
        self.pending: dict[str, asyncio.Future] = {}
        self.navigating: set[str] = set()
        self._ids = itertools.count(1)
        self.run: Run | None = None
        self.left = False                          # the page said it's being replaced
        self.page: str | None = None               # which page load this is
        self.utterance: Utterance | None = None
        self.wake = None                  # function text -> (named?, rest), in wake mode
        self.wake_names: list[str] = []
        self.wake_hint = ""
        self.audio_context: dict = {}
        self.audio_wake = False
        self.audio_answer = False
        self.audio_continuous = False             # the mic stays open: quiet is not a failure
        self._finishing = False
        self._send_lock = asyncio.Lock()

    @property
    def busy(self) -> bool:
        return self.run is not None

    # -- sending ----------------------------------------------------------------
    async def send(self, msg: dict) -> None:
        async with self._send_lock:
            await self.ws.send_text(json.dumps(msg, ensure_ascii=False, default=str))

    def post(self, msg: dict) -> None:
        """Send without waiting for it."""
        async def quietly():
            try:
                await self.send(msg)
            except Exception:
                pass                    # the page went away
        asyncio.run_coroutine_threadsafe(quietly(), self.loop)

    # -- main loop --------------------------------------------------------------
    async def serve(self) -> None:
        self.loop = asyncio.get_running_loop()
        hello_by = self.loop.time() + HELLO_TIMEOUT
        try:
            while True:
                if self.memory is None:
                    try:
                        msg = await asyncio.wait_for(self.ws.receive(),
                                                     max(0.01, hello_by - self.loop.time()))
                    except asyncio.TimeoutError:
                        raise Refused(4408, "no hello") from None
                else:
                    msg = await self.ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    if self.memory is None:
                        raise Refused(4403, "say hello first")
                    if not self.audio.take(len(msg["bytes"])):
                        raise Refused(4429, "sound sent faster than anyone can speak")
                    await self.on_audio(msg["bytes"])
                elif msg.get("text") is not None:
                    if not self.messages.take():
                        raise Refused(4429, "too many messages")
                    try:
                        data = json.loads(msg["text"])
                    except (ValueError, RecursionError):
                        data = None
                    if not isinstance(data, dict):
                        await self.send({"type": "error", "message": "bad JSON"})
                        continue
                    if data.get("type") == "leaving":
                        self.left = True
                        break
                    await self.on_message(data)
        except Refused as e:
            self.log(f"[{self.id}] closed ({e.code}): {e}")
            try:
                await self.ws.close(code=e.code, reason=str(e))
            except Exception:
                pass
        except WebSocketDisconnect:
            pass
        finally:
            self.gone = True
            if self.memory:
                self.memories.close(self.memory)
            if self.who:
                self.limits.disconnect(self.who)
            for cid, fut in list(self.pending.items()):
                if not fut.done():
                    # Opening a screen may load a new page, which ends this connection:
                    # that is the call working, not failing.
                    fut.set_result({"ok": True, "left": True}
                                   if self.left or cid in self.navigating
                                   else {"ok": False, "error": "disconnected"})
            if self.utterance:
                self.utterance.close()

    def sign_in(self, data: dict) -> None:
        """Work out who this is, from the signed token if the app key has a secret."""
        secret = self.settings.secrets.get(self.key)
        if self.key in self.settings.personal:
            token = str(data.get("token") or "")
            if self.model is None or self.model.token_workspace(token) != "app:" + self.key:
                self.note("bad_token", "extension not signed in")
                raise Refused(4403, "sign-in token: sign the AirHail extension in again")
            who = json.dumps([self.key, "user", "me"])
        elif secret:
            try:
                user, self.expires = check_token(data.get("token"), secret, self.key)
            except TokenError as e:
                self.note("bad_token", str(e))
                raise Refused(4403, f"sign-in token: {e}") from None
            who = json.dumps([self.key, "user", user])
        else:
            who = json.dumps([self.key, "address", self.ws.client.host if self.ws.client else ""])
        if self.who and who != self.who:
            raise Refused(4403, "sign-in token: for a different user")
        if not self.who:
            if not self.limits.connect(who):
                raise Refused(4429, "too many open connections")
            self.who = who

    async def add_learned(self, site: str) -> None:
        """For a signed-in customer: add what was learned about the site they are on."""
        self.targets, self.locatable, self.product = {}, {}, None
        if self.model is None or self.key not in self.settings.personal or "://" not in site:
            return
        workspace, host = "app:" + self.key, site.split("://", 1)[1]

        def build():
            product = self.model.product_for_host(host, workspace)
            return self.model.release(product, workspace) if product else None
        try:
            release = await asyncio.get_running_loop().run_in_executor(None, build)
            if release:
                self.product = self.model.product_for_host(host, workspace)
                self.manifest, self.targets = learned.merge(self.manifest, release)
                self.locatable = learned.locatable(self.targets)
        except Exception as e:                     # the page's own description still works
            self.log(f"[{self.id}] what was learned can't be used: {type(e).__name__}: {e}")

    def note_problems(self, used: list) -> None:
        """Learned screens, fields and buttons that the browser did or didn't find. Only what it
        was sent can be reported."""
        if not (self.product and self.targets):
            return
        titles = {t["title"] for t in self.targets.values()}
        items = {item["element"]: (t["title"], item["label"]) for t in self.targets.values()
                 for item in [*t.get("fields", {}).values(), *([t["button"]] if "button" in t else [])]}
        workspace = "app:" + self.key
        for u in used:
            if not isinstance(u, dict) or not (u.get("found") or u.get("missing")):
                continue
            where = items.get(u["element"]) if isinstance(u.get("element"), int) else \
                (u["screen"], "") if isinstance(u.get("screen"), str) and u["screen"] in titles else None
            if where is None:
                continue
            try:
                if u.get("found"):
                    self.model.clear_problem(workspace, self.product, *where)
                elif self.model.add_problem(workspace, self.product, *where) and self.tell is not None:
                    self.tell(self.key)
            except Exception as e:
                self.log(f"[{self.id}] a problem with a site wasn't noted: {type(e).__name__}")

    def report_locators(self, used) -> None:
        self.note_problems(used[:40] if isinstance(used, list) else [])
        outcomes = []
        for u in (used if isinstance(used, list) else [])[:40]:
            if isinstance(u, dict) and isinstance(u.get("locator"), dict) and isinstance(u.get("element"), int):
                locator = learned.spec(u["locator"])
                if locator in self.locatable.get(u["element"], ()):
                    outcomes.append((u["element"], locator, bool(u.get("ok"))))
        if outcomes:
            try:
                self.model.record_outcomes("app:" + self.key, outcomes)
            except Exception as e:
                self.log(f"[{self.id}] outcomes not saved: {type(e).__name__}")

    def note(self, result: str, detail: str = "") -> None:
        if self.registry is not None:
            self.registry.record_seen(self.key, result, self.ws.headers.get("origin") or "", detail)

    def check_expiry(self) -> None:
        if self.expires is not None and time.time() > self.expires + LEEWAY:
            raise Refused(4403, "sign-in token: expired")

    async def on_message(self, data: dict) -> None:
        kind = data.get("type")
        if kind == "hello":
            self.sign_in(data)
            try:
                self.manifest = protocol.normalize_manifest(data.get("manifest") or {})
            except protocol.ManifestError as e:
                await self.send({"type": "error", "message": f"manifest: {e}"})
                return
            await self.add_learned(str(data.get("site") or ""))
            try:
                self.today = date.fromisoformat(str(data.get("today"))[:10])
            except ValueError:
                self.today = None
            wake = data.get("wake")
            self.wake_names = [str(n)[:40] for n in wake[:5]] if isinstance(wake, list) else []
            self.wake = wake_matcher(self.wake_names)
            self.hint = vocabulary_hint(self.manifest)
            # Told the wake words, Whisper writes "Hey RX" and not "HRX" or "Hay.x".
            self.wake_hint = ", ".join(self.wake_names) + ". " + self.hint
            self.names, self.common = names_of(self.manifest), common_words(self.manifest)
            self.can_ask = bool(data.get("asks"))
            m = self.manifest
            if self.registry is not None:
                self.note("ok")
                self.registry.record_described(self.key, self.ws.headers.get("origin") or "", m)
            self.log(f"[{self.id}] app {m['app']['name']!r}: {len(m['screens'])} screens, "
                     f"{len(m['queries'])} queries, {len(m['actions'])} actions, "
                     f"{len(m['tasks'])} tasks")
            for warning in m["warnings"]:
                self.log(f"[{self.id}] warning: {warning}")
            self.page = str(data.get("page") or "") or None
            resumed, late = False, None
            if self.memory is None:
                self.memory, resumed = self.memories.open(
                    data.get("resume") if isinstance(data.get("resume"), str) else None,
                    self.who, self.ws.headers.get("origin"))
                late = self.memory.attach(self.post)
                self.memory.session = self
                self.run = self.memory.run
            ready = {"type": "ready", "session": self.id, "protocol": protocol.PROTOCOL_VERSION,
                     "stt": self.transcriber is not None, "llm": self.planner.llm is not None,
                     "resume": self.memory.token, "resumed": resumed}
            if resumed:
                ready["history"] = [{"text": t, "say": s} for t, s in self.memory.history]
            if self.routines is not None:
                mine = await asyncio.get_running_loop().run_in_executor(None, self.routines.for_command, self.key)
                if mine:
                    ready["routines"] = [r["phrase"] for r in mine]
            if m["warnings"]:
                ready["warnings"] = m["warnings"]
            if self.run:
                ready["running"] = {"text": self.run.text, "voice": self.run.voice}
            if self.expires is not None:
                ready["expires_in"] = max(0, round(self.expires - time.time()))
            await self.send(ready)
            if late:
                await self.send(late)       # finished while the new page was loading
        elif self.manifest is None:
            await self.send({"type": "error", "message": "send hello first"})
        elif kind == "text":
            self.asked = False
            await self.start_command(str(data.get("text") or "").strip(), data.get("context"),
                                     spoken=bool(data.get("voice")))
        elif kind == "misheard":
            if self.asked:
                self.asked = False
                self.count(False, "misheard", voice=True)
        elif kind == "wrong":
            if isinstance(data.get("ref"), (int, float)):
                self.stats.mark_wrong(self.key, self.who, float(data["ref"]))
                if where := self.learnt.pop(float(data["ref"]), None):
                    self.phrases.forget(self.key, self.who, *where)
        elif kind == "context":
            self.context = protocol.normalize_context(data.get("context"))
        elif kind == "audio_start":
            await self.start_audio(data)
        elif kind == "audio_end":
            if self.utterance is not None:
                await self.end_audio("stopped")
        elif kind == "result":
            fut = self.pending.pop(str(data.get("id")), None)
            if fut and not fut.done():
                self.report_locators(data.get("used"))
                fut.set_result({"ok": bool(data.get("ok")), "data": data.get("data"),
                                "error": data.get("error"),
                                "declined": bool(data.get("declined"))})
        elif kind == "used":
            self.report_locators(data.get("used"))
        elif kind == "cancel":
            if self.run:
                self.run.stop.set()
            for fut in list(self.pending.values()):
                if not fut.done():
                    fut.set_result({"ok": False, "declined": True, "error": "cancelled"})
            if self.utterance is not None:
                self.utterance.close()
                self.utterance = None
        else:
            await self.send({"type": "error", "message": f"unknown message type {kind!r}"})

    # -- voice ------------------------------------------------------------------
    async def start_audio(self, data: dict) -> None:
        self.check_expiry()
        if self.transcriber is None:
            await self.send({"type": "error", "code": "no_speech_engine",
                             "message": "speech recognition is off on this "
                                                         "server; use the browser's or type"})
            return
        answer = data.get("purpose") == "answer"
        if data.get("wake") and self.wake_transcriber is None:
            await self.send({"type": "error", "code": "no_wake",
                             "message": "Always listening needs the speech model on the server itself. "
                                        "Press the mic to talk instead."})
            return
        if data.get("wake") and self.wake is None:      # or everything said would be a command
            await self.send({"type": "error", "code": "no_wake",
                             "message": "Always listening needs a wake word, such as \"Hey Acme\"."})
            return
        if self.busy and not data.get("wake") and not answer:
            await self.send({"type": "error", "message": "busy with the last command"})
            return
        if getattr(self.transcriber, "overloaded", False) and not answer:
            self.count(False, "speech_busy", voice=True)
            await self.send({"type": "error", "code": "speech_busy",
                             "message": "Many people are talking right now. "
                                                         "Try again in a moment, or type."})
            return
        if self.utterance:
            self.utterance.close()
        # They are about to speak: have the model's connection open by the time they stop.
        if warm := getattr(self.planner.llm, "warm_up", None):
            MODELS.submit(warm)
        self.audio_context = data.get("context") or {}
        self.audio_answer = answer
        self.audio_wake = bool(data.get("wake")) and not answer
        self.audio_continuous = bool(data.get("continuous")) and not answer
        self.utterance = Utterance(self.wake_transcriber if self.audio_wake else self.transcriber,
                                   "Yes. No. Yes, do it. No, cancel." if answer
                                   else self.wake_hint if self.audio_wake else self.hint,
                                   silence_after=0.6 if answer else 1.0,
                                   no_speech_timeout=WAKE_CHUNK if self.audio_wake else 8.0)
        await self.send({"type": "listening", "wake": self.audio_wake, "answer": answer})

    async def on_audio(self, chunk: bytes) -> None:
        u = self.utterance
        if u is None or self._finishing:
            return
        self.check_expiry()
        if self.busy and not self.audio_answer:   # ignore the room while working
            return
        status = u.feed(chunk)
        if len(u.rms) % 8 == 0:
            await self.send({"type": "level", "level": round(u.level, 2)})
        text = u.partial()
        if text and not self.audio_wake:
            await self.send({"type": "partial", "text": text})
        if status:
            await self.end_audio(status)

    async def end_audio(self, status: str) -> None:
        u = self.utterance
        if u is None:
            return
        self._finishing = True
        try:
            text = await asyncio.get_running_loop().run_in_executor(SPEECH, u.finish)
        except Exception as e:
            self.log(f"[{self.id}] speech failed: {e!r}")
            if not self.audio_answer:
                self.count(False, "speech_failed", voice=True)
            self.utterance, self.audio_answer = None, False
            await self.send({"type": "error", "code": "speech_failed",
                             "message": "I couldn't turn that into text. Please try again."})
            return
        finally:
            self._finishing = False
        stt_ms = round((time.perf_counter() - u.ended_at) * 1000)
        if self.audio_answer:
            self.utterance, self.audio_answer = None, False
            await self.send({"type": "answer", "text": text, "yes": yes_or_no(text)})
            return
        wake = self.audio_wake
        if wake:      # keep listening for the next sentence
            # Quiet is thrown away every half minute, so listening all day costs no memory.
            self.utterance = Utterance(self.wake_transcriber, self.wake_hint, no_speech_timeout=WAKE_CHUNK,
                                       threshold=u.room())
        else:
            self.utterance = None
        if not text:
            if not wake:
                if not self.audio_continuous:
                    self.count(False, "unheard", voice=True)
                await self.send({"type": "no_speech"})
            return
        if wake:
            named, rest = self.wake(text)
            if not named:
                await self.send({"type": "ignored", "text": text})
                return
            # The small local model can write "Hey RX." and leave out the Hindi that follows.
            more = self.wake_transcriber is not self.transcriber and len(u.said()) > WAKE_ONLY * 16000
            if not rest and not more:
                await self.send({"type": "heard", "text": text, "wake_only": True})
                return
            text = rest
            if self.wake_transcriber is not self.transcriber:       # this one was for us: hear it well
                try:
                    better = await asyncio.get_running_loop().run_in_executor(
                        SPEECH, lambda: self.transcriber.transcribe(u.said(), hint=self.wake_hint))
                except Exception as e:
                    self.log(f"[{self.id}] speech failed: {type(e).__name__}")
                    better = ""
                if better:
                    named, rest = self.wake(better)
                    text = (rest if named else better) or text
            if not text:
                await self.send({"type": "heard", "text": self.wake_names[0], "wake_only": True})
                return
        sure = getattr(text, "confidence", None)
        named, certain = await asyncio.get_running_loop().run_in_executor(
            SPEECH, fix_names, str(text), self.names, self.common)
        ask = self.can_ask and not wake and not DICTATION.match(str(named))
        if certain or ask:                  # nobody to ask: leave a likely name as it was heard
            text = named
        text = tidy(str(text))
        # A name the app never mentioned would become a filter unchecked: ask first.
        odd = ask and bool(unknown_values(str(text), self.manifest, self.names, self.today))
        if ask and (not certain or odd or sure is not None and sure < UNSURE):
            self.asked = True
            await self.send({"type": "unsure", "text": text})     # comes back as text if it's right
            return
        await self.send({"type": "heard", "text": text, "stt_ms": stt_ms})
        await self.start_command(text, self.audio_context, stt_ms=stt_ms)

    # -- commands ---------------------------------------------------------------
    async def start_command(self, text: str, context, stt_ms: int | None = None,
                            spoken: bool = False) -> None:
        spoken = spoken or stt_ms is not None
        if not text:
            await self.send({"type": "done", "ok": False, "say": "I didn't catch that."})
            return
        if self.busy:
            await self.send({"type": "error", "message": "busy with the last command"})
            return
        self.check_expiry()
        if STOP_LISTENING.fullmatch(text):
            await self.send({"type": "done", "ok": True, "say": "Okay, I've stopped listening.",
                             "path": "none", "stop_listening": True})
            return
        if WHAT_CAN_I_SAY.fullmatch(text.strip()):     # the page knows; nothing is counted or charged
            await self.send({"type": "done", "ok": True, "say": "Here's what you can say.",
                             "path": "none", "help": True})
            return
        refused = why = None
        if len(text) > MAX_COMMAND:
            refused = "That's too long for one command."
        elif self.key in self.settings.paused:
            refused, why = "Voice is switched off for this app.", "paused"
        elif (cap := self.settings.monthly_limits.get(self.key)) and self.stats.month_count(self.key) >= cap:
            refused, why = "This app has used all its voice commands for the month.", "over_limit"
        elif not self.limits.command(self.who):
            refused = "That's a lot of commands. Please wait a moment and try again."
        if why == "over_limit":
            self.check_limit()
        if refused:
            self.count(False, why if why else "too_long" if len(text) > MAX_COMMAND else "too_many",
                       voice=spoken)
            await self.send({"type": "done", "ok": False, "say": refused, "path": "none"})
            return
        if context:
            self.context = protocol.normalize_context(context)
        self.run = self.memory.run = Run(text, spoken)
        await self.send({"type": "thinking"})
        task = asyncio.create_task(self.run_command(self.run, dict(self.context), stt_ms))
        self._tasks.add(task)                  # keep a reference, or it may be thrown away
        task.add_done_callback(self._tasks.discard)

    def check_limit(self) -> None:
        if self.warn is not None and self.settings.monthly_limits.get(self.key):
            self.loop.run_in_executor(None, self.warn, self.key)

    async def next_page(self, run: Run) -> Session | None:
        """The connection to use now: this one, or that of the page that replaced it."""
        until = self.loop.time() + PAGE_LOAD
        while not run.stop.is_set():
            if not self.gone:
                return self
            now = self.memory.session
            if now is not None and not now.gone and now.loop is self.loop:
                return now
            if self.loop.time() > until:
                return None
            await asyncio.sleep(0.03)
        return None

    async def call_app(self, run: Run, tool: str, args: dict, confirm: bool,
                       names: dict | None = None) -> dict:
        """Run a call on whichever page is open, and wait for the page it leads to."""
        page = await self.next_page(run)
        if page is None:
            return {"ok": False, "error": "disconnected"}
        run.kind, run.target = self.about(tool, args)
        asked = time.perf_counter()
        r = await page.call(tool, args, confirm, names=names)
        self.note_change(tool, args, confirm, r)
        if confirm:
            run.waited += time.perf_counter() - asked      # the person was thinking, not us
            run.unanswered = run.unanswered or bool(r.get("late"))
        if not page.gone or r.get("declined"):
            return r
        after = await page.next_page(run)
        if after is None:
            return r
        # A learned call may still have its question to ask on the new page: give the person time.
        asking = confirm and self.target_of(tool, args) is not None
        look = await after.call("look", {}, False, timeout=CONFIRM_TIMEOUT if asking else 8)
        if look.get("declined"):
            return look
        if not r.get("left") and after.page == page.page:
            # Only the connection dropped. Nobody can say whether it was done.
            return {**look, "ok": False, "error": "the connection was lost; check on the screen "
                                                  "whether that worked before trying it again"}
        for _ in range(3):                # setting filters there may load the page once more
            if not look.get("left"):
                break
            again = await after.next_page(run)
            if again is None:
                break
            after = again
            look = await after.call("look", {}, False, timeout=8)
        data = look.get("data")
        problem = data.pop("problem", None) if isinstance(data, dict) else None
        return {**look, "ok": not problem, "error": problem}

    def target_of(self, tool: str, args: dict) -> dict | None:
        return self.targets.get((tool, str(args.get("screen") or args.get("name") or "")))

    def about(self, tool: str, args: dict) -> tuple[str, str]:
        """What a call is about, for the dashboard: (kind, title). Only titles the app declared:
        those read off a page could contain anything, such as a customer's name."""
        kind = {"navigate": "screen", "query": "query", "action": "action", "task": "task",
                "search": "search"}.get(tool, "page")
        if kind == "search":
            return kind, ""
        group = {"screen": "screens", "query": "queries"}.get(kind, kind + "s")
        if kind == "page":
            return kind, ""
        item = protocol.find(self.manifest, group, str(args.get("screen") or args.get("name") or ""))
        private = not item or item.get("auto") or self.target_of(tool, args)      # read off their site
        return kind, "" if private else str(item.get("title") or "")

    def note_change(self, tool: str, args: dict, confirm: bool, r: dict) -> None:
        """Keep the list of what voice changed: actions, tasks and anything that asked first."""
        if r.get("ok") and (confirm or tool in ("action", "task")):
            self.stats.changed(self.key, self.who, self.about(tool, args)[1])

    def count(self, ok: bool, reason: str = "", **details) -> float | None:
        return self.stats.record(self.key, self.who, ok, reason, **details)

    async def call(self, tool: str, args: dict, confirm: bool,
                   timeout: float | None = None, names: dict | None = None) -> dict:
        """Have this page do something and wait for the outcome."""
        cid = f"c{next(self._ids)}"
        fut = self.pending[cid] = self.loop.create_future()
        target = self.target_of(tool, args)
        if tool == "navigate" or target:           # it may open another page
            self.navigating.add(cid)
        try:
            await self.send({"type": "call", "id": cid, "tool": tool, "args": args,
                             "confirm": confirm, **({"names": names} if names else {}),
                             **({"target": target} if target else {})})
            return await asyncio.wait_for(
                fut, timeout or (CONFIRM_TIMEOUT if confirm else CALL_TIMEOUT))
        except asyncio.TimeoutError:
            return {"ok": False, "error": "the app didn't answer in time", "late": True}
        finally:
            self.pending.pop(cid, None)
            self.navigating.discard(cid)

    async def ask_model(self, run: Run, messages: list[dict]) -> str | None:
        """The model's reply, or None when the person pressed stop first."""
        reply = self.loop.run_in_executor(MODELS, self.planner.llm.chat, list(messages))
        stopped = asyncio.ensure_future(run.stop.wait())
        await asyncio.wait({reply, stopped}, return_when=asyncio.FIRST_COMPLETED)
        stopped.cancel()
        if reply.done():
            return reply.result()
        reply.add_done_callback(lambda f: f.cancelled() or f.exception())     # nobody's waiting
        return None

    async def plan(self, run: Run, context: dict, manifest: dict) -> Outcome:
        steps = self.planner.steps(run.text, manifest, context, today=self.today,
                                   history=list(self.memory.history),
                                   should_stop=run.stop.is_set)
        return await self.carry_out(run, steps)

    def phrase_of(self, text: str, context: dict) -> tuple[str, str]:
        return str(context.get("screen") or context.get("title") or ""), phrases.normalize(text)

    async def plan_or_recall(self, run: Run, context: dict,
                             manifest: dict | None = None) -> tuple[Outcome, tuple | None]:
        """The outcome, and the remembered phrase behind it, if any."""
        manifest = manifest or self.manifest
        if self.phrases is None or intents.match(run.text, manifest, self.today or date.today()):
            return await self.plan(run, context, manifest), None
        where = self.phrase_of(run.text, context)
        loop = asyncio.get_running_loop()
        known = await loop.run_in_executor(None, self.phrases.find, self.key, self.who, *where)
        if known:
            out = await self.carry_out(run, self.planner.recall(known, manifest, context))
            if not out.ok:
                await loop.run_in_executor(None, self.phrases.forget, self.key, self.who, *where)
            if out.reason != "forgotten":
                return out, where
        out = await self.plan(run, context, manifest)
        if out.ok and out.repeat and not out.reason:
            await loop.run_in_executor(None, self.phrases.remember, self.key, self.who, *where, out.repeat)
            return out, where
        return out, None

    async def carry_out(self, run: Run, steps) -> Outcome:
        answer, error = None, None
        while True:
            try:
                step = steps.throw(error) if error else steps.send(answer)
            except StopIteration as end:
                return end.value
            answer, error = None, None
            if step.kind == "call":
                answer = await self.call_app(run, step.tool, step.args, step.confirm,
                                             step.names)
                data = answer.get("data")
                if isinstance(data, dict) and isinstance(data.get("context"), dict):
                    run.seen = data["context"]
            elif step.kind == "say":
                (self.memory.session or self).post({"type": "say", "text": step.text})
            else:
                try:
                    answer = await self.ask_model(run, step.messages)
                except Exception as e:
                    error = e
                if answer is None and error is None:
                    steps.close()
                    return Outcome(False, "Stopped.", "model", reason="stopped")

    async def run_one(self, run: Run, context: dict, stt_ms: int | None,
                      manifest: dict | None = None) -> dict | None:
        """Carry out one command and count it. The reply, or None when nobody is left to hear it."""
        t0 = time.perf_counter()
        out, remembered = await self.plan_or_recall(run, context, manifest)
        if self.gone and self.memory.session is None and not out.ok:
            self.count(False, "page_closed", path=out.path, voice=run.voice, kind=run.kind,
                       target=run.target)
            return None
        timing = dict(out.timing)
        if stt_ms is not None:
            timing["stt_ms"] = stt_ms
        timing["server_ms"] = round((time.perf_counter() - t0) * 1000)
        reason = "stopped" if run.stop.is_set() and not out.ok else \
            "unanswered" if run.unanswered else out.reason
        run.reason = reason
        ref = self.count(out.ok, reason, path=out.path, voice=run.voice, kind=run.kind,
                   target=run.target, text=run.text,
                   tokens=(timing.get("tokens_in", 0), timing.get("tokens_out", 0)),
                   model=timing.get("model", ""),
                   ms=max(0, round(timing["server_ms"] - run.waited * 1000)) + (stt_ms or 0))
        self.memory.add(run.text, out.say)
        self.check_limit()
        if ref and remembered:
            self.learnt = {ref: remembered}
        said = f": {run.text!r} -> {out.say!r}" if self.settings.log_speech else ""
        self.log(f"[{self.id}] {out.path}, {'ok' if out.ok else 'not done'}, "
                 f"{out.calls} call(s), {timing['server_ms']} ms"
                 + (f" (speech {stt_ms} ms)" if stt_ms is not None else "")
                 + (f" (model {timing['model_s']} s in {timing['model_rounds']} round(s))"
                    if timing.get("model_rounds") else "") + said)
        done = {"type": "done", "ok": out.ok, "say": out.say, "path": out.path,
                "timing": timing, **({"ref": ref} if ref else {})}
        return done

    async def run_routine(self, run: Run, context: dict, steps: list[str], stt_ms: int | None) -> dict | None:
        """Each step as its own command, on whatever page is open by then. Stops at the first that
        doesn't work, is declined or is refused."""
        done: dict = {}
        said = []
        for n, text in enumerate(steps, 1):
            where = f"Step {n} of {len(steps)}"
            if run.stop.is_set():
                return {"type": "done", "ok": False, "say": "Stopped."}
            if (cap := self.settings.monthly_limits.get(self.key)) and self.stats.month_count(self.key) >= cap:
                self.check_limit()
                return {"type": "done", "ok": False,
                        "say": f"{where} wasn't run: this app has used all its voice commands for the month."}
            page = await self.next_page(run)
            if page is None:
                return None
            step = Run(text, run.voice)
            step.stop = run.stop
            (self.memory.session or self).post({"type": "say", "text": f"{where}: {text}"})
            done = await self.run_one(step, context, stt_ms if n == 1 else None, page.manifest)
            if done is None:
                return None
            context = protocol.normalize_context(step.seen) if step.seen else context
            if step.reason == "declined":                 # "no" ends the whole routine
                return {**done, "say": f"Stopped at step {n} of {len(steps)}. {done['say']}"}
            if not done["ok"] or result_of(True, step.reason) == "failed":
                return {**done, "ok": False, "say": f"{where} didn't work. {done['say']}"}
            said.append(done["say"])
        return {**done, "say": " ".join(x for x in said if x)}

    async def run_command(self, run: Run, context: dict, stt_ms: int | None) -> None:
        try:
            found = None
            if self.routines is not None:
                mine = await asyncio.get_running_loop().run_in_executor(None, self.routines.for_command, self.key)
                found = routines.match(run.text, mine)
            if found:
                done = await self.run_routine(run, context, found[1], stt_ms)
            else:
                done = await self.run_one(run, context, stt_ms)
            if done is None:
                return                        # the page closed halfway: nothing to report
        except Exception as e:     # never leave the app waiting
            self.log(f"[{self.id}] command failed: {type(e).__name__}"
                     + (f": {e}" if self.settings.log_speech else ""))
            self.count(False, "server_error", voice=run.voice, text=run.text)
            done = {"type": "done", "ok": False, "say": "Something went wrong on the server."}
        finally:
            # Before the reply, so the next command is accepted.
            for s in (self, self.memory.session):
                if s is not None and s.run is run:
                    s.run = None
            self.memory.run = None
        self.memory.finished(done)
