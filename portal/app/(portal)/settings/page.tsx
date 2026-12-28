"use client";
import { useState } from "react";
import { usePortal } from "@/components/data";
import { NewSecret } from "@/components/Secret";
import { Badge, Card, Confirmed } from "@/components/ui";
import { YourData } from "@/components/YourData";
import { api, ApiError } from "@/lib/api";
import { number, planName, times, when } from "@/lib/format";
import { useRouter } from "next/navigation";

export default function Settings() {
  const { app, reload } = usePortal();
  const router = useRouter();
  const [origins, setOrigins] = useState(app.origins.join("\n"));
  const [dirty, setDirty] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [off, setOff] = useState(false);
  const locked = !app.editable;
  const lockedWhy = "These are set in the server's .env file. Ask whoever runs the AirHail server to change them.";

  const lines = (t: string) => t.split("\n").map((x) => x.trim()).filter(Boolean);

  async function voice(on: boolean) {
    setBusy(true); setNote("");
    try { await api("POST", "/voice", { on }); await reload(); setOff(false); }
    catch (e) { setNote(e instanceof Error ? e.message : "That didn't work."); }
    finally { setBusy(false); }
  }

  return (
    <>
      <header>
        <h1>Settings</h1>
        <p className="soft">Switch voice on or off, choose where it may run, and look after your secret and password.</p>
      </header>
      {locked && <p className="banner">{lockedWhy}</p>}

      <Card title="Account">
        <ul className="facts">
          <li>Name: <b>{app.owner || "–"}</b></li>
          <li>Email: <b>{app.email || "–"}</b></li>
          <li>App: <b>{app.name}</b> <code>{app.key}</code></li>
        </ul>
      </Card>

      <Card title="Voice" aside={<Badge tone={app.paused ? "off" : "on"}>{app.paused ? "voice is off" : "voice is on"}</Badge>}>
        <div className="stack">
          <p>{app.paused
            ? "Voice is switched off for all your people. New connections are refused, and anyone already talking is told it is off."
            : "Voice is on for all your people. Switch it off to pause it everywhere at once; you can switch it back on at any time."}</p>
          {!app.paused && off ? (
            <div className="row">
              <button type="button" className="danger" disabled={busy} onClick={() => voice(false)}>Yes, switch voice off for everyone</button>
              <button type="button" onClick={() => setOff(false)}>Cancel</button>
            </div>
          ) : (
            <div><button type="button" className={app.paused ? "primary" : ""} disabled={busy || locked} onClick={() => (app.paused ? voice(true) : setOff(true))}>
              {app.paused ? "Switch voice on" : "Switch voice off…"}</button></div>
          )}
          <p className="error" role="alert">{note}</p>
        </div>
      </Card>

      <Card title="Allowed addresses">
        <Confirmed label="Save addresses" success="Saved. The change works at once." onSubmit={async (password) => {
          try {
            await api("PATCH", "/origins", { origins: lines(origins), password });
            setDirty(false); await reload();
          } catch (e) { throw e instanceof ApiError ? e : new Error("That didn't work."); }
        }}>
          <div className="field">
            <label htmlFor="origins">Addresses where your app runs, one per line</label>
            <textarea id="origins" rows={Math.max(3, origins.split("\n").length + 1)} spellCheck={false} disabled={locked} value={origins}
              placeholder={"https://app.example.com\nhttp://localhost:3000"}
              onChange={(e) => { setOrigins(e.target.value); setDirty(true); }} />
            <p className="small">The voice server only talks to pages from these addresses. A path, or a bare * for all sites, is refused. Add a staging address here when you need one.</p>
            {dirty && <p className="small">Not saved yet.</p>}
          </div>
        </Confirmed>
      </Card>

      <Card title="Signing secret">
        {app.signed ? (
          <div className="stack">
            <p className="small">Your backend signs sign-in tokens with this secret. It is never shown again after it is made. Make a new one if it is lost, or if someone who knew it has left.</p>
            {locked ? <p className="small">{lockedWhy}</p> : <NewSecret onMade={reload} />}
          </div>
        ) : <p className="small">This app doesn't use sign-in tokens, so it has no secret.</p>}
      </Card>

      <Card title="Your plan" aside={<Badge>{planName(app)}</Badge>}>
        <ul className="facts">
          <li>Monthly commands: <b>{app.monthly_limit ? number(app.monthly_limit) : "no limit"}</b>{app.used_this_month !== null && ` (${number(app.used_this_month)} used this month)`}</li>
          <li>Commands per person: <b>{number(app.commands_per_minute)} a minute</b></li>
          <li>Open pages per person: up to <b>{number(app.connections_per_user)}</b></li>
        </ul>
        <p className="small" style={{ marginTop: 10 }}>{app.plan === "free" ? "Need more commands? Ask your AirHail contact to upgrade you." : "Your AirHail contact changes these."}</p>
      </Card>

      <Card title="Portal password">
        <Confirmed label="Change password" success="Changed. Sign in again with the new password." onSubmit={async (password) => {
          if (next !== again) throw new Error("The two new passwords are different.");
          await api("POST", "/password", { password, new_password: next });
          setTimeout(() => router.replace("/login/business/"), 800);
        }}>
          <div className="field">
            <label htmlFor="new">New password (at least 10 characters)</label>
            <input id="new" type="password" autoComplete="new-password" minLength={10} required disabled={locked} value={next} onChange={(e) => setNext(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="again">New password again</label>
            <input id="again" type="password" autoComplete="new-password" required disabled={locked} value={again} onChange={(e) => setAgain(e.target.value)} />
          </div>
        </Confirmed>
      </Card>

      <YourData locked={locked} />

      <Card title="What AirHail keeps">
        <ul className="facts">
          <li>{app.keeps.on
            ? <>Numbers about each command (when, worked or failed, how fast, which screen or action) are kept for <b>{times(app.keeps.days, "day")}</b>.</>
            : "This server isn't keeping command numbers."}</li>
          <li>{app.keeps.text ? `The words of failed commands are kept for ${app.keeps.text_days} days.`
            : app.keeps.unmet ? `The words of requests your app couldn't do are kept for ${app.keeps.text_days} days (switch off on the Failures page).`
            : "What people say isn't kept."}</li>
          <li>Audio isn't saved. Your data and your people's names stay in your own app.</li>
          <li>People are shown as scrambled ids, so the numbers can count people without knowing who they are.</li>
        </ul>
        <p className="small" style={{ marginTop: 10 }}>App created {app.created ? when(app.created, { day: "numeric", month: "long", year: "numeric" }) : "in the server's .env"}.</p>
      </Card>
    </>
  );
}
