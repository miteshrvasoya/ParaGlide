# AirHail desktop agent (Windows)

> Part of the AirHail repo. This is the original **computer-use agent**: it drives any
> Windows app by looking at the screen. For adding voice to *your own* app with an SDK,
> see the [main README](../../README.md).
>
> Run commands from the repo root. Install with `pip install -e .` plus
> `pip install -r requirements.txt` (and `connectors/desktop/requirements-voice.txt` for voice).

An open-source computer-use agent for Windows that you control by text or voice.
Tell it what to do ("open Notepad and write a shopping list") and it looks at your
screen, decides what to click or type, does it, and checks the result.

It runs on **free LLM APIs**: Google Gemini (free tier) or OpenRouter's free models.
Any OpenAI-compatible server works too, including a local Ollama.

## How it works

```
your command (text, or voice via local Whisper)
        │
        ▼
 ┌──────────────┐   screenshot of the active monitor, with numbered boxes
 │   observe    │ + list of clickable elements from Windows UI Automation
 └──────┬───────┘
        ▼
 ┌──────────────┐   the model replies with JSON: a thought, up to 8 actions,
 │     LLM      │   and a status (continue / done / need_user)
 └──────┬───────┘
        ▼
 ┌──────────────┐   click / type / key / scroll / open_app / wait
 │   execute    │   with safety checks before each action
 └──────┬───────┘
        └──────── repeat until done
```

* **UI Automation tree.** Button and field names with exact positions come from
  Windows' accessibility API, so the model can say "click element 12" instead of
  guessing pixels. This is faster and more accurate than pixels alone.
* **Set of marks.** The same numbers are drawn on the screenshot, so vision models
  can match what they see to the element list.
* **Batched actions.** Up to 8 actions per model call (e.g. click a field, type, press Enter).

## Safety

| Control | What it does |
|---|---|
| **Esc Esc** | Press Esc twice quickly to stop immediately |
| **Move the mouse** | The agent pauses as soon as you move the mouse; click **Resume** or **Stop** in the status box |
| **See the target first** | Before each click or typing action, an amber frame (with a label like `click "Save"`) shows the target for 0.35 s, so you can press Esc Esc in time. In the AirHail browser it's an outline inside the page. The frame is click-through and gone before the action happens. `--highlight-ms 0` turns it off, `--highlight-ms 800` gives you longer. With `--dry-run` it shows what *would* be clicked |
| **Screen corner** | Slam the mouse into any screen corner: hard stop (pyautogui fail-safe) |
| **Confirmations** | Asks you first before clicking things like Send, Delete, Pay, Submit, Install, or when the model marks an action as risky. The question appears in the status box at the bottom-right with **Allow** / **Deny** buttons (typing y/n in the console also works). No answer within 60 s counts as Deny |
| **Password fields** | Refuses to type into password fields; the model is told never to type passwords or card numbers |
| **Privacy** | Screenshots are kept in memory only and never saved. They are sent to the LLM provider you choose |

> ⚠ Free API tiers may use your prompts and screenshots to improve their models.
> Close anything private before running a task, or use a local model (`--provider custom` with Ollama).

## Setup

Requires Windows 10/11 and Python 3.10+.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env
```

Then open `.env` and fill in **one** key:

* Gemini: create a free key at https://aistudio.google.com/apikey → `GEMINI_API_KEY=...`
* OpenRouter: create a key at https://openrouter.ai/keys → `OPENROUTER_API_KEY=...`

## Run

Try a dry run first. It shows what the agent would do without touching anything:

```powershell
.\.venv\Scripts\python.exe -m airhail --dry-run "open notepad and type hello"
```

For real:

```powershell
.\.venv\Scripts\python.exe -m airhail "open notepad and type hello"
```

Interactive mode (keep giving commands):

```powershell
.\.venv\Scripts\python.exe -m airhail
```

Useful options:

| Option | Meaning |
|---|---|
| `--provider gemini\|openrouter\|custom` | Pick the API (default: whichever key is set) |
| `--model ID` | Choose a model. `--list-models` shows what your key can use |
| `--screenshots auto\|always\|never` | `auto` (default) sends a screenshot only when likely needed; `always` is the most robust; `never` suits text-only models |
| `--fallback LIST` | Backup models if the main one fails, e.g. `"openrouter:nvidia/nemotron-3.5-super-vl:free, gemini"` |
| `--no-schema` | Don't ask the API for strict JSON replies (if a provider misbehaves with it) |
| `--no-fastpath` | Always use the model, even for simple commands |
| `--no-timing` | Hide the ⏱ timing lines |
| `--voice` | Talk to it (see below). Offers to install the voice packages on first use |
| `--language en\|hi\|auto` | Spoken language (default `en`, the fastest; `auto` detects it but adds 1–2 s) |
| `--whisper tiny\|base\|small` | Speech model size: bigger is more accurate but slower (default `base`) |
| `--speak` | Read the result aloud (automatic with `--voice`) |
| `--no-overlay` | Hide the on-screen status box |
| `--max-steps N` | Give up after N steps (default 25) |

### Voice mode

```powershell
.\.venv\Scripts\python.exe -m airhail --voice
```

1. Press **Ctrl+Alt+Shift+A** ("A" for assistant) from any app, or **Enter** in the console.
   You hear a rising beep.
2. Speak your command. It **stops listening by itself** when you pause, or you can press the key again.
3. A falling beep plays, and it shows what it heard: `🗣 You said: "open notepad and type hello"`.
4. It does the task and **reads the result aloud**.

You can also type a command at the same prompt at any time.

**Hands-free: no shortcut for every command.** By default (`--listen after-task`), AirHail
starts listening on its own at startup and again after each command, as soon as it has
finished reading the result aloud. It never hears its own voice as a command. Just say the
next command. If it asked you something ("Needs you: which Ravi?"), simply answer: your
answer goes back to the task it was doing. Listening stops, until you press the shortcut
again, when you:

* say nothing for about 8 seconds,
* say *"stop listening"*, *"that's all"*, *"never mind"* or *"go to sleep"*, or
* press **Esc Esc**. Stopping a running command with Esc Esc doesn't restart listening either.

**Always listening** (`--listen always`, or *Always listening* in the tray menu): the mic stays
on and only sentences that start with **"AirHail"** count, e.g. *"AirHail, open notepad"*
(or say *"AirHail"*, wait for the beep, then the command). Everything else is ignored and
never printed. Right after a command, you can give the next one without the name. The
status box shows a purple *Listening for "AirHail, ..."* while it waits. Speech is
recognized on your PC: nothing is sent anywhere until a sentence starts with the name.

`--listen hotkey` brings back the old behaviour (listen only when you press the shortcut).
Switch at any time by typing `listen always`, `listen after-task` or `listen hotkey`, or set
`AIRHAIL_LISTEN` in `.env`.

**Changing the shortcut.** Set `AIRHAIL_HOTKEY` in `.env`, or pass `--hotkey`:

```powershell
.\.venv\Scripts\python.exe -m airhail --voice --hotkey ctrl+alt+shift+k
```

Use `ctrl`, `alt`, `shift` and `win` with a letter, a digit, `space`, `f1`–`f24` or `pause`.
The shortcut is registered with Windows, so the app in front never receives the key press.
If another app already owns it, AirHail says so at startup and you can still press Enter.
Check whether a shortcut is free:

```powershell
.\.venv\Scripts\python.exe -c "from airhail.hotkey import is_free; print(is_free('ctrl+alt+shift+k'))"
```

**How you can tell it's listening:**

* **Status box** (bottom-right, always on top): a pulsing red dot and a live mic level bar while
  listening, then *Understanding…*, *Heard you*, each step's thought while *Working*, and *Done*.
  Clicks pass straight through it, and it never takes focus.
* **Console meter:** `🎤 Hearing you ███████░░░░ 2.4s`
* **Beeps:** rising for start, falling for stop, low tone for "didn't hear you" or "needs your OK".

Speech recognition runs **locally** with faster-whisper: your voice never leaves the PC.
The first run downloads the speech model (~150 MB for `base`).

### Tray app (no console window)

```powershell
.\.venv\Scripts\pythonw.exe -m airhail --tray --voice
```

AirHail runs in the background with an icon in the system tray (bottom-right; you
may need the **^** arrow). Nothing else changes: the talk shortcut works from any app,
the status box shows what it's doing, and confirmations still appear there with
**Allow** / **Deny**.

* **Icon colour = state:** grey ready, red listening or live, amber waiting for you,
  green working. Hover it to see what it's doing.
* **Menu:** Talk, **Type a command...** (a small box above the status box; Enter runs
  it, Esc cancels, focus goes back to your app), Stop current task, Live mode on/off,
  **Start with Windows** (adds a shortcut to your Startup folder; untick to remove it),
  Open log, Quit.
* Without `--voice`, the shortcut opens the **Type a command** box instead.
* Output goes to `%USERPROFILE%\.airhail\airhail.log` (Open log in the menu).
* Only one tray AirHail runs at a time (two would fight over the shortcut).
* Starting AirHail no longer takes the keyboard focus from the app you're in.

### Model notes

* **Gemini:** if `GEMINI_MODEL` isn't set, the newest `gemini-X.Y-flash` model is picked
  automatically. Flash models handle screenshots well and the free tier is generous,
  but rate limited. The client waits and retries on HTTP 429.
* **OpenRouter:** the default `openrouter/free` routes each request to some free model
  that accepts images, so behaviour can vary between steps. For consistent results,
  pin one free vision model with `--model <id>:free`. Check the free models list
  on openrouter.ai, because the line-up changes often.
* **Local (Ollama):** `--provider custom` with `AIRHAIL_BASE_URL=http://localhost:11434/v1`
  and a vision model such as `qwen2.5vl`. This is free, private and offline, but slower.

## Speed

Every command prints where its time went:

```
[1] Open Notepad and type the list
    ⏱ observe 0.68s · llm 2.41s · act 1.10s · waits 0.90s · 📷 first step · 2.3k tokens in
  ⏱ task 4.3s total  (observe 0.7s · llm 2.4s · act 1.1s · waits 0.9s)
✔ Done ...
  ⏱ command took 4.3s · 4.4s from when you stopped talking
```

What makes it fast:

* **Fast path:** simple commands such as "open notepad and type hello", "search google for …",
  "open youtube.com", "scroll down", "minimize this window", "copy" or "new tab" run locally
  with **no AI call at all**. Anything else goes to the model.
* **Fewer, smaller model calls:** up to 8 actions per reply, screenshots only when needed
  (`--screenshots auto`), 1024 px JPEG, and the model is asked to think less
  (`AIRHAIL_REASONING=low`; set `none` for even faster, or `default`).
* **Smart waits:** after each action it continues as soon as the screen stops changing,
  instead of fixed sleeps. Opening an app waits for the new window to appear.
* **Faster speech:** the `base` model with the language set to English, all CPU cores and
  a warm-up at start. About 0.9 s instead of 3.4 s on a 12-thread laptop. It stops
  listening after 0.8 s of silence.
* **Understands you while you talk:** each phrase that ends in a short pause (0.3 s) is
  turned into text in the background while you keep talking, and the last phrase starts
  0.3 s into the silence instead of after the 0.8 s cutoff. The status box shows the
  words as they're understood. Measured from when you stop talking until the text is
  ready: 0.97 s instead of 1.53 s for a short command, 1.26 s instead of 1.97 s for
  one with a pause in it. Most of what's left is the 0.8 s wait to be sure you've
  finished.
* **Gets the first step ready while you talk:** as soon as you start speaking it reads
  the screen (element list and screenshot) and opens the connection to the model, so
  when your words are understood the model call can start straight away. The early
  read is used only if nothing on screen changed since (AirHail's own status box and
  console don't count). Reading the screen takes 0.7–1.8 s for most apps, and that
  time is now hidden behind your talking; in a test with a slow window the first model
  call started 2.8 s sooner. The model itself still waits for your whole sentence:
  planning on half a command would act on the wrong thing and use up free-tier quota.
* **Never waits on frozen windows:** the list of open windows is read with plain
  Windows calls instead of UI Automation, which asks every window to answer and waits
  10–30 s for one that doesn't. This was why the first step could take over 10 s in
  voice mode (the spoken-reply engine's hidden window never answered; that's fixed too).
  A screen read now takes 0.2–0.4 s for a typical window.
* **Kept-alive model connection:** every model call reuses one connection instead of
  opening a new secure one each time (~0.4 s saved per step).

### Continuous capture

While a command runs, a background thread keeps the latest picture of the screen
(4 frames a second, up to 15 while waiting for the screen to settle). Measured on an
i5-1235U laptop:

| | before (screenshot each time) | with continuous capture |
|---|---|---|
| screenshot for the model | 107 ms | ~1 ms (latest frame) |
| "did the click change anything?" check | 40 ms | ~0 ms |
| wait for a quiet screen to settle | 267 ms | 161 ms |

It costs about 14% of one CPU core while a command runs and nothing while idle
(capture pauses between commands). An observe step is still mostly the UI Automation
read (0.6–1.8 s), which the screenshot already ran alongside, so the gain per step is
smaller than the table suggests; settle waits and change checks are where it shows.
`--capture-fps 0` turns it off.

## Live mode (Gemini Live)

```powershell
.\.venv\Scripts\python.exe -m airhail --live --voice
```

Instead of one request per step, AirHail keeps a streaming session open with
Gemini's Live API (`gemini-3.8-live` by default, free tier; change with
`--live-model` or `AIRHAIL_LIVE_MODEL`):

* **Your voice goes straight in, while you talk.** The microphone audio is streamed to
  Gemini as you speak (no local speech-to-text step), so it's already listening and
  can start answering when you stop. Its replies are spoken back and printed.
* **Screen frames stream in**: at most 1 per second and only when the screen changed,
  plus a frame with numbered boxes whenever it reads the element list.
* **Actions are tools.** The model calls `look`, `do_actions` (the same click / type /
  key / scroll / open_app / open_url / tab / wait actions) and `finish`. Every action
  still goes through the normal executor: password refusal, confirmations in the status
  box, Esc-Esc stop, mouse takeover pause, loop detection.
* **Clear LIVE indicator.** The status box turns red ("● LIVE - streaming to Gemini")
  while a command runs. Nothing is streamed between commands: frames and audio are
  sent only while a command is running. Type `live off` to stop using live mode for the
  rest of the session, `live on` to switch back.
* **Falls back automatically** to the normal step loop (OpenRouter, Gemini or a local
  model) when there's no `GEMINI_API_KEY`, the connection fails, or it drops mid-task.

Needs `pip install -r requirements.txt` (adds `google-genai`) and `GEMINI_API_KEY` in
`.env`. Notes:

* Free-tier data may be used by Google to improve its products, and live mode sends
  your screen while it works. Use the paid tier or the normal mode with a local model
  for private work.
* Sessions use context compression so they aren't cut off after 2 minutes of video.
* **Reconnects by itself.** Google renews Live connections about every 10 minutes and
  warns first (GoAway). AirHail switches to a new connection at the next pause between
  actions, resuming the same session with Google's resume handle, so the model still
  remembers the task. If a connection simply drops, it reconnects straight away (up to
  3 times per command) and tells the model the results of the actions it was waiting
  for, plus the current screen, so nothing is repeated. Without a resume handle it
  re-sends the task and a short log of what's done. Only if it can't reconnect does
  the command end (and finish in the step loop when it was typed).

## Browser control

Web pages open in a **AirHail browser** window (your installed Edge, or Chrome) that the
agent drives through the page itself, not by guessing from screen pixels:

* It reads the page's real links, buttons and fields, and screenshots just the page, so
  the numbered boxes always line up.
* Clicks, typing, keys and scrolling go straight to the page. They work even while the
  window is behind other windows, and **never move your mouse**.
* It also reads inside **iframes** (including other sites' embeds such as payment or
  login widgets, and frames inside frames) and **web components** (open shadow DOM).
  Elements from another site's frame are labelled, e.g. `"Pay now [in checkout.example.com]"`.
  Only the part of a frame you can actually see is listed.
* Links that open a new tab are followed. `ctrl+t`, `ctrl+w`, `alt+left` (back) and `f5`
  work, and the model can switch tabs.
* It notices popups and cookie banners covering a button (`BLOCKED`), clicks that change
  nothing (`UNCHANGED`), and lists only elements that are actually visible.
* **Safety:** it refuses to type into password, card-number and one-time-code fields.
  Downloads are blocked. Buttons such as "Buy" or "Send" still ask you first. Text on pages
  is treated as content, never as instructions.

It uses its own profile in `%USERPROFILE%\.airhail\browser-profile`, separate from your
everyday browser. Sign in to sites there yourself once, and they stay signed in.

The browser runs as its own program, so **it stays open when AirHail exits**, and you
can keep using it. The next time AirHail needs a page, it reconnects to that same
window and opens a new tab. Close it like any other window when you're done.

AirHail talks to it through a local control port (`127.0.0.1:9333`, change it with
`AIRHAIL_BROWSER_PORT`). While that window is open, other programs on your PC could use
the port to control it, which is one more reason it uses a separate profile rather than
your everyday one.

| Setting | Effect |
|---|---|
| `AIRHAIL_BROWSER=msedge\|chrome\|chromium` | Which browser to use (default `msedge`, falls back to the others) |
| `AIRHAIL_CDP_URL=http://localhost:9222` | Drive your own already-open Chrome/Edge instead (start it with `--remote-debugging-port=9222`) |
| `--no-browser` | Open pages in your default browser, as before |

The agent works in the browser when it opens a page, or when the AirHail browser is the
window you're looking at as you give the command. It goes back to the desktop when it
opens an app.

## Reliability

* **Safer clicks and typing:** before acting on an element it brings that window to the
  front, re-reads where the element is now (it may have moved), and checks that nothing
  such as a popup or dialog is covering it. If something is, the model is told
  `BLOCKED: ... is covered by "..."` instead of clicking the wrong thing.
* **Direct actions when possible:** empty single-line text boxes are filled, checkboxes
  toggled and tabs selected through UI Automation, without the mouse or the clipboard.
  Existing text is only replaced when the model sets `"clear": true`.
* **Every action is checked:** if a click or scroll changes nothing on screen, or typed
  text doesn't show up in the field, the model gets `UNCHANGED` and must try another way.
* **Loop detection:** repeating the same failing actions gets a warning and a fresh
  screenshot; a third time, or 6 failed steps in a row, it stops and asks you.
* **Strict JSON:** the API is asked to reply in the exact plan format (JSON schema),
  falling back to plain JSON mode and then to normal replies if the provider refuses.
* **Backup models:** with `AIRHAIL_FALLBACK` set, a rate limit, outage or repeated bad
  replies switch to the next model for the rest of that command. The next command starts
  with the main model again.

## Known limitations (MVP)

* Drives the monitor that shows the active window. Other monitors are ignored.
* Electron/Chromium apps (Slack, VS Code, Claude desktop…) often don't expose their
  contents to UI Automation, so only the window buttons show up. The agent falls back
  to screenshot coordinates there, which is less precise. Websites are fine: they use
  the AirHail browser. Other browser windows you opened yourself are still screen-only.
* Components with a *closed* shadow root can't be read by any page script; there it
  falls back to screenshot coordinates. It reads up to 12 frames per page.
* The normal mode isn't real-time like OpenAI's Skydive: each step is one model call
  (about 1–5 seconds on free tiers). Live mode is closer, but still reads the element
  list through UI Automation each step.


## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q tests/desktop
```

## Project layout

```
connectors/desktop/airhail/
  __main__.py   command line, wiring, console prompts
  agent.py      prompt, JSON parsing, observe → think → act loop
  screen.py     DPI-aware capture of the active monitor, numbered markers
  stream.py     continuous screen capture (latest frame, settle detection)
  live.py       live mode: streaming Gemini Live session, actions as tools
  tray.py       system tray mode: icon, menu, log file, Start with Windows
  uitree.py     Windows UI Automation element list
  executor.py   mouse/keyboard actions via pyautogui
  safety.py     Esc-Esc stop, mouse takeover pause, risky-action rules
  voice.py      local Whisper speech-to-text, auto-stop on silence, beeps, spoken replies
  overlay.py    click-through status box (listening / understanding / working / done)
  console.py    single keyboard reader + talk shortcut events
  hotkey.py     Windows-registered global shortcut (default Ctrl+Alt+Shift+A)
tests/desktop/  unit tests (no screen, mouse or API needed)

shared with the voice server (core/airhail_core/):
  llm.py        OpenAI-compatible client (Gemini, OpenRouter, custom), retries
  stt.py        local Whisper speech-to-text, phrase-by-phrase dictation, wake words
  timing.py     per-step timing log
```

## Next steps

1. Press UIA buttons directly with Invoke, without moving the mouse
