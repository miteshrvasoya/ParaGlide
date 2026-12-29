/** The SDK's core: what the app registered, the server connection, and running calls. */

import { Undo } from "./undo";
import { AppConfig, applyConfig, fetchConfig } from "./config";
import { Mic, Voice, browserRecognizer } from "./audio";
import { discoverScreens, FoundScreen } from "./discover";
import { closeDialog, fill, noteOptions, press, scroll } from "./act";
import { applyFilters, learnScreen, merge, paramsOf, pathKey } from "./learn";
import { busy, byRef, flash, labelOf, saveRefs, settle, visible, openDialog } from "./dom";
import { readContext, ScreenContext } from "./read";
import type {
  ActionOptions, EventName, InitOptions, LearnedScreen, ListenMode, Microphone, Outcome, Params, QueryOptions, ScreenOptions,
  SearchOptions, SearchResult, State, TaskOptions, Values,
} from "./types";
import { keyName, Settings, Widget } from "./ui";

export const VERSION = "0.2.0";

type Msg = Record<string, any>;
interface Result { ok: boolean; data?: any; error?: string; declined?: boolean }

const ID = /^[A-Za-z][\w.\-]*$/;

function checkId(kind: string, id: string): void {
  if (!ID.test(id)) throw new Error(`AirHail: ${kind} id "${id}" must start with a letter`);
}

function words(id: string): string {
  return id.replace(/([a-z0-9])([A-Z])/g, "$1 $2").replace(/[_\-.]+/g, " ").toLowerCase();
}

/** `names`: what the ids stand for, from the app's own answers to earlier lookups. */
function describe(params: Values, names: Record<string, unknown> = {}): string {
  return Object.entries(params || {}).filter(([, v]) => v !== undefined && v !== "")
    .map(([k, v]) => {
      const name = Object.prototype.hasOwnProperty.call(names, k) && typeof names[k] === "string" && names[k];
      return name ? `${words(k).replace(/ (id|number|no|code)$/, "")} "${name}" (${v})` : `${words(k)} ${v}`;
    }).join(", ");
}

function question(title: string, params: Values, names?: Record<string, unknown>): string {
  const what = describe(params, names);
  return what ? `${title}: ${what}?` : `${title}?`;
}

function parseKeys(spec: string | false | undefined): ((e: KeyboardEvent) => boolean) | null {
  if (!spec) return null;
  const parts = spec.toLowerCase().split("+").map((p) => p.trim());
  const key = parts.pop() || "";
  return (e) => e.ctrlKey === parts.includes("ctrl") && e.shiftKey === parts.includes("shift")
    && e.altKey === parts.includes("alt") && e.metaKey === parts.includes("meta")
    && (e.key.toLowerCase() === key || e.code.toLowerCase() === key || (key === "space" && e.code === "Space"));
}

export class AirHailClient {
  private undoer = new Undo((v) => this.keep("undo", v), () => this.recall("undo"),
    (href) => (this.opts.navigate ? this.opts.navigate(href) : location.assign(href)));
  readonly version = VERSION;
  private screens = new Map<string, ScreenOptions>();
  private searches = new Map<string, SearchOptions>();
  private queries = new Map<string, QueryOptions>();
  private actions = new Map<string, ActionOptions>();
  private tasks = new Map<string, TaskOptions>();
  private found: FoundScreen[] = [];
  private ws?: WebSocket;
  private retry = 0;
  private closed = false;
  private resyncTimer?: number;
  private listeners = new Map<string, Set<(d: any) => void>>();
  private waiting: ((o: Outcome) => void)[] = [];
  private current?: string;
  private streaming = false;
  private fromVoice = false;
  private autoListen = false;
  private cancelled = false;
  private taskCount = 0;
  private mic: Microphone;
  private voice: Voice;
  private widget?: Widget;
  private ready = false;                  // has the server accepted this connection?
  private token?: string;
  private renewTimer?: number;
  private leaving = false;                // is this page being replaced by another?
  private pageId = Math.random().toString(36).slice(2);
  private learnedAt = "";
  private initial = new Map<string, Map<string, string>>();
  private warned = new Set<string>();
  private names: string[] = [];           // to hear them right
  private spoken = false;                 // anything said or shown on this page yet?
  private configured: Promise<void> = Promise.resolve();
  private held = document.hidden;         // "always" mode: another tab listens, not this one
  private claims = 0;
  private release?: () => void;
  state: State = "connecting";
  mode: ListenMode;

  constructor(private opts: InitOptions) {
    if (!opts.server || !opts.key) throw new Error("AirHail.init needs { server, key }");
    this.mode = (this.recall("mode") as ListenMode) || opts.listen || "push";
    this.voice = new Voice(opts.lang);
    const onChunk = (pcm: ArrayBuffer) => {
      if (this.streaming && this.ws?.readyState === WebSocket.OPEN) this.ws.send(pcm);
      this.widget?.setLevel(this.mic.level);
    };
    this.mic = opts.host ? opts.host.microphone(onChunk) : new Mic(onChunk);
    if (opts.config) this.configured = this.configure(opts.config);
    if (opts.vocabulary) this.loadNames();
    const ui = opts.ui === undefined ? true : opts.ui;
    if (ui) {
      const cfg = typeof ui === "object" ? ui : {};
      const start = () => {
        if (this.closed) return;
        this.widget = new Widget({
          appName: this.opts.app?.name || document.title || "Voice", position: cfg.position || "bottom-right",
          accent: cfg.accent || "#2563eb", examples: this.opts.examples || [], mode: this.mode,
          voice: true, shortcutHint: this.hint(), guarded: !!opts.host,
          always: true,
          wake: opts.wakeWordFixed ? undefined : this.wakeWords().join(", "),
        }, {
          submit: (t) => this.run(t).catch(() => {}),
          mic: () => this.toggleListening(),
          mode: (m) => this.setMode(m),
          wake: (t) => this.setWakeWords(t.split(",")),
          help: () => this.showHelp(),
          history: () => this.history(),
          settings: () => this.settings(),
          change: (patch) => this.change(patch),
          resetKeys: () => this.change({ panel: undefined, talk: undefined }),
          firstTime: () => {
            if (this.recall("seen", true)) return false;
            return this.keep("seen", "1", true);            // storage blocked: never nag
          },
          pick: (item) => this.openResult(item),
        });
        this.widget.setState(this.state);
      };
      this.configured.then(() => {
        document.body ? start() : document.addEventListener("DOMContentLoaded", start);
      });
    }
    window.addEventListener("keydown", this.onKey, true);
    window.addEventListener("focus", this.onLook);
    document.addEventListener("visibilitychange", this.onLook);
    window.addEventListener("beforeunload", this.onLeaving);
    if (opts.learn !== false) document.addEventListener("click", this.onClick, true);
    window.addEventListener("pagehide", this.onGone);
    this.connect();
  }

  /** Fill in what the file describes; the page's own registrations and options win. */
  private async configure(source: string | AppConfig): Promise<void> {
    try {
      const cfg = typeof source === "string" ? await fetchConfig(source) : source;
      if ((cfg.version ?? 1) !== 1) throw new Error(`version ${cfg.version} needs a newer SDK`);
      this.opts = { ...this.opts, app: this.opts.app || cfg.app, examples: this.opts.examples || cfg.examples,
        wakeWord: this.opts.wakeWord || cfg.wakeWord, filters: this.opts.filters || cfg.filters };
      const maps: Record<string, Map<string, unknown>> = { screens: this.screens, search: this.searches,
        queries: this.queries, actions: this.actions, tasks: this.tasks };
      applyConfig(cfg, this, (kind, id) => maps[kind].has(id), this.opts);
    } catch (e: any) {
      console.error("AirHail: the config could not be used:", e?.message || e);
      this.emit("error", `config: ${e?.message || e}`);
    }
  }

  // The next page picks up where this one stops, so tell the server at once.
  private onLeaving = () => { this.leaving = true; };
  private onGone = () => {
    saveRefs();
    this.send({ type: "leaving" });
    this.ws?.close();
  };

  // -- filters found on screens nobody described ------------------------------
  private known(): Record<string, LearnedScreen> {
    const out: Record<string, LearnedScreen> = {};
    if (this.opts.learn !== false) {
      try {
        const saved = JSON.parse(this.recall("learned", true) || "[]");
        for (const s of Array.isArray(saved) ? saved : []) if (s?.path && Array.isArray(s.filters)) out[s.path] = s;
      } catch { /* blocked or damaged: learn again */ }
    }
    for (const s of this.opts.filters || []) out[pathKey(s.path)] = s;
    return out;
  }

  /** The filters learned so far. Check them, then pass them to `init({ filters })`. */
  learned(): LearnedScreen[] { return Object.values(this.known()); }

  /** Forget the learned filters of one screen (by path), or of all. */
  forget(path?: string): void {
    const rest = path === undefined ? [] : this.learned().filter((s) => s.path !== path);
    this.keep("learned", JSON.stringify(rest), true);
    this.resync();
  }

  private foundHere(): FoundScreen | undefined {
    const here = pathKey(location.href);
    return this.found.find((f) => pathKey(f.href) === here);
  }

  private learnHere(): void {
    const f = this.foundHere();
    const here = pathKey(location.href);
    if (!f || busy()) return;
    this.learnedAt = here;
    const { screen, values } = learnScreen(here, f.title);
    if (!this.initial.has(here)) this.initial.set(here, new Map());
    const first = this.initial.get(here)!;            // how the screen opened, before anyone used it
    values.forEach((v, label) => { if (!first.has(label)) first.set(label, v); });
    if (!screen || this.opts.learn === false || this.opts.filters?.some((s) => pathKey(s.path) === here)) return;
    const all = this.known();
    const next = merge(all[here], screen);
    if (JSON.stringify(all[here]) === JSON.stringify(next)) return;
    delete all[here];
    const mine = [...Object.values(all).filter((s) => !this.opts.filters?.includes(s)), next].slice(-100);
    if (!this.keep("learned", JSON.stringify(mine), true)) return;
    this.resync();
  }

  /** The person moved to another screen, or opened a dropdown whose choices we don't know. */
  private onClick = (e: Event) => {
    const drop = (e.composedPath()[0] as Element)?.closest?.("[role=combobox], [aria-haspopup=listbox]") as HTMLElement | null;
    window.setTimeout(() => {
      if (this.closed || (!(drop && noteOptions(drop)) && pathKey(location.href) === this.learnedAt)) return;
      settle().then(() => this.learnHere());
    }, 300);
  };

  /** Open a discovered screen with these filters. The page may be replaced on the way, so
   *  what is still to do is kept for the next one. */
  private async filterFound(f: { path: string; params: Values }): Promise<string | undefined> {
    const s = this.known()[f.path];
    if (!s) return "its filters are not known";
    if (pathKey(location.href) !== f.path) { this.keep("pending"); return "another screen opened"; }
    try {
      if (!this.initial.has(f.path)) this.learnHere();
      await applyFilters(s, f.params, this.initial.get(f.path) || new Map());
      return undefined;
    } catch (e: any) {
      this.keep("pending");
      if (!this.opts.filters?.includes(s)) this.forget(s.path);
      return String(e?.message || e);
    }
  }

  private pending(): { path: string; params: Values; tries: number; until: number } | undefined {
    try {
      const p = JSON.parse(this.recall("pending") || "null");
      if (p && p.until > Date.now() && p.tries < 4) return p;
    } catch { /* damaged */ }
    this.keep("pending");
    return undefined;
  }

  /** What AirHail sees on this screen: useful to check how well a page can be read. */
  look(): ScreenContext { return readContext(this.activeScreen() || this.foundHere()?.id); }

  /** The screen after something was done on it. If a new page is on its way, wait for it:
   *  this one's fields and buttons are about to go. */
  private async after(near?: Element): Promise<Result> {
    await settle(120, 4000, near);
    for (let i = 0; this.leaving && i < 100; i++) await new Promise((r) => setTimeout(r, 100));
    this.leaving = false;                          // it was a download, or the person stayed
    this.learnHere();
    return { ok: true, data: { context: this.look() } };
  }

  // -- registration (chainable) ---------------------------------------------
  screen(id: string, o: ScreenOptions): this { checkId("screen", id); this.screens.set(id, o); this.resync(); return this; }
  search(type: string, o: SearchOptions): this { checkId("search", type); this.searches.set(type, o); this.resync(); return this; }
  query(id: string, o: QueryOptions): this { checkId("query", id); this.queries.set(id, o); this.resync(); return this; }
  action(id: string, o: ActionOptions): this { checkId("action", id); this.actions.set(id, o); this.resync(); return this; }
  task(id: string, o: TaskOptions): this { checkId("task", id); this.tasks.set(id, o); this.resync(); return this; }

  /** Take back a registration, for a component that went away. */
  unregister(kind: "screen" | "search" | "query" | "action" | "task", id: string): void {
    const maps = { screen: this.screens, search: this.searches, query: this.queries,
                   action: this.actions, task: this.tasks } as const;
    if (maps[kind].delete(id)) this.resync();
  }

  /** Tell AirHail which registered screen is showing (if it can't tell from the URL). */
  setScreen(id: string | undefined): void { this.current = id; }

  /** Read the menus again (after the app changed them). */
  refresh(): void { this.resync(); }

  on(event: EventName, fn: (data: any) => void): () => void {
    if (!this.listeners.has(event)) this.listeners.set(event, new Set());
    this.listeners.get(event)!.add(fn);
    return () => this.listeners.get(event)?.delete(fn);
  }

  private emit(event: EventName, data?: any): void {
    this.listeners.get(event)?.forEach((fn) => { try { fn(data); } catch (e) { console.error(e); } });
  }

  /** Fetch the app's names again, for example after customers were added. */
  async loadNames(): Promise<void> {
    const from = this.opts.vocabulary;
    try {
      const list = typeof from === "function" ? await from() : from || [];
      this.names = list.filter((n) => typeof n === "string" && n).slice(0, 500);
      if (this.ready) this.resync();
    } catch (e) {
      console.error("AirHail: vocabulary failed", e);          // commands work without it
    }
  }

  manifest(): Msg {
    const params = (p?: Params) => {
      const out: Msg = {};
      for (const [k, v] of Object.entries(p || {})) out[k] = typeof v === "string" ? { type: v } : v;
      return out;
    };
    const pick = (o: { title?: string; description?: string; keywords?: string[]; params?: Params }) => ({
      title: o.title, description: o.description, keywords: o.keywords, params: params(o.params),
    });
    const screens: Msg[] = [];
    const titles = new Set<string>();
    for (const [id, s] of this.screens) {
      screens.push({ id, group: s.group, ...pick(s) });
      titles.add(`${(s.group || "").toLowerCase()}|${s.title.toLowerCase()}`);
      titles.add(`|${s.title.toLowerCase()}`);
    }
    if (this.opts.discover !== false) {
      const sel = typeof this.opts.discover === "object" ? this.opts.discover.selector : undefined;
      const paths = new Set([...this.screens.values()].map((s) => (s.path || "").split("?")[0]).filter(Boolean));
      this.found = discoverScreens(sel).filter((f) => !this.screens.has(f.id)
        && !paths.has(f.href.split("?")[0])
        && !titles.has(`${f.group.toLowerCase()}|${f.title.toLowerCase()}`)
        && !(f.group === "" && titles.has(`|${f.title.toLowerCase()}`)));
      const known = this.known();
      for (const f of this.found) {
        const s = known[pathKey(f.href)];
        screens.push({ id: f.id, title: f.title, group: f.group, keywords: f.keywords, auto: true,
          ...(s ? { params: paramsOf(s) } : {}) });
      }
    }
    return {
      app: this.opts.app || { name: document.title },
      screens,
      vocabulary: this.names,
      search: [...this.searches].map(([type, s]) => ({ type, description: s.description, keywords: s.keywords })),
      queries: [...this.queries].map(([id, q]) => ({ id, ...pick(q) })),
      actions: [...this.actions].map(([id, a]) => ({ id, ...pick(a), risk: a.risk })),
      tasks: [...this.tasks].map(([id, t]) => ({ id, ...pick(t), risk: t.risk })),
    };
  }

  // -- kept for this browser tab, so a page load doesn't end the conversation --
  private slot(name: string): string {
    return `airhail:${this.opts.key}:${this.opts.user || ""}:${name}`;
  }
  /** `lasting`: for the next visits too, not only this tab. */
  private recall(name: string, lasting = false): string | undefined {
    if (this.opts.host) return this.opts.host.recall(name, lasting);
    try { return (lasting ? localStorage : sessionStorage).getItem(this.slot(name)) || undefined; } catch { return undefined; }
  }
  private keep(name: string, value?: string, lasting = false): boolean {
    if (this.opts.host) { this.opts.host.keep(name, value, lasting); return true; }
    try {
      const store = lasting ? localStorage : sessionStorage;
      if (value) store.setItem(this.slot(name), value);
      else store.removeItem(this.slot(name));
      return true;
    } catch { return false; }                    // storage is blocked: just don't resume
  }

  // -- connection -------------------------------------------------------------
  private connect(): void {
    if (this.closed) return;
    const url = this.opts.server.replace(/\/$/, "").replace(/^http/, "ws")
      + `/v1/session?key=${encodeURIComponent(this.opts.key)}`;
    const ws = this.opts.host ? this.opts.host.connect() : new WebSocket(url);
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onopen = () => { this.hello(); };
    ws.onmessage = (e) => { if (typeof e.data === "string") this.handle(JSON.parse(e.data)); };
    ws.onclose = (e) => {
      if (this.ws !== ws) return;
      this.ready = false;
      this.streaming = false;
      clearTimeout(this.renewTimer);
      this.mic.stop();
      this.waiting.splice(0).forEach((f) => f({ ok: false, say: "The connection was lost." }));
      if (e.code === 4401) {
        this.setState("offline", "This page isn't allowed to use the voice server (check the key)");
        return;
      }
      if (e.code === 1009) {
        console.error("AirHail: a message was too big for the voice server. Describe fewer screens, "
          + "or raise AIRHAIL_MAX_MESSAGE_KB there.");
      }
      this.token = undefined;                    // ask for a fresh one next time
      this.setState("offline", e.code === 4403 ? "Couldn't sign in to the voice server"
        : e.code === 4429 ? "Too much at once - trying again shortly" : undefined);
      if (e.code === 4429) this.retry = Math.max(this.retry, 4);
      const delay = [500, 1000, 2000, 5000, 10000][Math.min(this.retry++, 4)];
      setTimeout(() => this.connect(), delay);
    };
  }

  private async hello(): Promise<void> {
    const ws = this.ws;
    await this.configured;
    if (this.ws !== ws || ws?.readyState !== WebSocket.OPEN) return;
    if (document.readyState === "loading") {       // the menus aren't there yet
      await new Promise((r) => document.addEventListener("DOMContentLoaded", r, { once: true }));
      if (this.ws !== ws || ws?.readyState !== WebSocket.OPEN) return;
    }
    if (this.opts.getToken && !this.token) {
      try {
        this.token = await this.opts.getToken();
      } catch (e) {
        console.error("AirHail: getToken failed", e);
      }
      if (this.ws !== ws || ws?.readyState !== WebSocket.OPEN) return;
      if (!this.token) return ws.close();        // tries again after a pause
    }
    const today = new Date();
    const local = new Date(today.getTime() - today.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    this.send({ type: "hello", manifest: this.manifest(), today: local, locale: navigator.language,
      resume: this.recall("resume"), token: this.token, page: this.pageId,
      asks: !!this.widget,
      wake: this.wakeWords() });
  }

  private resync(): void {
    clearTimeout(this.resyncTimer);
    this.resyncTimer = window.setTimeout(() => {
      if (this.ws?.readyState === WebSocket.OPEN) this.hello();
    }, 30);
  }

  private send(msg: Msg): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(msg));
  }

  private setState(s: State, detail?: string): void {
    this.state = s;
    this.widget?.setState(s, detail);
    this.emit("state", s);
  }

  // -- commands ---------------------------------------------------------------
  /** Run a typed (or otherwise obtained) command. */
  run(text: string): Promise<Outcome> {
    this.fromVoice = false;
    return this.command(text);
  }

  private command(text: string, voice = false): Promise<Outcome> {
    if (this.ws?.readyState !== WebSocket.OPEN) {
      return Promise.resolve({ ok: false, say: "Not connected to the voice server." });
    }
    if (!this.ready) return Promise.resolve({ ok: false, say: "Still connecting. Try again in a second." });
    this.cancelled = false;
    this.spoken = true;
    this.begin(text);
    this.widget?.addUser(text);
    this.widget?.clearSlot();
    const go = () => this.send({ type: "text", text, voice, context: this.look() });
    if (busy()) settle(60, 2000).then(go);         // what they mean may still be loading
    else go();
    return new Promise((resolve) => this.waiting.push(resolve));
  }

  private begin(text: string): void {
    this.undoer.begin();
    this.widget?.dropUndo();
    const past = this.history().filter((t) => t !== text);
    this.keep("history", JSON.stringify([text, ...past].slice(0, 20)));      // this tab only
  }

  /** What was asked in this tab, newest first. */
  history(): string[] {
    try { return JSON.parse(this.recall("history") || "[]"); } catch { return []; }
  }

  /** What can be said, in the panel: first what fits the screen that is showing. */
  private routines: string[] = [];

  showHelp(): void {
    const m = this.manifest();
    const title = (x: Msg) => String(x.title || x.id);
    const items: { label: string; text: string; run: boolean; group: string }[] = [];
    let group = "On this screen";
    const put = (label: string, text: string, run = true) => items.push({ label, text, run, group });
    const add = (label: string, text: string, params?: Msg) => put(label, text, !Object.keys(params || {}).length);

    const id = this.activeScreen() || this.foundHere()?.id;
    const here = m.screens.find((s: Msg) => s.id === id);
    const filters = Object.entries((here?.params || {}) as Record<string, Msg>).slice(0, 4);
    for (const [name, spec] of filters) {
      const what = title(here!);
      if (spec.type === "enum") {
        for (const v of (spec.enum || []).slice(0, 3)) put(`${what}: ${v}`, `show ${v} ${what}`);
      } else if (spec.type === "date") put(`${what} this month`, `show ${what} this month`);
      else if (spec.type !== "boolean") put(`${what} for a ${words(name)}`, `show ${what} for `, false);
    }
    if (!filters.length) {          // nobody described this screen: go by the fields on it
      const typed = (this.look().fields || []).filter((f) => f.label && !f.row
        && !["password", "checkbox", "switch", "file"].includes(f.type));
      for (const f of typed.slice(0, 3)) put(`Set ${f.label}`, `set ${f.label} to `, false);
    }
    if (openDialog()) put("Close this pop-up", "close the popup");
    if (document.documentElement.scrollHeight > innerHeight + 40) put("Scroll down", "scroll down");

    group = "Your commands";
    for (const phrase of this.routines) {
      const at = phrase.indexOf("{");
      put(phrase, at < 0 ? phrase : phrase.slice(0, at), at < 0);
    }

    group = "Anywhere in this app";
    for (const x of m.queries.slice(0, 4)) add(title(x), title(x), x.params);
    for (const x of m.actions.filter((a: Msg) => a.risk !== "blocked").slice(0, 4)) add(title(x), title(x), x.params);
    for (const x of m.tasks.slice(0, 3)) add(title(x), title(x), x.params);
    for (const x of m.search.slice(0, 3)) put(`Find a ${x.type}`, `find ${x.type} `, false);
    for (const x of m.screens.filter((s: Msg) => s !== here).slice(0, 12)) add(`Open ${title(x)}`, `open ${title(x)}`);
    this.widget?.showHelp(items);
  }

  // -- what each person chooses -------------------------------------------------
  private chosen(): Partial<Settings> {
    try { return JSON.parse(this.recall("settings", true) || "{}") || {}; } catch { return {}; }
  }

  private settings(): Settings {
    const mine = this.chosen();
    const keys = (name: "panel" | "talk", usual: string): string | false => {
      const app = this.opts.shortcuts?.[name];
      return app === false ? false : mine[name] ?? app ?? usual;
    };
    return {
      aloud: mine.aloud ?? this.opts.speak !== false,
      rate: typeof mine.rate === "number" && mine.rate >= 0.5 && mine.rate <= 2 ? mine.rate : 1.05,
      panel: keys("panel", "ctrl+k"), talk: keys("talk", "ctrl+shift+space"),
    };
  }

  private change(patch: Partial<Settings>): void {
    this.keep("settings", JSON.stringify({ ...this.chosen(), ...patch }), true);
    if (patch.aloud === false) this.voice.stop();
    this.widget?.setHint(this.hint());
  }

  private hint(): string {
    const { panel, talk } = this.settings();
    return [panel && `${keyName(panel)} to type`, talk && `${keyName(talk)} to talk`, "Esc to stop"]
      .filter(Boolean).join(" · ");
  }

  private async speak(text: string): Promise<void> {
    const { aloud, rate } = this.settings();
    if (aloud) await this.voice.say(text, rate);
  }

  /** Tell the dashboard that this reply wasn't what was meant. */
  private wrong(ref: number): void { this.send({ type: "wrong", ref }); }

  private async undoLast(undo: () => Promise<void>): Promise<void> {
    if (this.state === "thinking" || !(await this.ask("Undo the last command?"))) return;
    try {
      await undo();
      this.widget?.addReply("Undone.");
    } catch (e) {
      console.error("AirHail: undo failed", e);
      this.widget?.addReply("Couldn't undo that. Please check the screen.", false);
    }
  }

  /** Open the panel, ready to type. */
  open(): void { this.widget?.focusInput(); }

  /** Stop whatever is happening: listening, working, a question on screen. */
  cancel(): void {
    this.cancelled = true;
    this.send({ type: "cancel" });
    this.stopMic();
    this.voice.stop();
    if (this.widget?.confirming) this.widget.answerConfirm(false);
    this.setState("idle", "Stopped");
    if (this.staysOn()) this.startWake();
  }

  /** The microphone stays on between commands. */
  private staysOn(): boolean {
    return this.mode === "always" || this.mode === "continuous";
  }

  setMode(m: ListenMode): void {
    this.mode = m;
    this.keep("mode", m);
    this.widget?.setMode(m);
    this.stopMic();
    this.release?.();
    if (this.staysOn()) this.claim();
    else this.setState("idle", m === "after-task" ? "Hands-free: I listen again after each command"
      : "Press the mic to talk");
  }

  /** What starts a command in "always" mode: chosen here, or by the app. */
  wakeWords(): string[] {
    const own = this.opts.wakeWordFixed ? undefined : this.recall("wake", true);
    return own ? own.split(",") : this.opts.wakeWord || (this.opts.app?.name ? [this.opts.app.name] : []);
  }

  /** The person's own wake words, kept in this browser. None: back to the app's. */
  setWakeWords(words: string[]): void {
    const own = words.map((w) => w.replace(/[^\p{L}\p{M}\p{N}' ]/gu, " ").replace(/\s+/g, " ").trim())
      .filter(Boolean).slice(0, 5);
    this.keep("wake", own.join(",") || undefined, true);
    this.widget?.setWake(this.wakeWords().join(", "));
    if (this.ready) this.hello();
    if (this.staysOn() && this.state !== "thinking") { this.stopMic(); this.claim(); }
  }

  // -- voice ------------------------------------------------------------------
  toggleListening(): void {
    if (this.streaming && this.state === "listening") {
      this.send({ type: "audio_end" });           // done talking: process now
      return;
    }
    this.listen(false);
  }

  private async listen(auto: boolean, purpose: "command" | "answer" = "command"): Promise<void> {
    this.autoListen = auto;
    if (this.opts.stt === "browser") {
      this.setState("listening");
      try {
        const text = await browserRecognizer(this.opts.lang, (t) => this.widget?.setStatus(`"${t}"...`));
        if (purpose === "answer") return this.onAnswer(text, yesNo(text));
        if (!text) return this.afterSilence();
        this.fromVoice = true;
        this.command(text).catch(() => {});
      } catch (e: any) {
        this.setState("idle", `Speech: ${e.message}`);
      }
      return;
    }
    this.widget?.setStatus("Starting the microphone...");      // what is said now is lost
    try {
      await this.mic.start();
    } catch (e: any) {
      if (e?.name === "MicStopped") return;
      this.setState("idle", "Microphone blocked - allow it in the browser to talk");
      this.widget?.toast(this.opts.host && e?.message
        || "Allow the microphone for this site to use voice. You can still type.");
      return;
    }
    this.mic.muted = false;
    this.streaming = true;
    this.send({ type: "audio_start", context: readContext(this.activeScreen()), purpose });
  }

  /** The server isn't sure what it heard. Better one question than the wrong thing done. */
  private async onUnsure(text: string): Promise<void> {
    this.stopMic();
    this.fromVoice = true;
    this.cancelled = false;
    const yes = await this.ask(`Did you say "${text.replace(/[\s.,?!]+$/, "")}"?`);
    if (this.cancelled) return;
    if (yes) { this.command(text, true).catch(() => {}); return; }
    this.send({ type: "misheard" });
    if (this.mode === "after-task") { this.listen(true); return; }
    if (this.staysOn()) this.startWake();
    else this.setState("idle", "Press the mic and say it again, or correct it here");
    this.widget?.suggest(text);
  }

  /**
   * Only one tab listens for the wake word, or a command would be done in each of them: the one
   * looked at last. It goes on when the person looks at something else.
   */
  private claim(): void {
    this.held = false;
    const locks = navigator.locks, mine = ++this.claims;
    if (!this.opts.host && locks) {
      locks.request("airhail-listening", { steal: true }, () => new Promise<void>((done) => { this.release = done; }))
        .catch(() => { if (mine === this.claims) this.pause(); });          // another tab took it
    }
    this.startWake();
  }

  /** Another tab listens now. This one takes over again when the person looks at it. */
  pause(): void {
    if (!this.staysOn()) { if (this.state === "listening") this.cancel(); return; }
    this.held = true;
    this.stopMic();
    if (this.state !== "thinking") this.setState("idle", "Listening in another tab. Click here to use this one");
  }

  private onLook = (): void => {
    if (!this.staysOn() || !this.ready) return;
    if (document.hidden) { if (!this.opts.host && !navigator.locks) this.pause(); } else if (this.held) this.claim();
  };

  private startWake(): void {
    if (this.held || !this.ready || this.closed) return;
    this.mic.start().then(() => {
      if (this.held || !this.staysOn()) return this.stopMic();
      this.mic.muted = false;
      this.streaming = true;
      const wake = this.mode === "always";
      this.send({ type: "audio_start", wake, continuous: !wake, context: readContext(this.activeScreen()) });
    }).catch((e) => {
      if (e?.name === "MicStopped") return;
      this.held = true;                              // tries again when the person comes back
      this.setState("idle", this.opts.host && e?.message || "Microphone blocked - allow it to use always-listening");
    });
  }

  private stopMic(): void {
    this.streaming = false;
    this.mic.stop();
  }

  private afterSilence(): void {
    if (this.staysOn()) return this.startWake();
    this.stopMic();
    this.setState("idle", this.autoListen ? "Stopped listening - press the mic to talk again"
      : "Didn't hear anything - try again");
  }

  private onAnswer(text: string, yes: boolean | null): void {
    if (!this.widget?.confirming) return;
    if (yes === null) {
      this.widget.setStatus(`Heard "${text}" - say yes or no, or use the buttons`);
      this.listen(false, "answer");
      return;
    }
    this.widget.answerConfirm(yes);
  }

  // -- messages from the server -----------------------------------------------
  private handle(m: Msg): void {
    switch (m.type) {
      case "ready":
        this.routines = (m.routines || []).map(String);
        this.keep("resume", m.resume);
        this.retry = 0;
        for (const w of m.warnings || []) {           // for the developer, each once
          if (!this.warned.has(w)) { this.warned.add(w); console.warn(`AirHail: ${w}`); }
        }
        clearTimeout(this.renewTimer);
        if (m.expires_in !== undefined && this.opts.getToken) {
          this.renewTimer = window.setTimeout(() => { this.token = undefined; this.hello(); },
            Math.max(5, m.expires_in * 0.8) * 1000);
        }
        if (this.ready) break;                   // an update on a working connection
        this.ready = true;
        if (m.resumed && !this.spoken) {
          for (const h of m.history || []) { this.widget?.addUser(h.text); this.widget?.addReply(h.say); }
        }
        this.spoken = true;
        this.emit("ready", m);
        if (m.running) {                           // a command that opened this page goes on
          this.fromVoice = !!m.running.voice;
          this.widget?.addUser(m.running.text);
          this.setState("thinking");
          break;
        }
        settle().then(() => { if (!this.closed) this.learnHere(); });
        this.setState("idle", m.stt ? undefined : "Ready (type your commands)");
        if (this.staysOn()) { if (!this.held || !document.hidden) this.claim(); }
        else if (this.mode === "after-task") {
          // The extension's microphone needs no click on the page, so it just goes on.
          if (this.opts.host && m.stt && !document.hidden) this.listen(true);
          else this.setState("idle", "Hands-free: press the mic once to start");
        }
        break;
      case "listening":
        this.setState(m.wake ? "standby" : "listening", m.answer ? "Say yes or no"
          : m.wake ? `Say "${this.wakeWords()[0]}", then what you need`
          : this.mode === "continuous" ? 'Listening. Say "stop listening" to end' : undefined);
        break;
      case "level":
        break;
      case "partial":
        this.widget?.setStatus(`"${m.text}" ...`);
        this.emit("partial", m.text);
        break;
      case "heard":
        if (this.mode !== "always") this.stopMic();
        if (m.wake_only) {
          this.listen(true);
          break;
        }
        this.fromVoice = true;
        this.cancelled = false;
        this.begin(m.text);
        this.widget?.addUser(m.text);
        this.widget?.clearSlot();
        this.emit("heard", m.text);
        break;
      case "unsure":
        this.onUnsure(m.text);
        break;
      case "no_speech":
        this.afterSilence();
        break;
      case "ignored":
        break;
      case "answer":
        this.stopMic();
        this.onAnswer(m.text, m.yes);
        break;
      case "thinking":
        this.setState("thinking");
        break;
      case "call":
        this.emit("call", m);
        this.execute(m).then((r) => this.send({ type: "result", id: m.id, ...r }));
        break;
      case "say":
        this.widget?.setStatus(m.text);
        this.emit("say", m.text);
        break;
      case "done":
        this.finish(m as Outcome);
        break;
      case "error":
        this.widget?.setStatus(m.message);
        this.emit("error", m.message);
        if (m.code === "speech_busy" || m.code === "speech_failed") {
          this.stopMic();
          this.setState("idle", m.message);
          if (this.staysOn()) window.setTimeout(() => {
            if (this.ready && this.staysOn() && !this.streaming) this.startWake();
          }, 5000);
          break;
        }
        if (m.code === "no_wake") {                // nothing listens, so the microphone goes off
          this.setMode("push");
          this.setState("idle", m.message);
          break;
        }
        if (/busy/.test(m.message)) break;
        if (this.state === "listening") this.afterSilence();
        break;
    }
  }

  private async finish(o: Outcome): Promise<void> {
    const t = o.timing || {};
    const meta = o.path === "fast" ? `instant · ${Math.round(t.server_ms ?? t.total_ms ?? 0)} ms`
      : o.path === "memory" ? `remembered · ${Math.round(t.server_ms ?? t.total_ms ?? 0)} ms`
      : o.path === "model" ? `${((t.server_ms ?? 0) / 1000).toFixed(1)} s` : undefined;
    const undo = this.undoer.finish();
    const ref = (o as Msg).ref;
    this.widget?.addReply(o.say, o.ok, meta, {
      undo: undo && (() => this.undoLast(undo)),
      wrong: ref ? () => this.wrong(ref) : undefined,
    });
    if ((o as Msg).help) this.showHelp();
    this.waiting.shift()?.(o);
    this.emit("done", o);
    const wasVoice = this.fromVoice;
    if (this.staysOn()) this.mic.muted = true;
    this.setState("idle", o.ok ? "Done" : "Couldn't do that");
    if (wasVoice) await this.speak(o.say);
    this.mic.muted = false;
    if ((o as Msg).stop_listening) { this.setMode("push"); return; }
    if (this.state !== "idle") return;             // the next command came already
    if (wasVoice && !this.cancelled && (this.mode === "after-task" || this.mode === "always" && this.opts.followUp)) {
      this.listen(true);
    } else if (this.staysOn()) this.startWake();
  }

  // -- running calls inside the app -------------------------------------------
  activeScreen(): string | undefined {
    for (const [id, s] of this.screens) {
      try {
        if (s.isActive?.()) return id;
      } catch { /* app code */ }
      if (s.path) {
        const base = s.path.split("?")[0];
        const here = base.startsWith("#") ? location.hash.split("?")[0] : location.pathname;
        if (here === base) return id;
      }
    }
    return this.current;
  }

  private async ask(question: string): Promise<boolean> {
    if (!this.widget) return window.confirm(question);
    const answer = this.widget.confirm(question);
    if (this.fromVoice) {
      await this.speak(question);
      if (this.widget.confirming) this.listen(false, "answer");
    }
    return answer;
  }

  private async navigate(id: string, params: Values): Promise<Result> {
    const s = this.screens.get(id);
    if (s) {
      await s.open(params || {});
      this.current = id;
    } else {
      const f = this.found.find((x) => x.id === id);
      if (!f) return { ok: false, error: `unknown screen ${id}` };
      const path = pathKey(f.href);
      const filters = Object.keys(params || {}).length > 0;
      this.keep("pending", filters ? JSON.stringify({ path, params, tries: 0, until: Date.now() + 20000 }) : undefined);
      if (f.link.isConnected) f.link.click();            // let the app's router handle it
      else if (this.opts.navigate) this.opts.navigate(f.href);
      else if (f.href.startsWith("#")) location.hash = f.href;
      else location.assign(f.href);
      this.current = id;
    }
    let r = await this.after();
    const found = !s && this.found.find((x) => x.id === id);
    if (found && this.known()[pathKey(found.href)]) {
      // Without filters asked for, this puts back any that were left set.
      const problem = await this.filterFound({ path: pathKey(found.href), params: params || {} });
      if (problem && Object.keys(params || {}).length) {
        return { ok: false, error: problem, data: { context: this.look() } };
      }
      r = await this.after();
      this.keep("pending");
    }
    r.data.context.screen = id;
    return r;
  }

  private async openResult(item: SearchResult): Promise<void> {
    if (item.screen) {
      const r = await this.navigate(item.screen, item.params || {});
      this.widget?.addReply(r.ok ? `Opened ${item.title}.` : `Couldn't open ${item.title}.`, r.ok);
    }
  }

  private async execute(call: Msg): Promise<Result> {
    const { tool, args = {}, confirm, names } = call;
    try {
      const done = await this.opts.host?.run?.(call, (q) => this.ask(q));
      if (done) {
        // Sent now: what was pressed may be about to replace the page, and the result with it.
        const { used } = done as { used?: unknown[] };
        if (used?.length) this.send({ type: "used", used });
        delete (done as { used?: unknown[] }).used;
        if (tool !== "navigate" && tool !== "look") this.undoer.never();
        const context = (await this.after()).data.context;
        return { ...done, data: { context, ...(done.ok || done.declined ? {} : { problem: done.error }) } };
      }
      switch (tool) {
        case "navigate":
          return await this.navigate(args.screen, args.params || {});
        case "search": {
          const s = this.searches.get(args.type);
          if (!s) return { ok: false, error: `unknown search ${args.type}` };
          const items = (await s.handler(String(args.query || ""))) || [];
          return { ok: true, data: items.slice(0, 20) };
        }
        case "query": {
          const q = this.queries.get(args.name);
          if (!q) return { ok: false, error: `unknown query ${args.name}` };
          return { ok: true, data: await q.handler(args.params || {}) };
        }
        case "action": {
          const a = this.actions.get(args.name);
          if (!a) return { ok: false, error: `unknown action ${args.name}` };
          if (a.risk === "blocked") return { ok: false, error: "blocked: this is never run by voice" };
          if ((confirm || a.risk === "confirm")
              && !(await this.ask(question(a.title, args.params, names)))) {
            return { ok: false, declined: true, error: "the user said no" };
          }
          const result = await a.handler(args.params || {});
          if (a.undo) this.undoer.add(() => a.undo!(args.params || {}, result));
          else this.undoer.never();
          const r = await this.after();
          return { ok: true, data: { result, context: r.data.context } };
        }
        case "task": {
          const t = this.tasks.get(args.name);
          if (!t) return { ok: false, error: `unknown task ${args.name}` };
          if (t.risk === "blocked") return { ok: false, error: "blocked: this is never run by voice" };
          if ((confirm || t.risk === "confirm")
              && !(await this.ask(question(t.title, args.params, names)))) {
            return { ok: false, declined: true, error: "the user said no" };
          }
          this.undoer.never();
          this.startTask(t, args.params || {});
          return { ok: true, data: { started: true } };
        }
        case "look": {
          const r = await this.after();
          const p = this.pending();
          if (!p) return r;
          this.keep("pending", JSON.stringify({ ...p, tries: p.tries + 1 }));
          const problem = await this.filterFound(p);
          const done = await this.after();
          this.keep("pending");
          return problem ? { ...done, data: { ...done.data, problem } } : done;
        }
        case "fill": {
          const el = byRef(args.ref);
          if (!el) return { ok: false, error: `field ${args.ref} is gone`, data: { context: this.look() } };
          if (confirm && !(await this.ask(`Set "${labelOf(el)}" to "${args.value}"?`))) {
            return { ok: false, declined: true, error: "the user said no" };
          }
          await flash(el, 300);
          this.undoer.field(el, !!args.enter);
          try {
            await fill(el, String(args.value ?? ""), !!args.enter);
          } catch (e: any) {
            return { ok: false, error: String(e?.message || e), data: { context: this.look() } };
          }
          return await this.after(el);
        }
        case "click": {
          const el = byRef(args.ref);
          if (!el) return { ok: false, error: `button ${args.ref} is gone`, data: { context: this.look() } };
          if (confirm && !(await this.ask(`Press "${labelOf(el)}"${args.row ? ` for ${args.row}` : ""}?`))) {
            return { ok: false, declined: true, error: "the user said no" };
          }
          if (!visible(el)) return { ok: false, error: "it went away before it could be pressed" };
          await flash(el, 300);
          this.undoer.never();
          press(el);
          return await this.after(el);
        }
        case "scroll":
          await scroll(args.to, args.target, args.amount === "little");
          return await this.after();
        case "close":
          await closeDialog();
          return await this.after();
        case "show_results":
          this.widget?.showResults(args.title || "Pick one", args.items || []);
          return { ok: true };
        default:
          return { ok: false, error: `unknown tool ${tool}` };
      }
    } catch (e: any) {
      return { ok: false, error: String(e?.message || e) };
    }
  }

  private startTask(t: TaskOptions, params: Values): void {
    const id = `t${++this.taskCount}`;
    const title = `${t.title}${Object.keys(params).length ? ": " + describe(params) : ""}`;
    this.widget?.taskStart(id, title);
    this.emit("task-start", { id, title });
    Promise.resolve()
      .then(() => t.handler(params, { progress: (text) => this.widget?.taskProgress(id, text) }))
      .then((result) => {
        const r = result || {};
        this.widget?.taskDone(id, true, r);
        const say = r.say || `${t.title} is ready.`;
        this.widget?.toast(say, r.url ? { url: r.url, filename: r.filename } : undefined);
        if (!this.voice.speaking) this.speak(say);
        this.emit("task-done", { id, ok: true, result: r });
      })
      .catch((e) => {
        this.widget?.taskDone(id, false, undefined, String(e?.message || e));
        this.widget?.toast(`${t.title} failed: ${e?.message || e}`);
        this.emit("task-done", { id, ok: false, error: String(e?.message || e) });
      });
  }

  private onKey = (e: KeyboardEvent): void => {
    if (!e.isTrusted) return;                      // our own key presses, not the person's
    if (this.widget?.recording) return;            // they are choosing a shortcut
    const keys = this.settings();
    const panel = parseKeys(keys.panel);
    const talk = parseKeys(keys.talk);
    if (panel?.(e)) {
      e.preventDefault();
      this.widget?.inUse ? this.widget.close() : this.widget?.focusInput();
    } else if (talk?.(e)) {
      e.preventDefault();
      this.widget?.open();
      this.toggleListening();
    } else if (e.key === "Escape" && (this.streaming || this.state === "thinking" || this.widget?.confirming)) {
      this.cancel();
    }
  };

  /** Disconnect, forget the conversation and remove the widget. Call this on sign-out. */
  destroy(): void {
    this.closed = true;
    clearTimeout(this.renewTimer);
    window.removeEventListener("beforeunload", this.onLeaving);
    window.removeEventListener("pagehide", this.onGone);
    document.removeEventListener("click", this.onClick, true);
    this.keep("resume");
    this.keep("mode");
    this.keep("history");
    this.keep("undo");
    window.removeEventListener("keydown", this.onKey, true);
    window.removeEventListener("focus", this.onLook);
    document.removeEventListener("visibilitychange", this.onLook);
    this.release?.();
    this.stopMic();
    this.voice.stop();
    this.ws?.close();
    this.widget?.destroy();
  }
}

function yesNo(text: string): boolean | null {
  const w = new Set((text.normalize("NFC").toLowerCase().match(/[\p{L}\p{M}']+/gu) || []));
  if (["no", "nope", "cancel", "stop", "don't", "nahi", "nahin", "mat", "wait", "नहीं", "नही", "मत", "रुको"].some((x) => w.has(x))) return false;
  if (["yes", "yeah", "yep", "sure", "ok", "okay", "confirm", "haan", "go", "हाँ", "हां", "जी", "ठीक"].some((x) => w.has(x))) return true;
  return null;
}
