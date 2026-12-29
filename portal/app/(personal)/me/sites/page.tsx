"use client";
import { useCallback, useEffect, useState } from "react";
import { Badge, Card, Confirmed } from "@/components/ui";
import { api } from "@/lib/api";
import { when } from "@/lib/format";

interface Learned { product: string; name: string; hosts: string[]; private: boolean; screens: number; elements: number; last_seen: number | null; changed: number; went_back: boolean; can_go_back: boolean; problems: { screen: string; label: string; at: number }[] }
interface Browser { id: number; label: string; created: number; last_used: number }

export default function MySites() {
  const [apps, setApps] = useState<Learned[] | null>(null);
  const [browsers, setBrowsers] = useState<Browser[]>([]);
  const [sites, setSites] = useState<{ site: string; on: boolean }[]>([]);
  const [sharing, setSharing] = useState(false);
  const [code, setCode] = useState("");
  const [note, setNote] = useState("");
  const [forget, setForget] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [l, b, s] = await Promise.all([api<{ apps: Learned[]; sharing: boolean }>("GET", "/learned"), api<{ browsers: Browser[] }>("GET", "/extension"),
      api<{ sites: { site: string; on: boolean }[] }>("GET", "/sites")]);
    setApps(l.apps); setSharing(l.sharing); setBrowsers(b.browsers); setSites(s.sites.filter((x) => x.on));
  }, []);
  useEffect(() => { load().catch(() => setApps([])); }, [load]);

  async function getCode() {
    setNote("");
    try { setCode((await api<{ code: string }>("POST", "/extension/code")).code); }
    catch (e) { setNote(e instanceof Error ? e.message : "That didn't work."); }
  }
  async function version(what: "back" | "latest", product: string) {
    setNote("");
    try { await api("POST", `/learned/${what}`, { product }); await load(); }
    catch (e) { setNote(e instanceof Error ? e.message : "That didn't work."); }
  }
  async function share(on: boolean) {
    setSharing(on);
    await api("POST", "/learned/sharing", { share: on }).catch(() => setSharing(!on));
  }

  return (
    <>
      <header>
        <h1>My sites</h1>
        <p className="soft">Use voice on any website with the AirHail browser extension. AirHail learns how a site is laid out (its menus, fields and buttons), never what is in it, and remembers it for you.</p>
      </header>

      <Card title="Sites AirHail is on" aside={<Badge>{sites.length} {sites.length === 1 ? "site" : "sites"}</Badge>}>
        {sites.length === 0
          ? <p className="soft">None yet. Sign the extension in below, then open a website and choose <b>Switch on for this site</b> from the AirHail button.</p>
          : <ul className="facts">{sites.map((s) => <li key={s.site}><code>{s.site}</code></li>)}</ul>}
        <p className="small">Switch a site off from the extension&apos;s settings.</p>
      </Card>

      <Card title="1. Sign the extension in">
        <div className="stack">
          <p>Install the AirHail extension, open its settings, and paste this code under <b>Learning your apps</b>. The code works once, for 5 minutes. The extension never sees your password.</p>
          <div className="row">
            <button type="button" className="primary" onClick={getCode}>Get a code</button>
            {code && <code aria-label="Your code" style={{ fontSize: 18, padding: "6px 10px" }}>{code}</code>}
          </div>
          <p className="error" role="alert">{note}</p>
          {browsers.length > 0 && (
            <ul className="facts">
              {browsers.map((b) => (
                <li key={b.id}>{b.label || "Browser"} · signed in {when(b.created)}{b.last_used ? `, last used ${when(b.last_used)}` : ""}{" "}
                  <button type="button" onClick={async () => { await api("DELETE", `/extension/${b.id}`); load(); }}>Sign this browser out</button></li>
              ))}
            </ul>
          )}
        </div>
      </Card>

      <Card title="2. What AirHail has learned" aside={apps ? <Badge>{apps.length} {apps.length === 1 ? "app" : "apps"}</Badge> : undefined}>
        {apps === null ? <p className="soft">Loading…</p> : apps.length === 0 ? (
          <p className="soft">Nothing yet. Switch learning on in the extension, then open a site you switched on and press Learn this app in the AirHail button. Its screens appear here within a minute.</p>
        ) : (
          <ul className="facts">
            {apps.map((a) => (
              <li key={a.product}>
                <b>{a.name}</b> · {a.screens} {a.screens === 1 ? "screen" : "screens"}, {a.elements} fields and buttons
                {a.changed > 0 && ` · ${a.changed} changed since first seen`}
                {a.last_seen && ` · last learned ${when(a.last_seen)}`}{" "}
                {forget === a.product ? (
                  <Confirmed label="Delete what was learned" success="Deleted." onSubmit={async (password) => {
                    await api("POST", "/learned/forget", { password, product: a.product });
                    setForget(null); await load();
                  }}><p className="small">This deletes everything learned about {a.name}. Type your password to confirm.</p></Confirmed>
                ) : <button type="button" onClick={() => setForget(a.product)}>Delete…</button>}
                {a.can_go_back && <> <button type="button" onClick={() => version("back", a.product)}>Go back a version</button></>}
                {a.went_back && <p className="banner">You went back to an earlier version, so newer learning isn&apos;t used.{" "}
                  <button type="button" onClick={() => version("latest", a.product)}>Use the latest again</button></p>}
                {a.problems.length > 0 && (
                  <div className="banner" role="status">
                    <p>AirHail couldn&apos;t find these, so the site may have changed. Open the screen with learning on to teach it again.</p>
                    <ul>{a.problems.map((p) => <li key={p.screen + p.label}>{p.label ? `“${p.label}” on ${p.screen}` : `The ${p.screen} screen`} · {when(p.at)}</li>)}</ul>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <p className="error" role="alert">{note}</p>

      <Card title="3. Sharing">
        <div className="stack">
          <label className="check">
            <input type="checkbox" checked={sharing} onChange={(e) => share(e.target.checked)} /> Share how public websites are laid out, so nobody has to teach them twice
          </label>
          <p className="small">Each website is kept once. Only what at least two people have both seen is shared, so what only you see stays yours. Your values, rows and anything you type are never kept or shared, and sites on your own network are never shared. Turn this off and nothing from you counts toward sharing; you still get what others share.</p>
        </div>
      </Card>
    </>
  );
}
