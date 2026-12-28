"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { AuthLayout } from "@/components/AuthLayout";
import { Value } from "@/components/ui";
import { api, home, type Kind, type MadeAccount, type PublicConfig, toOrigin } from "@/lib/api";
import { number } from "@/lib/format";

/** How strong a password looks, only to help; the server's rule is 10 characters. */
function strength(p: string): [number, string] {
  if (!p) return [0, ""];
  let n = 0;
  if (p.length >= 10) n++;
  if (p.length >= 14) n++;
  if (/[a-z]/.test(p) && /[A-Z]/.test(p)) n++;
  if (/\d/.test(p) && /[^A-Za-z0-9]/.test(p)) n++;
  return [Math.max(p.length < 10 ? 0 : 1, n), p.length < 10 ? `${10 - p.length} more characters` : ["", "OK", "Good", "Strong", "Very strong"][Math.min(n, 4)]];
}

export function SignUp({ kind }: { kind: Kind }) {
  const personal = kind === "personal";
  const router = useRouter();
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [f, setF] = useState({ owner: "", email: "", name: "", site: "", password: "" });
  const [signed, setSigned] = useState(true);
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [made, setMade] = useState<MadeAccount | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { api<PublicConfig>("GET", "/config").then(setConfig).catch(() => {}).finally(() => setLoaded(true)); }, []);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const [level, hint] = strength(f.password);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const account = await api<MadeAccount>("POST", "/sign-up", personal
        ? { kind, owner: f.owner, email: f.email, password: f.password }
        : { kind, owner: f.owner, email: f.email, name: f.name, password: f.password, origins: [toOrigin(f.site)], signed: signed || !config?.may_skip_tokens });
      if (personal) router.replace(home(kind) + "sites/");      // no key or secret to save
      else setMade(account);
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work.");
      setBusy(false);
    }
  }

  // Step 2: the account exists and they are signed in. The secret is shown once, here only.
  if (made) {
    return (
      <AuthLayout kind={kind}>
        <div className="auth-card">
          <p className="step">Step 2 of 2</p>
          <h1>Your account is ready</h1>
          <p className="soft">Welcome, {f.owner.split(" ")[0]}. {made.free_limit > 0 ? `You're on the free plan: ${number(made.free_limit)} voice commands a month.` : ""}</p>
          <div className="stack">
            <Value name="App key" hint="goes in your web page; it isn't secret" value={made.key} />
            {made.signed
              ? <>
                  <Value name="Signing secret" hint="only for your backend, never in a page or in Git" value={made.secret} />
                  <p className="banner">Save the secret now. It is shown only once; if you lose it you can make a new one in Settings.</p>
                  <label className="check"><input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} /> I have saved my secret</label>
                </>
              : <p className="small">You chose to try it without sign-in tokens, which only works on your own computer. You can turn tokens on later.</p>}
            <button className="primary big" disabled={made.signed && !saved} onClick={() => router.replace("/setup/")}>Continue to setup</button>
          </div>
        </div>
      </AuthLayout>
    );
  }

  const outdated = !!config && !config.kinds?.includes(kind);

  if (loaded && config && !config.signup) {
    return (
      <AuthLayout kind={kind}>
        <div className="auth-card">
          <h1>Sign-up is closed</h1>
          <p className="soft">New accounts are made by the AirHail team on this server. Ask your AirHail contact for yours.</p>
          <p className="auth-switch"><Link href={`/login/${kind}`}>Back to sign in</Link></p>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout kind={kind}>
      <div className="auth-card">
        <p className="step">{personal ? "Customer" : "Business · step 1 of 2"}</p>
        <h1>Create your account</h1>
        <p className="soft">{personal ? "Use your voice on the websites you choose." : "Start using voice control in your app today."} {config && config.free_limit > 0 && `Free: ${number(config.free_limit)} commands a month.`}</p>
        {outdated && <p className="banner bad" role="alert">The AirHail server is older than this page. Restart it, then reload.</p>}
        <form className="stack" onSubmit={submit}>
          <div className={personal ? "" : "two"}>
            <div className="field">
              <label htmlFor="owner">Your name</label>
              <input id="owner" autoComplete="name" required maxLength={80} value={f.owner} onChange={set("owner")} />
            </div>
            {!personal && (
            <div className="field">
              <label htmlFor="company">Company or app</label>
              <input id="company" autoComplete="organization" required maxLength={80} placeholder="Acme Billing" value={f.name} onChange={set("name")} />
            </div>
            )}
          </div>
          <div className="field">
            <label htmlFor="email">{personal ? "Email" : "Work email"}</label>
            <input id="email" type="email" autoComplete="email" required placeholder={personal ? "you@example.com" : "you@company.com"} value={f.email} onChange={set("email")} />
          </div>
          {!personal && (
          <div className="field">
            <label htmlFor="site">Where your app runs</label>
            <input id="site" required spellCheck={false} placeholder="app.company.com" value={f.site} onChange={set("site")} />
            <p className="small">The website address of your app. AirHail only works on pages from here{f.site && toOrigin(f.site) !== f.site.trim() && <>: <code>{toOrigin(f.site)}</code></>}. You can add more later (for testing, <code>localhost:3000</code> works).</p>
          </div>
          )}
          <div className="field">
            <label htmlFor="new-password">Password</label>
            <div className="reveal-input">
              <input id="new-password" type={show ? "text" : "password"} autoComplete="new-password" required minLength={10} maxLength={200}
                value={f.password} onChange={set("password")} />
              <button type="button" aria-pressed={show} onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button>
            </div>
            {f.password && <div className="strength" aria-live="polite"><span className={`level l${level}`} /><small>{hint}</small></div>}
            <p className="small">At least 10 characters.</p>
          </div>
          {!personal && config?.may_skip_tokens && (
            <label className="check"><input type="checkbox" checked={signed} onChange={(e) => setSigned(e.target.checked)} />
              My backend will sign in users with a token (recommended; needed for a live app)</label>
          )}
          <p className="small">By creating an account you agree to the <Link href="/terms">terms</Link> and the <Link href="/privacy">privacy notice</Link>.</p>
          <button className="primary big" disabled={busy || outdated}>{busy ? "Creating your account…" : "Create account"}</button>
          <p className="error" role="alert">{error}</p>
        </form>
        <p className="auth-switch">Already have an account? <Link href={`/login/${kind}`}>Sign in</Link></p>
        <p className="auth-switch"><Link href="/signup">{personal ? "Are you a business?" : "Are you a customer?"} Choose again</Link></p>
      </div>
    </AuthLayout>
  );
}
