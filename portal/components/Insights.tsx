import type { Outcomes, Summary } from "@/lib/api";
import { duration, number, percent, time, times } from "@/lib/format";
import { KINDS, thing } from "@/lib/why";
import { Legend } from "./Chart";
import { Card, Empty, Table, Tile } from "./ui";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const PARTS = ["worked", "cancelled", "failed"] as const;
const total = (o: Outcomes) => o.worked + o.failed + o.cancelled;
const hourName = (h: number) => new Date(2000, 0, 1, h).toLocaleTimeString(undefined, { hour: "numeric" });
const said = (o: Outcomes) => `${number(o.worked)} worked, ${number(o.failed)} failed, ${number(o.cancelled)} cancelled`;

/** One horizontal stacked bar per row, all on the same scale, each with its total written out. */
function Rows({ rows, label }: { rows: { name: string; o: Outcomes }[]; label: string }) {
  const most = Math.max(1, ...rows.map((r) => total(r.o)));
  return (
    <ul className="rows" aria-label={label}>
      {rows.map(({ name, o }) => (
        <li key={name} tabIndex={0} title={`${name}: ${said(o)}`} aria-label={`${name}: ${said(o)}`}>
          <span className="small">{name}</span>
          <span className="track">
            {PARTS.filter((p) => o[p]).map((p) => <i key={p} className={p} style={{ width: `${(o[p] / most) * 100}%` }} />)}
          </span>
          <span className="small num">{number(total(o))}</span>
        </li>
      ))}
    </ul>
  );
}

/** When in the day and the week commands are given. */
export function Busiest({ d }: { d: Summary }) {
  const used = d.hours.map((o, h) => (total(o) ? h : -1)).filter((h) => h >= 0);
  if (!used.length) return <Card title="Busiest times"><Empty>No commands in this period.</Empty></Card>;
  const busiest = d.hours.reduce((best, o, h) => (total(o) > total(d.hours[best]) ? h : best), 0);
  const hours = d.hours.slice(used[0], used[used.length - 1] + 1).map((o, i) => ({ name: hourName(used[0] + i), o }));
  return (
    <div className="grid2">
      <Card title="Time of day" aside={<Legend />}>
        <p className="small">Busiest from {hourName(busiest)} to {hourName((busiest + 1) % 24)}, by your clock.</p>
        <Rows rows={hours} label="Commands by hour of the day" />
      </Card>
      <Card title="Day of the week" aside={<Legend />}>
        {d.days < 7 ? <Empty>Pick 7 days or more to compare the days of the week.</Empty>
          : <Rows rows={d.weekdays.map((o, i) => ({ name: WEEKDAYS[i], o }))} label="Commands by day of the week" />}
      </Card>
    </div>
  );
}

export function SpokenAndTyped({ d }: { d: Summary }) {
  const rows = [["Spoken", d.input.voice], ["Typed", d.input.typed]] as const;
  return (
    <Card title="Speaking and typing">
      {!d.totals.commands ? <Empty>No commands in this period.</Empty> : (
        <Table heads={["How", "#Commands", "#Share", "#Success", "#Typical time"]} rows={rows.map(([name, t]) => [
          name, number(t.commands), percent(t.commands / d.totals.commands), percent(t.rate), time(t.typical_ms)])} />
      )}
    </Card>
  );
}

export function TimeSavedTile({ d }: { d: Summary | null }) {
  return <Tile name="Time saved (estimate)" value={d ? duration(d.saved.seconds) : "–"}
    lines={[d && `on ${times(d.saved.commands, "command")} that worked`]} />;
}

export function TimeSaved({ d }: { d: Summary }) {
  return (
    <Card title="Time saved (estimate)">
      <p><b style={{ fontSize: 26 }}>{duration(d.saved.seconds)}</b> on {times(d.saved.commands, "command")} that worked.</p>
      <p className="small" style={{ marginTop: 8 }}>This is a guess, not a measurement. It assumes doing it by hand takes{" "}
        {Object.entries(d.saved.by_hand).map(([k, s]) => `${s} s (${(KINDS[k] || k).toLowerCase()})`).join(", ")}, and takes off the time AirHail needed.</p>
    </Card>
  );
}

export function Failing({ d }: { d: Summary }) {
  return (
    <Card title="What fails most">
      {!d.failing.length ? <Empty>Nothing with a known screen or action failed in this period.</Empty> : (
        <Table heads={["What", "Kind", "#Failed", "#Of", "#Share failed"]} rows={d.failing.map((f) => [
          thing(f), f.target ? KINDS[f.kind] : "–", number(f.failed), number(f.count), percent(f.failed / f.count)])} />
      )}
    </Card>
  );
}
