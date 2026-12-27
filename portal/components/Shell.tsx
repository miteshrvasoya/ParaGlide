"use client";
import Link from "next/link";
import { type ReactNode, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { PortalData, usePortal } from "./data";
import { Badge } from "./ui";

const NAV: [string, string][] = [
  ["/", "Overview"], ["/usage", "Usage"], ["/failures", "Failures"], ["/setup", "Setup & connection"],
  ["/settings", "Settings"], ["/activity", "Activity"], ["/help", "Help"],
];

function Frame({ children }: { children: ReactNode }) {
  const { app } = usePortal();
  const path = usePathname().replace(/\/$/, "") || "/";
  const router = useRouter();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [path]);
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
        <div className="who">
          <div className="small">Signed in as</div>
          <b>{app.name}</b>
          <button type="button" onClick={async () => { try { await api("POST", "/sign-out", {}); } finally { router.replace("/login/"); } }}>Sign out</button>
        </div>
      </aside>
      <div className="main">
        <div className="top">
          <button type="button" className="menu-button" aria-expanded={open} onClick={() => setOpen(!open)}>Menu</button>
          <strong>{current}</strong>
          <span className="fill" />
          <Badge tone={app.paused || app.disabled ? "off" : "on"}>{app.disabled ? "turned off by AirHail" : app.paused ? "voice is off" : "voice is on"}</Badge>
          {todo > 0 && problems === 0 && <Link className="small" href="/setup">{todo} setup {todo === 1 ? "step" : "steps"} left</Link>}
        </div>
        <main className="page">{children}</main>
      </div>
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  return <PortalData><Frame>{children}</Frame></PortalData>;
}
