"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { AuthLayout } from "@/components/AuthLayout";
import { api, type PublicConfig } from "@/lib/api";

export default function Login() {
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
      await api("POST", "/sign-in", { key, password });
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work.");
      setBusy(false);
    }
  }

  return (
    <AuthLayout>
      <div className="auth-card">
        <h1>Welcome back</h1>
        <p className="soft">Sign in to your AirHail portal.</p>
        <form className="stack" onSubmit={submit}>
          <div className="field">
            <label htmlFor="key">Email or app key</label>
            <input id="key" name="username" autoComplete="username" spellCheck={false} placeholder="you@company.com" required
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
        <p className="small">Forgot your password? Ask your AirHail contact to reset it.</p>
        {config?.signup && <p className="auth-switch">New to AirHail? <Link href="/signup">Create an account</Link></p>}
      </div>
    </AuthLayout>
  );
}
