"use client";
import { usePortal } from "@/components/data";
import { Card, Empty, Table } from "@/components/ui";
import { when } from "@/lib/format";

export default function Activity() {
  const { app } = usePortal();
  return (
    <>
      <header>
        <h1>Activity</h1>
        <p className="soft">Every change to your app's setup, who made it, and when. Your AirHail team's changes show here too.</p>
      </header>
      <Card title="Changes to your setup">
        {!app.editable ? <Empty>Your app's settings are in the server's .env file, which has no change log.</Empty>
          : !app.changes.length ? <Empty>No changes yet.</Empty>
          : <Table heads={["When", "What", "Details"]} rows={app.changes.map((c) => [when(c.at), c.action, c.note || "–"])} />}
      </Card>
    </>
  );
}
