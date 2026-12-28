"use client";
import Link from "next/link";
import { type ReactNode, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api, home, type Kind } from "@/lib/api";
import { initials, planName } from "@/lib/format";
import { PortalData, usePortal } from "./data";
import { Badge } from "./ui";

const NAV: [string, string][] = [
  ["/", "Overview"], ["/analytics", "Analytics"], ["/usage", "Usage"], ["/failures", "Failures"], ["/commands", "Team commands"], ["/setup", "Setup & connection"],
  ["/settings", "Settings"], ["/activity", "Activity"], ["/help", "Help"],
];

const MINE: [string, string][] = [["/me", "Overview"], ["/me/sites", "My sites"], ["/me/commands", "My commands"], ["/me/settings", "Settings"], ["/me/help", "Help"]];

/** Shown until the email address is confirmed; voice doesn't work before that. */
function Unverified() {
  const [unverified, setUnverified] = useState(false);
  const [note, setNote] = useState("");
  const path = usePathname();
  useEffect(() => { api<{ unverified?: boolean }>("GET", "/me").then((m) => setUnverified(!!m.unverified)).catch(() => {}); }, [path]);
  if (!unverified) return null;
  return (
    <p className="banner" role="status">Confirm your email address to start using voice: open the link we sent you.{" "}
      <button type="button" onClick={async () => {
        try { await api("POST", "/resend", {}); setNote("Sent."); } catch (e) { setNote(e instanceof Error ? e.message : "That didn't work."); }
      }}>Send it again</button> {note}
    </p>
  );
}

function Frame({ children, kind }: { children: ReactNode; kind: Kind }) {
  const personal = kind === "personal";
  const nav = personal ? MINE : NAV;
  const settings = personal ? "/me/settings" : "/settings", help = personal ? "/me/help" : "/help";
  const { app } = usePortal();
  const path = usePathname().replace(/\/$/, "") || "/";
  const router = useRouter();
  const [open, setOpen] = useState(false);
  useEffect(() => { setOpen(false); document.querySelector<HTMLDetailsElement>("details.userbox")?.removeAttribute("open"); }, [path]);
  const problems = app.checks.filter((c) => c.state === "wrong").length;
  const todo = app.checks.filter((c) => c.state === "todo").length;
  const wrongHome = app.kind !== kind;            // a customer at a business page, or the reverse
  useEffect(() => { if (wrongHome) router.replace(home(app.kind)); }, [wrongHome, app.kind, router]);
  const current = nav.find(([p]) => p === path)?.[1] ?? "";

  if (wrongHome) return <div className="door"><p className="soft" role="status">Loading…</p></div>;

  return (
    <div className="shell">
      <aside className={`side ${open ? "open" : ""}`} aria-label="Portal">
        <div className="brand"><i aria-hidden /> AirHail</div>
        <p className="small" style={{ padding: "0 10px" }}>{personal ? "Customer" : "Business"}</p>
        <nav className="nav">
          {nav.map(([href, label]) => (
            <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>
              {label}
              {href === "/setup" && problems > 0 && <span className="count" aria-label={`${problems} problems`}>{problems}</span>}
            </Link>
          ))}
        </nav>
        <div className="grow" />
        <p className="small" style={{ padding: "0 10px" }}>Need help? <Link href={help}>Read the help page</Link>.</p>
      </aside>
      <div className="main">
        <div className="top">
          <button type="button" className="menu-button" aria-expanded={open} onClick={() => setOpen(!open)}>Menu</button>
          <strong>{current}</strong>
          <span className="fill" />
          {!personal && todo > 0 && problems === 0 && <Link className="small" href="/setup">{todo} setup {todo === 1 ? "step" : "steps"} left</Link>}
          <Badge>{planName(app)}</Badge>
          <Badge tone={app.paused || app.disabled ? "off" : "on"}>{app.disabled ? "turned off by AirHail" : app.paused ? "voice is off" : "voice is on"}</Badge>
          <details className="userbox">
            <summary aria-label="Account menu"><span className="avatar" aria-hidden>{initials(app.owner || app.name)}</span><span className="small" aria-hidden>▾</span></summary>
            <div className="pop">
              <div><b>{app.owner || app.name}</b><div className="small">{app.email || app.name}</div>{!personal && <div className="small">{app.name}</div>}</div>
              <Link href={settings}>Settings</Link>
              <Link href={help}>Help</Link>
              <button type="button" onClick={async () => { try { await api("POST", "/sign-out", {}); } finally { router.replace(`/login/${kind}/`); } }}>Sign out</button>
            </div>
          </details>
        </div>
        <main className="page"><Unverified />{children}</main>
      </div>
    </div>
  );
}

export function Shell({ children, kind = "business" }: { children: ReactNode; kind?: Kind }) {
  return <PortalData><Frame kind={kind}>{children}</Frame></PortalData>;
}
