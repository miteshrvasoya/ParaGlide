"use client";
import Link from "next/link";
import { type ReactNode, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { initials, planName } from "@/lib/format";
import { PortalData, usePortal } from "./data";
import { Badge } from "./ui";

const NAV: [string, string][] = [
  ["/", "Overview"], ["/usage", "Usage"], ["/failures", "Failures"], ["/setup", "Setup & connection"],
  ["/learned", "Learned apps"], ["/settings", "Settings"], ["/activity", "Activity"], ["/help", "Help"],
];

function Frame({ children }: { children: ReactNode }) {
  const { app } = usePortal();
  const path = usePathname().replace(/\/$/, "") || "/";
  const router = useRouter();
  const [open, setOpen] = useState(false);
  useEffect(() => { setOpen(false); document.querySelector<HTMLDetailsElement>("details.userbox")?.removeAttribute("open"); }, [path]);
  const problems = app.checks.filter((c) => c.state === "wrong").length;
  const todo = app.checks.filter((c) => c.state === "todo").length;
  const current = NAV.find(([p]) => p === path)?.[1] ?? "";

  return (
    <div className="shell">
      <aside className={`side ${open ? "open" : ""}`} aria-label="Portal">
        <div className="brand"><i aria-hidden /> AirHail</div>
        <nav className="nav">
          {NAV.map(([href, label]) => (
            <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>
              {label}
              {href === "/setup" && problems > 0 && <span className="count" aria-label={`${problems} problems`}>{problems}</span>}
            </Link>
          ))}
        </nav>
        <div className="grow" />
        <p className="small" style={{ padding: "0 10px" }}>Need help? <Link href="/help">Read the help page</Link>.</p>
      </aside>
      <div className="main">
        <div className="top">
          <button type="button" className="menu-button" aria-expanded={open} onClick={() => setOpen(!open)}>Menu</button>
          <strong>{current}</strong>
          <span className="fill" />
          {todo > 0 && problems === 0 && <Link className="small" href="/setup">{todo} setup {todo === 1 ? "step" : "steps"} left</Link>}
          <Badge>{planName(app)}</Badge>
          <Badge tone={app.paused || app.disabled ? "off" : "on"}>{app.disabled ? "turned off by AirHail" : app.paused ? "voice is off" : "voice is on"}</Badge>
          <details className="userbox">
            <summary aria-label="Account menu"><span className="avatar" aria-hidden>{initials(app.owner || app.name)}</span><span className="small" aria-hidden>▾</span></summary>
            <div className="pop">
              <div><b>{app.owner || app.name}</b><div className="small">{app.email || app.name}</div><div className="small">{app.name}</div></div>
              <Link href="/settings">Settings</Link>
              <Link href="/help">Help</Link>
              <button type="button" onClick={async () => { try { await api("POST", "/sign-out", {}); } finally { router.replace("/login/"); } }}>Sign out</button>
            </div>
          </details>
        </div>
        <main className="page">{children}</main>
      </div>
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  return <PortalData><Frame>{children}</Frame></PortalData>;
}
