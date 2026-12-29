/** The built-in mic button and command panel, isolated from the app's styles. */

import { openDialog, WIDGET_ATTR } from "./dom";
import type { ListenMode, SearchResult, State, TaskResult } from "./types";

const MIC = `<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor"><path d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"/></svg>`;

const CSS = (accent: string) => `
:host { all: initial; }
* { box-sizing: border-box; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
.wrap { position: fixed; bottom: 20px; z-index: 2147483647; display: flex; flex-direction: column; gap: 10px; }
.wrap.right { right: 20px; align-items: flex-end; } .wrap.left { left: 20px; align-items: flex-start; }
.fab { width: 56px; height: 56px; border-radius: 50%; border: none; cursor: pointer; color: #fff;
  background: ${accent}; box-shadow: 0 6px 20px rgba(0,0,0,.25); display: grid; place-items: center;
  position: relative; transition: transform .15s, background .2s; }
.fab:hover { transform: scale(1.06); }
.fab .ring { position: absolute; inset: -6px; border-radius: 50%; border: 3px solid transparent; transition: border-color .1s, inset .08s; pointer-events: none; }
.fab.listening { background: #dc2626; } .fab.listening .ring { border-color: rgba(220,38,38,.45); }
.fab.standby { background: #7c3aed; } .fab.thinking { background: #2563eb; }
.fab.thinking::after { content: ""; position: absolute; inset: -4px; border-radius: 50%; border: 3px solid transparent; border-top-color: #93c5fd; animation: spin .8s linear infinite; }
.fab.offline { background: #6b7280; }
@keyframes spin { to { transform: rotate(360deg); } }
.panel { width: 380px; max-width: calc(100vw - 40px); background: #fff; color: #111827; border-radius: 14px;
  box-shadow: 0 12px 40px rgba(0,0,0,.22); overflow: hidden; display: none; border: 1px solid #e5e7eb; }
.panel.open { display: block; }
.head { display: flex; align-items: center; justify-content: space-between; padding: 10px 14px; background: #f9fafb; border-bottom: 1px solid #eef0f3; font-size: 13px; }
.head b { font-size: 14px; } .head select { font-size: 12px; border: 1px solid #d1d5db; border-radius: 6px; padding: 2px 4px; background: #fff; }
.status { padding: 8px 14px; font-size: 13px; color: #4b5563; min-height: 34px; display: flex; gap: 8px; align-items: center; }
.dot { width: 8px; height: 8px; border-radius: 50%; background: #9ca3af; flex: none; }
.dot.listening { background: #dc2626; animation: pulse 1s infinite; } .dot.thinking { background: #2563eb; animation: pulse .7s infinite; }
.dot.standby { background: #7c3aed; } .dot.idle { background: #10b981; } .dot.offline { background: #6b7280; }
@keyframes pulse { 50% { opacity: .3; } }
.wake { display: flex; gap: 8px; align-items: center; padding: 0 14px 8px; font-size: 12px; color: #4b5563; } .wake[hidden] { display: none; }
.wake input { flex: 1; min-width: 0; font-size: 13px; border: 1px solid #d1d5db; border-radius: 6px; padding: 4px 8px; }
.log { max-height: 220px; overflow-y: auto; padding: 0 14px; font-size: 13px; }
.msg { margin: 6px 0; line-height: 1.35; } .msg.you { color: #374151; } .msg.you::before { content: "You: "; color: #9ca3af; }
.msg.bot { color: #111827; } .msg.bot::before { content: "→ "; color: ${accent}; font-weight: 700; } .msg.bad { color: #b91c1c; }
.msg .meta { color: #9ca3af; font-size: 11px; margin-left: 4px; }
.tools { display: flex; gap: 6px; align-items: center; }
.tool { font-size: 12px; border: 1px solid #d1d5db; border-radius: 6px; background: #fff; color: #374151; padding: 2px 8px; cursor: pointer; }
.tool:hover { border-color: ${accent}; color: ${accent}; }
.after { margin: -2px 0 6px 16px; display: flex; gap: 10px; }
.after button { border: none; background: none; padding: 0; font-size: 11px; color: #6b7280; text-decoration: underline; cursor: pointer; }
.after button:disabled { text-decoration: none; cursor: default; }
.box.results .list { max-height: 190px; overflow-y: auto; }
.examples { padding: 4px 14px 8px; display: flex; flex-wrap: wrap; gap: 6px; }
.chip { font-size: 12px; border: 1px solid #e5e7eb; background: #f9fafb; border-radius: 999px; padding: 4px 10px; cursor: pointer; color: #374151; }
.chip:hover { border-color: ${accent}; color: ${accent}; }
.box { margin: 8px 14px; padding: 10px; border-radius: 10px; background: #fffbeb; border: 1px solid #fde68a; font-size: 13px; }
.box.results { background: #f8fafc; border-color: #e2e8f0; }
.box .q { margin-bottom: 8px; font-weight: 600; }
.box button { margin-right: 6px; margin-top: 4px; }
.btn { border: none; border-radius: 8px; padding: 6px 12px; font-size: 13px; cursor: pointer; background: ${accent}; color: #fff; }
.btn.ghost { background: #e5e7eb; color: #111827; }
.item { display: block; width: 100%; text-align: left; border: 1px solid #e5e7eb; background: #fff; border-radius: 8px; padding: 6px 8px; margin: 4px 0; cursor: pointer; font-size: 13px; }
.item:hover { border-color: ${accent}; } .item small { color: #6b7280; display: block; }
.row { display: flex; gap: 6px; padding: 10px 14px 12px; border-top: 1px solid #eef0f3; }
.row input { flex: 1; border: 1px solid #d1d5db; border-radius: 8px; padding: 8px 10px; font-size: 14px; outline: none; }
.row input:focus { border-color: ${accent}; box-shadow: 0 0 0 3px rgba(37,99,235,.12); }
.row .mic { width: 38px; padding: 0; display: grid; place-items: center; }
.row .mic.on { background: #dc2626; }
.tasks { padding: 0 14px 6px; font-size: 12px; }
.task { display: flex; justify-content: space-between; gap: 8px; padding: 6px 8px; border-radius: 8px; background: #f0f9ff; margin: 4px 0; border: 1px solid #e0f2fe; }
.task.done { background: #f0fdf4; border-color: #dcfce7; } .task.failed { background: #fef2f2; border-color: #fee2e2; }
.task a { color: ${accent}; }
.toasts { display: flex; flex-direction: column; gap: 6px; align-items: inherit; }
.toast { background: #111827; color: #fff; font-size: 13px; padding: 8px 12px; border-radius: 10px; max-width: 340px; box-shadow: 0 6px 20px rgba(0,0,0,.2); }
.toast a { color: #93c5fd; }
.group { font-size: 11px; color: #6b7280; text-transform: uppercase; letter-spacing: .04em; margin: 6px 0 2px; }
.set { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin: 6px 0; }
.set select, .key { font-size: 12px; border: 1px solid #d1d5db; border-radius: 6px; background: #fff; color: #111827; padding: 3px 8px; }
.key { cursor: pointer; min-width: 110px; } .note { font-size: 12px; color: #b91c1c; min-height: 15px; }
.settings button.off { margin: 0; padding: 3px 8px; }
.hint { font-size: 11px; color: #9ca3af; padding: 0 14px 8px; }
`;

export interface WidgetHandlers {
  submit: (text: string) => void;
  mic: () => void;
  mode: (m: ListenMode) => void;
  wake: (words: string) => void;
  pick: (item: SearchResult) => void;
  help: () => void;
  /** True once, the first time this person sees the panel. */
  firstTime: () => boolean;
  history: () => string[];
  settings: () => Settings;
  change: (patch: Partial<Settings>) => void;
  /** Back to the app's own shortcuts. */
  resetKeys: () => void;
}

/** What each person chooses for themselves. A shortcut is "" when they turned it off, and
 *  false when the app has none, so there is nothing to choose. */
export interface Settings { aloud: boolean; rate: number; panel: string | false; talk: string | false }

export const keyName = (spec: string) => spec.split("+")
  .map((k) => k.length === 1 ? k.toUpperCase() : k[0].toUpperCase() + k.slice(1)).join("+");

const SPEEDS: [number, string][] = [[0.8, "Slow"], [1.05, "Normal"], [1.3, "Fast"], [1.6, "Very fast"]];

const STATUS: Record<State, string> = {
  connecting: "Connecting...", idle: "Ready", listening: "Listening...", standby: "Waiting for your wake word",
  thinking: "Working...", offline: "Offline - retrying",
};

export class Widget {
  private host: HTMLElement;
  private root: ShadowRoot;
  private $ = (sel: string) => this.root.querySelector(sel) as HTMLElement;
  private confirmResolve?: (yes: boolean) => void;

  constructor(private opts: { appName: string; position: "bottom-right" | "bottom-left"; accent: string;
    examples: string[]; mode: ListenMode; voice: boolean; shortcutHint: string; guarded?: boolean;
    always: boolean; /** wake words people may change */ wake?: string },
  private on: WidgetHandlers) {
    this.host = document.createElement("div");
    this.host.setAttribute(WIDGET_ATTR, "panel");       // the highlight box has the bare attribute
    this.root = this.host.attachShadow({ mode: opts.guarded ? "closed" : "open" });
    const side = opts.position === "bottom-left" ? "left" : "right";
    this.root.innerHTML = `<style>${CSS(opts.accent)}</style>
      <div class="wrap ${side}">
        <div class="toasts"></div>
        <div class="panel" role="dialog" aria-label="Voice commands">
          <div class="head"><b></b>
            <span class="tools"><button class="tool past" title="Earlier commands">History</button>
            <button class="tool help" title="What can I say?" aria-label="What can I say?">?</button>
            <button class="tool gear" title="Settings" aria-label="Settings">&#9881;</button>
            <select class="mode" aria-label="Listening mode" ${opts.voice ? "" : "hidden"}>
              <option value="push">Push to talk</option>
              <option value="after-task">Hands-free</option>
              <option value="continuous">Keep listening (no wake word)</option>
              ${opts.always ? '<option value="always">Wake word, always listening</option>' : ""}
            </select></span></div>
          <div class="status"><span class="dot"></span><span class="text">Connecting...</span></div>
          <label class="wake" hidden>Wake words <input type="text" maxlength="200" placeholder="Hey Acme"></label>
          <div class="log" aria-live="polite"></div>
          <div class="examples"></div>
          <div class="slot"></div>
          <div class="tasks"></div>
          <div class="row">
            <input type="text" placeholder="Ask or tell me what to open..." aria-label="Command">
            <button class="btn send" title="Run">Go</button>
            <button class="btn mic" title="Speak" ${opts.voice ? "" : "hidden"}>${MIC}</button>
          </div>
          <div class="hint"></div>
        </div>
        <button class="fab" title="Voice commands" aria-label="Voice commands">${MIC}<span class="ring"></span></button>
      </div>`;
    this.$(".head b").textContent = opts.appName;
    (this.$(".mode") as HTMLSelectElement).value = opts.mode;
    this.$(".hint").textContent = opts.shortcutHint;
    const wake = this.$(".wake input") as HTMLInputElement;
    this.setWake(opts.wake || "");
    this.setMode(opts.mode);
    wake.onchange = () => this.on.wake(wake.value);
    wake.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") wake.blur(); });
    const ex = this.$(".examples");
    for (const e of opts.examples.slice(0, 4)) {
      const c = document.createElement("button");
      c.className = "chip";
      c.textContent = e;
      c.onclick = () => this.on.submit(e);
      ex.appendChild(c);
    }
    this.$(".help").onclick = () => this.on.help();
    this.$(".past").onclick = () => this.showPast();
    this.$(".gear").onclick = () => this.showSettings();
    const input = this.$(".row input") as HTMLInputElement;
    let back = -1;                                 // how far up in the earlier commands
    const send = () => {
      const t = input.value.trim();
      if (t) { input.value = ""; this.on.submit(t); }
    };
    input.addEventListener("keydown", (e) => {
      e.stopPropagation();                       // the app's own shortcuts stay out of it
      if (e.key === "Enter") { back = -1; send(); }
      if (e.key === "ArrowUp" || e.key === "ArrowDown") {
        const past = this.on.history();
        back = Math.max(-1, Math.min(past.length - 1, back + (e.key === "ArrowUp" ? 1 : -1)));
        input.value = back < 0 ? "" : past[back];
        e.preventDefault();
      }
      if (e.key === "Escape") { e.preventDefault(); this.close(); }   // not the page's popup
    });
    this.$(".send").onclick = send;
    this.$(".row .mic").onclick = () => this.on.mic();
    this.$(".fab").onclick = () => {
      if (opts.voice) this.on.mic();
      this.open();
    };
    this.$(".fab").addEventListener("contextmenu", (e) => { e.preventDefault(); this.toggle(); });
    (this.$(".mode") as HTMLSelectElement).onchange = (e) =>
      this.on.mode((e.target as HTMLSelectElement).value as ListenMode);
    // Clicks and focus in the panel are no business of the page, such as "close on outside click".
    for (const type of ["click", "pointerdown", "pointerup", "mousedown", "mouseup", "focusin", "focusout"]) {
      this.host.addEventListener(type, (e) => e.stopPropagation());
    }
    if (typeof this.host.showPopover === "function") {
      this.host.popover = "manual";                  // the top layer: above any popup of the page
      this.host.style.cssText = "position:fixed;inset:auto;width:0;height:0;margin:0;padding:0;border:0;"
        + "background:transparent;overflow:visible";
    }
    this.rehome();
    this.watch.observe(document.documentElement, { childList: true, subtree: true, attributes: true,
      attributeFilter: ["open", "aria-modal", "role", "style", "class", "hidden", "aria-hidden", "inert"] });
  }

  private due = 0;
  private watch = new MutationObserver(() => {
    this.due ||= window.setTimeout(() => { this.due = 0; this.rehome(); }, 60);
  });

  /** A popup that blocks the page must not block the panel: while one is open, live inside it. */
  private rehome(): void {
    this.host.removeAttribute("inert");               // popup libraries switch off everything beside them
    this.host.removeAttribute("aria-hidden");
    const home = openDialog() || document.body;
    if (this.host.parentElement === home) return;
    const typing = this.root.activeElement as HTMLElement | null;
    home.appendChild(this.host);
    if (this.host.popover) this.host.showPopover();
    typing?.focus();
  }

  open(): void {
    this.$(".panel").classList.add("open");
    if (!this.greeted) { this.greeted = true; if (this.on.firstTime()) this.tour(); }
  }
  private greeted = false;

  private tour(step = 0): void {
    if (this.confirming) return;
    const steps = [
      ["New here?", "Press the microphone or type what you need, such as \"open\" and a screen's name."],
      ["You stay in control", "Anything that changes data asks you first. Afterwards you may see Undo, and "
        + "\"That was wrong\" tells us a reply missed. Esc stops."],
      ["Make it yours", "The gear button turns spoken replies on or off, sets their speed and changes the "
        + "shortcuts. The ? button shows what you can say on each screen."],
    ];
    const last = step === steps.length - 1;
    const box = document.createElement("div");
    box.className = "box results tour";
    box.innerHTML = `<div class="q"></div><div class="body"></div>
      <button class="btn ${last ? "show" : "next"}">${last ? "What can I say?" : "Next"}</button>
      <button class="btn ghost shut">Got it</button>`;
    (box.querySelector(".q") as HTMLElement).textContent = `${steps[step][0]} (${step + 1} of ${steps.length})`;
    (box.querySelector(".body") as HTMLElement).textContent = steps[step][1];
    (box.querySelector(".btn") as HTMLElement).onclick = () => (last ? this.on.help() : this.tour(step + 1));
    (box.querySelector(".shut") as HTMLElement).onclick = () => this.slot(null);
    this.slot(box);
  }

  /** True while a new shortcut is being pressed, so the old ones keep quiet. */
  recording = false;
  setHint(text: string): void { this.$(".hint").textContent = text; }

  private showSettings(): void {
    if (this.confirming) return;
    const now = this.on.settings();
    const box = document.createElement("div");
    box.className = "box results settings";
    box.innerHTML = `<div class="q">Settings</div>
      <label class="set">Read replies aloud <input type="checkbox" class="aloud"></label>
      <label class="set">Speaking speed <select class="rate"></select></label>
      <div class="keys"></div><div class="note" role="status"></div>
      <button class="btn ghost reset">Reset shortcuts</button><button class="btn ghost shut">Close</button>`;
    const aloud = box.querySelector(".aloud") as HTMLInputElement;
    aloud.checked = now.aloud;
    aloud.onchange = () => this.on.change({ aloud: aloud.checked });
    const rate = box.querySelector(".rate") as HTMLSelectElement;
    for (const [value, label] of SPEEDS) rate.add(new Option(label, String(value), false, value === now.rate));
    rate.onchange = () => this.on.change({ rate: Number(rate.value) });
    const note = box.querySelector(".note") as HTMLElement;
    const keys = box.querySelector(".keys") as HTMLElement;
    for (const [name, label] of [["panel", "Open the panel"], ["talk", "Talk"]] as const) {
      if (now[name] === false) continue;
      const row = document.createElement("div");
      row.className = "set";
      row.innerHTML = `<span></span><span><button class="key key-${name}"></button> <button class="btn ghost off">Off</button></span>`;
      (row.querySelector("span") as HTMLElement).textContent = label;
      const key = row.querySelector(".key") as HTMLButtonElement;
      key.setAttribute("aria-label", `Change the shortcut: ${label}`);
      const show = () => {
        const spec = this.on.settings()[name];
        key.textContent = spec ? keyName(spec) : "Off";
      };
      const stop = () => { this.recording = false; show(); };
      key.onclick = () => { this.recording = true; note.textContent = ""; key.textContent = "Press the keys..."; };
      key.onblur = stop;
      key.addEventListener("keyup", (e) => e.preventDefault());        // Space would press it again
      key.addEventListener("keydown", (e) => {
        if (!this.recording) return;
        e.preventDefault();
        e.stopPropagation();
        if (["Control", "Shift", "Alt", "Meta"].includes(e.key)) return;
        if (e.key === "Escape") return stop();
        const k = e.code === "Space" ? "space" : e.key.toLowerCase();
        const spec = [e.ctrlKey && "ctrl", e.altKey && "alt", e.shiftKey && "shift", e.metaKey && "meta", k]
          .filter(Boolean).join("+");
        const other = this.on.settings()[name === "panel" ? "talk" : "panel"];
        if (k === "+" || !(e.ctrlKey || e.altKey || e.metaKey || /^f\d+$/.test(k))) {
          note.textContent = "Use Ctrl or Alt with another key, or a function key.";
          return;
        }
        if (spec === other) { note.textContent = "That shortcut is already used."; return; }
        this.on.change({ [name]: spec });
        note.textContent = "";
        stop();
      });
      (row.querySelector(".off") as HTMLElement).onclick = () => { this.on.change({ [name]: "" }); show(); };
      keys.appendChild(row);
      show();
    }
    const reset = box.querySelector(".reset") as HTMLElement;
    reset.hidden = !keys.children.length;
    reset.onclick = () => { this.on.resetKeys(); this.showSettings(); };
    (box.querySelector(".shut") as HTMLElement).onclick = () => { this.recording = false; this.slot(null); };
    this.slot(box);
  }
  close(): void { this.$(".panel").classList.remove("open"); }
  toggle(): void { this.isOpen ? this.close() : this.open(); }
  get isOpen(): boolean { return this.$(".panel").classList.contains("open"); }
  /** Open, and the person is typing in it. */
  get inUse(): boolean { return this.isOpen && this.root.activeElement === this.$(".row input"); }
  focusInput(): void { this.open(); (this.$(".row input") as HTMLInputElement).focus(); }
  setMode(m: ListenMode): void {
    (this.$(".mode") as HTMLSelectElement).value = m;
    this.$(".wake").hidden = m !== "always" || this.opts.wake === undefined;
  }
  setWake(words: string): void { (this.$(".wake input") as HTMLInputElement).value = words; }

  setState(state: State, detail?: string): void {
    const fab = this.$(".fab");
    fab.className = "fab " + state;
    this.$(".dot").className = "dot " + state;
    this.$(".status .text").textContent = detail || STATUS[state];
    this.$(".row .mic").classList.toggle("on", state === "listening");
  }

  setLevel(level: number): void {
    const ring = this.$(".fab .ring");
    ring.style.inset = `${-6 - Math.round(level * 10)}px`;
  }

  setStatus(text: string): void { this.$(".status .text").textContent = text; }

  private addMsg(cls: string, text: string, meta?: string): void {
    const log = this.$(".log");
    const d = document.createElement("div");
    d.className = "msg " + cls;
    d.textContent = text;
    if (meta) {
      const m = document.createElement("span");
      m.className = "meta";
      m.textContent = meta;
      d.appendChild(m);
    }
    log.appendChild(d);
    while (log.children.length > 12) log.firstElementChild?.remove();
    log.scrollTop = log.scrollHeight;
    this.$(".examples").style.display = "none";
  }

  addUser(text: string): void { this.addMsg("you", text); }
  addReply(text: string, ok = true, meta?: string, then?: { undo?: () => void; wrong?: () => void }): void {
    this.addMsg(ok ? "bot" : "bot bad", text, meta);
    if (!then?.undo && !then?.wrong) return;
    const row = document.createElement("div");
    row.className = "after";
    const button = (cls: string, label: string, click: (b: HTMLButtonElement) => void) => {
      const b = document.createElement("button");
      b.className = cls;
      b.textContent = label;
      b.onclick = () => click(b);
      row.appendChild(b);
    };
    const { undo, wrong } = then;
    if (undo) button("undo", "Undo", (b) => { b.remove(); undo(); });
    if (wrong) button("wrong", "That was wrong", (b) => { b.disabled = true; b.textContent = "Noted, thank you"; wrong(); });
    const log = this.$(".log");
    log.appendChild(row);
    log.scrollTop = log.scrollHeight;
  }
  /** Only the last command can be undone. */
  dropUndo(): void { this.root.querySelectorAll(".after .undo").forEach((b) => b.remove()); }

  private showList(title: string, empty: string, items: { label: string; click: () => void; group?: string }[]): void {
    if (this.confirming) return;                   // a question is waiting for an answer
    this.open();
    const box = document.createElement("div");
    box.className = "box results";
    box.innerHTML = `<div class="q"></div><div class="list"></div><button class="btn ghost shut">Close</button>`;
    (box.querySelector(".q") as HTMLElement).textContent = items.length ? title : empty;
    const list = box.querySelector(".list") as HTMLElement;
    let group = "";
    for (const it of items) {
      if (it.group && it.group !== group) {
        const head = document.createElement("div");
        head.className = "group";
        head.textContent = group = it.group;
        list.appendChild(head);
      }
      const b = document.createElement("button");
      b.className = "item";
      b.textContent = it.label;
      b.onclick = () => { this.slot(null); it.click(); };
      list.appendChild(b);
    }
    (box.querySelector(".shut") as HTMLElement).onclick = () => this.slot(null);
    this.slot(box);
  }

  /** `run`: complete as it is. Otherwise it goes into the box, to be finished. */
  showHelp(items: { label: string; text: string; run: boolean; group?: string }[]): void {
    this.showList("You can say, or type:", "Ask for any screen by its name.", items.map((it) => (
      { label: it.label, group: it.group, click: () => (it.run ? this.on.submit(it.text) : this.suggest(it.text, false)) })));
  }

  private showPast(): void {
    this.showList("Asked in this tab:", "Nothing asked in this tab yet.",
      this.on.history().map((t) => ({ label: t, click: () => this.on.submit(t) })));
  }

  private slot(el: HTMLElement | null): void {
    this.recording = false;
    const s = this.$(".slot");
    s.innerHTML = "";
    if (el) s.appendChild(el);
  }

  confirm(question: string): Promise<boolean> {
    this.open();
    const box = document.createElement("div");
    box.className = "box";
    box.innerHTML = `<div class="q"></div><button class="btn yes">Yes, do it</button><button class="btn ghost no">No</button>`;
    (box.querySelector(".q") as HTMLElement).textContent = question;
    this.slot(box);
    return new Promise((resolve) => {
      this.confirmResolve = (yes) => {
        this.confirmResolve = undefined;
        this.slot(null);
        resolve(yes);
      };
      (box.querySelector(".yes") as HTMLElement).onclick = () => this.confirmResolve?.(true);
      (box.querySelector(".no") as HTMLElement).onclick = () => this.confirmResolve?.(false);
    });
  }

  get confirming(): boolean { return !!this.confirmResolve; }
  answerConfirm(yes: boolean): void { this.confirmResolve?.(yes); }

  showResults(title: string, items: SearchResult[]): void {
    this.open();
    const box = document.createElement("div");
    box.className = "box results";
    const q = document.createElement("div");
    q.className = "q";
    q.textContent = title;
    box.appendChild(q);
    for (const it of items.slice(0, 8)) {
      const b = document.createElement("button");
      b.className = "item";
      b.textContent = it.title;
      if (it.subtitle) {
        const s = document.createElement("small");
        s.textContent = it.subtitle;
        b.appendChild(s);
      }
      b.onclick = () => { this.slot(null); this.on.pick(it); };
      box.appendChild(b);
    }
    this.slot(box);
  }

  /** Put text in the box, for the person to correct. */
  suggest(text: string, all = true): void {
    this.focusInput();
    const box = this.$(".row input") as HTMLInputElement;
    box.value = text;
    if (all) box.select();
  }
  clearSlot(): void { this.slot(null); }

  taskStart(id: string, title: string): void {
    const d = document.createElement("div");
    d.className = "task";
    d.dataset.id = id;
    d.innerHTML = `<span class="t"></span><span class="s">Working...</span>`;
    (d.querySelector(".t") as HTMLElement).textContent = title;
    this.$(".tasks").prepend(d);
  }

  taskProgress(id: string, text: string): void {
    const s = this.root.querySelector(`.task[data-id="${id}"] .s`);
    if (s) s.textContent = text;
  }

  taskDone(id: string, ok: boolean, result?: TaskResult | void, error?: string): void {
    const d = this.root.querySelector(`.task[data-id="${id}"]`) as HTMLElement | null;
    if (!d) return;
    d.classList.add(ok ? "done" : "failed");
    const s = d.querySelector(".s") as HTMLElement;
    s.textContent = ok ? "Ready" : `Failed: ${error || ""}`;
    if (ok && result && result.url) {
      const a = document.createElement("a");
      a.href = result.url;
      a.textContent = "Open";
      if (result.filename) a.download = result.filename;
      s.textContent = "";
      s.appendChild(a);
    }
  }

  toast(text: string, link?: { url: string; filename?: string }): void {
    const t = document.createElement("div");
    t.className = "toast";
    t.textContent = text + " ";
    if (link) {
      const a = document.createElement("a");
      a.href = link.url;
      a.textContent = "Open";
      if (link.filename) a.download = link.filename;
      t.appendChild(a);
    }
    this.$(".toasts").appendChild(t);
    setTimeout(() => t.remove(), 7000);
  }

  destroy(): void { this.watch.disconnect(); clearTimeout(this.due); this.host.remove(); }
}
