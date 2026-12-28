/** Small helpers for looking at a page: visibility, labels, secrets and element refs.
 *  They work inside open shadow roots and same-origin frames too. */

const SECRET = /pass(word|code|phrase)|\bpin\b(?! ?code)|\botp\b|cvv|cvc|card ?number|secret|api ?key|token/i;
// "Search by mobile, name, card number" finds a customer (a membership card); it takes no payment card.
const spoken = (t: string) => (/\b(mobile|phone)\b/i.test(t) ? t.replace(/card ?number/gi, "") : t);
const CONTROLS = "input, select, textarea, button, [role=combobox], [role=textbox], [role=listbox]";

export const WIDGET_ATTR = "data-airhail-widget";

export function clean(text: string | null | undefined, max = 80): string {
  return (text || "").replace(/\s+/g, " ").trim().slice(0, max);
}

export function styleOf(el: Element): CSSStyleDeclaration {
  return (el.ownerDocument.defaultView || window).getComputedStyle(el);
}

/** Left out with everything inside it: hidden, our own widget, or marked to be ignored. */
export function skipped(el: Element, style = styleOf(el)): boolean {
  return style.display === "none" || el.hasAttribute("inert") || el.hasAttribute(WIDGET_ATTR)
    || el.hasAttribute("data-pg-ignore") || el.getAttribute("aria-hidden") === "true";
}

export function hasSize(el: Element): boolean {
  const r = el.getBoundingClientRect();
  return r.width > 0 || r.height > 0;
}

/** The element around this one, also out of a shadow root or a frame. */
export function parentOf(el: Element): Element | null {
  if (el.assignedSlot) return el.assignedSlot;
  if (el.parentElement) return el.parentElement;
  const root = el.getRootNode();
  if ((root as ShadowRoot).host) return (root as ShadowRoot).host;
  try { return el.ownerDocument.defaultView?.frameElement || null; } catch { return null; }
}

export function visible(el: Element): boolean {
  if (!el.isConnected || !hasSize(el) || styleOf(el).visibility !== "visible") return false;
  for (let e: Element | null = el; e; e = parentOf(e)) if (skipped(e)) return false;
  return true;
}

/** The open popup that blocks the rest of the page, if any. */
export function openDialog(): HTMLElement | undefined {
  return findAll("dialog, [role=dialog], [role=alertdialog]").filter((d) => {
    let modal = d.getAttribute("aria-modal") === "true" || d.getAttribute("role") === "alertdialog";
    try { modal = modal || d.matches("dialog:modal"); } catch { /* old browser */ }
    return modal && visible(d);
  }).pop() || overlay();
}

/** A popup that doesn't say so: a see-through cover over the whole window, with something to press. */
function overlay(): HTMLElement | undefined {
  const corner = document.elementsFromPoint?.(3, 3).find((e) => !e.closest(`[${WIDGET_ATTR}]`));
  for (let e = corner as HTMLElement | null | undefined; e && e !== document.body; e = e.parentElement) {
    const style = styleOf(e);
    if (style.position !== "fixed") continue;
    const r = e.getBoundingClientRect();
    const alpha = Number(/^rgba\(.*,\s*([\d.]+)\)$/.exec(style.backgroundColor)?.[1] ?? 0);
    if (r.width >= innerWidth * 0.95 && r.height >= innerHeight * 0.95 && alpha > 0.05 && alpha < 1
        && e.querySelector("button, [role=button]") && visible(e)) return e;
  }
  return undefined;
}

export function disabled(el: Element): boolean {
  return el.matches(":disabled") || el.getAttribute("aria-disabled") === "true";
}

/** The elements to visit inside this one, including shadow roots, slots and frames. */
export function childrenOf(el: Element): Node[] {
  if (el.tagName === "IFRAME" || el.tagName === "FRAME") {
    try {
      const body = (el as HTMLIFrameElement).contentDocument?.body;
      return body ? [body] : [];
    } catch { return []; }                         // another site's page: not ours to read
  }
  if (el.shadowRoot) return Array.from(el.shadowRoot.childNodes);
  if (el.tagName === "SLOT") {
    const given = (el as HTMLSlotElement).assignedNodes();
    if (given.length) return given;
  }
  return Array.from(el.childNodes);
}

/** Like querySelectorAll, but also inside shadow roots and frames. */
export function findAll(selector: string, root: Element = document.body): HTMLElement[] {
  const out: HTMLElement[] = [];
  const visit = (el: Element) => {
    if (el.matches(selector)) out.push(el as HTMLElement);
    for (const c of childrenOf(el)) if (c.nodeType === 1) visit(c as Element);
  };
  visit(root);
  return out;
}

/** The text a person can see in an element, without what its controls contain. */
export function textOf(el: Element, max = 80, controls = false): string {
  const parts: string[] = [];
  let length = 0;
  const visit = (node: Node) => {
    if (length > max) return;
    if (node.nodeType === 3) {
      const t = (node.textContent || "").trim();
      if (t) { parts.push(t); length += t.length + 1; }
      return;
    }
    if (node.nodeType !== 1) return;
    const e = node as Element;
    if (/^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT)$/.test(e.tagName) || e.hasAttribute("data-pg-private")) return;
    if (e !== el && !controls && e.matches(CONTROLS)) return;
    const st = styleOf(e);
    if (skipped(e, st) || st.visibility !== "visible") return;
    childrenOf(e).forEach(visit);
  };
  visit(el);
  return clean(parts.join(" "), max);
}

/** Words next to an unlabeled field: "Name: [____]", also across table cells. */
export function nearby(el: Element): string {
  for (let e: Element | null = el, up = 0; e && up < 3; e = e.parentElement, up++) {
    const prev = e.previousSibling?.nodeType === 3 && clean(e.previousSibling.textContent)
      ? clean(e.previousSibling.textContent)
      : e.previousElementSibling && !e.previousElementSibling.matches(CONTROLS + ", h1, h2, h3, h4, h5, h6")
        && !e.previousElementSibling.querySelector(CONTROLS) ? textOf(e.previousElementSibling, 60) : "";
    if (prev && prev.length < 60) return prev.replace(/[\s:*]+$/, "");
    if (/^(TR|FORM|FIELDSET|MAIN|BODY)$/.test(e.tagName)) break;
  }
  return "";
}

export function labelOf(el: Element, column = ""): string {
  const he = el as HTMLInputElement;
  const aria = clean(he.getAttribute("aria-label"));
  if (aria) return aria;
  const root = he.getRootNode() as Document | ShadowRoot;
  const by = he.getAttribute("aria-labelledby");
  if (by) {
    const t = clean(by.split(/\s+/).map((id) => root.getElementById?.(id)?.textContent || "").join(" "));
    if (t) return t;
  }
  if (he.labels?.length) {
    const t = clean(Array.from(he.labels).map((l) => textOf(l)).join(" ")).replace(/[\s:*]+$/, "");
    if (t) return t;
  }
  if (he.type === "radio" || he.type === "checkbox") {      // ( ) Cash: the words come after
    const next = he.nextSibling?.nodeType === 3 && clean(he.nextSibling.textContent)
      || (he.nextElementSibling && !he.nextElementSibling.matches(CONTROLS) ? textOf(he.nextElementSibling, 60) : "");
    if (next) return next;
  }
  const field = /^(INPUT|SELECT|TEXTAREA)$/.test(he.tagName) || he.isContentEditable
    || he.getAttribute("role") === "combobox";
  if (!field) {
    const t = textOf(he, 80, true);
    if (t) return t;
  }
  if (/^(submit|button|reset)$/.test(he.type || "") && he.tagName === "INPUT") {
    return clean(he.value) || (he.type === "reset" ? "Reset" : "Submit");
  }
  // "Find a task" names a field; "dd-mm-yyyy" or "Select..." doesn't.
  const hint = clean(he.placeholder);
  const named = /\p{L}{3}/u.test(hint) && !/^(e\.?g|dd|mm|yyyy|select|choose)\b/i.test(hint);
  return clean(column) || (named ? hint : "") || (field ? nearby(he) : "") || hint || clean(he.title)
    || clean(he.querySelector?.("img[alt]")?.getAttribute("alt"))
    || clean(he.querySelector?.("svg title")?.textContent) || (field ? clean(he.name || he.id) : "");
}

export function isSecretName(name: string): boolean {
  return SECRET.test(name);
}

export function isSecret(el: Element, label = labelOf(el)): boolean {
  const he = el as HTMLInputElement;
  const auto = he.getAttribute("autocomplete") || "";
  // Not "new-password": many sites put it on ordinary search boxes, only to stop the browser's own
  // suggestions. A real password box is type=password, or says so in its label or name.
  return he.type === "password" || /cc-|current-password|one-time-code/.test(auto)
    || !["none", "", undefined].includes((styleOf(he) as any).webkitTextSecurity)
    || [label, he.name, he.id, he.placeholder].some((t) => typeof t === "string" && SECRET.test(spoken(t)));
}

// -- refs: short names for elements, so the server can point at them ----------------
// Kept outside the page's HTML. Numbers go on after a page load, so an old name can
// never mean a different element.
const COUNTER = "airhail:refs";
let counter = 0;
try { counter = Number(sessionStorage.getItem(COUNTER)) || 0; } catch { /* blocked */ }
const names = new WeakMap<Element, string>();
const elements = new Map<string, WeakRef<Element>>();

export function refFor(el: Element, prefix: string): string {
  let r = names.get(el);
  if (!r) {
    r = `${prefix}${++counter}`;
    names.set(el, r);
    elements.set(r, new WeakRef(el));
    if (elements.size > 5000) {
      for (const [k, w] of elements) if (!w.deref()?.isConnected) elements.delete(k);
    }
  }
  return r;
}

export function saveRefs(): void {
  try { sessionStorage.setItem(COUNTER, String(counter)); } catch { /* blocked */ }
}

/** The element of a ref, if it can still be seen. */
export function byRef(ref: string): HTMLElement | null {
  const el = elements.get(ref)?.deref();
  return el && visible(el) ? el as HTMLElement : null;
}

/** Does the page say it's still loading? */
export function busy(): boolean {
  return Array.from(document.querySelectorAll("[aria-busy=true], [role=progressbar]:not([aria-valuenow])"))
    .some(visible);
}

/** Wait until the page stops changing and stops saying it's loading. */
export function settle(quietMs = 120, maxMs = 4000, near?: Element): Promise<void> {
  return new Promise((resolve) => {
    let timer = window.setTimeout(done, quietMs);
    const stop = window.setTimeout(finish, maxMs);
    const obs = new MutationObserver(() => {
      clearTimeout(timer);
      timer = window.setTimeout(done, quietMs);
    });
    const what = { childList: true, subtree: true, attributes: true, characterData: true };
    obs.observe(document.body, what);
    const root = near?.getRootNode();
    if (root && root !== document) obs.observe(root, what);
    function done() {
      if (busy()) { timer = window.setTimeout(done, quietMs); return; }
      finish();
    }
    function finish() {
      obs.disconnect();
      clearTimeout(timer);
      clearTimeout(stop);
      resolve();
    }
  });
}

/** Briefly outline what's about to be used, so the user sees where it acts. */
export function flash(el: HTMLElement, ms = 450): Promise<void> {
  el.scrollIntoView({ block: "nearest", inline: "nearest" });
  const r = el.getBoundingClientRect();
  let { left, top } = r;
  for (let w = el.ownerDocument.defaultView; w && w !== window; w = w.parent as any) {
    const f = w.frameElement?.getBoundingClientRect();
    if (!f) break;
    left += f.left;
    top += f.top;
  }
  const box = document.createElement("div");
  box.setAttribute(WIDGET_ATTR, "");
  Object.assign(box.style, {
    position: "fixed", left: `${left - 3}px`, top: `${top - 3}px`, width: `${r.width + 6}px`,
    height: `${r.height + 6}px`, border: "3px solid #f59e0b", borderRadius: "6px",
    pointerEvents: "none", zIndex: "2147483646", transition: "opacity .2s",
  });
  const modal = openDialog();                       // a popup would cover a box left on the body
  (modal || document.body).appendChild(box);
  if (modal && box.showPopover) {
    box.popover = "manual";
    Object.assign(box.style, { margin: "0", padding: "0", background: "transparent", overflow: "visible" });
    box.showPopover();
  }
  return new Promise((resolve) => setTimeout(() => {
    box.style.opacity = "0";
    setTimeout(() => box.remove(), 200);
    resolve();
  }, ms));
}
