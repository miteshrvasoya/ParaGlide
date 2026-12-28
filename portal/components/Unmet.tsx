"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { number, when } from "@/lib/format";
import { Card, Empty, Table } from "./ui";

interface Report { on: boolean; days: number; rows: { text: string; count: number; last: number }[] }

/** What people asked that the app couldn't do. Off until the account's admin switches it on. */
export function Unmet() {
  const [r, setR] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api<Report>("GET", "/unmet").then(setR).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  const keep = async (on: boolean) => {
    setError("");
    try { await api("POST", "/unmet", { keep: on }); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
  };
  return (
    <Card title="Things people asked that AirHail couldn't do"
      aside={r?.on ? <button type="button" onClick={() => keep(false)}>Switch off and delete</button> : undefined}>
      {error && <p className="error" role="alert">{error}</p>}
      {!r ? <Empty>Loading…</Empty> : !r.on ? (
        <div className="stack">
          <p>AirHail doesn&apos;t keep what people say. To see which screens or actions to add next, you can keep the words of
            requests that nothing in your app matched.</p>
          <p className="small">Only those requests, from now on, for {r.days} days. They can contain names your people said,
            so tell your people, and check that your privacy notice allows it.</p>
          <div><button type="button" className="primary" onClick={() => keep(true)}>Keep those requests</button></div>
        </div>
      ) : !r.rows.length ? <Empty>Nothing yet in the last {r.days} days.</Empty> : (
        <Table heads={["What was asked", "#Times", "Last asked"]}
          rows={r.rows.map((x) => [x.text, number(x.count), when(x.last)])} />
      )}
    </Card>
  );
}
