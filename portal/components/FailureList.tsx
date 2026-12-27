import type { Summary } from "@/lib/api";
import { when } from "@/lib/format";
import { thing, why } from "@/lib/why";
import { Empty, Table } from "./ui";

export function FailureList({ d, limit }: { d: Summary; limit?: number }) {
  const rows = limit ? d.recent.slice(0, limit) : d.recent;
  if (!rows.length) return <Empty>Nothing failed in this period.</Empty>;
  return (
    <Table heads={["When", "What went wrong", "About", "Given by", ...(d.keeps_text ? ["What was said"] : [])]}
      rows={rows.map((r) => [when(r.at), why(r.reason)[0], r.kind ? thing(r) : "–", r.voice ? "Voice" : "Typing",
        ...(d.keeps_text ? [r.text || "–"] : [])])} />
  );
}
