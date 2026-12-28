import Link from "next/link";
import type { ReactNode } from "react";

/** The privacy notice and terms: plain pages anyone can read, signed in or not. */
export function Legal({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="legal">
      <div className="brand"><i aria-hidden /> AirHail</div>
      <h1>{title}</h1>
      <p className="banner">A draft, last changed 28 December 2026. A lawyer has not reviewed it yet.</p>
      {children}
      <p className="small"><Link href="/privacy">Privacy</Link> · <Link href="/terms">Terms</Link> · <Link href="/login">Sign in</Link></p>
    </div>
  );
}
