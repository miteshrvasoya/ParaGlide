/**
 * Learning a screen's filters by looking at it, so "only blocked tasks" works at once.
 *
 * A field counts as a filter only with evidence: it is in a form that looks things up, or it
 * stands above a table it clearly belongs to. Anything that might change data (edit fields,
 * bulk actions, settings) is left to the language model, which asks first. The same check
 * runs again right before a filter is used.
 */

import { byRef, clean, labelOf, settle } from "./dom";
import { fill, press, seenOptions } from "./act";
import { readContext, ScreenContext } from "./read";
import type { LearnedFilter, LearnedScreen, ParamSpec, Values } from "./types";

const TYPES = /^(select|choice|radio|checkbox|search|text|date|number)$/;
const LOOK = /\b(search|find|filters?|show|go)\b/i;
const CHANGING = /\b(add|save|create|submit|update|send|post|delete|remove|book|approve|reject|assign|pay|invite|upload|import)\b/i;
const NOT_A_FILTER = /\b(actions?|assign|move|change|set|bulk|export|sort|order by|per page|page size|rows|language|theme|write|notes?|comments?|message|reply|new)\b/i;
const EMPTY = /^(|-+|any( .*)?|all( .*)?|none|select.*|choose.*|everything|everyone)$/i;
const MAX_OPTIONS = 30;

interface Found { filter: LearnedFilter; el: HTMLElement; value: string }

/** What tells one screen from another: the path, or the route after "#". */
export function pathKey(href: string): string {
  const u = new URL(href, location.href);
  const path = u.pathname.replace(/\/(index\.\w+)?$/, "") || "/";
  return /^#!?\//.test(u.hash) ? path + u.hash.split("?")[0].replace(/\/$/, "") : path;
}

function id(label: string): string {
  const words = label.toLowerCase().replace(/\b(show|only|include|by|a|an|the)\b/g, " ")
    .replace(/[^a-z0-9]+/g, " ").trim().split(" ").filter(Boolean);
  const s = words.map((w, i) => (i ? w[0].toUpperCase() + w.slice(1) : w)).join("");
  return /^[a-z]/.test(s) ? s.slice(0, 40) : "";
}

/** The buttons that belong with a field: the closest box around it that has any. */
function buttonsNear(el: HTMLElement, table?: Element): HTMLElement[] {
  for (let box = el.parentElement; box && !(table && box.contains(table)); box = box.parentElement) {
    const all = Array.from(box.querySelectorAll<HTMLElement>("button, input[type=submit], input[type=button], [role=button]"))
      .filter((b) => b !== el && !b.contains(el) && b.getAttribute("aria-haspopup") !== "listbox");
    if (all.length) return all;
  }
  return [];
}

/** The filters on the screen now, with the button that applies them if there is one. */
export function findFilters(ctx: ScreenContext = readContext()): { found: Found[]; button?: HTMLElement } {
  const found: Found[] = [];
  let button: HTMLElement | undefined;
  if (ctx.dialog) return { found };
  const table = Array.from(document.querySelectorAll("table, [role=table], [role=grid]"))
    .find((t) => t.querySelector("th, [role=columnheader]"));
  const columns = new Set((ctx.tables || []).flatMap((t) => t.columns).map((c) => c.toLowerCase()).filter(Boolean));
  const cells = new Set((ctx.tables || []).flatMap((t) => t.rows.flat()).map((c) => c.toLowerCase()));

  for (const f of ctx.fields || []) {
    const el = byRef(f.ref);
    if (!el || el.ownerDocument !== document || f.at || !TYPES.test(f.type) || f.value === undefined || !f.label) continue;
    if (el.closest("nav, aside, header, footer, [role=navigation], [role=banner]") || NOT_A_FILTER.test(f.label)) continue;
    const options = f.options?.length ? f.options : seenOptions.get(el);
    if (options?.some((o) => CHANGING.test(o))) continue;

    const form = (el as HTMLInputElement).form;
    let near: HTMLElement[];
    if (form) {
      near = Array.from(form.querySelectorAll<HTMLElement>("button:not([type=button]):not([type=reset]), input[type=submit]"));
      const method = (form.getAttribute("method") || "").toLowerCase();
      if (method === "post" || near.some((b) => CHANGING.test(labelOf(b)))) continue;
      if (method !== "get" && !form.closest("[role=search], search") && !near.some((b) => LOOK.test(labelOf(b)))) continue;
      near = near.slice(0, 1);
    } else {
      if (!table || !(el.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING)) continue;
      near = buttonsNear(el, table);
      if (near.some((b) => CHANGING.test(labelOf(b)))) continue;
      near = near.filter((b) => LOOK.test(labelOf(b)));
      const known = columns.has(f.label.toLowerCase()) || !!options?.some((o) => EMPTY.test(o) || cells.has(o.toLowerCase()));
      if (/^(select|choice|radio)$/.test(f.type) ? !known
        : f.type === "checkbox" ? !/\b(only|show|include)\b/i.test(f.label)
        : f.type !== "search" && (!!f.value || !(known || LOOK.test(f.label) || f.type === "date"))) continue;
    }
    button = button || near[0];
    found.push({ el, value: f.value, filter: describe(f.label, f.type, options) });
  }

  // "From" and "To" together make a period; alone, "Due by" means more than a day.
  const ends = (re: RegExp) => found.filter((x) => x.filter.type === "date" && re.test(x.filter.label));
  const from = ends(/\b(from|start|since|after)\b/i);
  const to = ends(/\b(to|end|until|till)\b/i).filter((x) => !from.includes(x));
  const pair = from.length === 1 && to.length === 1;
  if (pair) { from[0].filter.param = "from"; to[0].filter.param = "to"; }
  for (const x of found) {
    if (x.filter.type === "date" && !(pair && (x === from[0] || x === to[0]))
      && /\b(from|start|since|after|to|end|until|till|by|before)\b/i.test(x.filter.label)) x.filter.match = "model";
  }
  const used = new Set<string>();
  found.forEach((x, i) => {
    let p = x.filter.param || `filter${i + 1}`;
    while (used.has(p)) p += "2";
    used.add(p);
    x.filter.param = p;
  });
  return { found, button };
}

function describe(label: string, field: string, options?: string[]): LearnedFilter {
  const f: LearnedFilter = { param: id(label), label, field, type: "string" };
  const values = (options || []).filter((o) => !EMPTY.test(o) && o.length <= 40);
  if (values.length && values.length <= MAX_OPTIONS && field !== "checkbox") {
    f.type = "enum";
    f.enum = values;
  } else if (/^(select|choice|radio)$/.test(field)) f.match = "model";      // its choices aren't known yet
  else if (field === "checkbox") {
    f.type = "boolean";
    if (/\b(hide|exclude|without|not)\b/i.test(label)) f.match = "model";
  } else if (field === "date" || field === "number") f.type = field;
  else if (field === "search" || LOOK.test(label)) f.match = "search";      // looks anywhere, not for names
  return f;
}

export function paramsOf(s: LearnedScreen): Record<string, ParamSpec> {
  return Object.fromEntries(s.filters.map((f) => [f.param, {
    type: f.type, ...(f.enum ? { enum: f.enum } : {}), ...(f.match ? { match: f.match } : {}),
    description: f.match === "search" ? `${f.label} (free text search)` : f.label,
  }]));
}

/** Keep the choices of a home-made dropdown that were seen earlier: now it's closed. */
export function merge(old: LearnedScreen | undefined, now: LearnedScreen): LearnedScreen {
  if (!old) return now;
  return { ...now, filters: now.filters.map((f) => {
    const was = old.filters.find((o) => o.label === f.label && o.field === f.field);
    return was?.enum && !f.enum ? { ...f, type: "enum", enum: was.enum, match: undefined } : f;
  }) };
}

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

/** Set the screen's filters to exactly these; the others go back to how the screen opened. */
export async function applyFilters(screen: LearnedScreen, params: Values, initial: Map<string, string>): Promise<void> {
  const wanted = Object.entries(params).map(([k, v]) => {
    const f = screen.filters.find((x) => x.param === k);
    if (!f) throw new Error(`this screen has no filter "${k}"`);
    return { f, value: typeof v === "boolean" ? (v ? "on" : "off") : String(v ?? "") };
  });
  const { found, button } = findFilters();
  for (const w of wanted) {
    if (!found.some((x) => x.filter.label === w.f.label)) throw new Error(`the filter "${w.f.label}" isn't there any more`);
  }
  let last: HTMLElement | undefined;
  for (const x of found) {
    const given = wanted.find((w) => w.f.label === x.filter.label);
    const target = given ? given.value : initial.get(x.filter.label);
    if (target === undefined || same(target, x.value)) continue;
    if (!x.el.isConnected) throw new Error(`the filter "${x.filter.label}" changed while it was being set`);
    await fill(x.el, target);
    await settle(60, 1500, x.el);
    last = x.el;
  }
  if (!last) return;
  if (button?.isConnected) press(button);
  else if ((last as HTMLInputElement).form) (last as HTMLInputElement).form!.requestSubmit();
}

/** What a screen shows about its filters now, to remember. */
export function learnScreen(path: string, title: string): { screen?: LearnedScreen; values: Map<string, string> } {
  const { found } = findFilters();
  return {
    values: new Map(found.map((x) => [x.filter.label, x.value])),
    screen: found.length ? { path, title: clean(title), filters: found.map((x) => x.filter) } : undefined,
  };
}
