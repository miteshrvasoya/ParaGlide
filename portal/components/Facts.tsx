import type { Summary } from "@/lib/api";
import { percent, times } from "@/lib/format";
import { Empty } from "./ui";

export function Facts({ d }: { d: Summary }) {
  const t = d.totals, ends = Object.fromEntries(d.reasons.map((r) => [r.reason, r.count]));
  const facts: string[] = [];
  if (t.commands) facts.push(`${percent(t.voice / t.commands)} of commands were spoken, the rest typed.`);
  const asked = (ends.unable || 0) + (ends.not_understood || 0);
  if (asked) facts.push(`${times(asked, "request")} asked for something your app can't do, or that AirHail couldn't match to anything in it. If people ask often, add a screen or action for it.`);
  if (t.words_only) facts.push(`${times(t.words_only, "command")} got an answer in words only, with nothing opened or done. Counted as worked.`);
  if (t.nothing_found) facts.push(`${times(t.nothing_found, "search", "searches")} found nothing. Counted as worked.`);
  if (t.unheard) facts.push(`${times(t.unheard, "recording")} had no speech in ${t.unheard === 1 ? "it" : "them"}. Not counted as commands. Many of these can mean microphone trouble.`);
  if (d.wrong) facts.push(`${times(d.wrong, "reply", "replies")} marked "That was wrong" by the person. These may count as worked above: AirHail did something, but not what was meant.`);
  if (ends.declined) facts.push(`${times(ends.declined, "time")} the person answered No when asked to confirm.`);
  if (ends.stopped) facts.push(`${times(ends.stopped, "time")} the person pressed stop.`);
  if (ends.unanswered) facts.push(`${times(ends.unanswered, "confirmation")} got no answer.`);
  if (ends.page_closed) facts.push(`${times(ends.page_closed, "time")} the page was closed before the command finished.`);
  if (!facts.length) return <Empty>No commands in this period.</Empty>;
  return <ul className="facts">{facts.map((f) => <li key={f}>{f}</li>)}</ul>;
}
