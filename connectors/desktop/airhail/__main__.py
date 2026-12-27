"""Command line entry point:  python -m airhail "open notepad and type hello" """

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .screen import set_dpi_aware

# Must happen before anything reads screen or mouse coordinates.
set_dpi_aware()

from . import fastpath, screen, uitree  # noqa: E402
from airhail_core import timing  # noqa: E402
from .agent import PLAN_SCHEMA, Agent  # noqa: E402
from .browser import Browser  # noqa: E402
from .console import ANSWER, EOF, TALK, Console  # noqa: E402
from .executor import Executor  # noqa: E402
from .hotkey import DEFAULT_HOTKEY, HotkeyError, parse_hotkey, pretty  # noqa: E402
from airhail_core.llm import (PROVIDER_NAMES, FallbackLLM, LLMClient, LLMError,  # noqa: E402
                  get_provider, parse_fallbacks, pick_provider)
from .overlay import Overlay  # noqa: E402
from .safety import Guard, keep_focus  # noqa: E402
from .stream import ScreenStream  # noqa: E402
from . import live as live_mod  # noqa: E402
from . import tray as tray_mod  # noqa: E402


def load_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    # The app used to be called Freefall: keep old FREEFALL_* settings working.
    renamed = []
    for key, value in list(os.environ.items()):
        if key.upper().startswith("FREEFALL_"):
            new = "AIRHAIL_" + key[len("FREEFALL_"):]
            if new not in os.environ:
                os.environ[new] = value
                renamed.append(key)
    if renamed:
        print(f"Note: rename {', '.join(sorted(renamed))} to AIRHAIL_... in your .env "
              f"(the old names still work for now).")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="airhail",
                                description="Voice/text controlled computer-use agent for Windows")
    p.add_argument("task", nargs="*", help="what to do; leave empty for interactive mode")
    p.add_argument("--provider", choices=PROVIDER_NAMES, default=None,
                   help="LLM provider (default: gemini if GEMINI_API_KEY is set, else openrouter)")
    p.add_argument("--model", help="model id (default depends on provider)")
    p.add_argument("--voice", action="store_true",
                   help="talk to it: press the talk shortcut anywhere (or Enter) and speak")
    p.add_argument("--hotkey", default=None,
                   help=f"talk shortcut, e.g. ctrl+alt+shift+k or pause "
                        f"(default: AIRHAIL_HOTKEY from .env, else {DEFAULT_HOTKEY})")
    p.add_argument("--speak", action="store_true", help="read results aloud (on with --voice)")
    p.add_argument("--whisper", default="base", help="speech model size: tiny/base/small/medium")
    p.add_argument("--language", default=None,
                   help="spoken language: en (default, fastest), hi, ... or auto to detect "
                        "(adds about 1-2 s); also AIRHAIL_LANGUAGE in .env")
    p.add_argument("--no-overlay", action="store_true", help="hide the on-screen status box")
    p.add_argument("--dry-run", action="store_true", help="show actions without doing them")
    p.add_argument("--max-steps", type=int, default=25)
    p.add_argument("--screenshots", choices=("auto", "always", "never"), default="auto",
                   help="auto: send a screenshot only when likely needed (fastest); "
                        "always: every step (most robust); never: element list only")
    p.add_argument("--no-screenshot", action="store_true", help="same as --screenshots never")
    p.add_argument("--max-width", type=int, default=1024, help="screenshot width sent to the model")
    p.add_argument("--capture-fps", type=float, default=4.0,
                   help="continuous screen capture rate while working (0 = off, take a "
                        "screenshot each time instead)")
    p.add_argument("--live", action="store_true",
                   default=os.environ.get("AIRHAIL_LIVE", "").lower() in ("1", "true", "yes"),
                   help="live mode: keep a streaming session with Gemini Live (screen frames, "
                        "your voice and actions as tools). Needs GEMINI_API_KEY. Falls back to "
                        "the normal step loop if it can't connect")
    p.add_argument("--live-model", default=None,
                   help=f"Gemini Live model (default: {live_mod.DEFAULT_MODEL})")
    p.add_argument("--highlight-ms", type=int,
                   default=int(os.environ.get("AIRHAIL_HIGHLIGHT_MS", "350")),
                   help="show each click/typing target this long before acting "
                        "(0 = off; the frame is gone before the action happens)")
    p.add_argument("--listen", choices=["after-task", "always", "hotkey"],
                   default=os.environ.get("AIRHAIL_LISTEN", "after-task"),
                   help="voice mode: after-task = start listening again by itself after "
                        "each command (default); always = keep listening, commands start "
                        "with 'AirHail'; hotkey = only when you press the talk shortcut")
    p.add_argument("--tray", action="store_true",
                   help="run in the system tray with no console window (use pythonw.exe). "
                        "Talk with the shortcut, or type commands from the tray menu")
    p.add_argument("--no-fastpath", action="store_true",
                   help="always use the model, even for simple commands like 'open notepad'")
    p.add_argument("--no-timing", action="store_true", help="hide the ⏱ timing lines")
    p.add_argument("--fallback", default=None, metavar="LIST",
                   help="backup models used when the main one fails, e.g. "
                        "'openrouter:nvidia/nemotron-3.5-super-vl:free, gemini' "
                        "(also AIRHAIL_FALLBACK in .env)")
    p.add_argument("--no-browser", action="store_true",
                   help="open web pages in your default browser instead of the AirHail browser")
    p.add_argument("--no-schema", action="store_true",
                   help="don't ask the API for strict JSON replies")
    p.add_argument("--list-models", action="store_true", help="list the provider's models and exit")
    return p




def meter(level: float, width: int = 20) -> str:
    filled = int(round(level * width))
    return "█" * filled + "░" * (width - filled)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(argv)
    log_path = None
    if args.tray:
        if tray_mod.already_running():
            tray_mod.message_box("AirHail is already running. Look for its icon in the "
                                 "system tray (bottom-right, you may need the ^ arrow).")
            return 1
        log_path = tray_mod.redirect_output()
        print(f"\n===== AirHail tray started {time.strftime('%Y-%m-%d %H:%M:%S')} =====")
        args.no_overlay = False          # the status box is the only window in tray mode
        args.task = []
    load_env()
    provider = get_provider(pick_provider(args.provider))

    try:
        primary = LLMClient(provider, args.model, schema=None if args.no_schema else PLAN_SCHEMA)
    except LLMError as e:
        print(f"Error: {e}")
        return 2

    if args.list_models:
        for m in primary.list_models():
            print(m)
        return 0

    spec = args.fallback if args.fallback is not None else os.environ.get("AIRHAIL_FALLBACK", "")
    try:
        backups = parse_fallbacks(spec)
    except ValueError as e:
        print(f"Error: {e}")
        return 2
    llm = FallbackLLM(primary, backups)

    # Voice set-up happens before the console reader starts, so the install
    # question can use a plain input().
    voice = None
    if args.voice:
        from . import voice as voice_mod
        try:
            if args.tray:   # no console to ask "install now?": just check
                voice_mod.ensure_voice_packages(ask=lambda prompt: "n")
            else:
                voice_mod.ensure_voice_packages()
            recorder = voice_mod.Recorder()
        except voice_mod.VoiceUnavailable as e:
            print(e)
            if not args.tray:
                return 2
            tray_mod.message_box(f"Voice is unavailable, so AirHail starts with typed "
                                 f"commands only.\n\n{e}")
            args.voice = False
        language = args.language or os.environ.get("AIRHAIL_LANGUAGE") or "en"
        transcriber = voice_mod.Transcriber(args.whisper, language)
        voice = (voice_mod, recorder, transcriber)

    hotkey = args.hotkey or os.environ.get("AIRHAIL_HOTKEY") or DEFAULT_HOTKEY
    try:
        parse_hotkey(hotkey)
    except HotkeyError as e:
        print(f"Bad talk shortcut {hotkey!r}: {e}")
        return 2
    holder = {}    # the overlay doesn't exist yet when the console starts

    def open_type_box() -> None:
        ov = holder.get("overlay")
        if ov is not None:
            ov.prompt_text(console.put)

    console = Console(voice=bool(voice), hotkey=hotkey, stdin=not args.tray,
                      on_hotkey=open_type_box if args.tray else None)
    if args.tray:
        talk_keys = pretty(hotkey) if console.hotkey_ok else "the tray menu"
        hint = (f"Ready - press {talk_keys} to talk" if voice
                else f"Ready - press {talk_keys} to type a command")
    else:
        talk_keys = f"{pretty(hotkey)} or Enter" if console.hotkey_ok else "Enter"
        hint = (f"Ready - press {talk_keys} to talk" if voice
                else "Ready - type a command in the console")
    overlay = Overlay(enabled=not args.no_overlay, idle_hint=hint)
    holder["overlay"] = overlay
    speaker = None
    if voice or args.speak:
        from .voice import Speaker
        speaker = Speaker()

    shot_mode = "never" if args.no_screenshot else args.screenshots
    show_timing = not args.no_timing
    pool = ThreadPoolExecutor(max_workers=1)
    # Continuous capture: keeps the latest frame ready while a command runs.
    stream = ScreenStream(fps=args.capture_fps) if args.capture_fps > 0 else None
    screen.use_stream(stream)
    if stream is not None:
        # AirHail's own status box and console updating aren't screen changes.
        stream.ignore = lambda: overlay.rects() + [r for r in [screen.console_rect()] if r]

    browser = None if args.no_browser else Browser(max_width=args.max_width)

    # The first look at the screen can be taken while you're still talking (voice
    # mode). It's used only if nothing on screen changed since it was taken.
    prefetched: dict = {"obs": None, "at": 0.0}

    def observe():
        p, prefetched["obs"] = prefetched["obs"], None
        if p is not None and stream is not None and stream.running \
                and stream.last_change() < prefetched["at"]:
            shot, ui, note = p
            timing.note(f"(observe ready before you finished talking; took {note})")
            return shot, ui
        shot, ui, note = observe_now()
        timing.note(f"(observe = {note})")
        return shot, ui

    def prefetch_observe() -> None:
        """Look at the screen now, for the first step of the coming command."""
        if stream is None:
            return       # without continuous capture there's no way to tell if it's stale
        stream.start()
        stream.frame(newer_than=time.monotonic(), timeout=0.6)   # a current frame first
        at = time.monotonic()
        try:
            if browser is not None and browser.running:
                browser.active = False
                browser.active = browser.is_foreground()
            prefetched["obs"] = observe_now()
            prefetched["at"] = at
        except Exception:
            prefetched["obs"] = None

    def drop_prefetch() -> None:
        """Nothing was said: forget the early look and stop capturing."""
        prefetched["obs"] = None
        if stream is not None:
            stream.pause()

    def observe_now():
        """Returns (screenshot, ui, timing note)."""
        if browser is not None and browser.running and browser.active:
            t0 = time.perf_counter()
            try:
                shot, ui = browser.observe(with_image=shot_mode != "never")
            except Exception as e:  # the user closed the browser, a page crashed ...
                print(f"  (browser unavailable: {str(e).splitlines()[0][:100]})")
                browser.active = False
            else:
                if shot is not None:
                    screen.draw_markers(shot, ui.elements)
                return shot, ui, f"page {time.perf_counter() - t0:.2f}s"
        # Screenshot on a worker thread while UI Automation runs here: both at once.
        mon = screen.active_monitor()
        t0 = time.perf_counter()
        fut = pool.submit(screen.capture, args.max_width) if shot_mode != "never" else None
        ui = uitree.snapshot((mon.left, mon.top, mon.width, mon.height))
        t_tree = time.perf_counter() - t0
        shot = fut.result() if fut else None
        source = "live frame" if stream is not None and stream.running else "screenshot in parallel"
        if shot is not None:
            screen.draw_markers(shot, ui.elements)
        return shot, ui, f"ui tree {t_tree:.2f}s, {source}"

    guard = Guard()

    CONFIRM_TIMEOUT = 60   # no answer in time = no

    def ask_user(state: str, detail: str, buttons, console_prompt: str,
                 timeout: float | None) -> str | None:
        """Ask in the overlay (buttons) and the console (typed answer) at once; the
        first answer wins. None = timed out or stopped with Esc Esc."""
        if not overlay.enabled:
            console_prompt = console_prompt.replace("the box at the bottom-right, or ", "")
        overlay.ask(state, detail, buttons, console.feed, timeout)
        if voice:
            voice[0].beep("error")
        with keep_focus():
            ans = console.ask(console_prompt, timeout=timeout, cancel=lambda: guard.stopped)
        overlay.end_ask()
        guard.resync()  # moving the mouse to answer isn't a takeover
        if ans is None:
            print("(no answer: counted as no)" if not guard.stopped else "(stopped)")
        elif ans.startswith(ANSWER):   # a button: echo it so the console log reads well
            ans = ans[len(ANSWER):]
            print(f"[{dict((v, l) for l, v in buttons)[ans]} clicked]")
        return ans

    def confirm(desc: str, reason: str) -> bool:
        ans = ask_user("confirm", f"{desc}  (because {reason})",
                       [("Allow", "y"), ("Deny", "n")],
                       f"\n  ⚠ Allow: {desc}?  (because {reason})\n"
                       f"    Answer in the box at the bottom-right, or type y/n here: ",
                       CONFIRM_TIMEOUT)
        allowed = (ans or "").strip().lower() in ("y", "yes")
        overlay.set("working", "Continuing..." if allowed else "Skipped that action")
        return allowed

    def on_pause() -> bool:
        ans = ask_user("paused", "You moved the mouse, so I paused.",
                       [("Resume", ""), ("Stop", "q")],
                       "\n  ⏸ You moved the mouse, so I paused.\n"
                       "    Answer in the box at the bottom-right, or press Enter = resume, "
                       "q = stop: ", None)
        resume = ans is not None and ans.strip().lower() not in ("q", "quit", "stop")
        overlay.set("working", "Resuming..." if resume else "Stopping")
        return resume

    executor = Executor(guard, confirm, on_pause, dry_run=args.dry_run, browser=browser,
                        highlighter=overlay if overlay.enabled else None,
                        highlight_ms=args.highlight_ms)
    agent = Agent(llm, observe, executor, max_steps=args.max_steps, screenshot_mode=shot_mode,
                  on_status=overlay.set, timing=show_timing)

    live = None
    if args.live:
        why = live_mod.live_available()
        if why:
            print(f"⚠ {why}\n  Using the normal step-by-step mode instead.")
        else:
            live = live_mod.LiveAgent(observe, executor, stream=stream, model=args.live_model,
                                      speak=bool(voice) or args.speak, on_status=overlay.set)
            if stream is None:
                print("⚠ Live mode works best with continuous capture (--capture-fps > 0).")

    def run_live(task: str | None, audio, streamed: bool = False) -> str | None:
        """Run a command in live mode. None = live mode failed, use the step loop."""
        nonlocal live
        overlay.set("live", task or "listening")
        try:
            result = live.run(task, audio=audio, should_stop=lambda: guard.stopped,
                              streamed=streamed)
        except live_mod.LiveError as e:
            print(f"  ⚠ Live mode unavailable ({e}). Using the normal step loop.")
            return None
        if result.startswith("Live connection closed") and task:
            print(f"  ⚠ {result} Finishing with the normal step loop.")
            return None
        return result

    # Hands-free voice: listen again by itself (after each command, or all the time).
    hands_free = {"mode": args.listen if voice else "hotkey",
                  "next": False,     # start listening now, without the shortcut
                  "wake": False}     # only sentences that start with "AirHail" count

    tray = None
    if args.tray:
        try:
            tray = tray_mod.Tray(
                on_talk=console.talk if voice else None,
                talk_label=f"Talk ({pretty(hotkey)})" if console.hotkey_ok else "Talk",
                on_type=open_type_box,
                on_stop=guard.stop_event.set,
                on_hands_free=(lambda: console.put(
                    "listen after-task" if hands_free["mode"] == "always" else "listen always"))
                if voice else None,
                hands_free_state=lambda: hands_free["mode"] == "always",
                on_live=(lambda: console.put("live off" if live is not None else "live on"))
                if live_mod.live_available() is None else None,
                live_state=lambda: live is not None,
                on_quit=lambda: (guard.stop_event.set(), console.quit()),
                argv=argv, log_path=log_path)
            tray.start()
            overlay.add_listener(tray.on_state)
        except Exception as e:
            tray_mod.message_box(f"Couldn't create the tray icon: {e}")
            return 2

    def run_fast(actions: list[dict]) -> str | None:
        """Run a locally understood command. None = hand it to the model instead."""
        steps = " → ".join(Executor.describe(a) for a in actions)
        print(f"  ⚡ Simple command, no AI call needed: {steps}")
        overlay.set("working", f"⚡ {steps}")
        in_browser = browser is not None and browser.running and browser.active
        empty_ui = uitree.UISnapshot(source="browser" if in_browser else "desktop")
        for action in actions:
            res = executor(action, None, empty_ui)
            print(f"    -> {Executor.describe(action)}  =>  {res}")
            if res.startswith("STOPPED"):
                return "Stopped."
            if res.startswith("SKIPPED"):
                return "Cancelled: you said no."
            if not res.startswith("OK"):
                print("  (fast path failed; asking the model instead)")
                return None
        return f"Done: {steps}."

    voice_stats: dict[str, float] = {}

    heard = {"reason": ""}   # how the last listen() ended

    def listen(raw: bool = False, on_audio=None, auto: bool = False, wake: bool = False):
        """Record one spoken command with live feedback, then turn it into text.
        raw=True returns the recorded audio instead (live mode hears it directly);
        on_audio(samples) receives the audio while it's being recorded.
        auto: started by itself (hands-free), so silence just ends it quietly.
        wake: always-listening mode; only sentences starting with "AirHail" count.
        heard["reason"] says how it ended: heard, timeout, cancelled, no_wake,
        wake_only, sleep or error."""
        voice_stats.clear()
        voice_mod, recorder, transcriber = voice
        console.recorder = recorder
        heard["reason"] = "error"
        if speaker:
            speaker.wait_quiet()     # never hear our own spoken reply as a command
        guard.stop_event.clear()     # Esc Esc from now on cancels listening
        if wake:
            overlay.set("standby", f"or press {talk_keys}")
        else:
            voice_mod.beep("start")
            overlay.set("listening", "Speak now - I stop when you pause"
                        + (" (say nothing to stop listening)" if auto else ""))

        # Transcribe each phrase while you're still talking (not in live mode,
        # where the live model hears the audio itself).
        dictation = None if raw else voice_mod.Dictation(transcriber)
        if wake:
            print("  👂 Waiting for \"AirHail, ...\"  (Esc Esc to stop listening)")
        shown = [""]

        cancelled = [False]

        def tick(level: float, secs: float, speaking: bool) -> None:
            overlay.level = level
            if guard.stopped and not cancelled[0]:
                cancelled[0] = True          # Esc Esc: stop listening
                recorder.stop()
            if wake:
                return   # waiting for "AirHail ...": keep the console quiet
            label = "Hearing you " if speaking else "Listening..."
            print(f"\r  🎤 {label} {meter(level)} {secs:4.1f}s  ({talk_keys} to stop)  ",
                  end="", flush=True)
            if dictation is not None:
                so_far = dictation.partial()
                if so_far and so_far != shown[0]:
                    shown[0] = so_far
                    overlay.set("listening", f'"{so_far}" ...')

        try:
            t_rec = time.perf_counter()
            # Record on a helper thread; meanwhile this thread (which the browser
            # connection needs) reads the screen and opens the model connection.
            result: dict = {}

            def do_record():
                try:
                    result["value"] = recorder.record(
                        on_tick=tick, dictation=dictation, on_audio=on_audio,
                        no_speech_timeout=60.0 if wake else None)
                except BaseException as e:
                    result["error"] = e

            rec_thread = threading.Thread(target=do_record, name="record", daemon=True)
            rec_thread.start()
            if not wake:     # most always-on sentences aren't commands: don't prepare
                threading.Thread(target=llm.warm_up, daemon=True).start()
                prefetch_observe()
            rec_thread.join()
            if "error" in result:
                raise result["error"]
            audio, reason = result["value"]
            voice_stats["record"] = time.perf_counter() - t_rec
            voice_stats["silence"] = recorder.silence_after_speech if reason == "silence" else 0.0
            voice_stats["ended"] = time.perf_counter()
        except voice_mod.VoiceUnavailable as e:
            print(f"\n  {e}")
            overlay.set("error", str(e))
            return ""
        finally:
            print("\r" + " " * 90 + "\r", end="")
        if cancelled[0]:
            heard["reason"] = "cancelled"
            print("  🛑 Stopped listening (Esc Esc). Press the talk shortcut to talk again.")
            overlay.set("idle", "Stopped listening")
            return ""
        if audio is None:
            heard["reason"] = "timeout"
            if wake:
                return ""      # nobody spoke: keep waiting quietly
            if auto and hands_free["mode"] == "always":
                print('  👂 Back to waiting for "AirHail, ..."')
                return ""
            if auto:
                print(f"  💤 No command heard, so I stopped listening. Press {talk_keys} "
                      f"to talk again.")
                overlay.set("idle", "Stopped listening - nothing heard")
                return ""
            print("  🔇 I didn't hear anything. Try again, a bit closer to the mic.")
            overlay.set("idle", "Didn't hear anything - try again")
            voice_mod.beep("error")
            return ""
        if not wake:
            voice_mod.beep("stop")

        if raw:
            if show_timing:
                how = ("streamed to the live model while you talked" if on_audio
                       else "sent to the live model")
                print(f"  ⏱ voice: recording {voice_stats['record']:.1f}s · {how} "
                      f"(no speech-to-text step)")
            return audio
        if not transcriber.ready.is_set():
            print("  ⏳ Speech model is still loading (the first run downloads it)...")
            overlay.set("loading", "First run downloads the speech model")
        overlay.set("transcribing", f'"{dictation.partial()}" ...' if dictation.partial()
                    else f"{len(audio) / recorder.RATE:.1f}s of speech")
        print("  ✍ Understanding...", end="", flush=True)
        try:
            t_tr = time.perf_counter()
            try:
                text = dictation.finish()
            except voice_mod.VoiceUnavailable:
                text = transcriber.transcribe(audio)   # phrase by phrase failed: all at once
            voice_stats["transcribe"] = time.perf_counter() - t_tr
            voice_stats["phrases"] = dictation.phrases
        except voice_mod.VoiceUnavailable as e:
            print(f"\r  {e}")
            overlay.set("error", str(e))
            return ""
        print("\r" + " " * 40 + "\r", end="")
        if show_timing:
            print(f"  ⏱ voice: recording {voice_stats['record']:.1f}s "
                  f"(incl. {voice_stats['silence']:.1f}s waiting for silence) · "
                  f"speech-to-text {voice_stats['transcribe']:.2f}s after recording "
                  f"({voice_stats['phrases']} phrase(s), transcribed while you talked)")
        if not text:
            heard["reason"] = "timeout" if (auto or wake) else "error"
            if wake:
                return ""
            print("  🤔 I couldn't make out any words. Try again.")
            overlay.set("idle", "Couldn't make out any words - try again")
            voice_mod.beep("error")
            return ""
        if wake:
            said_name, rest = voice_mod.split_wake(text)
            if not said_name:
                heard["reason"] = "no_wake"     # not for us: ignore (and don't print it)
                return ""
            voice_mod.beep("stop")
            if not rest:
                heard["reason"] = "wake_only"   # "AirHail?" ... then the command
                print("  👂 Yes?")
                return ""
            text = rest
        if voice_mod.is_stop_phrase(text):
            heard["reason"] = "sleep"
            print(f'  💤 "{text}" - I stopped listening. Press {talk_keys} to talk again.')
            overlay.set("idle", "Stopped listening")
            return ""
        heard["reason"] = "heard"
        print(f'  🗣 You said: "{text}"')
        overlay.set("heard", f'"{text}"')
        return text

    def listen_text_from(audio) -> str:
        """Live mode failed after recording: transcribe the audio locally instead."""
        if not voice:
            return ""
        try:
            text = voice[2].transcribe(audio)
        except Exception:
            return ""
        if text:
            print(f'  🗣 You said: "{text}"')
        return text

    # -- banner -----------------------------------------------------------
    print(f"AirHail MVP  |  provider: {provider.name}  model: {llm.model}"
          f"{'  |  DRY RUN' if args.dry_run else ''}")
    if backups:
        print(f"Backup models: {llm.describe()}")
    if live is not None:
        print(f"🔴 Live mode: {live.model} (screen frames + voice stream only while a command "
              f"runs; type 'live off' to stop using it)")
        overlay.set("live_idle", "")
    print("Stop anytime: press Esc twice, move the mouse to a screen corner"
          + (", or use Stop in the tray menu." if args.tray else ", or Ctrl+C."))
    print("Moving the mouse yourself pauses the agent.")
    if voice:
        if console.hotkey_ok:
            print(f"🎤 Voice on: press {pretty(hotkey)} from any app (or Enter here) and speak.")
        else:
            print("🎤 Voice on: press Enter here and speak.")
        print("   It stops listening when you pause. You can also just type a command.")
        transcriber = voice[2]
        if not transcriber.ready.is_set():
            overlay.set("loading", "First run downloads the speech model (~150 MB)")

            def announce_ready():
                transcriber.ready.wait()
                if transcriber.error:
                    overlay.set("error", "Speech model failed to load")
                else:
                    overlay.set("idle", "Voice ready")

            threading.Thread(target=announce_ready, daemon=True).start()
    print()

    guard.start()
    one_shot = " ".join(args.task).strip()
    prompt = (f"🎤 {talk_keys} to talk, or type a command (q to quit) > "
              if voice else "What should I do? (q to quit) > ")
    last_result = ""
    # Hands-free: listen again by itself (after each command, or all the time).
    if hands_free["mode"] == "always":
        hands_free["next"], hands_free["wake"] = True, True
    elif hands_free["mode"] == "after-task":
        hands_free["next"] = True    # listen straight away at start too
    if voice and hands_free["mode"] != "hotkey":
        print("🎧 Hands-free: " + (
            "always listening - start commands with \"AirHail\" (e.g. \"AirHail, open "
            "notepad\"). Right after a command you can just speak."
            if hands_free["mode"] == "always" else
            "I start listening again after each command; say nothing (or \"stop "
            "listening\") to stop.") + " Esc Esc stops listening.\n")
    pending_question = None   # (task, question) when the last command asked something

    def after_listen() -> None:
        """Decide whether to keep listening, from how listen() ended."""
        r, mode = heard["reason"], hands_free["mode"]
        if r == "no_wake":
            hands_free["next"], hands_free["wake"] = True, True
        elif r == "wake_only":
            hands_free["next"], hands_free["wake"] = True, False
        elif r == "timeout" and mode == "always":
            hands_free["next"], hands_free["wake"] = True, True
        else:   # timeout (after-task), cancelled, sleep, error: wait for the shortcut
            hands_free["next"] = False
            if mode == "always" and r == "sleep":
                hands_free["next"], hands_free["wake"] = True, True

    try:
        while True:
            if one_shot:
                task = one_shot
                audio = None
                streamed = False
            else:
                if last_result:
                    pass  # keep showing "Done: ..." until the next command
                elif not (voice and not voice[2].ready.is_set()):
                    overlay.set("idle", "")
                auto_listen = hands_free["next"]
                item = TALK if auto_listen else console.next(prompt)
                hands_free["next"] = False
                last_result = ""
                if item == EOF:
                    break
                audio = None
                streamed = False
                if item == TALK and not auto_listen:
                    hands_free["wake"] = False     # you pressed the shortcut: just speak
                wake = auto_listen and hands_free["wake"]
                if item == TALK:
                    if not wake:
                        print()
                    if live is not None and not wake:
                        # Stream the voice to the live model while you talk.
                        try:
                            feed = live.begin_stream()
                        except live_mod.LiveError as e:
                            print(f"  ⚠ Live mode unavailable ({e}); recording first.")
                            feed = None
                        audio = listen(raw=True, on_audio=feed, auto=auto_listen)
                        if audio is None or getattr(audio, "size", 1) == 0:
                            if feed is not None:
                                live.cancel_stream()
                            drop_prefetch()
                            after_listen()
                            continue
                        streamed = feed is not None
                        task = "(spoken command)"
                    else:
                        task = listen(auto=auto_listen, wake=wake)
                        if not task:
                            drop_prefetch()
                            after_listen()
                            continue
                else:
                    task = item.strip()
            if task.lower().startswith("listen "):      # listen always / after-task / hotkey
                mode = task.lower().split(None, 1)[1].strip()
                if voice and mode in ("always", "after-task", "hotkey"):
                    hands_free["mode"] = mode
                    hands_free["next"] = mode != "hotkey"
                    hands_free["wake"] = mode == "always"
                    print(f"  Listening mode: {mode}")
                else:
                    print("  Use: listen always | listen after-task | listen hotkey "
                          "(voice mode only)")
                continue
            if task.lower() in ("live off", "pause live"):
                if live is not None:
                    live.close()
                    live = None
                    print("  Live mode off (normal step loop until you restart or type 'live on').")
                    overlay.set("idle", "Live mode off")
                continue
            if task.lower() in ("live on", "resume live"):
                why = live_mod.live_available()
                if why:
                    print(f"  {why}")
                elif live is None:
                    live = live_mod.LiveAgent(observe, executor, stream=stream,
                                              model=args.live_model,
                                              speak=bool(voice) or args.speak,
                                              on_status=overlay.set)
                    print("  Live mode on.")
                    overlay.set("live_idle", "")
                continue
            if task.lower() in ("q", "quit", "exit"):
                break
            if not task:
                continue

            if pending_question and audio is None:
                # The last command asked a question: this is the answer.
                prev_task, question = pending_question
                task = (f"{prev_task}\n\n(Earlier you asked me: {question} "
                        f"My answer: {task})")
            pending_question = None
            guard.reset()
            if stream is not None:
                stream.start()
            if browser is not None and browser.running:
                # Work in the browser only if that's what the user is looking at now.
                browser.active = False
                browser.active = browser.is_foreground()
            overlay.set("working", task)
            t_task = time.perf_counter()
            result = None
            actions = None if (args.no_fastpath or audio is not None) else fastpath.parse(task)
            if actions:
                result = run_fast(actions)
            if result is None and live is not None:
                result = run_live(None if audio is not None else task, audio, streamed)
                if result is None and audio is not None:
                    task = listen_text_from(audio)
                    if not task:
                        result = "Couldn't understand the recording."
            if result is None:
                llm.reset()   # every command starts with the main model again
                try:
                    result = agent.run(task, should_stop=lambda: guard.stopped)
                except LLMError as e:
                    result = f"LLM error: {e}"
            print(f"\n✔ {result}")
            if tray is not None and result.startswith(("Needs you", "LLM error", "Stopped after",
                                                       "Live connection closed")):
                tray.notify(result)
            if show_timing:
                line = f"  ⏱ command took {time.perf_counter() - t_task:.1f}s"
                if voice_stats.get("ended"):
                    line += (f" · {time.perf_counter() - voice_stats['ended']:.1f}s "
                             f"from when you stopped talking")
                print(line)
            voice_stats.clear()
            print()
            prefetched["obs"] = None
            if stream is not None:
                stream.pause()   # no capturing while idle
            overlay.set("error" if result.startswith(("LLM error", "Stopped")) else "done", result)
            last_result = result
            if speaker:
                speaker.say(result)
            if result.startswith("Needs you:"):
                pending_question = (task, result.removeprefix("Needs you:").strip())
            console.drain()
            if one_shot:
                break
            if voice and hands_free["mode"] != "hotkey":
                # Listen for the next command (or the answer) by itself; no wake word
                # needed right after a command, even in always mode.
                hands_free["next"], hands_free["wake"] = True, False
                if result.startswith("Stopped") and guard.stopped:
                    # you pressed Esc Esc: don't start listening again by yourself
                    hands_free["next"] = hands_free["mode"] == "always"
                    hands_free["wake"] = True
    except KeyboardInterrupt:
        print("\nBye.")
    finally:
        guard.stop()
        console.close()
        overlay.close()
        pool.shutdown(wait=False)
        if stream is not None:
            stream.stop()
        if live is not None:
            live.close()
        if tray is not None:
            tray.stop()
        if browser is not None:
            browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
