"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Chart, Legend } from "@/components/Chart";
import { FailureList } from "@/components/FailureList";
import { Busiest, SpokenAndTyped, TimeSaved, TimeSavedTile } from "@/components/Insights";
import { usePortal, useSummary } from "@/components/data";
import { Bars, Card, Empty, Meter, Ranges, Tile } from "@/components/ui";
import { api } from "@/lib/api";
import { number, percent, time } from "@/lib/format";
import { thing, KINDS } from "@/lib/why";

export default function MyOverview() {
  const { app } = usePortal();
  const [days, setDays] = useState(7);
  const { data: d, error } = useSummary(days);
  const [on, setOn] = useState<number | null>(null);
  useEffect(() => {
    api<{ sites: { on: boolean }[] }>("GET", "/sites").then((r) => setOn(r.sites.filter((s) => s.on).length)).catch(() => {});
  }, []);
  const limit = app.monthly_limit, used = app.used_this_month;

  return (
    <>
      <header>
        <h1>Hello, {(app.owner || app.name).split(" ")[0]}</h1>
        <p className="soft">Your own voice commands, on the sites you switched on.</p>
      </header>
      {on === 0 && <p className="banner" role="status">AirHail isn&apos;t on any site yet. <Link href="/me/sites">Connect the extension</Link>.</p>}
      {limit > 0 && used !== null && used >= limit && <p className="banner bad" role="alert">You have used all {number(limit)} commands in your plan this month.</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <Ranges days={days} onChange={setDays} />
      <section className="tiles" aria-label="Summary">
        <Tile name="Commands" value={d ? number(d.totals.commands) : "–"} lines={[d && d.totals.voice > 0 && `${percent(d.totals.voice / Math.max(1, d.totals.commands))} spoken`]} />
        <Tile name="Success rate" value={d ? percent(d.totals.rate) : "–"} lines={[d && d.wrong > 0 && `${number(d.wrong)} marked “That was wrong”`]} />
        <Tile name="Typical time" value={d ? time(d.totals.typical_ms) : "–"} />
        <TimeSavedTile d={d} />
        <Tile name="Sites on" value={on === null ? "–" : number(on)} lines={[<Link key="s" href="/me/sites">See your sites</Link>]} />
      </section>
      <Card title={d?.step === 3600 ? "Commands per hour" : "Commands per day"} aside={<Legend />}>
        {d ? <Chart d={d} /> : <Empty>Loading…</Empty>}
      </Card>
      <div className="grid2">
        <Card title="What you use most">
          {d?.used.length
            ? <Bars rows={d.used.slice(0, 6).map((u) => ({ name: thing(u), count: u.count, note: u.target ? KINDS[u.kind] : "" }))} />
            : <Empty>No commands in this period.</Empty>}
        </Card>
        <Card title="What didn't work">
          {d ? <FailureList d={d} limit={5} /> : <Empty>Loading…</Empty>}
        </Card>
      </div>
      {d && <Busiest d={d} />}
      {d && <div className="grid2"><SpokenAndTyped d={d} /><TimeSaved d={d} /></div>}
      <Card title="This month">
        {used === null ? <Empty>This server isn't counting usage.</Empty> : (
          <div className="stack">
            <p><b style={{ fontSize: 26 }}>{number(used)}</b> {limit ? `of ${number(limit)} commands used` : "commands. Your plan has no limit."}</p>
            {limit > 0 && <Meter used={used} limit={limit} />}
          </div>
        )}
      </Card>
    </>
  );
}
