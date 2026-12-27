"use client";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { number } from "@/lib/format";

export function Card({ title, aside, children, className = "" }: { title?: ReactNode; aside?: ReactNode; children?: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || aside) && <div className="head">{title && <h2>{title}</h2>}<span className="fill" />{aside}</div>}
      {children}
    </section>
  );
}

export function Tile({ name, value, lines }: { name: string; value: ReactNode; lines?: (ReactNode | false | "" | null | undefined)[] }) {
  return (
    <div className="card tile">
      <div className="soft">{name}</div>
      <div className="value">{value}</div>
      {lines?.filter(Boolean).map((l, i) => <div className="small" key={i}>{l}</div>)}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) { return <p className="empty">{children}</p>; }

export function Badge({ children, tone }: { children: ReactNode; tone?: "on" | "off" }) {
  return <span className={`badge ${tone || ""}`}>{children}</span>;
}

export function Bars({ rows, tone }: { rows: { name: string; count: number; note?: string }[]; tone?: "bad" }) {
  const most = Math.max(...rows.map((r) => r.count));
  return (
    <ul className={`bars ${tone || ""}`}>
      {rows.map((r) => (
        <li key={r.name}>
          <div className="line"><span>{r.name}</span><b>{number(r.count)}</b></div>
          <div className="bar" style={{ width: `${(r.count / most) * 100}%` }} />
          {r.note && <div className="small">{r.note}</div>}
        </li>
      ))}
    </ul>
  );
}

export function Table({ heads, rows }: { heads: string[]; rows: ReactNode[][] }) {
  return (
    <div className="scroll">
      <table>
        <thead><tr>{heads.map((h) => <th key={h} className={h.startsWith("#") ? "num" : ""}>{h.replace("#", "")}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={heads[j].startsWith("#") ? "num" : ""}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <button type="button" onClick={async () => {
      try { await navigator.clipboard.writeText(text); setDone("Copied"); } catch { setDone("Select and copy it"); }
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setDone(""), 2000);
    }}>{done || label}</button>
  );
}

export function Value({ name, value, hint }: { name: string; value: string; hint?: string }) {
  return (
    <div>
      <div className="soft">{name}{hint && ` · ${hint}`}</div>
      <div className="value-line"><code>{value}</code><CopyButton text={value} /></div>
    </div>
  );
}

export function Code({ children, label }: { children: string; label: string }) {
  return (
    <div className="stack" style={{ gap: 8 }}>
      <pre tabIndex={0} aria-label={label}>{children}</pre>
      <div><CopyButton text={children} label="Copy code" /></div>
    </div>
  );
}

export function Meter({ used, limit }: { used: number; limit: number }) {
  const share = Math.min(1, used / limit);
  return (
    <div className={`meter ${share >= 0.9 ? "near" : ""}`} role="img" aria-label={`${Math.round(share * 100)}% of the monthly limit used`}>
      <i style={{ width: `${Math.round(share * 100)}%` }} />
    </div>
  );
}

export function Ranges({ days, onChange, options = [1, 7, 30, 90] }: { days: number; onChange: (d: number) => void; options?: number[] }) {
  const name = (d: number) => (d === 1 ? "Today" : `${d} days`);
  return (
    <div className="ranges" role="group" aria-label="Period">
      {options.map((d) => <button key={d} type="button" aria-pressed={d === days} onClick={() => onChange(d)}>{name(d)}</button>)}
    </div>
  );
}

/** A password box and a button for a change that needs the password again. */
export function Confirmed({ label, danger, children, onSubmit, success }: {
  label: string; danger?: boolean; children?: ReactNode; success?: string;
  onSubmit: (password: string) => Promise<void>;
}) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  return (
    <form className="form" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true); setError(""); setDone("");
      try { await onSubmit(password); setPassword(""); if (success) setDone(success); }
      catch (err) { setError(err instanceof Error ? err.message : "That didn't work."); }
      finally { setBusy(false); }
    }}>
      {children}
      <div className="field">
        <label>Your portal password, to confirm
          <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
      </div>
      <div className="row"><button className={danger ? "danger" : "primary"} disabled={busy || !password}>{label}</button></div>
      <p className="error" role="alert">{error}</p>
      {done && <p className="ok" role="status">{done}</p>}
    </form>
  );
}
