"use client";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Card, Confirmed, Value } from "./ui";

/** Makes a new signing secret and shows it once. */
export function NewSecret({ onMade }: { onMade?: () => void }) {
  const [secret, setSecret] = useState("");
  const [sure, setSure] = useState(false);
  if (secret) {
    return (
      <Card title="Your new secret" className="reveal">
        <div className="stack">
          <Value name="Secret" hint="only for your backend, never in a page or in Git" value={secret} />
          <p className="small">It isn't shown again. Put it in your backend's settings now: sign-in tokens made with the old secret have stopped working.</p>
          <div><button type="button" className="primary" onClick={() => { setSecret(""); setSure(false); onMade?.(); }}>I have saved it</button></div>
        </div>
      </Card>
    );
  }
  if (!sure) return <div><button type="button" onClick={() => setSure(true)}>Make a new secret…</button></div>;
  return (
    <div className="stack">
      <p className="banner">Sign-in tokens made with the old secret stop working at once, until your backend uses the new one. People will not be able to use voice in between.</p>
      <Confirmed label="Make a new secret" danger onSubmit={async (password) => {
        try { setSecret((await api<{ secret: string }>("POST", "/rotate-secret", { password })).secret); }
        catch (e) { throw e instanceof ApiError ? e : new Error("That didn't work."); }
      }} />
      <div><button type="button" onClick={() => setSure(false)}>Cancel</button></div>
    </div>
  );
}
