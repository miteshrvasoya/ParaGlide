/**
 * Guided "Learn this app": a small box that says which screens in the menu haven't been opened
 * yet. The person opens them; nothing is pressed or opened for them.
 */
import { WIDGET_ATTR } from "../../../sdk/web/src/dom";
import { discoverScreens } from "../../../sdk/web/src/discover";
import { pathKey } from "../../../sdk/web/src/learn";

const CSS = `:host{all:initial}
div{position:fixed;left:16px;bottom:16px;z-index:2147483646;width:260px;max-height:45vh;overflow:auto;box-sizing:border-box;
  padding:12px 14px;border-radius:12px;border:1px solid #cbd5e1;background:#fff;color:#1f2937;font:13px/1.45 system-ui,sans-serif;
  box-shadow:0 8px 28px rgba(0,0,0,.18)}
p{margin:0 0 8px}ul{margin:0 0 8px;padding-left:18px}
button{font:inherit;padding:5px 12px;border-radius:8px;border:1px solid #cbd5e1;background:#fff;color:inherit;cursor:pointer}`;

export function guide(keep: (value: string) => void, kept: string | undefined, done: () => void) {
  let seen: string[] = [];
  try { seen = JSON.parse(kept || "").seen || []; } catch { /* just started */ }
  const host = document.createElement("airhail-guide");
  host.setAttribute(WIDGET_ATTR, "guide");           // so reading the page leaves it out
  const root = host.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = CSS;
  const box = document.createElement("div");
  box.setAttribute("role", "status");
  root.append(style, box);
  document.body.append(host);

  const save = () => keep(JSON.stringify({ seen }));
  const remove = () => host.remove();
  const line = (tag: string, text: string) => Object.assign(document.createElement(tag), { textContent: text });

  function draw(): void {
    const left = discoverScreens().filter((s) => {
      try { return !seen.includes(pathKey(new URL(s.href, location.href).href)); } catch { return false; }
    });
    const list = document.createElement("ul");
    list.append(...left.slice(0, 8).map((s) => line("li", s.title)));
    const close = line("button", "Done");
    close.onclick = () => { keep(""); remove(); done(); };
    box.replaceChildren(line("p", `AirHail is learning this app. Screens opened: ${seen.length}.`),
      line("p", left.length ? `Open these from the menu when you can${left.length > 8 ? ` (and ${left.length - 8} more)` : ""}:`
        : "Every screen in the menu has been opened. Open any others you use."),
      list, close);
  }

  save();
  draw();
  return {
    /** The screen on show has been looked at. */
    saw(): void {
      const here = pathKey(location.href);
      if (!seen.includes(here)) { seen.push(here); save(); }
      draw();
    },
    remove,
  };
}
