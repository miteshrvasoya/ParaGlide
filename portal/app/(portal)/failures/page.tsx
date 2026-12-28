"use client";
import { useState } from "react";
import { FailureList } from "@/components/FailureList";
import { Unmet } from "@/components/Unmet";
import { Bars, Card, Empty, Ranges, Tile } from "@/components/ui";
import { useSummary } from "@/components/data";
import { number, percent } from "@/lib/format";
import { thing, why } from "@/lib/why";

export default function Failures() {
  const [days, setDays] = useState(30);
  const { data: d, error } = useSummary(days);
  const failed = d?.reasons.filter((r) => r.result === "failed") ?? [];
  const asked = failed.filter((r) => r.reason === "unable" || r.reason === "not_understood").reduce((n, r) => n + r.count, 0);
  const total = failed.reduce((n, r) => n + r.count, 0);
  const worst = d?.used.filter((u) => u.failed > 0).sort((a, b) => b.failed - a.failed).slice(0, 6) ?? [];

  return (
    <>
      <header>
        <h1>Failures</h1>
        <p className="soft">Which commands failed and why. No personal content: only the reasons and the numbers.</p>
      </header>
      <Ranges days={days} onChange={setDays} options={[7, 30, 90]} />
      {error && <p className="error" role="alert">{error}</p>}

      <div className="tiles" style={{ gridTemplateColumns: "repeat(3, 1fr)" }}>
        <Tile name="Failed commands" value={d ? number(d.totals.failed) : "–"} lines={[d && d.totals.rate !== null && `Success rate ${percent(d.totals.rate)}`]} />
        <Tile name="Asked for something your app can't do" value={d ? number(asked) : "–"}
          lines={["Requests with nothing in your app to match. Add a screen or action if they are common."]} />
        <Tile name="Misheard" value={d ? number(failed.find((r) => r.reason === "misheard")?.count ?? 0) : "–"}
          lines={["AirHail asked “Did you say…?” and the person said no."]} />
      </div>

      <div className="grid2">
        <Card title="Why commands failed">
          {!d ? <Empty>Loading…</Empty> : !failed.length
            ? <Empty>{d.totals.commands ? "Nothing failed in this period." : "No commands in this period."}</Empty>
            : <Bars tone="bad" rows={failed.map((r) => ({ name: why(r.reason)[0], count: r.count, note: why(r.reason)[1] }))} />}
          {total > 0 && <p className="small" style={{ marginTop: 12 }}>{number(total)} failed commands in these {days} days.</p>}
        </Card>
        <Card title="Where it fails most">
          {!worst.length ? <Empty>Nothing failed in this period.</Empty>
            : <Bars tone="bad" rows={worst.map((u) => ({ name: thing(u), count: u.failed, note: `${number(u.failed)} of ${number(u.count)} commands failed` }))} />}
        </Card>
      </div>

      <Unmet />

      <Card title="Latest failures">
        {d ? <FailureList d={d} /> : <Empty>Loading…</Empty>}
        {d && <p className="small" style={{ marginTop: 10 }}>{d.keeps_text
          ? `The words of failed commands are kept for ${Math.min(d.text_days, d.keep_days)} days, so you can see what people asked for.`
          : "What people say isn't kept, so this shows only what went wrong, not the words."}</p>}
      </Card>
    </>
  );
}
