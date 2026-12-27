"use client";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { api } from "@/lib/api";

export default function Login() {
  const router = useRouter();
  const [key, setKey] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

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
    <main className="door">
      <div className="brand"><i aria-hidden /> AirHail</div>
      <h1>Customer portal</h1>
      <p className="soft">Set up voice control in your app, check that it works, and see how it is doing.</p>
      <form className="card" onSubmit={submit}>
        <div className="field">
          <label htmlFor="key">App key</label>
          <input id="key" name="username" autoComplete="username" spellCheck={false} placeholder="pk_…" required value={key} onChange={(e) => setKey(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input id="password" name="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <button className="primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        <p className="error" role="alert">{error}</p>
      </form>
      <p className="small">Your AirHail contact gave you the app key and password when your app was set up.</p>
    </main>
  );
}
