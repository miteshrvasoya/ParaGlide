# Integration guide

This guide shows how to add AirHail voice and typed commands to a web app. The
[sample app](../examples/business-app/airhail-setup.js) is a complete, working example
of everything here.

## 1. Load the SDK and connect

```html
<script src="https://your-voice-server/sdk/airhail.js"></script>
<script>
  const pg = AirHail.init({
    server: "https://your-voice-server",
    key: "pk_your_app",                 // publishable key, tied to your app's origins
    app: { name: "Acme Books", description: "accounting, sales, purchases and inventory" },
    listen: "push",                     // "push" | "after-task" | "always"
    wakeWord: ["Hey Acme"],             // for "always" mode
    examples: ["Unpaid invoices this month", "Find invoice 1042"],
  });
</script>
```

To describe your app in a file instead of JavaScript, see [config-file.md](config-file.md).

With a bundler, build the package in `sdk/web` and use `import { init } from "@airhail/web"`.

| Option | Default | Meaning |
|---|---|---|
| `server`, `key` | required | your voice server and the app's publishable key |
| `learn` | `true` | remember the filters of screens you haven't described (section 10) |
| `filters` | none | filters you have checked, from `pg.learned()` |
| `config` | none | the address of your `airhail.json`, or its contents |
| `headers` | none | function that returns extra headers for the requests in the config |
| `getToken` | none | returns a sign-in token from your backend; needed when the key has a secret (see section 9) |
| `app` | page title | name and one-line description; this helps the model |
| `listen` | `"push"` | `push`: the mic button or shortcut. `after-task`: also listens again after each spoken command. `always`: listens all the time, but does nothing unless a sentence starts with the wake word. One tab listens at a time: the one looked at last, also while the person is in another window |
| `wakeWord` | the app name | what starts a command in `always` mode, such as `["Hey RX", "Hey Maya"]` (up to 5). Two words work best: a name alone also comes up in conversation. If you give "Hey RX", the "Hey" is required. Longer names may be heard a little differently, names of up to 3 letters must be exact. People can choose their own in the panel (kept in their browser), or with `pg.setWakeWords([...])` |
| `wakeWordFixed` | `false` | `true`: people can't change the wake word |
| `followUp` | `false` | `true`: in `always` mode, also listen without the wake word for 8 seconds after each command |
| `vocabulary` | none | names people say, such as customers and products: a list, or a function that returns one (up to 500, most important first). Without it, unusual names are often misheard. They go to your voice server. Call `pg.loadNames()` after the list changes |
| `user` | none | any id for the signed-in user, so one user never continues another's conversation in the same tab. It stays in the browser |
| `speak` | `true` | read answers aloud with the browser's voice |
| `stt` | `"server"` | `server` uses Whisper on your voice server; `browser` uses the browser's own speech recognition |
| `lang` | browser language | language for browser speech, for example `en-IN` or `hi-IN` |
| `discover` | `true` | find screens in your menus; `{ selector }` to say where the menus are |
| `navigate` | sets `location.hash` or `location` | how to open a discovered screen's URL in your router |
| `shortcuts` | `ctrl+k`, `ctrl+shift+space` | panel and talk shortcuts; `false` turns one off. People can change the others, spoken replies and their speed with the panel's gear button |
| `ui` | `true` | the built-in mic button and panel; `false` to build your own UI on the events |

## 2. Screens

Screens are the biggest win: one sentence replaces a menu, a sub-menu and several filters.

```js
pg.screen("purchaseInvoices", {
  title: "Purchase invoices",
  group: "Purchases",                         // "open purchase invoices" vs "sales invoices"
  keywords: ["bills", "vendor bills"],        // other names people use
  params: {
    supplier: "string",
    from: "date", to: "date",                 // "last month", "this financial year", "since 1 April"
    status: { type: "enum", enum: ["paid", "unpaid", "overdue"] },
    mine: { type: "boolean", description: "only invoices I created" },
  },
  path: "#/purchases/invoices",               // lets AirHail tell which screen is open
  open: (p) => router.push({ path: "/purchases/invoices", query: p }),
});
```

* Parameter types are `string`, `number`, `date` (always `YYYY-MM-DD`), `enum`, `boolean` and `id`.
* `open` receives only the parameters the user mentioned.
* Registered screens replace discovered ones with the same `path`, or the same title and group.

**Automatic discovery.** Links in `<nav>`, `<aside>`, `role="navigation"` and
`[data-pg-nav]` become screens, grouped by `data-pg-group`, `aria-label` or the nearest
heading. You can tune it in your HTML:

```html
<a href="/settings/company" data-pg-keywords="business details, GSTIN">Company profile</a>
<a href="/logout" data-pg-ignore>Log out</a>
```

## 3. Search

```js
pg.search("invoice", {
  keywords: ["bill"],
  handler: async (q) => (await api.get("/invoices", { q })).map((inv) => ({
    title: inv.number, subtitle: `${inv.customer} · ₹${inv.total}`,
    screen: "invoice", params: { number: inv.number },     // what to open
  })),
});
```

When there's one result, it opens. When there are several, the user picks from a list,
by voice or with the mouse. When there are none, AirHail says so.

## 4. Questions (queries)

```js
pg.query("salesSummary", {
  title: "Sales", keywords: ["revenue", "sold", "turnover"],
  params: { from: "date", to: "date" },
  handler: async (p) => {
    const r = await api.get("/reports/sales", p);
    return { total: r.total, invoices: r.count, say: `Sales were ₹${r.total} from ${r.count} invoices.` };
  },
});
```

Return any data. If you include `say`, that is the spoken answer; otherwise the model
writes one from the data. Questions never change anything, so they never need a confirmation.

## 5. Actions

```js
pg.action("createPurchaseOrder", {
  title: "Create purchase order",
  risk: "confirm",                    // the user must say or click "yes" first
  params: { supplier: { type: "string", required: true },
            product: { type: "string", required: true },
            quantity: { type: "number", required: true } },
  handler: async (p) => {
    const po = await api.post("/purchase-orders", p);   // your API applies your permissions
    return { say: `Created ${po.number}.`, number: po.number };
  },
});
```

If the handler throws, the error message goes back to the model, which can recover. For
example, it can search for the right product name and ask again. Use `risk: "confirm"` for
anything that creates, changes, sends or deletes data.

**Undo.** Give an action an `undo` and the reply gets an Undo button:

```js
pg.action("flagInvoice", {
  title: "Flag an invoice", params: { number: "string" }, risk: "confirm",
  handler: (p) => api.post(`/invoices/${p.number}/flag`),
  undo: (p) => api.delete(`/invoices/${p.number}/flag`),
});
```

The person is asked before it is undone. Without `undo`, a command that ran the action offers no Undo.
Going to another screen and filling in fields can be undone without any code from you; pressing
buttons and background tasks cannot.

**Payments and trades are blocked.** AirHail never runs anything that pays, transfers money,
buys, sells or places an order. An action or task whose id or title says so ("payInvoice",
"Buy shares", "Place order") is blocked automatically, and you can block any other with
`risk: "blocked"`. Buttons such as "Pay now" are refused too. The person hears that they must
do that step themselves; AirHail can still open the screen. Blocked items are also found in
config files and in OpenAPI imports (an endpoint that looks like a payment is imported as
blocked). Keep the id or title honest: a function named `doIt` that moves money needs
`risk: "blocked"`, because the check can only read names.

**Names in the question.** For a param such as `bookId`, the question shows the book's name
with the id: *Lend a book: book "Why Stars Hum" (3)?* The name comes from what your searches
and queries returned during the request, never from the language model. This needs a search or
query about the same thing (type `book`, or a query called `listBooks` or `books`) whose results have
an `id` and a `name` or `title`. If the param's name doesn't say what it is, add `of`:
`{ type: "id", of: "book" }`. When AirHail isn't sure, it shows only the id.

## 6. Background tasks

```js
pg.task("generateReport", {
  title: "Generate report",
  params: { report: { type: "enum", enum: ["sales", "gst", "outstanding"] }, from: "date", to: "date" },
  handler: async (p, { progress }) => {
    progress("Collecting invoices…");
    const file = await api.post("/reports", p);
    return { say: "Your report is ready.", url: file.url, filename: file.name };
  },
});
```

Tasks run while the user keeps working. The panel shows progress, and a notice with the
download link appears when the task finishes.

## 7. Events and your own UI

```js
pg.on("call", ({ tool, args }) => analytics.track("voice_call", { tool }));
pg.on("done", ({ ok, say, path, timing }) => console.log(path, timing));
await pg.run("unpaid invoices this month");     // run a command from your own UI
pg.setMode("always");                           // change the listening mode
pg.setWakeWords(["Hey RX"]);                    // this person's own wake words; [] = the app's
pg.destroy();                                   // on logout: also forgets the conversation
```

Events: `ready`, `state`, `partial` (words heard so far), `heard`, `call`, `say`, `done`,
`error`, `task-start`, `task-done`.

## React, Angular, Vue and other frameworks

Each framework has a small package on top of `@airhail/web`. They do the same three things: start AirHail once for the whole app, let each component register what it knows while it is on screen (and take it back when it goes), and keep handlers current so they never see stale state. Payments and trades stay blocked in all of them.

Where to register matters. **Screens go in something that is always there** (the root component or layout): "open invoices" has to work while the reports page is showing. **Questions, actions and searches go in the page that owns the data**; they exist only while that page shows.

**React** (17 and later; Next.js: use it in a client component)

```jsx
import { AirHailProvider, useAirHailScreens, useAirHailQuery, useAirHailAction } from "@airhail/react";

root.render(<AirHailProvider options={{ server: "https://voice.example.com", key: "pk_..." }}><App /></AirHailProvider>);

function Layout() {
  const navigate = useNavigate();
  useAirHailScreens({ invoices: { title: "Invoices", params: { customer: "string" },
    open: (p) => navigate(`/invoices?${new URLSearchParams(p)}`) } });
  ...
}
function Invoices() {
  useAirHailQuery("totalDue", { title: "Total due", handler: () => ({ say: `${total} due` }) });   // sees the latest `total`
  useAirHailAction("flagInvoice", { title: "Flag an invoice", params: { number: "string" }, risk: "confirm", handler: flag });
}
```
Also: `useAirHail()` (the client), `useAirHailState()`, `useAirHailEvent(name, fn)`, `useAirHailSearch`, `useAirHailTask`. Change `options.user` when someone signs in or out and AirHail restarts for them.

**Angular** (16 and later, standalone or NgModule)

```ts
bootstrapApplication(AppComponent, { providers: [provideRouter(routes),
  provideAirHail({ server: "https://voice.example.com", key: "pk_..." })] });

export class AppComponent {                       // always there
  router = inject(Router);
  constructor() { airhailScreen("invoices", { title: "Invoices", params: { customer: "string" },
    open: (p) => this.router.navigate(["/invoices"], { queryParams: p }) }); }
}
export class InvoicesPage {                       // known while it shows
  constructor() { airhailQuery("totalDue", { title: "Total due", handler: () => ({ say: `${this.total()} due` }) }); }
}
```
Call the helpers (`airhailScreen`, `airhailQuery`, `airhailAction`, `airhailSearch`, `airhailTask`) in a constructor or field initialiser. Handlers run inside Angular's zone, so a router call or a signal update from a voice command refreshes the page. `airhailState()` is a signal.

**Vue 3**

```js
app.use(AirHailPlugin, { server: "https://voice.example.com", key: "pk_..." });
// root component setup():
useAirHailScreens({ invoices: { title: "Invoices", open: (p) => router.push({ name: "invoices", query: p }) } });
// a page's setup():
useAirHailQuery("totalDue", { title: "Total due", handler: () => ({ say: `${total.value} due` }) });
```

**Anything else** (Svelte, Solid, plain JavaScript, server-rendered pages): use `@airhail/web` directly. `new AirHailClient(options)` and `client.screen(...)`, or `Registrar` to register before the client exists and take things back. Or the script tag, which needs no build step. Call `client.destroy()` when the user signs out.

Working samples of the same small app in each framework are in `examples/frameworks/` and are served at `/frameworks/react/`, `/frameworks/vue/` and `/frameworks/angular/` by the voice server. Build one with `npm install` and `npm run build` in its folder (after building `sdk/web` and the package).

## 8. Run the voice server

```powershell
pip install -e ".[server]"
docker compose up -d db                              # or set AIRHAIL_DATABASE_URL to your PostgreSQL
python -m airhail_server --new-key "Acme Books"      # prints a key and a secret for .env
python -m airhail_server --host 0.0.0.0 --port 8780 --no-demo
```

Put a reverse proxy with HTTPS in front: browsers only allow the microphone on secure pages.
If your app is on the public internet but the voice server is on a private network, current
Chrome and Edge block the connection or ask the user first; give both the same reach.

| Setting (environment or `.env`) | Meaning |
|---|---|
| `AIRHAIL_SERVER_KEYS` | `pk_app1=https://app.example.com\|https://staging.example.com;pk_app2=https://*.example.org` |
| `AIRHAIL_SERVER_SECRETS` | `pk_app1=sk_...;pk_app2=sk_...`: these keys need a sign-in token for each user |
| `AIRHAIL_ALLOW_UNSIGNED` | `1` lets keys without a secret be used from other computers. Only for a private network |
| `AIRHAIL_COMMANDS_PER_MINUTE` | for each user (default 30) |
| `AIRHAIL_MAX_MESSAGE_KB` | the largest message from an app (default 1024) |
| `AIRHAIL_LOG_SPEECH` | `1` writes what people say, and the replies, to the log. Off by default |
| `GEMINI_API_KEY` or `OPENROUTER_API_KEY` | the language model for commands the instant matcher can't handle |
| `AIRHAIL_SERVER_PROVIDER`, `AIRHAIL_SERVER_MODEL` | pin a provider or model. By default, Gemini uses its newest `flash-lite` model, with older ones as backups |
| `AIRHAIL_HEDGE_SECONDS` | if the model hasn't answered after this long, the next one is asked too and the first reply wins (default 2; `0` turns it off). It costs an extra request on slow ones |
| `AIRHAIL_MODEL_TIMEOUT` | seconds to wait for one model's reply before giving up on it (default 6). Raise it for a slow self-hosted model |
| `AIRHAIL_SERVER_REASONING` | `none` (default, fastest), `low`, or `default` |
| `AIRHAIL_FALLBACK` | extra backup models, for example `openrouter:some/model:free` |
| `AIRHAIL_STT` | `local` (default): speech never leaves your server. `gemini`: sends each recording to Google, using `GEMINI_API_KEY`; the local model takes over when Google is slow or refuses. Free plans may let Google use the recordings, so tell your users first. In `always` mode the wake word is still heard locally, and only sentences that start with it are sent |
| `AIRHAIL_STT_GEMINI_MODEL` | Gemini speech models separated by commas, the best first. By default `gemini-3.5-transcribe` (free plans: 3 clips a minute), then `gemini-3.5-flash-lite` |
| `AIRHAIL_STT_MODEL` | Whisper size: `tiny`, `base` (default), `small`, ... |
| `AIRHAIL_STT_WORKERS` | people transcribed at the same time; default is half the processor threads, up to 8 |
| `AIRHAIL_STT_DEVICE` | `cpu` (default) or `cuda` for an NVIDIA graphics card (not tested yet) |
| `AIRHAIL_RESUME_MINUTES` | how long a conversation survives a reload or lost connection (default 10; kept in memory only) |
| `AIRHAIL_STT_LANGUAGE` | `en` (default), `hi`, ... or `auto`, for the local model. The `base` model is not usable for Hindi or Hinglish; use `AIRHAIL_STT=gemini` for those, which needs no language setting |

**Commands misheard?** Open `http://127.0.0.1:8780/voice-check` on the computer the server runs on.
Say a command and compare what each speech model hears, with advice about the sound. Recordings are
kept in `data/voice-check` until you delete them, and go to Google only with `AIRHAIL_STT=gemini`.
The page is off with `--no-demo` or when other computers can reach the server.

Without `AIRHAIL_SERVER_KEYS`, only the development key `pk_local_dev` works, and only
from `localhost` pages. The server won't listen on a public address in that state.

Keys are publishable, like a payments widget key. They identify the app and limit which
browser origins may connect. They are not secrets. Your app's own API decides what each
user may see and do.

**How many people can one server handle?** Speech is the heavy part. Measured on a laptop
(Intel i5-1235U, 12 threads, no graphics card), from the end of speech to done, including
0.8 s of silence (the wait is 1.0 s now, so add about 0.2 s):

| Speech model | People speaking within 10 s | Typical | Slowest |
|---|---|---|---|
| `base` (default) | 5 | 2.3 s | 2.9 s |
| `base` | 10 | 3.0 s | 3.1 s |
| `base` | 20 | 5.1 s | 7.3 s |
| `tiny.en` (English only) | 20 | 1.7 s | 2.3 s |

`tiny.en` is much faster but misheard a supplier's name in this test. Measure your own
machine with `tests/load/speak.py`. When too many people speak at once, new speakers are
asked to try again or type. `stt: "browser"` moves the work to each user's browser.

### Apps and keys in the dashboard

The person who runs the server makes apps, keys and allowed addresses in the dashboard, with no
`.env` editing and no restart. Sign in at `/admin` with the name `operator`.

```powershell
python -m airhail_server --new-operator      # prints a password, and a line for .env
```

With the development key, the server prints an operator password at each start. The operator can:

* **Add an app.** Give a name and the addresses where it runs (`https://app.example.com`,
  `http://localhost:3000`, `https://*.example.com`). A path, a bare `*` and plain `http` outside
  localhost are refused. The dashboard shows the new **app key**, the **secret** for your backend and
  the app's **dashboard password**, once. The secret and the password are not shown again.
* **Change addresses, turn an app off or on, make a new secret or password, delete an app.** All take
  effect on the next connection. A new secret ends the old one at once, so tokens made with it stop
  working.
* **See an app's numbers**, and a list of the latest changes (time, what, which app; never a secret).

Keys set in `.env` still work. They are listed as "from .env" and can only be changed there. Apps made
in the dashboard are stored in the database (`AIRHAIL_DATABASE_URL`). The signing secret has to be known to
the server, so it is stored as it is: protect the database and its backups like `.env`. Dashboard passwords are stored only
as hashes. App admins still sign in with their app key and see only their own numbers. Only the operator
can manage apps.

### Customer portal and team dashboard

The portal has two kinds of account, each with its own sign-in and dashboard. The first page asks which.

* **Business** (`/portal/login/business/`): you built AirHail into your ERP or app. You see your
  integration, usage, failures, setup checks and how many people use it.
* **Customer** (`/portal/login/personal/`): you use the browser extension on sites you
  choose. You see your own commands, the sites you switched on and what was learned about them. A customer
  account has no app key to copy and no secret: the signed-in extension proves who it is.

There are two separate places, with separate sign-ins, and neither accepts the other's passwords.

**The customer portal (`/portal`)** is for the companies that use AirHail. A Next.js + React site
(source in `portal/`) on top of the voice server's `/portal/api`. A customer signs in with their app
key and password and sees only their own app: an overview, usage (with CSV download), failures and
their reasons, setup with copy-ready code for script tag, React, Next.js, Angular and Vue and for
signing tokens in Node, Python, Java and C#, a live "is it working?" check, settings (voice on/off,
allowed addresses, signing secret, password), the change log, and help. Changes to addresses, the
secret and the password ask for the password again and are logged.

**Customers can sign up themselves** at `/portal/signup/`: name, company, work email, the address of
their app and a password. They get an app key and a signing secret (shown once), are signed in, and
land on a "Get started" checklist. They sign in later with their email. An account made this way is
on the free plan (`AIRHAIL_FREE_LIMIT` commands a month, default 500; `0` = no limit), the operator
can raise it, and 50 app slots are kept free for the operator. Sign-ups from one address are limited
to 5, then one every 15 minutes. Turn sign-up off with `AIRHAIL_SIGNUP=0`; then only the operator
makes accounts. There is no email verification or "forgot password" yet (they need an email service).

```powershell
cd portal; npm ci; npm run build     # once; the voice server then serves it at /portal/
cd portal; npm run dev               # development on :3100, forwarding /portal/api to the server
```

**The team dashboard (`/admin`)** is for the people who run AirHail: the operator makes apps, keys,
allowed addresses and monthly limits, can turn an app off, and can look at any app's numbers.

Each app key has its own password, and a sign-in only shows that app.

```powershell
python -m airhail_server --new-admin pk_app1      # prints a password, and a line for .env
```

With the development key there is nothing to set up: the server prints a new password each time it
starts. To see the dashboard filled with invented numbers, start it with `--sample-stats`.

| Setting | Meaning |
|---|---|
| `AIRHAIL_SERVER_OPERATOR` | the operator's password hash, made by `--new-operator` |
| `AIRHAIL_DATABASE_URL` | the PostgreSQL (16 or newer) holding accounts, apps, numbers and learned sites (default: the local one in `docker-compose.yml`). Its user must be allowed to create a role |
| `AIRHAIL_SERVER_ADMINS` | `pk_app1=pbkdf2:...;pk_app2=pbkdf2:...`, made by `--new-admin` |
| `AIRHAIL_STATS_DAYS` | how long numbers are kept (default 90). `0` keeps none |
| `AIRHAIL_STATS_TEXT` | `1` also keeps the words of commands that **failed**, for 14 days. Off by default; tell your users if you turn it on |

**Coming from the SQLite files** (`data/*.db`) of earlier versions: stop the server, then run
`python -m airhail_server.import_sqlite` once. It only reads the files, and refuses to write into a
database that already has data.

**How commands are counted**

* *Worked*: the app did what was asked, or the question was answered. An answer in words alone
  counts too, and the dashboard says how many of those there were.
* *Failed*: not understood, refused by the app, or something broke. If the model says it can't do
  something, that is a failure too. The model marks these itself, so a few may be missed.
* *Cancelled*: the person said no, pressed stop, didn't answer, or closed the page. These aren't in
  the success rate.

AirHail can't tell whether the person got what they *meant*: opening the wrong screen without an
error counts as worked.

**What is stored:** for each command its time, result, duration, whether it was spoken, the title
of the screen or action if your app declared it, and a scrambled id of the person. Titles found by
reading a page aren't stored, because they could contain names.

## 9. Sign-in tokens

The key in your page is public, so give it a secret before anyone outside your network uses
it. Your backend, which already knows who is signed in, then signs a short token:

```js
// your backend (Node), behind your normal login
const crypto = require("crypto");
function airhailToken(userId) {
  const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
  const now = Math.floor(Date.now() / 1000);
  const body = b64({ alg: "HS256", typ: "JWT" }) + "."
    + b64({ aud: process.env.AIRHAIL_KEY, sub: String(userId), exp: now + 900 });
  return body + "." + crypto.createHmac("sha256", process.env.AIRHAIL_SECRET)
    .update(body).digest("base64url");
}
```

```js
// your page
AirHail.init({ server, key: "pk_acme_...", user: currentUser.id,
  getToken: () => fetch("/airhail-token").then((r) => r.text()) });
```

These are standard JWTs, so any JWT library works (PHP, Java, .NET, Python...): algorithm
`HS256`, `aud` = the app key, `sub` = the user's id, `exp` = at most one hour ahead. The SDK
asks for a new token before the old one runs out. Never create tokens in the page itself.

## 10. Screens you haven't described

AirHail also works on screens you never registered. It finds them through your menu, reads
what is visible, and uses the fields and buttons as a person would. This needs the language
model and takes a few seconds; registered screens open at once. So start with only the
script tag, then register what people use most.

* `pg.look()` in the browser's console shows exactly what AirHail sees on a screen.
* Buttons that can't be taken back or that others see (delete, send, submit, approve, connect...)
  and account security ask first. Typing, saving, adding and updating don't.
* `data-pg-private` keeps an element's content on the page. Columns and fields named like
  secrets (password, PIN, card number) are left out by themselves. `data-pg-ignore` hides an
  element completely.
* It reads the first 30 rows of a table, and can't read frames from other sites or closed
  shadow roots.
* Good labels help: anything a screen reader understands, AirHail understands.

**Learned filters.** When someone visits a screen, AirHail remembers its filters (fields
above a table, or in a search form) in that browser. From then on "only blocked tasks" or
"show Asha's returned bookings" opens the screen with the filters set in about half a
second, with no language model. Dropdowns your app built itself are known once they have been
opened. If the page changes, it learns again or asks the model.

To give every user this from the start, visit your screens, then in the console:

```js
copy(JSON.stringify(pg.learned(), null, 2))      // check it, rename params, remove what you don't want
```

```js
AirHail.init({ server, key, learn: false, filters: [ /* the checked list */ ] });
```

The browser's `localStorage` then holds field names and up to 30 choices per dropdown. If
your dropdowns list people, set `learn: false`, or mark them `data-pg-private`. On shared
computers pass `user`, so each user has their own list; `pg.forget()` clears it.

Try it on the two sample apps that describe nothing: `/react/` and `/classic/` on the voice
server. Build the first with `npm install` and `npm run build` in `examples/react-app`.

## Large apps

There is nothing to switch on. With more than 30 screens (or 15 questions or actions, or 10
background tasks), the language model gets a full description of the ones that fit the request
best and only the names of the others. Above roughly 500 screens it gets the names of your
menu areas instead, and looks up the rest when it needs to, which takes a little longer.

* Choose clear titles, ids and groups: they decide what is found.
* Add `keywords` in the words people really use ("bills" for invoices).
* Watch the browser console: if your app goes over a limit, a `AirHail:` warning says what
  was left out.

## Tips for good results

* Name filters the way users talk: `supplier`, not `vendor_fk`.
* Add `keywords` for local terms. For example, in a pharmacy: `"medicine"`, `"drug"`, `"batch"`.
* Make `say` answers short and speakable: amounts and counts, not tables.
* Keep handlers fast. Anything that takes more than a couple of seconds should be a task.

## Phrase memory and model cost

A phrase that the language model worked out runs without it the next time, for the same person
on the same screen. This covers only opening screens and reading data, without names or dates.
Pressing "That was wrong" forgets it. The words themselves are not stored. `AIRHAIL_PHRASES=0`
switches this off.

The team dashboard (`/admin`) shows tokens used by each app. To see cost, give your model's price
for a million tokens sent and received: `AIRHAIL_PRICES="your-model=in:out"`, or `*=in:out` for any.

## Accounts, email and personal data

Set `AIRHAIL_SMTP_URL`, `AIRHAIL_MAIL_FROM` and `AIRHAIL_PUBLIC_URL` to send email. New accounts
then confirm their address before voice works for them, and people can reset a forgotten
password. Customers can download their data and delete their account in the portal's Settings.
The privacy notice is at `/portal/privacy/` and the terms at `/portal/terms/`.

## Changes made by voice and limit warnings

The portal's Activity page lists what was changed by voice: actions, tasks and anything that asked
for a yes first. It keeps the action's title, never what was filled in. With email set up, the
owner is told when 80% of the monthly commands are used, and when all of them are.

