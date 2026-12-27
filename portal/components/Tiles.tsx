import type { Summary } from "@/lib/api";
import { change, number, percent, time, times } from "@/lib/format";
import { Tile } from "./ui";

export function Tiles({ d }: { d: Summary }) {
  const t = d.totals, b = d.before;
  const vs = (text: string, was: string) => text && `${text} (${d.days === 1 ? "yesterday by this time" : `${d.days} days before`}: ${was})`;
  return (
    <section className="tiles" aria-label="Summary">
      <Tile name="Success rate" value={percent(t.rate)} lines={[
        t.rate !== null && `${number(t.worked)} of ${number(t.worked + t.failed)} tried`,
        b && vs(change(t.rate, b.rate, "points", true), percent(b.rate))]} />
      <Tile name="Commands" value={number(t.commands)} lines={[
        t.cancelled > 0 && `${number(t.cancelled)} cancelled by the person`,
        b && vs(change(t.commands, b.commands, "%", null), number(b.commands))]} />
      <Tile name="Typical time" value={time(t.typical_ms)} lines={[
        t.slow_ms !== null && `1 in 20 takes ${time(t.slow_ms)} or more`,
        b && vs(change(t.typical_ms, b.typical_ms, "%", false), time(b.typical_ms))]} />
      <Tile name={d.signed ? "People" : "Computers"} value={number(t.people)} lines={[
        d.signed ? "who gave a command" : "Your people aren't signed in to AirHail, so network addresses are counted",
        t.voice > 0 && `${percent(t.voice / Math.max(1, t.commands))} spoken, the rest typed`]} />
    </section>
  );
}

export { times };
