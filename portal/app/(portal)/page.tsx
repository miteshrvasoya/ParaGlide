"use client";
import Link from "next/link";
import { useEffect } from "react";
import { Chart, Legend } from "@/components/Chart";
import { FailureList } from "@/components/FailureList";
import { TimeSaved } from "@/components/Insights";
import { Tiles } from "@/components/Tiles";
import { usePortal, useSummary } from "@/components/data";
import { Bars, Card, Empty, Meter } from "@/components/ui";
import { number, times, when } from "@/lib/format";
import { thing, KINDS } from "@/lib/why";

export default function Overview() {
  const { app, reload } = usePortal();
  const { data: d, error } = useSummary(7);
  useEffect(() => { reload(); }, [reload]);            // fresh when the page opens
  const limit = app.monthly_limit, used = app.used_this_month;
  const done = app.checks.filter((c) => c.state === "ok").length;
  const wrong = app.checks.filter((c) => c.state === "wrong");

  return (
    <>
      <header>
        <h1>Hello, {app.name}</h1>
        <p className="soft">How voice control is doing in your app over the last 7 days.</p>
      </header>

      {app.disabled && <p className="banner bad" role="alert">AirHail has turned your app off. Voice isn't working for your people. Ask your AirHail contact.</p>}
      {!app.disabled && app.paused && <p className="banner" role="status">Voice is switched off for all your people. <Link href="/settings">Switch it on in Settings</Link>.</p>}
      {limit > 0 && used !== null && used >= limit && <p className="banner bad" role="alert">You have used all {number(limit)} voice commands in your plan this month. Ask your AirHail contact about a higher limit.</p>}
      {limit > 0 && used !== null && used < limit && used >= limit * 0.9 && <p className="banner" role="status">You have used {number(used)} of your {number(limit)} commands this month.</p>}
      {wrong.length > 0 && <p className="banner bad" role="alert">{wrong[0].title}: {wrong[0].detail} <Link href="/setup">Open setup</Link></p>}
      {error && <p className="error" role="alert">{error}</p>}
      {d?.sample && <p className="banner">Sample numbers. These commands were invented to show what the portal looks like.</p>}
      {d && !d.on && <p className="banner">AirHail isn't keeping numbers on this server, so there is nothing to show yet.</p>}

      {done < app.checks.length && (!d || d.totals.commands === 0) && (
        <Card title="Get started" className="welcome" aside={<Link className="button primary" href="/setup">Open setup</Link>}>
          <p className="soft">{done === 0 ? "Welcome! A few steps and your people can talk to your app." : `${done} of ${app.checks.length} steps done. Keep going.`}</p>
          <ol style={{ marginTop: 12 }}>
            {app.checks.map((c) => (
              <li key={c.id} className={c.state === "ok" ? "ok" : ""}>
                <div><b>{c.title}</b>{c.state !== "ok" && <div className="small">{c.detail}</div>}</div>
                <span className="small">{c.state === "ok" ? "Done" : c.state === "wrong" ? "Needs attention" : ""}</span>
              </li>
            ))}
          </ol>
        </Card>
      )}

      {d && <Tiles d={d} />}

      <Card title="Your integration" aside={<Link href="/setup" className="small">Setup</Link>}>
        <ul className="facts">
          <li>Allowed addresses: {app.origins.map((o) => <code key={o} style={{ marginRight: 8 }}>{o}</code>)}</li>
          <li>Sign-in tokens: <b>{app.signed ? "on, each person is counted" : "off, computers are counted"}</b></li>
          <li>Last page connected: <b>{app.integration.last_connected ? when(app.integration.last_connected) : "not in the last 7 days"}</b></li>
          <li>Your app described: {app.integration.described
            ? <b>{app.integration.described.screens} screens, {app.integration.described.queries} questions, {app.integration.described.actions} actions, {app.integration.described.tasks} tasks</b>
            : <b>nothing yet</b>}</li>
          <li>People using AirHail in these 7 days: <b>{d ? number(d.totals.people) : "–"}</b></li>
        </ul>
      </Card>

      <Card title="Commands per day" aside={<Legend />}>
        {d ? <Chart d={d} /> : <Empty>Loading…</Empty>}
      </Card>

      {d && d.totals.commands > 0 && <TimeSaved d={d} />}

      <div className="grid2">
        <Card title="This month" aside={<Link href="/usage" className="small">All usage</Link>}>
          {used === null
            ? <Empty>This server isn't counting usage.</Empty>
            : <div className="stack">
                <p><b style={{ fontSize: 26 }}>{number(used)}</b> {limit ? `of ${number(limit)} commands used` : "commands. Your plan has no limit."}</p>
                {limit > 0 && <Meter used={used} limit={limit} />}
              </div>}
        </Card>
        <Card title="Setup" aside={<Link href="/setup" className="small">Open</Link>}>
          <p>{done} of {app.checks.length} steps done.</p>
          <ul className="checks" style={{ marginTop: 10 }}>
            {app.checks.filter((c) => c.state !== "ok").slice(0, 3).map((c) => (
              <li key={c.id} className={c.state}><span className="mark" aria-hidden>{c.state === "wrong" ? "✕" : "○"}</span>
                <div><b>{c.title}</b><div className="small">{c.detail}</div></div></li>
            ))}
            {done === app.checks.length && <li className="ok"><span className="mark" aria-hidden>✓</span><div><b>Everything checks out.</b></div></li>}
          </ul>
        </Card>
      </div>

      <div className="grid2">
        <Card title="What people use most">
          {d?.used.length
            ? <Bars rows={d.used.slice(0, 6).map((u) => ({ name: thing(u), count: u.count,
                note: [u.target ? KINDS[u.kind] : "", u.failed ? `${number(u.failed)} failed` : ""].filter(Boolean).join(" · ") }))} />
            : <Empty>No commands in this period.</Empty>}
        </Card>
        <Card title="Latest failures" aside={<Link href="/failures" className="small">All failures</Link>}>
          {d ? <FailureList d={d} limit={5} /> : <Empty>Loading…</Empty>}
          {d && d.totals.failed > 0 && <p className="small">{times(d.totals.failed, "command")} failed in these 7 days.</p>}
        </Card>
      </div>
    </>
  );
}
