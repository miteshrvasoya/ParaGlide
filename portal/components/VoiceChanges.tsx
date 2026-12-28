"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { number, when } from "@/lib/format";
import { Card, Empty, Table } from "./ui";

interface Changes { on: boolean; days: number; rows: { at: number; who: string; title: string }[] }

/** What was changed by voice: actions, tasks and anything that asked for a yes first. */
export function VoiceChanges() {
  const [d, setD] = useState<Changes | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<Changes>("GET", "/changes").then(setD).catch((e) => setError(e.message)); }, []);
  return (
    <Card title="Changes made by voice">
      {error ? <p className="error" role="alert">{error}</p>
        : !d ? <Empty>Loading…</Empty>
        : !d.on ? <Empty>This server keeps no record of commands.</Empty>
        : !d.rows.length ? <Empty>Nothing has been changed by voice in the last {number(d.days)} days.</Empty>
        : <>
            <Table heads={["When", "What", "Person (scrambled id)"]}
              rows={d.rows.map((r) => [when(r.at), r.title || "A button or field on the page", r.who])} />
            <p className="small">The latest {number(d.rows.length)}. Only the name of the action is kept, never what was filled in.</p>
          </>}
    </Card>
  );
}
