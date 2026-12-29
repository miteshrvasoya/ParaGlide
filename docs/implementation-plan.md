# Implementation plan: from prototype to a voice platform anyone can use

Status: **Phase 1 is done** (26 December 2026), except that its speech target is met for 10
people on our test laptop, not 20. **Phase 2 is done** (27 December 2026). From Phase 3, app vocabulary, the trained voice
detector and "did you say…?" are done. Git setup and the pilot are set aside for now.

**Next, in this order**

1. Check the new listening with real speakers. All measurements so far use two computer
   voices with an Indian English accent. Collect the "Misheard" count from the dashboard, and
   tune the point where AirHail asks (`UNSURE` in `session.py`).
2. Hindi, Hinglish and Gujarati speech. `base` is too weak (results below) and Gemini works. Decided
   on 27 December 2026: Gemini for these languages, no larger local model for now. Still to do:
   recordings of real speakers (the `/voice-check` page collects them), Gujarati.
3. The rest of Phase 3: language per user, accessibility, phones.

**First milestone, results**

| Item | Before | After |
|---|---|---|
| Command test set (223 sentences) | 120 instant, 6 wrong | 169 instant, 0 wrong |
| Hindi script sentences answered instantly | 0 of 26 | 20 of 26 |
| Sentences kept apart from tuning (63) | | 29 instant, 1 wrong (a harmless search) |
| A busy language model | moved everyone to the backup until restart | affects one request; the model rests 20 s, then returns |
| 10 clips at the same moment, slowest | 8.4 s | 5.9 s |
| Page reload | conversation lost | conversation kept for 10 minutes |

**Phase 2 so far, results**

| Item | Result |
|---|---|
| Page reading | tables (also ones built from `div`s), tabs, dialogs, home-made dropdowns, suggestions that load late, switches, radio buttons, unlabeled forms, shadow DOM, same-origin frames; hidden text is no longer sent |
| Full page loads | a command goes on over page loads: "show me Asha's returned bookings" opens the screen, sets two filters and reads the answer |
| Safety on undescribed pages | buttons that delete, send, approve and so on ask first and name the row; secret columns and card fields are left out |
| Sample apps | React with client-side routing, and a classic app with full page loads. Neither tells AirHail anything about itself |
| Tests | 14 in a real browser with a scripted model; 8 typed commands also worked with Gemini, in 4 to 14 s |
| Learned filters | after one look at a screen, "show Asha's returned bookings" takes 0.4 s with no model (over two page loads); "only blocked tasks" went from 4.5 s to 0.5 s |
| What isn't learned | edit fields, bulk actions, settings, secrets, anything without evidence that it only looks things up (15 trick pages in the tests) |
| Config file | an app gets screens, search, questions and actions from one script tag and `airhail.json`; changes always ask first, requests can't leave the app's API |
| OpenAPI import | GET requests become questions or searches; anything that changes data only when named; whatever can't be spoken is skipped with the reason |
| Large apps | see below |
| Browser extension | works on sites with no AirHail code, also with a strict security policy; off until switched on per site; connection, microphone and memory out of the site's reach |

Other commands on undescribed screens still need the language model and take seconds.
URL parameters are not used for learned filters: setting the controls works on every app.

**Large apps, results** (a made-up company system: 300 screens, 40 questions, 40 actions)

| What the model gets | Prompt | Right (10 requests, Gemini flash-lite) | Typical time |
|---|---|---|---|
| Everything in full, as before | 28,000 characters | 10 | 2.0 s |
| Only the 30 best | 9,500 | 8 (one was the service failing) | 4.0 s |
| **The 30 best in full, the rest by name** | 14,000 | 10 | 2.1 s |

Five of the ten requests share no word with their screen ("lorries", "petrol": Fuel logs), one
of them in Hindi. In 36 other requests, matching words alone put the right screen in the
first ten every time. The original target, no more prompt than a 30-screen app, was dropped
because it made answers worse; the prompt now stays under 18,000 characters even with 2,000
screens (215,000 before). Above about 500 screens the names no longer fit, and the model has
to look things up. That mode, forced on the same app: 8 of 10 right (one miss was the service
failing), typically 4.8 s. A real app of that size has not been tried.

**Rest of Phase 1, results**

| Item | Result |
|---|---|
| Sign-in tokens | signed by the app's backend, at most 1 hour, renewed automatically; forged, expired and borrowed ones are refused |
| Limits | commands, connections, messages, sound and message size, for each user |
| Private logs | what people say is left out unless turned on |
| Waiting for a "yes" | no longer holds a server thread (tested with 70 people waiting) |
| Speech capacity (Intel i5-1235U laptop) | 10 people within 10 s: slowest 3.1 s. 20 people: 7.3 s, or 2.3 s with the less accurate `tiny.en` |

**Hearing people right, results** (18 spoken commands, Whisper `base`, computer voices, names given)

| Situation | Before | After |
|---|---|---|
| Talking the instant the mic opens | 2 right | 17 right |
| A quiet moment first | 13 right (no names given) | 17 right |
| Echoing, noisy room | not measured | 12 right; 2 of the 6 wrong ones are asked about, 4 are not |
| A half-second pause mid-sentence (12 commands) | not measured | 8 right |

The main fault: the first 0.25 s was taken for room noise, so people who spoke at once were
cut up. `small.en` was twice as slow and no better on these clips.

To watch: a test browser tab crashed twice in early live runs. It did not come back in about 75
later microphone starts, but the cause was never found.

**Hindi and Hinglish speech, results** (commands spoken by two Gemini voices; right = the instant
matcher does the right thing with what was heard)

| Speech to text | Right | Time |
|---|---|---|
| Whisper `base`, set to English (the default) | 5 of 24 | 1.7 s |
| Whisper `base`, set to Hindi | 4 of 24 | 1.7 s |
| `gemini-3.5-transcribe` | 18 of 19 | 1.0 s |
| `gemini-3.5-flash-lite` | 17 of 24 | 1.7 s |

The clips are not the same for every row, because of Gemini's limits on the free plan. Gemini may
also find Gemini's voices easy. In English, the Gemini chain got 7 of 7. `flash-lite` sometimes
drops or changes a word. One clip was left out: the voice had misread the sentence.

**Wake word, results** ("Hey RX", chosen by each person; Windows' Indian English voices, a few
sentences played to a real browser): all 5 sentences right in the last run, two of them Hindi or
Hinglish commands after the wake word; "Hey, relax, it is fine" was ignored. In an earlier run,
"Open sales invoices" without the wake word was ignored too. Telling Whisper the wake words
matters: without that it wrote "HRX", "ARX" or "Hay.x". Not tried: real rooms, real speakers, a
television. Not done: recognising whose voice it is; the desktop app still only answers to
"AirHail".

Still open: a graphics card (`AIRHAIL_STT_DEVICE=cuda`) is not tested, for lack of one.

The "unexplained 0.7 s" on spoken commands was a fault in the test script. The server
takes 2-20 ms.

## 1. What "usable by all" means

| Who | What they need | Done when |
|---|---|---|
| **Any developer** | works with their framework, little code, good tools | a new app answers its first voice command within 10 minutes of starting the quick start |
| **Any app** | works even when nobody has registered screens or can change the code | the same engine runs through the SDK, a config file, or a browser extension |
| **Any user** | their language, accent, device and ability | commands work in the supported languages, on phones, by keyboard alone and with a screen reader |
| **Any organization** | run it themselves, choose their models, keep data private | one command starts the full server, with a mode that sends nothing outside |

## 2. Where we are

Works today: navigation with filters, search, questions, confirmed actions, background
tasks, menu discovery, three listening modes, typed commands, and local speech to text.

Gaps found by checking the code on 26 December 2026. G2 to G7, G10, G11 and
G13 are now fixed, and G1 is improved within the limits of the processor:

| # | Gap | Evidence | Phase |
|---|---|---|---|
| G1 | Speech handles one person at a time | one lock in `stt.py`; with 10 clips at once the slowest took 8.1 s, against 1.0 s alone (this laptop) | 1 |
| G2 | One busy reply moves **every** user to the backup model until restart | `FallbackLLM` is shared by all sessions; the server never calls `reset()` | 1 |
| G3 | A dropped connection or full page load loses the conversation | each connection creates a new `Session` | 1 |
| G4 | Keys are the only check, and non-browser clients skip the origin check | `key_allows` accepts a missing origin | 1 |
| G5 | No rate limits; user speech is written to the log | `session.py` | 1 |
| G6 | Commands waiting for a "yes" hold a server thread for up to 120 s | `_call` blocks in the shared thread pool | 1 |
| G7 | Hindi script breaks: "बिक्री" is split into "ब", "क", "र" | the `TOKEN` pattern in `intents.py` drops vowel signs | 3 |
| G8 | All product text is English, and speech is fixed to one language per server | `ui.ts`, `planner.py`, `Transcriber` | 3 |
| G9 | Follow-ups ("only the unpaid ones") and two-step requests always need the model | `intents.match` returns nothing for them | 4 |
| G10 | The model prompt grows with the app: about 3,000 characters for 11 screens, 26,000 for 300 | `system_prompt` lists everything | 2 |
| G11 | Only 300 screens are kept; the rest are dropped without a warning | `MAX_ITEMS` | 2 |
| G12 | Background tasks run in the page and die when it closes | `startTask` in `client.ts` | 4 |
| G13 | No `LICENSE` file, although the packages say MIT | repo root | 1 |

## 3. Target design

```
 WAYS IN                     ENGINE (one for all)              MODELS (replaceable)
 SDK + framework helpers ─┐                                  ┌─ speech: Whisper, browser, cloud
 Config file / OpenAPI   ─┼─▶ protocol v2 ─▶ session ─▶ planner ─┼─ language model: any provider or local
 Browser extension       ─┤                    │             └─ voice output: browser or server
 Desktop agent           ─┘              storage: memory, SQLite, Postgres
```

Rules that don't change:

1. The app runs every call with the user's own login. AirHail never holds app credentials.
2. Common commands stay instant, with no model.
3. Anything that can't be taken back, that others see or that touches account security needs a yes (changed 29 December 2026; typing and saving don't). Page text is treated as data, never as instructions.
4. No screenshots, passwords or card details leave the browser.
5. Every feature works by typing as well as by voice.

## 4. Phases

Size: S = a few files, M = one module, L = several modules.

### Phase 1: Ready for many users

| Work | Where | Size |
|---|---|---|
| Speech worker pool with a queue, a per-user limit and a clear "busy" reply (G1) | new `core/.../speech/` with a `SpeechEngine` interface | M |
| Choose the model per request, and skip a failing model for a short time only (G2) | `llm.py`, `app.py` | M |
| Resume a session after a reconnect or page load, using a short-lived resume token (G3) | `session.py`, `client.ts` | M |
| Run commands without holding threads while waiting for the user (G6) | `session.py`, `planner.py` | M |
| Sign-in tokens: the app's backend signs a short token with a secret key; publishable keys alone only for development (G4) | new `server/.../auth.py`, SDK `getToken` option | M |
| Limits on messages, audio length, manifest size and commands per minute; speech left out of logs by default (G5) | `session.py`, `config.py` | S |
| `LICENSE`, contribution guide, security policy (G13) | repo root | S |

**Accept when:** 20 simulated users can speak at once without errors, with the slowest
transcript within 3 s on the hardware we document. A busy model affects only that request.
Reloading the page keeps the conversation. Expired and forged tokens are refused.

### Phase 2: Works with any app

| Work | Where | Size |
|---|---|---|
| Better reading of pages: tables, filters, tabs, dialogs, date pickers, dropdowns, shadow DOM and same-origin iframes | `dom.ts`, split into readers | L |
| Learn filters by themselves: match a page's filter fields and URL parameters to screen params, for the developer to approve | `discover.ts`, new `learn.ts` | L |
| **Config file**: describe an app in `airhail.json`, no JavaScript needed | new schema in `core/`, loader in the SDK | M |
| **OpenAPI import**: turn chosen endpoints into questions and actions; anything except GET needs a confirmation | `core/airhail_core/openapi.py` | L |
| **Browser extension**: use AirHail on sites whose code you can't change, switched on per site by the user | new `connectors/extension/` | L |
| Large apps: send the model only the most relevant screens, and warn when limits are hit (G10, G11) | new `core/.../retrieval.py` | M |

**Accept when:** the test set (section 5) passes on three sample apps: Acme Books, a
React app with client-side routing, and a server-rendered app with full page loads. A
300-screen app sends about half the prompt text it did, without getting worse. The extension completes
navigation and search on all three without changes to them.

### Phase 3: Works for every user

| Work | Where | Size |
|---|---|---|
| Unicode-safe word splitting (G7) | `intents.py` | S |
| **Language packs**: fillers, question words, dates, numbers and yes/no as data files instead of code. First: English, Hindi, Hinglish, Gujarati | new `core/.../lang/` | L |
| Language per user, with automatic detection as an option; screen text and replies in the same language (G8) | server, `ui.ts` | M |
| **Done.** App vocabulary: product, customer and supplier names supplied by the app, used to correct misheard names | protocol, `speech/` | M |
| Accessibility: full keyboard use, focus handling, screen reader announcements, captions, reduced motion, high contrast. Target WCAG 2.2 AA | `ui.ts` | M |
| Phones: touch layout, hold to talk, mobile browser microphone rules, weak networks | `ui.ts`, `audio.ts` | M |
| Noise and speech differences: a trained voice detector (done), "did you say…?" when unsure (done), adjustable pause length | `speech.py` | M |

**Accept when:** each language passes its own test set at 90% or better, including clips
from real speakers. Automated accessibility checks are clean, and a manual screen reader
pass succeeds. The demo works on current Android Chrome and iOS Safari.

### Phase 4: Full features

| Feature | Example | Size |
|---|---|---|
| Follow-ups without the model (G9) | "only the unpaid ones", "now last month", "open the second one" | M |
| Several steps in one request | "open Apex's bills and export them" | M |
| Fill forms by voice | "supplier Apex, 50 reams, deliver Friday", then review and save | L |
| Ask for what's missing | "Which supplier?" instead of failing | M |
| Undo | actions can register an `undo`; "undo that" works | S |
| Questions about what's on screen | "which of these is the highest?" | M |
| Tasks that outlive the page (G12) | the app's backend runs the job; the result appears after a reload | M |
| Personal shortcuts | "morning check" runs three saved commands | M |
| Help in context | "what can I say here?" lists commands for this screen and this user's role | S |

**Accept when:** 10 scripted multi-turn conversations pass from start to finish, no action
that changes data runs without a yes, and a task finishes after the tab is closed and reopened.

### Phase 5: Easy for developers

- Packages split into `@airhail/core` (no UI) and `@airhail/web`, plus helpers for
  React, Vue and Angular. The headless core lets teams build their own interface.
- `npx airhail init` (set up an app), `check` (validate the config) and `test` (run
  sentences against an app and report misses).
- An inspector panel showing what was heard, how it was matched, and why.
- A documentation site with a live playground and copy-paste recipes.

**Accept when:** someone who hasn't seen the project completes the quick start in 10
minutes using only the docs, in plain HTML and in React.

### Phase 6: Easy to run

- `docker compose up` for the server, with CPU and GPU versions.
- **Private mode:** local speech and a local language model, tested with outside network blocked.
- Storage for apps, keys, settings and usage: SQLite by default, Postgres for larger setups.
- An admin dashboard. **Done early:** usage, speed and failures for each app. Now split: customers use the portal at `/portal` (Next.js), the AirHail team uses `/admin`.
  Still to do: managing keys and origins there. What users
  said is stored only if the organization turns it on, with a time limit.
- Health checks, metrics, and several servers behind a load balancer.

**Accept when:** a clean machine goes from nothing to a working demo with one command,
private mode makes no outside connections, and restarting one of two servers loses no session.

### Later

Native SDKs (Android, iOS, Electron, WPF), phone and WhatsApp channels, industry
vocabulary packs, single sign-on for the dashboard, and paid hosting.

## 5. Quality checks used in every phase

- **Command test set:** at least 200 sentences with the expected result, covering wording,
  languages and things that must *not* run. It reports accuracy, wrong actions, and how
  many commands were instant.
- **Targets:** 95% right in English and 90% in other languages; zero unconfirmed changes;
  instant commands within 1 s of the end of speech, and model commands within 3 s for 9 out
  of 10 requests.
- **Security tests:** hostile text in pages, forged tokens, oversized messages, and one
  app's user trying to reach another's session.
- **Browser tests** of the full flow on every sample app.

The 3 s target for model commands needs a paid or local model. We measured 2–7 s on the free tier.

## 6. Order of work

```
Test set ─▶ Phase 1 ─▶ Phase 2 ─▶ Phase 4 ─▶ Phase 5 ─▶ Phase 6
                 └───▶ Phase 3 ──────┘
```

Phase 1 comes first because later work builds on sessions, tokens and the speech
interface. Phases 2 and 3 are mostly independent. Build the test set before anything
else, so each change can be measured.

**First milestone:** the command test set, G2 (backup model), G7 (Hindi script), the
speech worker pool, and session resume. These fix the faults that would affect every user.

## 7. Risks

| Risk | What we do |
|---|---|
| Reading unknown pages is unreliable | prefer registered screens and config; ask when unsure; never guess at actions that change data |
| The extension can see sensitive sites | off by default, switched on per site, same secret-field rules, no page text stored |
| Speech is weak for some languages on small models | test before announcing a language; allow a larger or cloud speech engine |
| Speech needs heavy hardware at scale | worker pool, GPU version, browser speech as an option |
| The scope is large | each phase ships something usable, and stops at its acceptance check |

## 8. Decisions needed

1. **License.** Recommended: MIT for everything, as the packages already say. It has the
   fewest barriers to adoption, but lets others sell a hosted version.
2. **First languages.** Recommended: English, Hindi, Hinglish and Gujarati.
3. **Self-hosted or hosted first.** Recommended: self-hosted first, with paid hosting later.
4. **Browser extension timing.** Recommended: the end of Phase 2, after page reading is solid.
