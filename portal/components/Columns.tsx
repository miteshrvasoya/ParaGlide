"use client";
import { useState } from "react";
import { number } from "@/lib/format";
import { Empty, Table } from "./ui";

/** One measure over ordered slots (days, hours): thin columns in one colour, so no legend. */
export function Columns({ data, heads, title }: {
  data: { label: string; short: string; value: number }[]; heads: [string, string]; title: string;
}) {
  const [at, setAt] = useState<number | null>(null);
  const most = Math.max(0, ...data.map((d) => d.value));
  if (!most) return <Empty>No commands in this period.</Empty>;
  const every = Math.ceil(data.length / 8);
  const shown = at === null ? null : data[at];
  return (
    <>
      <p className="small" aria-live="polite">{shown ? `${shown.label}: ${number(shown.value)}` : `Highest: ${number(most)}`}</p>
      <div className="columns" role="group" aria-label={title} onPointerLeave={() => setAt(null)}>
        {data.map((d, i) => (
          <button type="button" key={d.label} className="column" aria-label={`${d.label}: ${number(d.value)}`}
            title={`${d.label}: ${number(d.value)}`} onPointerEnter={() => setAt(i)} onFocus={() => setAt(i)} onBlur={() => setAt(null)}>
            <span className="track"><i style={{ height: `${(d.value / most) * 100}%` }} /></span>
            <span className="tick">{i % every === 0 ? d.short : "\u00a0"}</span>
          </button>
        ))}
      </div>
      <details>
        <summary className="small">Show as table</summary>
        <div className="scroll tall"><Table heads={[heads[0], `#${heads[1]}`]} rows={data.map((d) => [d.label, number(d.value)])} /></div>
      </details>
    </>
  );
}
