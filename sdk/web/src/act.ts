/** Using the controls of a page the way a person would, so any framework notices. */

import { clean, disabled, findAll, isSecret, labelOf, openDialog, settle, visible } from "./dom";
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
  // A box that only suggests, and has nothing to suggest, keeps what was typed.
  if (!found && input && !options().length) { changed(input); return; }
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
  } else if ((role === "combobox" || el.getAttribute("aria-haspopup") === "listbox"
      || el.parentElement?.closest("[role=combobox]"))
      // Searching for their words and pressing Enter: a suggestion is not what they said.
      && !(enter && el.tagName === "INPUT" && (he.type === "search" || /search/i.test(labelOf(el))))) {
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

const DISMISS = /^(×|✕|✖|x|close( (dialog|popup|window|modal|banner|this))?|dismiss)$/i;
const DECLINE = /^(no,? thanks|not now|maybe later|skip( for now)?|cancel|got it)$/i;

/** Close the popup in the way that agrees to nothing: its ×, a "No thanks", or Escape. */
export async function closeDialog(): Promise<void> {
  const d = openDialog();
  if (!d) throw new Error("there's no popup open");
  const buttons = findAll("button, [role=button], a, input[type=button]", d).filter((b) => visible(b) && !disabled(b));
  const named = (words: RegExp) => buttons.find((b) => words.test(labelOf(b).trim()));
  const way = named(DISMISS) || named(DECLINE);
  if (way) press(way);
  else if (d.tagName === "DIALOG") {
    if (d.dispatchEvent(new Event("cancel", { cancelable: true }))) (d as HTMLDialogElement).close();
  } else key(d, "Escape");
  await settle(200, 2000);
  if (openDialog() === d) throw new Error("it didn't close; it may need you to choose something");
}

const REGIONS: Record<string, string> = {
  table: "table, [role=table], [role=grid]", list: "ul, ol, [role=list], [role=listbox]",
  sidebar: "aside, nav, [role=complementary], [role=navigation]", menu: "nav, [role=menu], [role=navigation]",
};

function scrolls(el: Element, sideways: boolean): boolean {
  const style = (el.ownerDocument.defaultView || window).getComputedStyle(el);
  return /auto|scroll|overlay/.test(sideways ? style.overflowX : style.overflowY)
    && (sideways ? el.scrollWidth - el.clientWidth : el.scrollHeight - el.clientHeight) > 8;
}

/** What "scroll" means here: the popup's or region's own scrolling part, else the page, else the
 *  biggest part of the page that scrolls (apps often scroll a panel rather than the page). */
function scroller(within: HTMLElement | undefined, sideways: boolean): HTMLElement | undefined {
  const page = document.scrollingElement as HTMLElement;
  const room = sideways ? page.scrollWidth - innerWidth : page.scrollHeight - innerHeight;
  if (!within && room > 8 && !/hidden|clip/.test(getComputedStyle(document.body).overflow)) return page;
  const area = (e: Element) => e.clientWidth * e.clientHeight;
  const best = findAll("*", within || document.body).filter((e) => scrolls(e, sideways) && visible(e))
    .sort((a, b) => area(b) - area(a))[0];
  if (best) return best;
  for (let e = within?.parentElement; e; e = e.parentElement) if (scrolls(e, sideways)) return e;
  return within && room > 8 ? page : undefined;
}

/** The part of the screen the person named: "table", or a heading such as "payment details". */
function place(target: string): HTMLElement | undefined {
  const want = same(target).replace(/^the | (section|part|area)$/g, "");
  const d = openDialog();
  const root = d || document.body;
  if (REGIONS[want]) return findAll(REGIONS[want], root).filter(visible)[0];
  const titled = findAll("h1, h2, h3, h4, h5, h6, legend, caption, [role=heading], section[aria-label], "
    + "[role=region][aria-label], th, label, button, a", root).filter(visible);
  return pick(titled, (e) => clean(e.getAttribute("aria-label") || e.textContent, 80), want);
}

export async function scroll(to?: string, target?: string, little = false): Promise<void> {
  const named = target ? place(target) : undefined;
  if (target && !named) throw new Error(`I can't see "${target}" on this screen`);
  if (!to) {
    if (!named) throw new Error("scroll where?");
    named.scrollIntoView({ block: "start", behavior: "instant" });
    await settle(150, 1500);
    return;
  }
  const sideways = to === "left" || to === "right";
  const box = scroller(named || openDialog(), sideways);
  if (!box) throw new Error("there's nothing more to scroll here");
  const size = sideways ? box.clientWidth : Math.min(box.clientHeight, innerHeight);
  const step = size * (little ? 0.35 : 0.8);
  const before = sideways ? box.scrollLeft : box.scrollTop;
  const goal = to === "top" ? 0 : to === "bottom" ? box.scrollHeight
    : before + (to === "up" || to === "left" ? -step : step);
  box.scrollTo({ [sideways ? "left" : "top"]: goal, behavior: "instant" });
  if (Math.abs((sideways ? box.scrollLeft : box.scrollTop) - before) < 2) {
    throw new Error(`it's already at the ${to === "down" || to === "bottom" ? "bottom" : to === "up" ? "top" : to + " end"}`);
  }
  await settle(150, 2500);                          // lists that load more when you reach the end
}
