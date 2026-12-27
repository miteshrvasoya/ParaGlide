/** Using the controls of a page the way a person would, so any framework notices. */

import { clean, disabled, findAll, isSecret, labelOf, settle, visible } from "./dom";
import { isOn, onlyLooks, radiosOf } from "./read";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const same = (s: string) => clean(s, 200).toLowerCase();

/** Press with the full series of events; some menus open on the first, some on the last. */
export function press(el: HTMLElement): void {
  if (disabled(el)) throw new Error(`"${labelOf(el)}" is switched off right now`);
  const view = el.ownerDocument.defaultView || window;
  const r = el.getBoundingClientRect();
  const at = { bubbles: true, cancelable: true, composed: true, view, button: 0,
    clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 };
  const pointer = { ...at, pointerId: 1, pointerType: "mouse", isPrimary: true };
  const V = view as any;
  el.dispatchEvent(new V.PointerEvent("pointerdown", { ...pointer, buttons: 1 }));
  if (el.dispatchEvent(new V.MouseEvent("mousedown", { ...at, buttons: 1, detail: 1 }))) el.focus?.();
  el.dispatchEvent(new V.PointerEvent("pointerup", pointer));
  el.dispatchEvent(new V.MouseEvent("mouseup", { ...at, detail: 1 }));
  el.click();
}

function key(el: HTMLElement, name: string): boolean {
  const V = (el.ownerDocument.defaultView || window) as any;
  const o = { key: name, code: name, keyCode: name === "Enter" ? 13 : 27, bubbles: true, cancelable: true, composed: true };
  const go = el.dispatchEvent(new V.KeyboardEvent("keydown", o));
  el.dispatchEvent(new V.KeyboardEvent("keyup", o));
  return go;
}

function changed(el: HTMLElement): void {
  el.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}

function type(el: HTMLInputElement, value: string): void {
  const V = (el.ownerDocument.defaultView || window) as any;
  const proto = el.tagName === "TEXTAREA" ? V.HTMLTextAreaElement.prototype : V.HTMLInputElement.prototype;
  el.focus();
  Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(el, value);
}

/** The one choice meant by `want`: the same, else the only one that starts with or has it. */
function pick<T>(all: T[], name: (x: T) => string, want: string): T | undefined {
  const w = same(want);
  if (!w) return undefined;
  for (const test of [(n: string) => n === w, (n: string) => n.startsWith(w), (n: string) => n.includes(w)]) {
    const hits = all.filter((x) => test(same(name(x))));
    if (hits.length === 1) return hits[0];
    if (hits.length > 1) return new Set(hits.map((h) => same(name(h)))).size === 1 ? hits[0] : undefined;
  }
  return undefined;
}

function noChoice(want: string, names: string[]): Error {
  const some = names.filter(Boolean).slice(0, 15).join(", ");
  return new Error(`no single choice "${want}"` + (some ? `; there are: ${some}` : ""));
}

/** The choices of home-made dropdowns that have been open. */
export const seenOptions = new WeakMap<Element, string[]>();

function openOptions(el: HTMLElement): HTMLElement[] {
  const holder = el.closest("[role=combobox]") || el;
  const id = [el, holder].map((e) => e.getAttribute("aria-controls") || e.getAttribute("aria-owns")).find(Boolean);
  const own = id ? (el.getRootNode() as Document).getElementById?.(id) || document.getElementById(id) : null;
  const lists = own ? [own] : findAll("[role=listbox]").filter(visible);
  return lists.flatMap((l) => findAll("[role=option]", l)).filter((o) => visible(o) && !disabled(o));
}

/** Remember an open dropdown's choices. Not for text boxes: those show only what fits. */
export function noteOptions(el: HTMLElement): boolean {
  if (el.tagName === "INPUT" || el.getAttribute("aria-expanded") !== "true") return false;
  const names = openOptions(el).map((o) => labelOf(o)).filter(Boolean);
  if (names.length) seenOptions.set(el, names);
  return names.length > 0;
}

/** Choose from a dropdown that the app built itself. */
async function choose(el: HTMLElement, want: string): Promise<void> {
  const input = el.tagName === "INPUT" && !(el as HTMLInputElement).readOnly ? el as HTMLInputElement : null;
  const before = input?.value;
  const options = () => openOptions(el);
  if (el.getAttribute("aria-expanded") !== "true") press(el);
  if (input) { type(input, want); input.dispatchEvent(new Event("input", { bubbles: true, composed: true })); }
  let found: HTMLElement | undefined;
  for (let i = 0; i < 30 && !found; i++) {         // the list may come from the network
    await wait(100);
    found = pick(options(), (o) => labelOf(o), want);
    if (!found && !input && i > 5 && options().length) break;
  }
  noteOptions(el);
  if (!found) {
    const names = options().map((o) => labelOf(o));
    if (input) { type(input, before || ""); changed(input); }
    key(el, "Escape");
    throw noChoice(want, names);
  }
  press(found);
}

/** Set a field's value. `enter` presses Enter afterwards, for search boxes. */
export async function fill(el: HTMLElement, value: string, enter = false): Promise<void> {
  if (isSecret(el)) throw new Error("this field is for a password or other secret");
  if (disabled(el)) throw new Error("this field is switched off right now");
  const he = el as HTMLInputElement;
  const role = el.getAttribute("role");
  if (el.tagName === "SELECT") {
    const s = el as unknown as HTMLSelectElement;
    const all = Array.from(s.options).filter((o) => !o.disabled);
    const opt = all.find((o) => same(o.value) === same(value)) || pick(all, (o) => o.text, value);
    if (!opt) throw noChoice(value, all.map((o) => o.text));
    if (s.multiple) opt.selected = true; else s.value = opt.value;
    changed(el);
  } else if (he.type === "radio" || role === "radiogroup") {
    const all = radiosOf(el);
    const r = pick(all, (x) => labelOf(x), value);
    if (!r) throw noChoice(value, all.map((x) => labelOf(x)));
    if (!isOn(r)) press(r);
  } else if (he.type === "checkbox" || role === "checkbox" || role === "switch") {
    if (isOn(el) !== /^(true|yes|on|1|checked)$/i.test(value.trim())) press(el);
  } else if (role === "combobox" || el.getAttribute("aria-haspopup") === "listbox"
      || el.parentElement?.closest("[role=combobox]")) {
    await choose(el, value);
  } else if (el.isContentEditable) {
    el.focus();
    const doc = el.ownerDocument;
    doc.getSelection()?.selectAllChildren(el);
    if (!doc.execCommand("insertText", false, value)) { el.textContent = value; changed(el); }
  } else {
    const before = he.value;
    type(he, value);
    if (value && !he.value) {                      // the browser refused it: a date like "tomorrow"
      type(he, before);
      const shape: Record<string, string> = { date: "YYYY-MM-DD", month: "YYYY-MM", time: "HH:MM",
        week: "YYYY-Www", "datetime-local": "YYYY-MM-DDTHH:MM", number: "digits only" };
      throw new Error(`"${value}" doesn't fit this field; use ${shape[he.type] || "another format"}`);
    }
    changed(el);
  }
  if (!enter) return;
  const form = he.form;
  if (form && !onlyLooks(form.querySelector("[type=submit], button:not([type])") || he)) {
    throw new Error("filled in, but this form changes something: press its button instead");
  }
  await settle(60, 1000, el);
  if (key(el, "Enter") && form) form.requestSubmit();
}
