"use client";
import { useEffect, useRef, useState } from "react";
import { day, number, percent, when } from "@/lib/format";
import type { Summary } from "@/lib/api";
import { Empty, Table } from "./ui";

const H = 250, LEFT = 42, BOTTOM = 26, TOP = 8;

export function Legend() {
  return (
    <ul className="legend">
      <li><i className="worked" />Worked</li>
      <li><i className="cancelled" />Cancelled by the person</li>
      <li><i className="failed" />Failed</li>
    </ul>
  );
}

const slotName = (d: Summary, at: number) =>
  d.step === 3600 ? when(at, { hour: "numeric", minute: "2-digit" }) : day(at);

export function Chart({ d }: { d: Summary }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  const [tip, setTip] = useState<{ i: number; x: number } | null>(null);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const read = () => setWidth(Math.max(280, el.clientWidth));
    read();
    const watch = new ResizeObserver(read);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  const most = Math.max(...d.buckets.map((b) => b.worked + b.failed + b.cancelled));
  if (!most) return <Empty>No commands in this period.</Empty>;

  const unit = [1, 2, 5].flatMap((m) => [0, 1, 2, 3, 4, 5, 6].map((p) => m * 10 ** p)).sort((a, b) => a - b).find((s) => most / s <= 4)!;
  const max = Math.ceil(most / unit) * unit;
  const y = (v: number) => TOP + (H - BOTTOM - TOP) * (1 - v / max);
  const slot = (width - LEFT) / d.buckets.length;
  const bar = Math.max(2, Math.min(26, slot * 0.7));
  const every = Math.ceil((d.step === 3600 ? 62 : 58) / slot);
  const ticks: number[] = [];
  for (let v = 0; v <= max; v += unit) ticks.push(v);

  return (
    <div className="chart" ref={box} onPointerLeave={() => setTip(null)}>
      <svg viewBox={`0 0 ${width} ${H}`} role="group" aria-label={d.step === 3600 ? "Commands per hour" : "Commands per day"}>
        {ticks.map((v) => (
          <g key={v}>
            <line className="grid" x1={LEFT} x2={width} y1={y(v)} y2={y(v)} />
            <text x={LEFT - 8} y={y(v) + 4} textAnchor="end">{number(v)}</text>
          </g>
        ))}
        {d.buckets.map((b, i) => {
          const x = LEFT + slot * i + (slot - bar) / 2;
          let sum = 0;
          const parts = (["worked", "cancelled", "failed"] as const).filter((p) => b[p]);
          return (
            <g key={b.at}>
              {parts.map((p, n) => {
                const low = y(sum) - (n ? 2 : 0);
                sum += b[p];
                const high = Math.min(y(sum), low - 1);
                const r = n === parts.length - 1 ? Math.min(4, bar / 2, low - high) : 0;
                return <path key={p} className={p} d={`M${x} ${low}V${high + r}Q${x} ${high} ${x + r} ${high}H${x + bar - r}Q${x + bar} ${high} ${x + bar} ${high + r}V${low}Z`} />;
              })}
              {i % every === 0 && (
                <text x={LEFT + slot * (i + 0.5)} y={H - 7} textAnchor="middle">
                  {d.step === 3600 ? when(b.at, { hour: "numeric" }) : when(b.at, { day: "numeric", month: "short" })}
                </text>
              )}
              <rect className="slot" x={LEFT + slot * i} y={TOP} width={slot} height={H - BOTTOM - TOP} tabIndex={0} role="img"
                aria-label={`${slotName(d, b.at)}: ${number(b.worked)} worked, ${number(b.failed)} failed, ${number(b.cancelled)} cancelled`}
                onPointerEnter={() => setTip({ i, x: LEFT + slot * (i + 0.5) })} onFocus={() => setTip({ i, x: LEFT + slot * (i + 0.5) })}
                onBlur={() => setTip(null)} />
            </g>
          );
        })}
      </svg>
      {tip && (() => {
        const b = d.buckets[tip.i], tried = b.worked + b.failed;
        return (
          <div className="tip" role="status" style={{ left: Math.min(tip.x + 12, width - 190), top: 8 }}>
            <strong>{slotName(d, b.at)}</strong>
            <div><i className="failed" style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, marginRight: 6 }} />Failed: {number(b.failed)}</div>
            <div><i className="cancelled" style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, marginRight: 6 }} />Cancelled: {number(b.cancelled)}</div>
            <div><i className="worked" style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, marginRight: 6 }} />Worked: {number(b.worked)}</div>
            {tried > 0 && <div className="small">Success rate {percent(b.worked / tried)}</div>}
          </div>
        );
      })()}
    </div>
  );
}

export function ChartTable({ d }: { d: Summary }) {
  return (
    <div className="scroll tall">
      <Table heads={[d.step === 3600 ? "Hour" : "Day", "#Worked", "#Failed", "#Cancelled", "#Success rate"]}
        rows={[...d.buckets].reverse().map((b) => [slotName(d, b.at), number(b.worked), number(b.failed), number(b.cancelled),
          percent(b.worked + b.failed ? b.worked / (b.worked + b.failed) : null)])} />
    </div>
  );
}
