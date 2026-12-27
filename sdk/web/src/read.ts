/** Reading the current screen: fields, buttons, tables and text. Never screenshots,
 *  never secrets, never what is hidden. */

import { childrenOf, clean, disabled, findAll, hasSize, isSecret, isSecretName, labelOf, nearby, refFor,
  skipped, styleOf, textOf, visible } from "./dom";

export interface Field {
  ref: string; label: string; type: string; value?: string; options?: string[];
  group?: string; row?: string; at?: [number, number];
}
export interface Button {
  ref: string; label: string; kind?: string; state?: string; row?: string; at?: [number, number];
  /** Pressing it sends a form that isn't a search: ask the person first. */
  changes?: boolean;
}
export interface Table { title?: string; columns: string[]; rows: string[][]; total: number }
export interface ScreenContext {
  screen?: string; title?: string; url?: string; dialog?: string;
  fields?: Field[]; buttons?: Button[]; tables?: Table[]; text?: string;
}

const MAX = { fields: 80, buttons: 120, tables: 5, rows: 30, columns: 12, text: 1500 };
const BUTTON_ROLES = new Set(["button", "tab", "menuitem", "menuitemcheckbox", "menuitemradio", "option", "link"]);
const HARMLESS = /\b(search|find|filters?|apply|go|show|view|refresh|next|previous|reset|clear)\b/i;
const SIDE = "nav, aside, header, footer, [role=navigation], [role=banner], [role=contentinfo], [role=complementary]";

/** What the reader knows about the place it is in. */
interface Place {
  main: boolean; hidden: boolean; inTable: boolean; pointer: boolean; heading: string;
  group?: string; row?: string; at?: [number, number]; columns?: string[]; column?: string;
}

/** The open dialog that blocks the rest of the page, if any. */
function openDialog(): HTMLElement | undefined {
  return findAll("dialog, [role=dialog], [role=alertdialog]").filter((d) => {
    let modal = d.getAttribute("aria-modal") === "true" || d.getAttribute("role") === "alertdialog";
    try { modal = modal || d.matches("dialog:modal"); } catch { /* old browser */ }
    return modal && visible(d);
  }).pop();
}

/** Does sending this form only look something up? */
export function onlyLooks(el: Element): boolean {
  const form = (el as HTMLButtonElement).form;
  if (!form) return true;
  const method = ((el.getAttribute("formmethod") || form.getAttribute("method")) || "").toLowerCase();
  if (method === "post") return false;
  return method === "get" || !!form.closest("[role=search], search") || HARMLESS.test(labelOf(el));
}

export function radiosOf(el: Element): HTMLElement[] {
  if (el.getAttribute("role") === "radiogroup") return findAll("[role=radio], input[type=radio]", el);
  const r = el as HTMLInputElement;
  if (!r.name) return [r];
  return Array.from((r.form || (r.getRootNode() as Document)).querySelectorAll<HTMLInputElement>("input[type=radio]"))
    .filter((x) => x.name === r.name && x.form === r.form);
}

export function isOn(el: Element): boolean {
  return (el as HTMLInputElement).checked ?? el.getAttribute("aria-checked") === "true";
}

export function readContext(screen?: string): ScreenContext {
  const fields: (Field & { main: boolean })[] = [];
  const buttons: (Button & { main: boolean })[] = [];
  const tables: Table[] = [];
  const text: string[] = [];
  const seenRadios = new Set<Element>();
  let textLength = 0;
  const dialog = openDialog();
  const hasMain = !!document.querySelector("main, [role=main]");
  let heading = "";

  function addField(el: HTMLElement, type: string, p: Place): void {
    const he = el as HTMLInputElement;
    let label = labelOf(el, p.column);
    let value: string | undefined;
    let options: string[] | undefined;
    if (type === "radio") {
      const all = radiosOf(el);
      all.forEach((r) => seenRadios.add(r));
      options = all.map((r) => labelOf(r));
      const on = all.find(isOn);
      value = on ? labelOf(on) : "";
      label = el.getAttribute("role") === "radiogroup" ? labelOf(el) : p.group || nearby(all[0] || el) || clean(he.name);
    } else if (type === "checkbox" || type === "switch") value = isOn(el) ? "on" : "off";
    else if (el.tagName === "SELECT") {
      const s = el as unknown as HTMLSelectElement;
      options = Array.from(s.options).map((o) => clean(o.text, 60)).slice(0, 40);
      value = clean(Array.from(s.selectedOptions).map((o) => o.text).join(", "), 120);
    } else if (type === "choice" && he.value === undefined) value = textOf(el, 120, true);
    else if (he.isContentEditable) value = clean(el.textContent, 120);
    else {
      value = clean(he.value, 120);
      if (he.list) options = Array.from(he.list.options).map((o) => clean(o.value || o.text, 60)).slice(0, 40);
    }
    const secret = isSecret(el, label);
    fields.push({ ref: refFor(el, "f"), label, type: secret ? "password" : type, main: p.main,
      ...(secret || p.hidden ? {} : { value, options }),
      ...(p.group && p.group !== label ? { group: p.group } : {}),
      ...(p.row && !p.hidden ? { row: p.row, at: p.at } : {}) });
  }

  function addButton(el: HTMLElement, kind: string, p: Place): void {
    const label = kind === "row" ? p.row || "" : labelOf(el);
    if (!label || disabled(el)) return;
    const on = ["selected", "pressed", "checked", "expanded"].filter((s) =>
      el.getAttribute(`aria-${s}`) === "true").join(" ")
      || (el.getAttribute("aria-current") && el.getAttribute("aria-current") !== "false" ? "current" : "");
    const submits = (el as HTMLButtonElement).type === "submit" && !onlyLooks(el);
    buttons.push({ ref: refFor(el, "b"), label, main: p.main, ...(kind !== "button" ? { kind } : {}),
      ...(on ? { state: on } : {}), ...(submits ? { changes: true } : {}),
      ...(p.row && !p.hidden ? { row: p.row, at: p.at } : {}) });
  }

  /** Read a data table; returns where each of its rows went. */
  function addTable(el: Element, p: Place): { rows: Map<Element, number>; columns: string[]; index: number } | undefined {
    const native = el.tagName === "TABLE";
    const role = el.getAttribute("role");
    if (role === "presentation" || role === "none") return;
    const mine = (e: Element) => e.closest("table, [role=table], [role=grid], [role=treegrid]") === el;
    const rows = (native ? Array.from((el as HTMLTableElement).rows)
      : Array.from(el.querySelectorAll("[role=row]"))).filter((r) => mine(r) && hasSize(r) && !skipped(r));
    const cellsOf = (r: Element) => native ? Array.from((r as HTMLTableRowElement).cells)
      : Array.from(r.querySelectorAll("[role=cell], [role=gridcell], [role=columnheader], [role=rowheader]")).filter(mine);
    const isHead = (r: Element) => { const c = cellsOf(r);
      return c.length > 0 && c.every((x) => x.matches("th:not([scope=row]), [role=columnheader]") || !textOf(x, 5, true))
        && c.some((x) => x.matches("th, [role=columnheader]")); };
    const head = rows.find(isHead);
    if (!head) return;                               // a table used for layout: read as normal page
    const columns = cellsOf(head).map((c) => textOf(c, 40, true));
    const body = rows.filter((r) => r !== head && !isHead(r) && cellsOf(r).length > 0);
    const index = tables.length;
    const where = new Map<Element, number>();
    const cell = (c: Element, i: number) => {
      if (c.hasAttribute("data-pg-private") || isSecretName(columns[i] || "")) return "(private)";
      const input = c.querySelector("input:not([type=hidden]), select, textarea") as HTMLInputElement | null;
      if (!input) return textOf(c, 60, false);
      if (isSecret(input, columns[i])) return "(private)";
      return /checkbox|radio/.test(input.type) ? (input.checked ? "on" : "") : input.tagName === "SELECT"
        ? clean((input as any).selectedOptions[0]?.text, 60) : clean(input.value, 60);
    };
    body.slice(0, MAX.rows).forEach((r, i) => where.set(r, i));
    body.slice(MAX.rows).forEach((r) => unlisted.add(r));
    if (p.hidden || index >= MAX.tables) return { rows: new Map(), columns, index };
    tables.push({
      title: clean(labelText(el)) || heading, columns: columns.slice(0, MAX.columns),
      rows: body.slice(0, MAX.rows).map((r) => cellsOf(r).slice(0, MAX.columns).map(cell)),
      total: Math.max(body.length, Number(el.getAttribute("aria-rowcount")) || 0),
    });
    return { rows: where, columns, index };
  }

  function visit(node: Node, p: Place): void {
    if (node.nodeType === 3) {
      const t = clean(node.textContent, 400);
      if (t && !p.hidden && !p.inTable && (p.main || dialog) && textLength < MAX.text) {
        text.push(t);
        textLength += t.length + 1;
      }
      return;
    }
    if (node.nodeType !== 1) return;
    const el = node as HTMLElement;
    const tag = el.tagName;
    if (/^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT|SVG|HEAD|OPTION|DATALIST)$/i.test(tag)) return;
    const st = styleOf(el);
    if (skipped(el, st)) return;
    const role = (el.getAttribute("role") || "").split(" ")[0];
    const type = ((el as HTMLInputElement).type || "").toLowerCase();
    const shown = st.visibility === "visible" && hasSize(el);
    const pointer = st.cursor === "pointer";
    p = { ...p, pointer };
    if (el.hasAttribute("data-pg-private")) p.hidden = true;
    if (el.matches("main, [role=main]")) p.main = true;
    else if (el.matches(SIDE) && !(hasMain && p.main)) p.main = false;
    if (/^H[1-6]$/.test(tag) || role === "heading") heading = textOf(el, 80);
    if (tag === "FIELDSET" || role === "group" || role === "radiogroup") {
      p.group = labelText(el) || (tag === "FIELDSET" ? clean(el.querySelector("legend")?.textContent, 60) : "") || p.group;
    }

    // Rows past the ones we list: their buttons couldn't be told apart anyway.
    if (p.inTable && !rowPlace.has(el) && (tag === "TR" || role === "row") && unlisted.has(el)) return;

    // Rows of tables and repeated cards tell apart the many buttons called "Delete".
    const spot = rowPlace.get(el);
    if (spot) {
      p.row = spot.label;
      p.at = spot.at;
      p.columns = spot.columns;
    } else if ((tag === "LI" || tag === "ARTICLE" || role === "listitem") && !p.at && p.main) {
      p.row = clean(el.querySelector("h1,h2,h3,h4,h5,h6")?.textContent || textOf(el, 60), 60) || p.row;
    }
    if (p.columns && (/^T[DH]$/.test(tag) || /^(cell|gridcell|rowheader)$/.test(role))) {
      const i = Array.from(el.parentElement?.children || []).indexOf(el);
      p.column = p.columns[i] || "";
      if (isSecretName(p.column)) p.hidden = true;
    }
    if (tag === "TABLE" || /^(table|grid|treegrid)$/.test(role)) {
      const t = shown ? addTable(el, p) : undefined;
      if (t) {
        p.inTable = true;
        t.rows.forEach((i, r) => rowPlace.set(r, { at: [t.index, i], columns: t.columns,
          label: clean((tables[t.index]?.rows[i] || []).filter((c) => c && c !== "(private)").slice(0, 3).join(" "), 60) }));
      }
    }

    // fields
    if (shown || (type === "checkbox" || type === "radio")) {
      const input = tag === "INPUT" && !/^(hidden|submit|button|reset|image|file)$/.test(type);
      const nested = role === "combobox" && el.querySelector("input");
      if (role === "radiogroup" || (type === "radio" && tag === "INPUT") || role === "radio") {
        if (!disabled(el) && !seenRadios.has(el) && role !== "radio") addField(el, "radio", p);
        if (role === "radiogroup") radiosOf(el).forEach((r) => seenRadios.add(r));
        return;
      }
      const kind = role === "switch" ? "switch" : role === "checkbox" || (input && type === "checkbox") ? "checkbox"
        : tag === "SELECT" ? "select"
        : (role === "combobox" && !nested) || (tag === "INPUT" && el.parentElement?.closest("[role=combobox]"))
          || (role !== "tab" && el.getAttribute("aria-haspopup") === "listbox") ? "choice"
        : tag === "TEXTAREA" ? "textarea" : input ? type || "text"
        : el.isContentEditable && !el.parentElement?.isContentEditable ? "textarea" : "";
      if (kind) {
        if (!disabled(el)) {
          if ((el as HTMLInputElement).readOnly && kind !== "choice") addButton(el, "button", p);
          else addField(el, kind, p);
        }
        return;
      }
    }

    // buttons
    if (shown) {
      const native = tag === "BUTTON" || tag === "SUMMARY" || (tag === "INPUT" && /^(submit|button|reset|image)$/.test(type));
      const link = tag === "A" && !!el.getAttribute("href");
      if (native || BUTTON_ROLES.has(role) || link) {
        const isLink = link && (!role || role === "link");
        const a = el as HTMLAnchorElement;
        // Menu links are screens already; links to other sites aren't part of the app.
        if (!isLink || ((p.main || dialog) && a.origin === location.origin)) {
          addButton(el, isLink ? "link" : role && role !== "button" ? role.replace(/(checkbox|radio)$/, "") : "button", p);
          if (isLink && !p.inTable && !p.hidden) text.push(labelOf(el));
        }
        return;
      }
      // Something clickable that doesn't say so: <div onclick>, clickable rows.
      const parentPointer = wasPointer.get(el.parentElement as Element);
      if (((pointer && !parentPointer) || el.hasAttribute("onclick")) && !/^(LABEL|BODY|HTML|IFRAME)$/.test(tag)) {
        const inner = el.querySelector("a[href], button, input, select, textarea, [role=button]");
        if (tag === "TR" || role === "row") addButton(el, "row", p);
        else if (!inner && textOf(el, 121, true).length <= 120) { addButton(el, "button", p); return; }
      }
      wasPointer.set(el, pointer);
    }
    childrenOf(el).forEach((c) => visit(c, p));
  }

  const rowPlace = new Map<Element, { label: string; at: [number, number]; columns: string[] }>();
  const unlisted = new Set<Element>();
  const wasPointer = new Map<Element, boolean>();
  const start: Place = { main: !hasMain, hidden: false, inTable: false, pointer: false, heading: "" };
  if (dialog) {
    visit(dialog, { ...start, main: true });
    // Lists and menus that belong to the dialog are often placed at the end of the page.
    findAll("[role=listbox], [role=menu]").filter((e) => !dialog.contains(e) && visible(e))
      .forEach((e) => visit(e, { ...start, main: true }));
  } else visit(document.body, start);

  const mainFirst = <T extends { main: boolean }>(all: T[], max: number) =>
    [...all.filter((x) => x.main), ...all.filter((x) => !x.main)].slice(0, max).map(({ main, ...x }) => x);
  const ctx: ScreenContext = {
    screen,
    title: clean(findAll("h1").filter(visible).map((h) => textOf(h, 120))[0] || document.title, 120),
    url: location.pathname + location.search + location.hash,
  };
  if (dialog) ctx.dialog = labelText(dialog) || clean(dialog.querySelector("h1,h2,h3")?.textContent) || "dialog";
  if (fields.length) ctx.fields = mainFirst(fields, MAX.fields) as Field[];
  if (buttons.length) ctx.buttons = mainFirst(buttons, MAX.buttons) as Button[];
  if (tables.length) ctx.tables = tables;
  ctx.text = clean(text.join(" "), MAX.text);
  return ctx;
}

/** An element's given name only (aria-label, labelledby, caption), not its contents. */
function labelText(el: Element): string {
  const by = el.getAttribute("aria-labelledby");
  const root = el.getRootNode() as Document;
  return clean(el.getAttribute("aria-label")
    || (by ? by.split(/\s+/).map((id) => root.getElementById?.(id)?.textContent || "").join(" ") : "")
    || (el as HTMLTableElement).caption?.textContent);
}
