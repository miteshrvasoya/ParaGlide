/**
 * Carries out what was learned about a site: go to a screen, set its filters, press a button, on a
 * site that has no AirHail in it. Cautious on purpose: it acts only when exactly one element fits,
 * a button must still have the same name, and filters pass the same check as anywhere else.
 */
import { byRef, flash, isSecret, settle, visible } from "../../../sdk/web/src/dom";
import { press } from "../../../sdk/web/src/act";
import { applyFilters, findFilters, pathKey } from "../../../sdk/web/src/learn";
import { readContext } from "../../../sdk/web/src/read";
import type { Host, HostResult } from "../../../sdk/web/src/types";
import { roleOf } from "./capture";

interface Item { element: number; label: string; type: string; locators: any[] }
interface Target { route: string; title: string; fields?: Record<string, Item>; button?: Item; risk?: string }
interface Job { target: Target; params: Record<string, any>; press: boolean; confirm: boolean; until: number; moves: number }

const RISKY = /log-?out|sign-?out|delete|remove|destroy|cancel|approve|reject|pay|checkout|unsubscribe/i;
const norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, " ").trim();

/** The same shape the server keeps routes in: ids become {id}, values are left out. */
export function routeOf(href: string): string {
  const u = new URL(href, location.href);
  const segment = (s: string) => (/^\d+$|^[0-9a-f]{8,}$|^[0-9a-f-]{36}$/i.test(s) || (s.length >= 10 && /\d/.test(s) && /[a-z]/i.test(s)) ? "{id}" : s);
  const path = (p: string) => "/" + p.split("/").filter(Boolean).map(segment).join("/");
  return path(u.pathname) + (/^#!?\//.test(u.hash) ? "#" + path(u.hash.replace(/^#!?/, "").split("?")[0]) : "");
}

/** The one element the locators point at, and which of them said so. */
function find(item: Item, kind: "fields" | "buttons", used: any[]): { el: HTMLElement; label: string } | undefined {
  const pool = ((readContext() as any)[kind] || [])
    .filter((x: any) => !x.at && !x.row)
    .map((x: any) => ({ el: byRef(x.ref), label: String(x.label || "") }))
    .filter((x: any) => x.el && visible(x.el) && !isSecret(x.el, x.label)) as { el: HTMLElement; label: string }[];
  const named = (x: { label: string }) => norm(x.label) === norm(item.label);
  for (const locator of item.locators) {
    const hits = pool.filter((x) =>
      locator.by === "role" ? roleOf(x.el) === locator.role && named(x)
        : locator.by === "attr" ? x.el.getAttribute(locator.attr) === locator.value
          : norm(x.label) === norm(locator.value || ""));
    // A renamed button may do something else now, whatever its id says.
    const ok = hits.length === 1 && (kind === "fields" || named(hits[0]));
    used.push({ element: item.element, locator, ok });
    if (ok) { used.push({ element: item.element, found: true }); return hits[0]; }
  }
  const same = pool.filter(named);
  // One of these on every card ("Like"): not gone from the site, only not one button.
  if (!same.length && ((readContext() as any)[kind] || []).some((x: any) => x.row && named(x))) return undefined;
  used.push({ element: item.element, [same.length === 1 ? "found" : "missing"]: true });
  return same.length === 1 ? same[0] : undefined;
}

/** Start going to the target's screen. False: there is no safe way there from here. */
function go(target: Target): boolean {
  const link = Array.from(document.querySelectorAll<HTMLAnchorElement>("a[href]")).find((a) => {
    try { return new URL(a.href).origin === location.origin && routeOf(a.href) === target.route && visible(a); } catch { return false; }
  });
  if (link) { link.click(); return true; }
  const r = target.route;
  if (!r.startsWith("/") || r.startsWith("//") || r.includes("{id}") || RISKY.test(r)) return false;
  location.assign(new URL(r, location.origin).href);
  return true;
}

export function runner(host: Pick<Host, "keep" | "recall">) {
  const keep = (job?: Job) => host.keep("job", job ? JSON.stringify(job) : undefined, false);

  async function carryOn(job: Job, ask: (q: string) => Promise<boolean>): Promise<HostResult> {
    const { target } = job;
    const used: any[] = [];
    const fail = (error: string): HostResult => { keep(); return { ok: false, error, used }; };
    if (routeOf(location.href) !== target.route) {
      if (++job.moves > 2) return fail(`"${target.title}" didn't open`);
      keep(job);                                      // the page may be replaced now
      const lost = () => used.push({ screen: target.title, missing: true });
      if (!go(target)) { lost(); return fail(`I can't find the way to "${target.title}" from here`); }
      for (let i = 0; i < 100 && routeOf(location.href) !== target.route; i++) await new Promise((r) => setTimeout(r, 100));
      if (routeOf(location.href) !== target.route) { lost(); return fail(`"${target.title}" didn't open`); }
    }
    used.push({ screen: target.title, found: true });
    keep();                                           // done once, whatever happens next
    await settle(150, 4000);

    const wanted = Object.entries(job.params);
    if (wanted.length) {
      const filters: any[] = [], values: Record<string, any> = {};
      for (const [param, value] of wanted) {
        const item = target.fields?.[param];
        const found = item && find(item, "fields", used);
        if (!found) return fail(`I couldn't find "${item?.label || param}" on this screen`);
        const current = findFilters().found.find((x) => x.el === found.el)?.filter;
        if (!current) return fail(`"${found.label}" isn't a filter; it has to be filled in on the screen`);
        filters.push({ ...current, param });
        values[param] = value;
      }
      try {
        await applyFilters({ path: pathKey(location.href), title: target.title, filters }, values, new Map());
      } catch (e: any) {
        return fail(String(e?.message || e));
      }
    }

    if (job.press && target.button) {
      let found = find(target.button, "buttons", used);
      if (!found) return fail(`I couldn't find the "${target.button.label}" button`);
      if (job.confirm || target.risk !== "safe") {
        if (!(await ask(`Press "${found.label}"?`))) return { ok: false, declined: true, error: "the user said no", used };
        found = find(target.button, "buttons", []);
        if (!found) return fail("it went away before it could be pressed");
      }
      await flash(found.el, 300);
      press(found.el);
    }
    return { ok: true, used };
  }

  return async (call: any, ask: (q: string) => Promise<boolean>): Promise<HostResult | undefined> => {
    if (call.tool === "look") {                        // a new page: is something still to be done here?
      let job: Job | undefined;
      try { job = JSON.parse(host.recall("job", false) || "null") || undefined; } catch { /* damaged */ }
      if (!job || job.until < Date.now()) { keep(); return undefined; }
      return carryOn(job, ask);
    }
    keep();
    if (!call.target) return undefined;
    return carryOn({ target: call.target, params: call.args?.params || {}, press: call.tool === "action",
      confirm: !!call.confirm, until: Date.now() + 150000, moves: 0 }, ask);
  };
}
