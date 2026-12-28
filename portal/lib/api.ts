// Everything the portal knows comes from the Python voice server's /portal/api.

export const API = "/portal/api";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(API + path, {
      method,
      credentials: "same-origin",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Can't reach the AirHail server.");
  }
  if (!r.ok) {
    let detail = "That didn't work. Please try again.";
    try {
      const d = (await r.json()).detail;
      if (typeof d === "string" && d) detail = d;
      else if (Array.isArray(d) && d[0]?.msg) detail = `${d[0].loc?.at(-1) ?? "Request"}: ${d[0].msg}`;   // which field
    } catch { /* not JSON */ }
    throw new ApiError(r.status, r.status === 429 ? "Too many tries. Wait a minute and try again." : detail);
  }
  return r.json() as Promise<T>;
}

// -- shapes ---------------------------------------------------------------------------------

export interface Check { id: string; state: "ok" | "todo" | "wrong"; title: string; detail: string }
export interface Change { at: number; action: string; key: string; note: string }

export type Kind = "business" | "personal";
/** Each kind of account has its own dashboard. */
export const home = (kind: Kind) => (kind === "personal" ? "/me/" : "/");

export interface Described { at: number; origin: string; screens: number; queries: number; actions: number; tasks: number; searches: number; names: number }

export interface AppInfo {
  kind: Kind;
  integration: { last_connected: number | null; described: Described | null };
  key: string;
  name: string;
  origins: string[];
  signed: boolean;
  paused: boolean;
  disabled: boolean;
  monthly_limit: number;
  email: string;
  owner: string;
  plan: string;
  used_this_month: number | null;
  created: number | null;
  changed: number | null;
  editable: boolean;
  server: string;
  checks: Check[];
  changes: Change[];
  commands_per_minute: number;
  connections_per_user: number;
  keeps: { on: boolean; days: number; text: boolean; text_days: number; unmet?: boolean };
}

export interface Bucket { at: number; worked: number; failed: number; cancelled: number; people: number }
export interface Totals {
  commands: number; worked: number; failed: number; cancelled: number; rate: number | null;
  typical_ms: number | null; slow_ms: number | null; people: number; voice: number;
  unheard?: number; words_only?: number; nothing_found?: number;
}
export interface Outcomes { worked: number; failed: number; cancelled: number }
export type InputTotals = Pick<Totals, "commands" | "worked" | "failed" | "cancelled" | "rate" | "typical_ms">;
export interface Summary {
  key: string; signed: boolean; on: boolean; days: number; step: number; sample: boolean; keep_days: number;
  keeps_text: boolean; text_days: number; first: number | null; monthly_limit: number;
  totals: Totals; before: Totals | null; buckets: Bucket[];
  speed: { path: string; count: number; typical_ms: number | null; slow_ms: number | null }[];
  reasons: { result: string; reason: string; count: number }[];
  used: { kind: string; target: string; count: number; worked: number; failed: number; cancelled: number }[];
  recent: { at: number; reason: string; voice: number; kind: string; target: string; text: string | null }[];
  input: { voice: InputTotals; typed: InputTotals };
  hours: Outcomes[];                 // 24, by the viewer's own clock
  weekdays: Outcomes[];              // 7, Monday first
  failing: { kind: string; target: string; failed: number; count: number }[];
  saved: { seconds: number; commands: number; by_hand: Record<string, number> };
  wrong: number;                     // replies the person said were not what they meant
  often: { label: string; people: number }[];
  returning: number; active_days: number;
}

export interface PublicConfig {
  email?: boolean; signup: boolean; free_limit: number; may_skip_tokens: boolean; kinds?: Kind[] }
export interface MadeAccount { key: string; name: string; secret: string; signed: boolean; free_limit: number; kind: Kind }

/** "app.acme.com" → "https://app.acme.com"; a pasted address with a path keeps just the site. */
export function toOrigin(text: string): string {
  const t = text.trim();
  if (!t) return "";
  const full = /^[a-z][a-z0-9+.-]*:\/\//i.test(t) ? t : `${/^(localhost|127\.0\.0\.1)(:|\/|$)/.test(t) ? "http" : "https"}://${t}`;
  try { return new URL(full).origin; } catch { return t; }
}
