/**
 * Finding an app's screens without any code: read its navigation menus.
 *
 * Every link inside <nav>, <aside>, [role=navigation] or [data-pg-nav] becomes a
 * screen ("Purchases > Invoices"). Links can be tuned with attributes:
 *   data-pg-screen="purchaseInvoices"    the id to use
 *   data-pg-keywords="bills, vendor bills"
 *   data-pg-ignore                       leave this link out
 */

export interface FoundScreen {
  id: string;
  title: string;
  group: string;
  keywords: string[];
  href: string;
  link: HTMLAnchorElement;
}

export const DEFAULT_SELECTOR = "nav a[href], aside a[href], [role=navigation] a[href], [data-pg-nav] a[href], "
  + "[role=menubar] a[href], [role=menu] a[href], [role=tablist] a[href]";

import { textOf } from "./dom";

function text(el: Element | null | undefined): string {
  return (el?.textContent || "").replace(/\s+/g, " ").trim();
}

function slug(s: string): string {
  const words = s.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim().split(" ").filter(Boolean);
  const id = words.map((w, i) => (i ? w[0].toUpperCase() + w.slice(1) : w)).join("");
  return /^[a-z]/.test(id) ? id : "screen" + id;
}

/** The heading of the menu section a link sits in ("Purchases"), if any. */
function groupOf(link: Element, root: Element | null): string {
  let el: Element | null = link.parentElement;
  while (el && el !== root && el !== document.body) {
    const label = el.getAttribute("data-pg-group") || el.getAttribute("aria-label");
    if (label) return label.trim();
    // <li><span>Purchases</span><ul><li><a>...</a></li></ul></li>
    const head = Array.from(el.children).find((c) =>
      c !== link && !c.contains(link) && /^(SPAN|STRONG|B|H\d|SUMMARY|BUTTON|P|DIV)$/.test(c.tagName)
      && text(c).length > 0 && text(c).length < 40);
    if (head && el.querySelector("a") !== null && el.tagName !== "NAV") return text(head);
    el = el.parentElement;
  }
  return "";
}

export function discoverScreens(selector?: string): FoundScreen[] {
  const out: FoundScreen[] = [];
  const seen = new Set<string>();
  document.querySelectorAll<HTMLAnchorElement>(selector || DEFAULT_SELECTOR).forEach((a) => {
    if (a.closest("[data-pg-ignore],[data-airhail-widget]")) return;
    const href = a.getAttribute("href") || "";
    if (!href || href === "#" || href.startsWith("javascript:") || href.startsWith("mailto:")) return;
    if (a.origin && a.origin !== location.origin) return;       // external links aren't screens
    // What can be seen, without the badge: "3 Notifications" and "Messaging (12)" are one screen.
    const title = (textOf(a, 80) || text(a) || a.getAttribute("aria-label") || a.title || "")
      .replace(/\b\d+\+? (new|unread) ([a-z]+ )?(notifications?|messages?|invitations?|updates?)\b|\(\d+\+?\)|^\d+\+? (?=\D)|(?<=\D) \d+\+?$/gi, "").replace(/\s+/g, " ").trim();
    if (!title || title.length > 60) return;
    const root = a.closest("nav, aside, [role=navigation], [data-pg-nav]");
    const group = groupOf(a, root);
    let id = a.dataset.pgScreen || slug(group && !title.toLowerCase().includes(group.toLowerCase())
      ? `${group} ${title}` : title);
    while (seen.has(id)) id += "2";
    seen.add(id);
    const keywords = (a.dataset.pgKeywords || "").split(",").map((k) => k.trim()).filter(Boolean);
    out.push({ id, title, group, keywords, href, link: a });
  });
  return out;
}
