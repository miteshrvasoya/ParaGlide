"use client";
import Link from "next/link";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { AuthLayout } from "@/components/AuthLayout";
import { api, type PublicConfig } from "@/lib/api";

/** The token from an emailed link. It follows "#", so it never reaches a server log. */
function useToken() {
  const [token, setToken] = useState<string | null>(null);
  useEffect(() => { setToken(window.location.hash.slice(1)); }, []);
  return token;
}

function Box({ title, children }: { title: string; children: ReactNode }) {
  return (
    <AuthLayout>
      <div className="auth-card">
        <h1>{title}</h1>
        {children}
        <p className="auth-switch"><Link href="/login">Back to sign in</Link></p>
      </div>
    </AuthLayout>
  );
}

/** Send `body` when the form is submitted; `done` once it worked. */
function useSend(path: string) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  async function send(e: FormEvent, body: unknown) {
    e.preventDefault();
    setBusy(true); setError("");
    try { await api("POST", path, body); setDone(true); }
    catch (err) { setError(err instanceof Error ? err.message : "That didn't work."); }
    finally { setBusy(false); }
  }
  return { busy, error, done, send };
}

export function Forgot() {
  const [email, setEmail] = useState("");
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const { busy, error, done, send } = useSend("/forgot");
  useEffect(() => { api<PublicConfig>("GET", "/config").then(setConfig).catch(() => {}); }, []);
  return (
    <Box title="Forgot your password?">
      {config && !config.email ? <p className="soft">This server can&apos;t send email. Ask your AirHail contact to reset your password.</p>
        : done ? <p className="ok" role="status">If there is an account with that email, a link is on its way. It works for one hour.</p>
        : (
          <form className="stack" onSubmit={(e) => send(e, { email })}>
            <div className="field">
              <label htmlFor="email">Email</label>
              <input id="email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <button className="primary big" disabled={busy}>Email me a link</button>
            <p className="error" role="alert">{error}</p>
          </form>
        )}
    </Box>
  );
}

export function Reset() {
  const token = useToken();
  const [password, setPassword] = useState("");
  const { busy, error, done, send } = useSend("/reset");
  return (
    <Box title="Choose a new password">
      {done ? <p className="ok" role="status">Your password is changed. Sign in with the new one.</p> : (
        <form className="stack" onSubmit={(e) => send(e, { token, password })}>
          <div className="field">
            <label htmlFor="new">New password (at least 10 characters)</label>
            <input id="new" type="password" autoComplete="new-password" required minLength={10} maxLength={200} value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          <button className="primary big" disabled={busy || !token}>Save password</button>
          <p className="error" role="alert">{error}</p>
        </form>
      )}
    </Box>
  );
}

export function Verify() {
  const token = useToken();
  const { busy, error, done, send } = useSend("/verify");
  return (
    <Box title="Confirm your email">
      {done ? <p className="ok" role="status">Thank you, your email is confirmed. Voice commands work now.</p> : (
        <form className="stack" onSubmit={(e) => send(e, { token })}>
          <button className="primary big" disabled={busy || !token}>Confirm my email</button>
          <p className="error" role="alert">{error}</p>
        </form>
      )}
    </Box>
  );
}
