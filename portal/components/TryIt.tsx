"use client";
import { type FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Card } from "./ui";

interface Result { understood: boolean; say: string; calls: unknown[] }

/** Type a command against a made-up app, to see what AirHail makes of it before adding any code. */
export function TryIt() {
  const [about, setAbout] = useState<{ examples: string[]; screens: string[] } | null>(null);
  const [text, setText] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<{ examples: string[]; screens: string[] }>("GET", "/try").then(setAbout).catch(() => {}); }, []);
  async function attempt(words: string) {
    setText(words); setError("");
    try { setResult(await api<Result>("POST", "/try", { text: words })); }
    catch (e) { setResult(null); setError(e instanceof Error ? e.message : "That didn't work."); }
  }
  return (
    <Card title="Try a command">
      <div className="stack">
        <p className="small">On a made-up app with these screens: {about?.screens.join(", ")}. Nothing runs, nothing is counted, and no language model is used.</p>
        <form className="row" onSubmit={(e: FormEvent) => { e.preventDefault(); if (text.trim()) attempt(text); }}>
          <input aria-label="A command to try" maxLength={200} value={text} placeholder="show unpaid invoices" onChange={(e) => setText(e.target.value)} />
          <button className="primary">Try it</button>
        </form>
        <div className="ranges" role="group" aria-label="Examples">
          {about?.examples.map((x) => <button key={x} type="button" onClick={() => attempt(x)}>{x}</button>)}
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        {result && (
          <div role="status">
            <p><b>{result.say}</b></p>
            {result.understood && <p className="small">Your app would be asked to: <code>{JSON.stringify(result.calls)}</code></p>}
          </div>
        )}
      </div>
    </Card>
  );
}
