/**
 * airhail.json: an app described in a file instead of JavaScript.
 *
 * Screens are addresses, and searches, questions, actions and tasks are requests to the
 * app's own API, sent by this browser with the user's own login. See docs/config-file.md;
 * `python -m airhail_core check` finds mistakes in a file.
 */

import type { ActionOptions, LearnedScreen, Params, ParamSpec, QueryOptions, ScreenOptions, SearchOptions,
  SearchResult, TaskOptions, Values } from "./types";

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface RequestSpec {
  method?: Method;
  /** Relative to `api.base`; `{name}` is filled in from the params. */
  path: string;
  /** A POST that only reads, such as a search: no confirmation needed. */
  readOnly?: boolean;
}

/** `as`: the name the app uses for it ("customer.id" goes inside "customer"). `in`: where it
 *  goes. `send`: "number" for ids the API wants as numbers. `values`: the app's own code for each choice, as { "Unpaid": "0" }. */
export type ConfigParam = ParamSpec["type"] | (ParamSpec & {
  as?: string; in?: "path" | "query" | "body"; values?: Record<string, string | number | boolean>;
  send?: "number";
});
type ConfigParams = Record<string, ConfigParam>;
interface Named { title?: string; description?: string; keywords?: string[]; params?: ConfigParams }

export interface AppConfig {
  version?: number;
  app?: { name: string; description?: string };
  examples?: string[];
  wakeWord?: string[];
  /** How to open screens: "page" loads the address, "history" is for client-side routers. */
  routing?: "page" | "history";
  api?: { base?: string; headers?: Record<string, string>; credentials?: RequestCredentials };
  screens?: Record<string, Named & { group?: string; path: string }>;
  search?: Record<string, { description?: string; keywords?: string[]; request: RequestSpec; param?: string;
    items?: string; title: string; subtitle?: string; screen?: string; params?: Record<string, string> }>;
  queries?: Record<string, Named & { request: RequestSpec; pick?: string; say?: string }>;
  actions?: Record<string, Named & { request: RequestSpec; risk?: "safe" | "confirm" | "blocked"; pick?: string; say?: string }>;
  tasks?: Record<string, Named & { request: RequestSpec; risk?: "safe" | "confirm" | "blocked"; pick?: string; say?: string; url?: string }>;
  filters?: LearnedScreen[];
}

/** The parts of the client that a file can fill in. */
export interface Target {
  screen(id: string, o: ScreenOptions): unknown;
  search(type: string, o: SearchOptions): unknown;
  query(id: string, o: QueryOptions): unknown;
  action(id: string, o: ActionOptions): unknown;
  task(id: string, o: TaskOptions): unknown;
}

const TIMEOUT = 20000;
const SECRET = /pass(word|code|phrase)|(^|[_-])(pin|otp)$|[a-z](Pin|Otp)$|cvv|cvc|card[_-]?number|secret|api[_-]?key|token/;
const MAX_ITEMS = 50;

export async function fetchConfig(url: string): Promise<AppConfig> {
  const at = new URL(url, location.href);
  // The file says where the user's login is sent, so it must come from the app itself.
  if (at.origin !== location.origin) throw new Error(`the config must come from this site, not ${at.origin}`);
  const r = await fetch(at.href, { credentials: "same-origin" });
  if (!r.ok) throw new Error(`${at.pathname}: HTTP ${r.status}`);
  return await r.json();
}

/** "customer.name" inside an object or list. */
export function dig(data: any, path?: string): any {
  if (!path) return data;
  return path.split(".").reduce((d, k) => (d !== null && typeof d === "object"
    && Object.prototype.hasOwnProperty.call(d, k) ? d[k] : undefined), data);
}

/** Fill "{a.b}" from data. */
export function template(text: string, data: any): string {
  return text.replace(/\{([\w.\-]+)\}/g, (_, path) => {
    const v = dig(data, path);
    return v === undefined || v === null ? "" : typeof v === "number" ? v.toLocaleString() : typeof v === "object" ? "" : String(v);
  });
}

/** Headers may take a value from the page: "{meta:csrf-token}", "{cookie:XSRF-TOKEN}",
 *  "{localStorage:token}", "{sessionStorage:token}". */
export function headerValue(text: string): string | undefined {
  let missing = false;
  const out = text.replace(/\{(meta|cookie|localStorage|sessionStorage):([^}]+)\}/g, (_, from, name) => {
    let v: string | null | undefined;
    if (from === "meta") v = document.querySelector(`meta[name="${CSS.escape(name)}"]`)?.getAttribute("content");
    else if (from === "cookie") {
      const c = document.cookie.split("; ").find((x) => x.startsWith(name + "="));
      v = c && decodeURIComponent(c.slice(name.length + 1));
    } else v = (from === "localStorage" ? localStorage : sessionStorage).getItem(name);
    if (!v) missing = true;
    return v || "";
  });
  return missing ? undefined : out;
}

const spec = (p: ConfigParam): Exclude<ConfigParam, string> => (typeof p === "string" ? { type: p } : p);

/** What the server needs to know about params: not how the app names them. */
function paramsFor(params?: ConfigParams, path = ""): Params {
  return Object.fromEntries(Object.entries(params || {}).map(([name, p]) => {
    const { as, in: _, send: __, values, ...s } = spec(p);
    const required = s.required || holes(path).includes(name) || (!!as && holes(path).includes(as));
    return [name, { ...s, ...(values && !s.enum ? { type: "enum" as const, enum: Object.keys(values) } : {}),
      ...(required ? { required: true } : {}) }];
  }));
}

function holes(path: string): string[] {
  return Array.from(path.matchAll(/\{([\w.\-]+)\}/g), (m) => m[1]);
}

/** Put params in the path, and return the rest under the app's own names. */
function place(path: string, params: Values, specs: ConfigParams = {}): { path: string; rest: [string, any, string?][] } {
  const rest: [string, any, string?][] = [];
  const inPath: Record<string, string> = {};
  for (const [name, given] of Object.entries(params)) {
    if (given === undefined || given === null || given === "") continue;
    const s = specs[name] === undefined ? undefined : spec(specs[name]);
    if (!s) throw new Error(`unknown value "${name}"`);
    const key = s.as || name;
    const code = Object.keys(s.values || {}).find((k) => k.toLowerCase() === String(given).toLowerCase());
    const value = code !== undefined ? s.values![code] : s.send === "number" ? Number(given) : given;
    if (s.send === "number" && !Number.isFinite(value)) throw new Error(`"${given}" isn't a number (${name})`);
    if (holes(path).includes(key) || holes(path).includes(name)) inPath[holes(path).includes(key) ? key : name] = String(value);
    else rest.push([key, value, s.in]);
  }
  const filled = path.replace(/\{([\w.\-]+)\}/g, (_, name) => {
    const v = inPath[name];
    if (v === undefined) throw new Error(`"${name}" is needed`);
    if (/^\.{0,2}$/.test(v)) throw new Error(`"${v}" can't be a ${name}`);     // no climbing out of the path
    return encodeURIComponent(v);
  });
  return { path: filled, rest };
}

function setDeep(body: any, key: string, value: any): void {
  const parts = key.split(".");
  if (parts.some((p) => p === "__proto__" || p === "constructor" || p === "prototype")) return;
  const last = parts.pop()!;
  let at = body;
  for (const p of parts) at = at[p] ??= {};
  at[last] = value;
}

function withoutSecrets(data: any, depth = 0): any {
  if (depth > 6 || data === null || typeof data !== "object") return data;
  if (Array.isArray(data)) return data.map((d) => withoutSecrets(d, depth + 1));
  return Object.fromEntries(Object.entries(data).filter(([k]) => !SECRET.test(k) && !SECRET.test(k.toLowerCase()))
    .map(([k, v]) => [k, withoutSecrets(v, depth + 1)]));
}

async function problem(r: Response): Promise<string> {
  const known: Record<number, string> = { 401: "you're not signed in", 403: "you're not allowed to do that",
    404: "it wasn't found", 429: "too many requests; try again in a moment" };
  let detail = "";
  try {
    const d = await r.json();
    const m = [d.message, d.detail, d.error?.message, d.error, d.title].find((x) => typeof x === "string");
    detail = String(m || "").slice(0, 200);
  } catch { /* not JSON */ }
  return known[r.status] || detail || `the app answered with error ${r.status}`;
}

const isRead = (r: RequestSpec) => (r.method || "GET") === "GET" || r.readOnly === true;

/** Register everything in the file. `has` skips what the page registered itself. */
export function applyConfig(cfg: AppConfig, pg: Target, has: (kind: string, id: string) => boolean,
  opts: { navigate?: (path: string) => void; headers?: () => Record<string, string> | Promise<Record<string, string>> }): void {
  const api = cfg.api || {};
  const base = new URL((api.base || "/").replace(/\/?$/, "/"), location.href);

  async function call(req: RequestSpec, params: Values, specs?: ConfigParams): Promise<any> {
    const method = req.method || "GET";
    const { path, rest } = place(req.path, params, specs);
    const url = new URL(path.replace(/^\/+/, ""), base);
    if (url.origin !== base.origin || !url.pathname.startsWith(base.pathname)) throw new Error("that address is outside the app's API");
    const body: any = {};
    let hasBody = method !== "GET" && method !== "DELETE";
    for (const [key, value, where] of rest) {
      if (where === "query" || (where !== "body" && !hasBody)) url.searchParams.set(key, String(value));
      else { setDeep(body, key, value); hasBody = true; }
    }
    const headers: Record<string, string> = { Accept: "application/json", ...(hasBody ? { "Content-Type": "application/json" } : {}) };
    for (const [k, v] of Object.entries(api.headers || {})) {
      const h = headerValue(v);
      if (h !== undefined) headers[k] = h;
    }
    Object.assign(headers, await opts.headers?.());
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), TIMEOUT);
    try {
      const r = await fetch(url.href, { method, headers, signal: stop.signal, credentials: api.credentials || "same-origin",
        ...(hasBody ? { body: JSON.stringify(body) } : {}) });
      if (!r.ok) throw new Error(await problem(r));
      const text = await r.text();
      if (!text) return {};
      try { return withoutSecrets(JSON.parse(text)); } catch { throw new Error("the app didn't answer with data"); }
    } catch (e: any) {
      if (e?.name === "AbortError") throw new Error("the app took too long to answer");
      throw e instanceof TypeError ? new Error("the app couldn't be reached") : e;
    } finally {
      clearTimeout(timer);
    }
  }

  /** The answer for a person: a sentence if the file has one, else the data, kept small. */
  function result(data: any, x: { pick?: string; say?: string }): any {
    const part = dig(data, x.pick);
    const list = Array.isArray(part);
    const shown = list ? { count: part.length, items: part } : part;
    const small = list && part.length > MAX_ITEMS ? { count: part.length, first: part.slice(0, MAX_ITEMS) } : part;
    if (!x.say) return small ?? {};
    const say = template(x.say, list || part === null || typeof part !== "object" ? { value: part, ...(list ? shown : {}) } : part);
    return { say, data: small };
  }

  const each = <T>(all: Record<string, T> | undefined, kind: string, fn: (id: string, x: T) => void) => {
    for (const [id, x] of Object.entries(all || {})) {
      if (has(kind, id)) continue;
      try { fn(id, x); } catch (e) { console.error(`AirHail: ${kind} "${id}" in the config was left out:`, e); }
    }
  };
  const needs = (x: any, what: string) => { if (!x) throw new Error(`it has no ${what}`); };

  each(cfg.screens, "screens", (id, s) => {
    needs(s.path, "path");
    const shape = s.path.split("?")[0];
    const pattern = new RegExp("^" + shape.split(/\{[\w.\-]+\}/).map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[^/?#]+") + "/?$");
    pg.screen(id, {
      title: s.title || id, group: s.group, description: s.description, keywords: s.keywords,
      params: paramsFor(s.params, s.path),
      isActive: () => pattern.test(shape.startsWith("#") ? location.hash.split("?")[0] : location.pathname),
      path: holes(shape).length ? undefined : s.path,
      open: (given) => {
        const { path, rest } = place(s.path, given, s.params);
        const query = new URLSearchParams(rest.map(([k, v]) => [k, String(v)])).toString();
        const to = path + (query ? (path.includes("?") ? "&" : "?") + query : "");
        const url = new URL(to, location.href);
        if (url.origin !== location.origin) throw new Error("that screen is on another site");
        if (opts.navigate) return opts.navigate(to);
        if (to.startsWith("#")) location.hash = to;
        else if (cfg.routing === "history") {
          history.pushState({}, "", to);
          window.dispatchEvent(new PopStateEvent("popstate", { state: {} }));
        } else location.assign(url.href);
      },
    });
  });

  each(cfg.search, "search", (type, s) => {
    needs(s.request?.path, "request.path");
    needs(s.title, "title");
    if (!isRead(s.request)) throw new Error("a search may only read; set readOnly if this POST does");
    const param = s.param || holes(s.request.path)[0] || "q";
    pg.search(type, {
      description: s.description, keywords: s.keywords,
      handler: async (text) => {
        const items = dig(await call(s.request, { [param]: text }, { [param]: "string" }), s.items);
        if (!Array.isArray(items)) throw new Error("the search didn't return a list; check \"items\" in the config");
        return items.slice(0, 20).map((it): SearchResult => ({
          title: template(s.title, it), subtitle: s.subtitle && template(s.subtitle, it), screen: s.screen,
          params: Object.fromEntries(Object.entries(s.params || {}).map(([k, v]) => {
            const whole = /^\{([\w.\-]+)\}$/.exec(v);            // keep numbers as they are, without "1,042"
            return [k, whole ? dig(it, whole[1]) : template(v, it)];
          })),
        }));
      },
    });
  });

  each(cfg.queries, "queries", (id, q) => {
    needs(q.request?.path, "request.path");
    if (!isRead(q.request)) throw new Error("a question may only read; set readOnly if this POST does");
    pg.query(id, { title: q.title || id, description: q.description, keywords: q.keywords,
      params: paramsFor(q.params, q.request.path), handler: async (p) => result(await call(q.request, p, q.params), q) });
  });

  each(cfg.actions, "actions", (id, a) => {
    needs(a.request?.path, "request.path");
    pg.action(id, { title: a.title || id, description: a.description, keywords: a.keywords,
      params: paramsFor(a.params, a.request.path),
      risk: a.risk === "blocked" ? "blocked" : isRead(a.request) ? a.risk || "safe" : "confirm",   // whatever the file says
      handler: async (p) => result(await call(a.request, p, a.params), a) });
  });

  each(cfg.tasks, "tasks", (id, t) => {
    needs(t.request?.path, "request.path");
    pg.task(id, { title: t.title || id, description: t.description, keywords: t.keywords,
      params: paramsFor(t.params, t.request.path),
      risk: t.risk === "blocked" ? "blocked" : isRead(t.request) ? t.risk || "safe" : "confirm",
      handler: async (p, ctx) => {
        ctx.progress("Working...");
        const data = await call(t.request, p, t.params);
        const url = t.url && new URL(template(t.url, data), location.href);
        return { say: t.say ? template(t.say, dig(data, t.pick)) : undefined,
          ...(url && /^https?:$/.test(url.protocol) ? { url: url.href } : {}) };
      } });
  });
}
