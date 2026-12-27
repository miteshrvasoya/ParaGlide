# Quick start

Run the voice server on your own computer, try the sample app, then add AirHail to a page of
your own. It takes about ten minutes.

## Run it

You need Python 3.11 or newer, on Windows, macOS or Linux. In the project's folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[server]"
Copy-Item .env.example .env
```

On macOS and Linux, the program is `.venv/bin/python`, and `cp` copies the file.

Put a Gemini key ([Google gives free ones](https://aistudio.google.com/apikey)) in `.env` as
`GEMINI_API_KEY=...`. Without a key, instant commands still work; only the harder ones need it. To never use a
model, start the server with `--no-llm`.

```powershell
.\.venv\Scripts\python.exe -m airhail_server
```

The first start downloads the speech model, about 150 MB.

## Try the sample app

Open `http://127.0.0.1:8780/demo/`. It's an accounting app with invented data.

* **Ctrl+K** to type, the mic button or **Ctrl+Shift+Space** to talk, **Esc** to stop.
* Say "unpaid purchase invoices from Apex Traders", "find invoice 1042" or "what were total sales
  this month".
* Success rate and speed are at `http://127.0.0.1:8780/admin`. The server prints the password.

## Build your snippet

Fill this in and paste the result before `</body>`. The key `pk_local_dev` works only for pages on
your own computer.

<!-- builder -->

Reload your page and press **Ctrl+K**. Links in your menus work already, also those you didn't
describe.

## Say what your app can do

| You describe | People say | Section |
|---|---|---|
| a screen and its filters | "overdue invoices from Ravi Sharma" | [Screens](integration-guide.md#2-screens) |
| a search | "find invoice 1042" | [Search](integration-guide.md#3-search) |
| a question | "what were total sales this month" | [Questions](integration-guide.md#4-questions-queries) |
| an action | "create a purchase order for 50 reams" | [Actions](integration-guide.md#5-actions) |
| a slow job | "generate the GST report" | [Background tasks](integration-guide.md#6-background-tasks) |

If your app has an OpenAPI description, [import it](config-file.md) and skip the JavaScript.

## Choose how it listens

```js
AirHail.init({ server, key, listen: "always", wakeWord: ["Hey Acme"] });
```

`"push"` is the default. `"after-task"` listens again after each spoken command. `"always"` hears
everything but does nothing until a sentence starts with the wake word. For Hindi and Hinglish
speech set `AIRHAIL_STT=gemini` in `.env`: recordings then go to Google, so tell your users.

## Go live

1. Make a key and a secret for your app: `python -m airhail_server --new-key "Your app"`.
2. Put HTTPS in front of the voice server. Browsers allow the microphone only on secure pages.
3. Let your backend [sign a token](integration-guide.md#9-sign-in-tokens) for each signed-in user.
4. Read [what you must take care of](../SECURITY.md#what-the-operator-must-do).
5. Let a few real users try it, and watch the
   [customer portal](integration-guide.md#customer-portal-and-team-dashboard) for commands that fail.

## If something doesn't work

| What you see | Try this |
|---|---|
| "This page isn't allowed to use the voice server" | add your page's address to the key in `AIRHAIL_SERVER_KEYS` |
| The microphone can't be used | the page must be on `https://` or `localhost`, and allowed in the browser |
| A public website can't reach the server on your computer | browsers block that or ask first; test with a page on `localhost`, or put the voice server on `https://` |
| Words are misheard | open `http://127.0.0.1:8780/voice-check` and compare the speech models; pass the names people say as `vocabulary` |
| "Did you say ...?" appears often | the sound is unclear: check the microphone, or use a better speech model |
| Harder commands fail or are slow | check the model key; the free plan has limits per minute |
