"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { AuthLayout } from "@/components/AuthLayout";
import { api, home, type Kind, type PublicConfig } from "@/lib/api";

export function SignIn({ kind }: { kind: Kind }) {
  const personal = kind === "personal";
  const router = useRouter();
  const [key, setKey] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  useEffect(() => { api<PublicConfig>("GET", "/config").then(setConfig).catch(() => {}); }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      await api("POST", "/sign-in", { key, password, kind });
      router.replace(home(kind));
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work.");
      setBusy(false);
    }
  }

  return (
    <AuthLayout kind={kind}>
      <div className="auth-card">
        <p className="step">{personal ? "Customer" : "Business"}</p>
        <h1>Welcome back</h1>
        <p className="soft">{personal ? "Sign in to see the sites you use AirHail on." : "Sign in to see how AirHail is doing in your app."}</p>
        <form className="stack" onSubmit={submit}>
          <div className="field">
            <label htmlFor="key">{personal ? "Email" : "Email or app key"}</label>
            <input id="key" name="username" autoComplete="username" spellCheck={false} placeholder={personal ? "you@example.com" : "you@company.com"} required
              value={key} onChange={(e) => setKey(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <div className="reveal-input">
              <input id="password" name="password" type={show ? "text" : "password"} autoComplete="current-password" required
                value={password} onChange={(e) => setPassword(e.target.value)} />
              <button type="button" aria-pressed={show} onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button>
            </div>
          </div>
          <button className="primary big" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
          <p className="error" role="alert">{error}</p>
        </form>
        {config?.email
          ? <p className="small"><Link href="/forgot">Forgot your password?</Link></p>
          : <p className="small">Forgot your password? Ask your AirHail contact to reset it.</p>}
        {config?.signup && <p className="auth-switch">New to AirHail? <Link href={`/signup/${kind}`}>Create an account</Link></p>}
        <p className="auth-switch"><Link href="/login">{personal ? "Are you a business?" : "Are you a customer?"} Choose again</Link></p>
      </div>
    </AuthLayout>
  );
}
