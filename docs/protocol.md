# Protocol (version 1)

The web SDK speaks this protocol. A desktop or mobile SDK would speak the same one.

**Connection:** `wss://your-voice-server/v1/session?key=<publishable key>`

The server checks the key and the browser's `Origin` header against
`AIRHAIL_SERVER_KEYS`. If the key has a secret, `hello` must also carry a signed token.

| closing code | meaning |
|---|---|
| `4401` | unknown key, or origin not allowed |
| `4403` | sign-in token missing, wrong, expired or for another user |
| `4408` | no `hello` within 10 seconds |
| `4429` | too many connections, messages, or sound |

`GET /v1/health` returns `{ok, stt, llm}`.

Messages are JSON text frames. Audio is sent as binary frames: 16 kHz mono PCM16
(little-endian). Any frame size works; the SDK sends one every 100 ms.

## Client → server

| type | fields | when |
|---|---|---|
| `hello` | `manifest`, `today?` (YYYY-MM-DD, the user's local date), `locale?`, `wake?` (up to 5 wake words; without a usable one `audio_start` with `wake` is refused with the error code `no_wake`), `resume?` (token from an earlier `ready`), `token?` (signed sign-in token), `page?` (id of this page load), `asks?` (bool: this client can show the question for `unsure`). The manifest may have `vocabulary`: up to 500 names | first; send again whenever the manifest changes |
| `text` | `text`, `context?`, `voice?` | a typed command, one the browser recognized, or a "yes" to `unsure` (`voice: true`) |
| `misheard` | | "no" to `unsure` |
| `audio_start` | `context?`, `wake?` (bool), `purpose?` (`"answer"`) | start of speech; binary frames follow |
| *(binary)* | PCM16 audio | while listening |
| `audio_end` | | push-to-talk released; otherwise the server detects the end of speech |
| `result` | `id`, `ok`, `data?`, `error?`, `declined?` | the outcome of a `call` |
| `leaving` | | another page is about to replace this one; a running command goes on there |
| `cancel` | | stop the current command |
| `context` | `context` | the screen changed between commands |

## Server → client

| type | fields | meaning |
|---|---|---|
| `ready` | `session`, `stt`, `llm`, `protocol`, `resume` (token), `resumed`, `history?`, `expires_in?` (seconds; send a new `hello` with a fresh token before then), `running?` (`text`, `voice`: a command from the last page that goes on here), `warnings?` (what the limits below left out; the SDK writes it to the console) | `hello` accepted. Send `resume` in the next `hello` to continue the conversation. A command that finished while the page was loading is delivered as `done` right after |
| `listening` | `wake`, `answer` | audio is being received |
| `level` | `level` (0–1) | microphone level, for the UI |
| `partial` | `text` | words heard so far |
| `heard` | `text`, `stt_ms?`, `wake_only?` | the final transcript |
| `unsure` | `text` | probably misheard, so nothing was started. Ask the user, then send `text` or `misheard`. Only with `asks` |
| `no_speech` / `ignored` | `text?` | nothing said, or (in wake mode) no wake word |
| `answer` | `text`, `yes` (true / false / null) | the spoken reply to a confirmation |
| `thinking` | | planning has started |
| `call` | `id`, `tool`, `args`, `confirm`, `names?` | run this in the app, then reply with `result`. `names` is for the question to the user: `{"bookId": "Why Stars Hum"}` |
| `say` | `text` | progress while working |
| `done` | `ok`, `say`, `path` (`fast` / `model` / `memory` / `none`), `timing` | the command finished |
| `error` | `message`, `code?` (`speech_busy`, `speech_failed`, ...) | a protocol or server error |

## Manifest

```json
{
  "app": {"name": "Acme Books", "description": "accounting and inventory"},
  "screens": [{"id": "purchaseInvoices", "title": "Purchase invoices", "group": "Purchases",
               "keywords": ["bills"],
               "params": {"supplier": {"type": "string"},
                          "status": {"type": "enum", "enum": ["paid", "unpaid"]}}}],
  "search":  [{"type": "invoice", "keywords": ["bill"]}],
  "queries": [{"id": "outstanding", "title": "Outstanding payments", "params": {}}],
  "actions": [{"id": "createPurchaseOrder", "title": "Create purchase order", "risk": "confirm",   // or "safe", or "blocked" (never run by voice)
               "params": {"quantity": {"type": "number", "required": true}}}],
  "tasks":   [{"id": "generateReport", "title": "Generate report", "params": {}}]
}
```

Ids start with a letter and use only letters, digits, `_`, `-` and `.`. Parameter types
are `string`, `number`, `date`, `enum`, `boolean` and `id`. The server rejects a bad
manifest with an `error` message.

Limits: 2,000 screens, queries, actions and tasks each, 50 search types, 50 values in an
`enum`, 500 names in `vocabulary`, and 1 MB for the whole message (`AIRHAIL_MAX_MESSAGE_KB`).
What is over a limit is left out and named in `warnings`.

## Context

A small text description of the current screen. It is **not** a screenshot:

```json
{"screen": "purchaseInvoices", "title": "Purchase invoices · Acme Books",
 "fields":  [{"ref": "f3", "label": "Supplier", "type": "text", "value": "Apex"}],
 "buttons": [{"ref": "b7", "label": "Save"}],
 "text": "Purchase invoices  12 records ..."}
```

The SDK leaves out password, card, CVV, PIN and OTP values, and the widget itself.
Text is limited to 4,000 characters.

## Tools (`call.tool`)

| tool | args | the SDK does |
|---|---|---|
| `navigate` | `screen`, `params` | calls the screen's `open(params)`, or follows a discovered link |
| `search` | `type`, `query` | calls the search handler; returns the results |
| `query` | `name`, `params` | calls the query handler; returns its data |
| `action` | `name`, `params` | calls the action handler (after confirmation if `confirm`) |
| `task` | `name`, `params` | starts the task in the background; returns at once |
| `show_results` | `title`, `items` | shows a chooser |
| `fill` | `ref`, `value`, `enter?` | sets a field on screen (never a secret field); `enter` for search boxes |
| `click` | `ref`, `row?` | presses a button on screen; `row` is only for the question to the user |
| `scroll` | `to?`, `target?`, `amount?` | `to` is up, down, left, right, top or bottom; `target` is a heading or "table", "list", "sidebar", "menu"; `amount: "little"` |
| `close` | | closes the open popup without agreeing to anything |
| `look` | | waits until the page is quiet and describes it. Sent by the server after a page load, never by the model |

When `confirm` is true, the SDK asks the user first. If the user says no, it replies with
`{ok: false, declined: true}`. The server checks every call before sending it: unknown ids,
unknown or missing parameters, and refs that aren't on screen are sent back to the model,
never to the app.
