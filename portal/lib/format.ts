export const number = (n: number) => n.toLocaleString();
export const percent = (x: number | null | undefined) =>
  x === null || x === undefined ? "–" : `${x === 1 ? 100 : Math.min(99.9, x * 100).toFixed(x > 0.995 ? 1 : 0)}%`;
export const time = (ms: number | null | undefined) =>
  ms === null || ms === undefined ? "–" : ms < 950 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
export const duration = (seconds: number) =>
  seconds < 90 ? `${seconds} s` : seconds < 5400 ? `${Math.round(seconds / 60)} min` : `${(seconds / 3600).toFixed(1)} h`;
export const times = (n: number, one: string, many = one + "s") => `${number(n)} ${n === 1 ? one : many}`;
export const when = (at: number, how: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) =>
  new Date(at * 1000).toLocaleString(undefined, how);
export const day = (at: number) => when(at, { weekday: "short", day: "numeric", month: "short" });
export const planName = (a: { plan: string; monthly_limit: number }) =>
  a.plan === "free" ? "Free plan" : a.monthly_limit ? `${number(a.monthly_limit)} commands a month` : "Custom plan";
export const initials = (name: string) => (name.trim().split(/\s+/).map((w) => w[0]).slice(0, 2).join("") || "?").toUpperCase();
export const tz = () => -new Date().getTimezoneOffset();

/** "▲ 3 points, better" for two success rates, or "▲ 12%" for two counts. */
export function change(now: number | null, before: number | null | undefined, unit: "points" | "%", betterUp: boolean | null) {
  if (now === null || before === null || before === undefined || (unit === "%" && !before)) return "";
  const d = Math.round((unit === "%" ? now / before - 1 : now - before) * 100);
  if (!d) return "No change";
  const judged = betterUp === null ? "" : (d > 0) === betterUp ? ", better" : ", worse";
  return `${d > 0 ? "▲" : "▼"} ${unit === "%" ? `${Math.abs(d)}%` : times(Math.abs(d), "point")}${judged}`;
}
