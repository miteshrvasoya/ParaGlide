# AirHail

**Voice for any app.** Add a script tag, describe your screens, and your users can say
*"open purchase invoices from Apex Traders for last month"* instead of clicking through
four menus and three filters.

AirHail is an SDK plus a voice server. It works with any web app: ERP, billing,
CRM, hospital, school or logistics software. Your app stays in charge. AirHail only
calls the functions you register, as the logged-in user, with that user's permissions.

| People say | AirHail does |
|---|---|
| "Unpaid sales invoices this month" | opens Sales invoices with the status and date filters set |
| "Find invoice 1042" | searches and opens it (or shows a chooser if there are several) |
| "What were total sales this month?" | asks your app and reads the answer aloud |
| "Generate the GST report for last month" | starts it in the background; the user keeps working |
| "Create a purchase order for 50 A4 paper reams from Apex" | asks for a yes first, then does it |
| "Kitni sales hui aaj" | opens or answers in Hinglish and Hindi, typed or spoken. Spoken Hindi needs `AIRHAIL_STT=gemini`, which sends the recording to Google |

The same engine answers typed commands (Ctrl+K), so keyboard users benefit as well.

## Try it in two minutes

Requires Python 3.11+ and Windows, macOS or Linux.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[server]"
Copy-Item .env.example .env
```

Put a free Gemini key (https://aistudio.google.com/apikey) in `.env` as `GEMINI_API_KEY=...`.
Without a key, instant commands still work. Only the harder ones need a model.

The voice server keeps its data in PostgreSQL. With Docker running, start the local one:

```powershell
docker compose up -d db
```

```powershell
.\.venv\Scripts\python.exe -m airhail_server
```

Open http://127.0.0.1:8780/demo/. It's **Acme Books**, a sample accounting app with
made-up data. Press **Ctrl+K** to type, or hold the mic button (or **Ctrl+Shift+Space**)
to talk. The header counts the clicks voice saved you.

Success rate, speed, failures and your setup are in the
[customer portal](docs/integration-guide.md#customer-portal-and-team-dashboard) at
http://127.0.0.1:8780/portal/ (build it once: `cd portal; npm ci; npm run build`). The server prints
its password when it starts. The AirHail team's own dashboard is separate, at `/admin`.

## Add it to your app

For sites whose code you can't change, there is a [browser extension](connectors/extension/README.md).

Without JavaScript: describe the app in [a file](docs/config-file.md), which can be written
from your OpenAPI description. Or in code:

```html
<script src="https://your-voice-server/sdk/airhail.js"></script>
<script>
  const pg = AirHail.init({ server: "https://your-voice-server", key: "pk_your_app" });

  // A screen with filters: "bills from Apex last month" just works.
  pg.screen("purchaseInvoices", {
    title: "Purchase invoices", group: "Purchases", keywords: ["bills"],
    params: { supplier: "string", from: "date", to: "date",
              status: { type: "enum", enum: ["paid", "unpaid", "overdue"] } },
    open: (p) => router.push({ path: "/purchases/invoices", query: p }),
  });

  // A question answered from your own API.
  pg.query("outstanding", {
    title: "Outstanding payments", keywords: ["unpaid", "due", "receivable"],
    handler: async () => {
      const r = await api.get("/reports/outstanding");
      return { ...r, say: `₹${r.total} is outstanding across ${r.count} invoices.` };
    },
  });
</script>
```

Screens in your menus are found automatically, so even an app with nothing registered
can say "open company profile". Registering screens, searches, questions, actions and
background tasks makes commands exact and instant. See the
[integration guide](docs/integration-guide.md).

## How it works

```
 your app (browser)                         AirHail voice server
┌─────────────────────────┐   WebSocket   ┌───────────────────────────────────┐
│ AirHail SDK           │──────────────▶│ speech to text (local Whisper)    │
│  • mic, panel, Ctrl+K   │  manifest,    │ instant matcher (no model, <1 ms) │
│  • what's on screen     │  audio, text  │ planner (LLM, only when needed)   │
│  • runs the calls       │◀──────────────│ checks every call against the     │
│    with your functions  │  calls: open  │ manifest; risky ones need a "yes" │
└─────────────────────────┘  screen, query└───────────────────────────────────┘
```

1. The SDK sends a **manifest**: the screens, filters, searches, questions, actions and
   tasks your app offers. It also sends a short text description of the current screen.
   It never sends screenshots, and never sends password or card fields.
2. Most commands are understood **instantly** by a matcher that knows dates ("last
   month", "this financial year"), names ("from Apex Traders"), filter values and synonyms.
3. Anything else goes to a language model. The model can only choose among the calls your
   manifest allows, and every call is checked before it runs.
4. The SDK runs the call inside your app with your own code, so the user's login and
   permissions apply.

More in [docs/architecture.md](docs/architecture.md) and [docs/protocol.md](docs/protocol.md).

## Speed

Measured on the sample app with the free Gemini tier:

| Step | Time |
|---|---|
| Speech to text (local Whisper `base`, transcribed while you talk) | 0.5–0.8 s after you stop |
| Instant commands (navigate, search, questions) | under 1 ms to plan, ~150 ms to open |
| Commands that need the model (`flash-lite`, no "thinking") | 2–7 s |
| Background report | the user keeps working; a notice appears when it's done |

## Repository layout

```
core/airhail_core/      shared engine: manifest checks, instant matcher, planner,
                          LLM client, speech to text, safety rules
server/airhail_server/  voice server: FastAPI + WebSocket sessions, keys, streaming speech
sdk/web/                  browser SDK in TypeScript (mic, widget, discovery, call runner)
sdk/react/ sdk/vue/ sdk/angular/   framework packages on top of sdk/web (provider, hooks, helpers)
examples/frameworks/       the same small app wired up in React, Vue and Angular
examples/business-app/    "Acme Books" sample app with fictional data
examples/react-app/       React sample with home-made controls, not described to AirHail
connectors/extension/     browser extension, for sites whose code you can't change
examples/config-app/      sample set up by airhail.json alone
examples/mocks/          local stand-ins for the pilot apps: pharmacy billing and stock broking (fictional data)
examples/classic-app/     sample with full page loads, not described to AirHail
connectors/desktop/       Windows desktop agent: drives any app by looking at the screen
docs/                     quick start, integration guide, architecture, protocol
website/                  the product site; its docs pages are built from docs/ with website/build.py
tests/                    core, server, browser and desktop tests (no network, mic or screen needed)
```

## Development

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe tests/commands/run.py --show    # how well commands are understood
```

To work on the SDK:

```powershell
cd sdk/web; npm install; npm run build
```

`npm run build` writes `sdk/web/dist/airhail.js`, which the server serves at `/sdk/airhail.js`.

## Status

This is a working prototype. What comes next is in the
[implementation plan](docs/implementation-plan.md).

## Safety

* AirHail only calls what your app registers, and every call is checked against the manifest.
* Actions and tasks marked `risk: "confirm"`, and clicks on buttons such as Delete or
  Submit, need a yes on screen or by voice.
* Payments, money transfers and trades are never run by voice. Actions named like that, buttons
  such as "Pay now" or "Buy", and anything marked `risk: "blocked"` get a spoken refusal. The
  person finishes that step by hand.
* It never fills password, card, CVV, PIN or OTP fields, and never sends their values.
* Each app key is tied to its allowed origins, and with a secret set, each user needs a
  short-lived token signed by your backend. The development key only works on localhost, and
  the server refuses to listen on a public address with that key or with unsigned keys.
* What people say is not written to the log unless you turn it on.

See [SECURITY.md](SECURITY.md). Contributions are welcome: [CONTRIBUTING.md](CONTRIBUTING.md).
Licensed under [MIT](LICENSE).
