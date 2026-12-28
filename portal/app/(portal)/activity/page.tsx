"use client";
import { usePortal } from "@/components/data";
import { VoiceChanges } from "@/components/VoiceChanges";
import { Card, Empty, Table } from "@/components/ui";
import { when } from "@/lib/format";

export default function Activity() {
  const { app } = usePortal();
  return (
    <>
      <header>
        <h1>Activity</h1>
        <p className="soft">What voice changed in your app, and every change to its setup.</p>
      </header>
      <VoiceChanges />
      <Card title="Changes to your setup">
        {!app.editable ? <Empty>Your app's settings are in the server's .env file, which has no change log.</Empty>
          : !app.changes.length ? <Empty>No changes yet.</Empty>
          : <Table heads={["When", "What", "Details"]} rows={app.changes.map((c) => [when(c.at), c.action, c.note || "–"])} />}
      </Card>
    </>
  );
}
