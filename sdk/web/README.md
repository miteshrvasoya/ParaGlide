# @airhail/web

Browser SDK for AirHail: let people use your web app by voice or typed plain language.

```html
<script src="https://your-voice-server/sdk/airhail.js"></script>
<script>
  const pg = AirHail.init({ server: "https://your-voice-server", key: "pk_your_app" });
  pg.screen("salesInvoices", {
    title: "Sales invoices", group: "Sales",
    params: { customer: "string", from: "date", to: "date" },
    open: (p) => router.push({ path: "/sales/invoices", query: p }),
  });
</script>
```

The full API is in the [integration guide](../../docs/integration-guide.md).

## Build

```powershell
npm install
npm run build       # dist/airhail.js (script tag), dist/airhail.mjs (module), dist/*.d.ts
npm run typecheck
```

## Source

| file | what |
|---|---|
| `src/client.ts` | `AirHailClient`: registry, connection, listening modes, running calls |
| `src/discover.ts` | turns menu links into screens |
| `src/dom.ts` | reads the current screen (no secrets), fills fields, waits for the page to settle |
| `src/audio.ts` | microphone to 16 kHz PCM, speech output, browser speech recognition |
| `src/ui.ts` | the widget: mic button, panel, confirm dialog, result chooser, tasks |
| `src/types.ts` | public types |
