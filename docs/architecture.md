# Architecture

## Pieces

```
┌──────────────────────────── your web app ─────────────────────────────┐
│  your code: router, API client, permissions                            │
│     ▲ open(params) / handler(params)                                   │
│  ┌──┴──────────────────────── AirHail SDK ───────────────────────┐  │
│  │ registry (screens, searches, queries, actions, tasks)           │  │
│  │ discovery (menus → screens)   context reader (no secrets)       │  │
│  │ mic (AudioWorklet → 16 kHz PCM)   speech out (speechSynthesis)  │  │
│  │ widget (shadow DOM): mic, panel, confirm, chooser, tasks        │  │
│  └──────────────────────────────┬──────────────────────────────────┘  │
└─────────────────────────────────┼─────────────────────────────────────┘
                                  │ WebSocket: manifest, context, audio, text ▲ calls
┌─────────────────────────────────┼───── AirHail voice server ────────────────────┐
│  session (one per connected user)                                                   │
│   ├─ Utterance: speech detector (Silero), end of speech after 1.0 s of silence      │
│   ├─ Dictation: Whisper transcribes while the user talks, whole sentence each time, │
│   │             with the app's own words (screens, filters) as a vocabulary hint    │
│   ├─ wake word / spoken yes-no for confirmations                                    │
│   └─ Planner                                                                        │
│        ├─ instant matcher (intents.py): no model; dates, names, enums, synonyms     │
│        └─ model loop: JSON {say, calls, done}, at most 6 rounds; each call checked  │
│           against the manifest; risky calls marked "confirm"                        │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

The code is split so other front ends can reuse the engine:

* `core/airhail_core`: no web framework. It has the manifest and context checks
  (`protocol.py`), the instant matcher (`intents.py`), the planner (`planner.py`), the choice of
  what the model sees of a large app (`retrieval.py`), the LLM
  client with retries and backup models (`llm.py`), speech to text (`stt.py`), and the
  safety rules (`safety.py`).
* `server/airhail_server`: FastAPI. It handles keys and origins (`config.py`), the
  WebSocket session (`session.py`), end of speech detection (`speech.py`), and the app
  wiring (`app.py`).
* `sdk/web`: TypeScript, no dependencies. It builds to `dist/airhail.js` (a script tag)
  and an ES module.
* `connectors/extension`: the web SDK as a browser extension, for sites that don't include it.
  The connection, microphone and memory are in the extension, out of the site's reach.
* `connectors/desktop`: the Windows computer-use agent. It uses the same LLM and speech
  code, but it sees the screen instead of a manifest.

## One command, step by step

"Open purchase invoices from Apex Traders for last month", spoken:

1. The SDK streams microphone audio. In the server's `Utterance`, a
   small network tells speech from noise, from the first word on. `Dictation` transcribes
   everything said so far at each pause.
2. After 1.0 s of silence, the last version is finished: about 0.5–0.8 s of speech-to-text
   after the user stops talking. `hearing.py` then puts misheard names right. If the text or a
   name is doubtful, the user is asked "Did you say ...?" before anything happens.
3. `intents.match` tokenizes the text and finds the date range (`last month` → Nov 1–30).
   It picks the best screen by words matched (`purchase invoices`), and takes the name
   after `from` as the `supplier` filter. Every word is accounted for, so it is confident.
   This takes under 1 ms.
4. The server sends `call navigate {screen: purchaseInvoices, params: {...}}`. The SDK
   calls the app's `open(params)`, waits for the page to settle, and replies with `result`.
5. The server sends `done` with a short spoken confirmation, and the timing.

If the matcher isn't sure (a word it can't explain, two screens tie, or a verb that changes
data), the planner asks the model instead. The model sees the manifest, the screen context,
recent commands and today's date. It replies with calls. Each call is validated: a wrong id
or parameter goes back to the model with the error, not to the app. Calls that change data
are marked `confirm`, so the SDK asks the user first.

## Reading and using pages

`sdk/web/src/read.ts` describes the visible screen as fields, buttons, tables and text;
`act.ts` uses the controls with the same events as a person. Elements get short refs that
are never reused, also not after a page load, so an old plan can't press a wrong button.

When a page is replaced by another, the SDK says `leaving`. The command (`Run`) lives in the
conversation's `Memory`, waits for the next page to connect, asks it to `look`, and goes on
there. On screens nobody described, the planner shows the model the result before it accepts
"done".

## Security

The app key is public; a token signed by the app's backend proves who the user is (`auth.py`).
Limits are counted per user, across connections (`limits.py`). Waiting for a person's "yes"
holds no server thread: the planner hands over one step at a time (`Planner.steps`) and the
session waits for each one. See [SECURITY.md](../SECURITY.md).

## Design choices

* **Manifest, not screenshots.** The app says what it can do, so a command costs a few
  hundred tokens and takes milliseconds, not seconds. Nothing visual leaves the browser.
* **The app runs every call.** AirHail never gets the app's credentials or database.
  Permissions, audit logs and validation stay in the app.
* **Instant first, model second.** Most real commands ("open X with Y for Z") never need a
  model. That makes them fast, free and predictable.
* **Light models, no "thinking".** Planning a call is easy for a model. A `flash-lite`
  model with reasoning off answers in about 1 s; with thinking on, it took 6–14 s.
* **Forgiving parsing.** Light models sometimes put filters next to `args`, use a screen id
  as the tool name, or leave out a task's name. The planner fixes these shapes before
  validating.

## Scaling to a hosted service

Conversations are kept in one server's memory for a few minutes, so a page reload can resume
them. Behind a load balancer, send each browser to the same server until shared storage
arrives (Phase 6). Whisper is the heavy part: run it on GPU nodes, or
switch `stt: "browser"` for apps that can rely on the browser's recognizer. A hosted
version would add pages to manage keys and origins, billing from the per-app numbers in
`metrics.py`, and stored manifests, so the model prompt can be cached.
