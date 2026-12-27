import type { ReactNode } from "react";

const POINTS = [
  ["Say it, don't click it", "“Open invoices for Birch.” “What's outstanding?” Your people get things done by voice, inside your own app."],
  ["Set up in an afternoon", "Add one SDK to your app and describe your main screens. No changes to your servers or your data."],
  ["Safe by design", "Payments, transfers and trades are never run by voice. Risky actions ask first."],
];

const PERSONAL = [
  ["Say it, don't click it", "“Open my watchlist.” “Show unpaid invoices.” On the websites you already use."],
  ["Only where you switch it on", "AirHail is off on every site until you turn it on in the browser extension."],
  ["Private by design", "It learns how a site is laid out, never what is in it. Payments and trades are never run by voice."],
];

const BOTH = [
  ["Say it, don't click it", "“Open invoices for Birch.” “What's outstanding?” Get things done by voice."],
  ["For businesses and their customers", "Build it into your app with our SDK, or use it on the sites you choose with the browser extension."],
  ["Safe by design", "Payments, transfers and trades are never run by voice. Risky actions ask first."],
];

export function AuthLayout({ children, kind }: { children: ReactNode; kind?: "business" | "personal" }) {
  const points = kind === "personal" ? PERSONAL : kind ? POINTS : BOTH;
  return (
    <div className="auth">
      <aside className="auth-brand" aria-hidden="false">
        <div className="brand"><i aria-hidden /> AirHail</div>
        <h2>{kind === "personal" ? "Voice control for the sites you use" : kind ? "Voice control for your business app" : "Voice control, your way"}</h2>
        <ul>
          {points.map(([t, d]) => <li key={t}><b>{t}</b><span>{d}</span></li>)}
        </ul>
        <div className="bubbles" aria-hidden>
          <div className="bubble me">Show unpaid invoices for Birch &amp; Co</div>
          <div className="bubble bot">Opening Invoices: customer Birch, status unpaid.</div>
        </div>
      </aside>
      <main className="auth-form">{children}</main>
    </div>
  );
}
