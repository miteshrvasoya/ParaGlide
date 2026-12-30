/**
 * Looks at the screen the person is on and describes its structure, never its data: the fields
 * and buttons (names, kinds, how to find them again), the columns of tables, the menu path.
 * No field values, no table rows, no text of the page. The server checks again.
 */
import { byRef, clean, isSecret } from "../../../sdk/web/src/dom";
import { DEFAULT_SELECTOR, discoverScreens } from "../../../sdk/web/src/discover";
import { pathKey } from "../../../sdk/web/src/learn";
import { readContext } from "../../../sdk/web/src/read";

const ROLES: Record<string, string> = { BUTTON: "button", A: "link", SELECT: "combobox", TEXTAREA: "textbox" };
const KIND: Record<string, string> = { select: "choice", choice: "choice", radio: "radio", checkbox: "checkbox", switch: "checkbox",
  search: "search", text: "text", textarea: "textarea", number: "number", date: "date", email: "email", tel: "tel" };

export function roleOf(el: HTMLElement): string {
  const explicit = el.getAttribute("role");
  if (explicit) return explicit;
  if (el.tagName === "INPUT") {
    const t = (el as HTMLInputElement).type;
    return t === "checkbox" ? "checkbox" : t === "radio" ? "radio" : t === "search" ? "searchbox" : t === "number" ? "spinbutton" : "textbox";
  }
  return ROLES[el.tagName] || "";
}

function locators(el: HTMLElement, label: string): any[] {
  const out: any[] = [];
  const role = roleOf(el);
  if (role) out.push({ by: "role", role, name: label });
  if (label) out.push({ by: "label", value: label });
  for (const attr of ["data-testid", "data-test", "name", "aria-label", "placeholder", "id"]) {
    const v = el.getAttribute(attr);
    if (v) out.push({ by: "attr", attr, value: clean(v, 80) });
  }
  return out;
}

/** The address without any value in it: "/orders?status=open" -> "/orders?status=". */
export function plainUrl(): string {
  const q = [...new URLSearchParams(location.search).keys()].map((k) => `${encodeURIComponent(k)}=`).join("&");
  return location.pathname + (q ? "?" + q : "") + (/^#!?\//.test(location.hash) ? location.hash.split("?")[0] : "");
}

/** A link to a person, a post or a record: its words are data. */
function leadsToData(el: HTMLElement): boolean {
  const href = el.getAttribute("href");
  return !!href && /\/(in|u|user|users|profile|people|members?|company|posts?|status)\/[^/?#]|\d{4,}/i.test(href);
}

export function observe(): any | undefined {
  if (!document.body) return undefined;
  const ctx = readContext();
  if (ctx.dialog) return undefined;                                   // a dialog is not a screen of its own
  const elements: any[] = [];
  for (const f of ctx.fields || []) {
    const el = byRef(f.ref);
    if (!el || f.at || f.row || !f.label || isSecret(el, f.label)) continue;
    elements.push({ kind: "field", label: f.label, type: KIND[f.type] || "other", options: f.options, role: roleOf(el),
      required: el.hasAttribute("required") || el.getAttribute("aria-required") === "true", locators: locators(el, f.label) });
  }
  // Buttons on cards: one that every card has ("Like") is something the screen does. A button or
  // link that only one card has is about what is on that card, and is left out.
  const cards = new Map<string, Set<string>>();
  for (const b of ctx.buttons || []) if (b.row && !b.at) cards.set(b.label, (cards.get(b.label) || new Set()).add(b.row));
  const taken = new Set<string>();
  for (const b of ctx.buttons || []) {
    const el = byRef(b.ref);
    if (!el || b.at || !b.label || taken.has(b.label) || leadsToData(el)) continue;
    if (b.row && b.row !== b.label && (b.kind === "link" || cards.get(b.label)!.size < 2)) continue;
    taken.add(b.label);
    elements.push({ kind: "button", label: b.label, role: roleOf(el), locators: locators(el, b.label) });
  }
  const here = pathKey(location.href);
  // Every screen the menus and the header lead to, so it can be opened before it was ever visited.
  const screens = discoverScreens(`${DEFAULT_SELECTOR}, header a[href]`);
  const menu = screens.find((s) => { try { return pathKey(new URL(s.href, location.href).href) === here; } catch { return false; } });
  const leads = screens.filter((s) => s !== menu).slice(0, 40).map((s) => {
    const u = new URL(s.href, location.href);
    return { url: u.pathname + (/^#!?\//.test(u.hash) ? u.hash.split("?")[0] : ""), title: s.title, group: s.group };
  });
  const title = menu?.title || clean(ctx.title || document.title, 80);
  const tables = (ctx.tables || []).map((t) => ({ columns: t.columns }));
  return { v: 1, host: location.hostname, url: plainUrl(), title,
    kind: tables.length ? "list" : (ctx.fields || []).length > 3 ? "form" : "other",
    nav_path: menu ? [menu.group, menu.title].filter(Boolean) : title ? [title] : [], elements, tables, menu: leads };
}

/** A short fingerprint, so a screen that hasn't changed isn't sent again. */
export function fingerprint(o: any): string {
  const parts = [o.url.split("?")[0], ...o.elements.map((e: any) => `${e.kind}|${e.label}|${e.type || ""}`).sort(),
    ...o.tables.flatMap((t: any) => t.columns), ...(o.menu || []).map((m: any) => m.title)];
  let h = 5381;
  for (const c of parts.join("\n")) h = ((h << 5) + h + c.charCodeAt(0)) | 0;
  return String(h >>> 0);
}
