"use client";
import { useState } from "react";
import { Chart, ChartTable, Legend } from "@/components/Chart";
import { Tiles } from "@/components/Tiles";
import { usePortal, useSummary } from "@/components/data";
import { Facts } from "@/components/Facts";
import { Busiest, Failing, SpokenAndTyped, TimeSaved } from "@/components/Insights";
import { Card, Empty, Meter, Ranges, Table } from "@/components/ui";
import { number, percent, tz, time, times } from "@/lib/format";
import { PATHS, thing, KINDS } from "@/lib/why";
import { API } from "@/lib/api";

export default function Usage() {
  const { app } = usePortal();
  const [days, setDays] = useState(7);
  const [asTable, setAsTable] = useState(false);
  const { data: d, error } = useSummary(days);
  const limit = app.monthly_limit, used = app.used_this_month;
  const speedTotal = d ? d.speed.reduce((n, s) => n + s.count, 0) : 0;

  return (
    <>
      <header>
        <h1>Usage</h1>
        <p className="soft">How many commands your people gave, what they used, and how fast it was.</p>
      </header>
      <div className="head">
        <Ranges days={days} onChange={setDays} />
        <span className="fill" />
        <a className="button" href={`${API}/export.csv?days=${days}&tz=${tz()}`} download>Download as CSV</a>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {d && <Tiles d={d} />}

      <Card title={d?.step === 3600 ? "Commands per hour" : "Commands per day"} aside={<>
        <Legend />
        <button type="button" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>{asTable ? "Show as chart" : "Show as table"}</button>
      </>}>
        {!d ? <Empty>Loading…</Empty> : asTable ? <ChartTable d={d} /> : <Chart d={d} />}
      </Card>

      {d && <Busiest d={d} />}
      {d && <div className="grid2"><SpokenAndTyped d={d} /><TimeSaved d={d} /></div>}

      <div className="grid2">
        <Card title="Plan">
          {used === null ? <Empty>This server isn't counting usage.</Empty> : (
            <div className="stack">
              <p><b style={{ fontSize: 26 }}>{number(used)}</b> {limit ? `of ${number(limit)} commands this month` : "commands this month"}</p>
              {limit > 0 ? <Meter used={used} limit={limit} /> : <p className="small">Your plan has no monthly limit.</p>}
              <p className="small">The month counts in UTC. Each command counts once, however many steps it took. Speaking and typing both count; recordings with no speech don't.</p>
              <p className="small">Each person can give up to {number(app.commands_per_minute)} commands a minute.</p>
            </div>
          )}
        </Card>
        <Card title="Speed">
          {!d || !speedTotal ? <Empty>No commands in this period.</Empty> : (
            <>
              <Table heads={["How it was done", "#Share", "#Typical", "#Slowest 5%"]} rows={d.speed.map((s) => {
                const [name, note] = PATHS[s.path] || ["Other", ""];
                return [<div key="n">{name}<div className="small">{note}</div></div>, percent(s.count / speedTotal), time(s.typical_ms), time(s.slow_ms)];
              })} />
              <p className="small" style={{ marginTop: 10 }}>For commands that worked, after the person stops talking. Waiting for their “yes” isn't counted.</p>
            </>
          )}
        </Card>
      </div>

      <Card title="What people use most">
        {!d?.used.length ? <Empty>No commands in this period.</Empty> : (
          <Table heads={["What", "Kind", "#Commands", "#Worked", "#Failed", "#Cancelled"]} rows={d.used.map((u) => [
            thing(u), u.target ? KINDS[u.kind] : "–", number(u.count), number(u.worked), number(u.failed), number(u.cancelled)])} />
        )}
      </Card>

      {d && <Failing d={d} />}

      <Card title="Worth knowing">
        {d ? <Facts d={d} /> : <Empty>Loading…</Empty>}
      </Card>
      {d && <p className="small">Numbers are kept for {times(d.keep_days, "day")}. {d.keeps_text
        ? `The words of failed commands are kept for ${Math.min(d.text_days, d.keep_days)} days.` : "What people say isn't kept."}</p>}
    </>
  );
}
