import type { ReactNode } from "react";

const POINTS = [
  ["Say it, don't click it", "“Open invoices for Birch.” “What's outstanding?” Your people get things done by voice, inside your own app."],
  ["Set up in an afternoon", "Add one SDK to your app and describe your main screens. No changes to your servers or your data."],
  ["Safe by design", "Payments, transfers and trades are never run by voice. Risky actions ask first."],
];

export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="auth">
      <aside className="auth-brand" aria-hidden="false">
        <div className="brand"><i aria-hidden /> AirHail</div>
        <h2>Voice control for your business app</h2>
        <ul>
          {POINTS.map(([t, d]) => <li key={t}><b>{t}</b><span>{d}</span></li>)}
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
