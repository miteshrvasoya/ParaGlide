"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Checks } from "@/components/Checks";
import { TryIt } from "@/components/TryIt";
import { usePortal } from "@/components/data";
import { Code, Card, Value } from "@/components/ui";
import { BACKENDS, type Backend, FRAMEWORKS, type Framework, INSTALL, integration, registerExample, tokenCode } from "@/lib/snippets";

export default function Setup() {
  const { app, reload } = usePortal();
  const [framework, setFramework] = useState<Framework>("Script tag");
  const [backend, setBackend] = useState<Backend>("Node.js");
  const [checking, setChecking] = useState(false);
  const where = { key: app.key, server: app.server, signed: app.signed };
  const done = app.checks.filter((c) => c.state === "ok").length;

  // While this page is open, look again every few seconds, so a page that connects shows up at once.
  useEffect(() => {
    reload();                                  // fresh as soon as the page opens
    const t = setInterval(reload, 5000);
    return () => clearInterval(t);
  }, [reload]);

  return (
    <>
      <header>
        <h1>Setup & connection</h1>
        <p className="soft">Add AirHail to your app, then check here that it works.</p>
      </header>

      <Card title="Is it working?" aside={<>
        <span className="small">{done} of {app.checks.length} done</span>
        <button type="button" disabled={checking} onClick={async () => { setChecking(true); await reload(); setChecking(false); }}>
          {checking ? "Checking…" : "Check again"}
        </button>
      </>}>
        <p className="small">What AirHail has seen from your pages in the last 7 days. Open your app in a browser with the code below, and these tick off by themselves.</p>
        <div style={{ marginTop: 14 }}><Checks checks={app.checks} /></div>
        <p className="small" style={{ marginTop: 14 }}>AirHail only sees whether a page connected and how much it described. It never sees what is on your screens or in your data, apart from the names of screens and fields you register.</p>
      </Card>

      <TryIt />

      <Card title="1 · Your key">
        <div className="stack">
          <Value name="App key" hint="goes in your web page; it isn't secret" value={app.key} />
          <Value name="Voice server" hint="where the SDK connects" value={app.server} />
          <div>
            <div className="soft">Signing secret</div>
            <p className="small">{app.signed
              ? "Your backend uses it to sign a token for each signed-in person. It is only shown when it is made. Lost it? Make a new one in Settings."
              : "This app doesn't use sign-in tokens. That is fine for trying it on your own computer; for real use, ask your AirHail contact to turn them on."}</p>
          </div>
          <div>
            <div className="soft">Allowed addresses</div>
            <p>{app.origins.map((o) => <code key={o} style={{ marginRight: 6 }}>{o}</code>)}</p>
            <p className="small">Pages from other addresses are refused. <Link href="/settings">Change them in Settings</Link>.</p>
          </div>
        </div>
      </Card>

      <Card title="2 · Add the SDK to your app">
        <div className="stack">
          <div className="ranges" role="group" aria-label="Framework">
            {FRAMEWORKS.map((f) => <button key={f} type="button" aria-pressed={f === framework} onClick={() => setFramework(f)}>{f}</button>)}
          </div>
          <p className="small">{framework === "Script tag" ? "Nothing to install: add the tag to your page."
            : <>Install: <code>{INSTALL[framework]}</code> (the AirHail packages are shared with you privately for now)</>}</p>
          <Code label={`${framework} integration code`}>{integration(framework, where)}</Code>
          <p className="small">Register <b>screens</b> in something that is always there, and <b>questions and actions</b> in the page that owns the data.
            Payments, transfers and trades are never run by voice, whatever you register.</p>
        </div>
      </Card>

      {app.signed && (
        <Card title="3 · Sign people in from your backend">
          <div className="stack">
            <p className="small">The key in your page is public, so by itself it proves nothing. Your backend knows who is signed in: it signs a short token with your secret, and the page sends it to AirHail.
              Add one route that returns it as plain text to signed-in people.</p>
            <p className="small">Token rules: <code>HS256</code>, <code>aud</code> = <code>{app.key}</code>, <code>sub</code> = your user's id, <code>exp</code> at most 1 hour ahead.</p>
            <div className="ranges" role="group" aria-label="Backend language">
              {BACKENDS.map((b) => <button key={b} type="button" aria-pressed={b === backend} onClick={() => setBackend(b)}>{b}</button>)}
            </div>
            <Code label={`${backend} token code`}>{tokenCode(backend, where)}</Code>
          </div>
        </Card>
      )}

      <Card title={app.signed ? "4 · Describe your app" : "3 · Describe your app"}>
        <div className="stack">
          <p className="small">AirHail can only open what you describe. Start with your main screens, then add the questions people ask (“what's outstanding?”) and the actions they do.
            Give it the names people say (customers, products, cities) as <code>vocabulary</code>, so speech is heard right.</p>
          <Code label="Describing your app">{registerExample}</Code>
          <p className="small">The “Is it working?” list above shows how much you have described so far.</p>
        </div>
      </Card>
    </>
  );
}
