import type { Check } from "@/lib/api";

const MARK = { ok: "✓", wrong: "✕", todo: "○" } as const;
const SAY = { ok: "done", wrong: "problem", todo: "not yet" } as const;

export function Checks({ checks }: { checks: Check[] }) {
  return (
    <ul className="checks">
      {checks.map((c) => (
        <li key={c.id} className={c.state}>
          <span className="mark" role="img" aria-label={SAY[c.state]}>{MARK[c.state]}</span>
          <div><b>{c.title}</b><div className="small">{c.detail}</div></div>
        </li>
      ))}
    </ul>
  );
}
