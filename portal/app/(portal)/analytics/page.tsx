"use client";
import { useState } from "react";
import { Columns } from "@/components/Columns";
import { usePortal, useSummary } from "@/components/data";
import { Bars, Card, Empty, Ranges, Tile } from "@/components/ui";
import { day, number, percent, when } from "@/lib/format";

export default function Analytics() {
  const { app } = usePortal();
  const [days, setDays] = useState(30);
  const { data: d, error } = useSummary(days);
  const limit = app.monthly_limit, used = app.used_this_month;
  // The month's pace, counted in UTC as the plan is.
  const now = new Date(), length = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 0)).getUTCDate();
  const pace = used === null ? null : Math.round((used / (now.getUTCDate() - 1 + (now.getUTCHours() + 1) / 24)) * length);
  const who = d && !d.signed ? "computers" : "people";
  const byHour = d?.step === 3600;

  return (
    <>
      <header>
        <h1>Analytics</h1>
        <p className="soft">How many of your people use voice control, and whether they keep using it.</p>
      </header>
      <Ranges days={days} onChange={setDays} />
      {error && <p className="error" role="alert">{error}</p>}
      {d?.sample && <p className="banner">Sample numbers. These commands were invented.</p>}

      <section className="tiles" aria-label="Adoption">
        <Tile name={`Active ${who}`} value={d ? number(d.totals.people) : "–"}
          lines={[d && d.totals.people > 0 && `${number(d.returning)} came back on another day`]} />
        <Tile name="Commands each" value={d && d.totals.people ? number(Math.round(d.totals.commands / d.totals.people)) : "–"}
          lines={[d && `used on ${number(d.active_days)} ${d.active_days === 1 ? "day" : "days"}`]} />
        <Tile name="This month, at this pace" value={pace === null ? "–" : number(pace)}
          lines={[used !== null && `${number(used)} so far`, limit > 0 && pace !== null
            && (pace > limit ? `Over your plan of ${number(limit)}` : `${percent(pace / limit)} of your plan of ${number(limit)}`)]} />
      </section>

      <Card title={`Active ${who} per ${byHour ? "hour" : "day"}`}>
        {d ? <Columns title="Active people over time" heads={[byHour ? "Hour" : "Day", "Active"]}
          data={d.buckets.map((b) => ({
            label: byHour ? when(b.at, { hour: "numeric", minute: "2-digit" }) : day(b.at),
            short: byHour ? when(b.at, { hour: "numeric" }) : when(b.at, { day: "numeric", month: "short" }),
            value: b.people,
          }))} /> : <Empty>Loading…</Empty>}
      </Card>

      <Card title={`How often ${who} use it`}>
        {d?.totals.people
          ? <Bars rows={d.often.map((o) => ({ name: o.label, count: o.people, note: "" }))} />
          : <Empty>No commands in this period.</Empty>}
      </Card>
    </>
  );
}
